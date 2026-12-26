"""Pairs of a render and an export, read once and kept on the disk in their reduced form.

A full-size picture of 40 megapixels takes seconds to read and 240 MB of memory. Every render
is paired with one export per preset, and each pair is needed twice: for its evidence, and to be
judged by a LUT that has not seen it. So both pictures are reduced when they are first read, and
only the reduced ones are read after that. One full picture is in memory at a time.
"""

from __future__ import annotations

import hashlib
import os
import re
import zipfile
from collections.abc import Collection, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.errors import LutError, PairError, ScratchError
from image_roll.lut.fit import Evidence, gather
from image_roll.lut.matching import Photo, check_same_photo
from image_roll.lut.own_change import Places, Tones, tones_of
from image_roll.lut.pair import FRAME, Mask, Picture, align, halve, reduce_picture
from image_roll.lut.tiff import read_rgb16

type Pixels = NDArray[np.uint16]

#: Goes up when a picture is reduced or a pair is laid on one another in another way, so that no
#: older file is taken for one of now.
_FORM = 2
_OURS = re.compile(r"\.?(render|export)-[0-9a-f]{64}\.[a-z.0-9]+")
#: The share of a photo inside the frame that the export may lack. Real pairs lack nothing: they
#: move by less than the frame is wide.
_MOST_LACKING = 0.01
_WHITE = 65535


@dataclass(frozen=True, slots=True, eq=False)
class Laid:
    """An export laid on its render: 16 bits, at the render's fine size."""

    export: Pixels
    #: Where the two may be compared.
    inside: Mask


class Pairs:
    """The reduced pictures in one folder, made when they are first asked for."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def render(self, photo: Photo) -> Pixels:
        """A photo's render at the fine size."""
        pixels: Pixels = self._reduced(photo, ("pixels",))["pixels"]
        return pixels

    def tones(self, photo: Photo) -> Tones:
        """The two figures of a photo's render that its own change is told by."""
        light, spread = self._reduced(photo, ("tones",))["tones"]
        return Tones(float(light), float(spread))

    def places(self, photo: Photo, export: Path) -> Places:
        """The colours at some places of the photo, in its render and in its export."""
        found = self._pair(photo, export, ("render_places", "export_places"))
        return Places(found["render_places"], found["export_places"])

    def evidence(self, photo: Photo, export: Path) -> Evidence:
        """What the pair shows. ``LutError`` when the two cannot be compared."""
        found = self._pair(photo, export, ("colours", "wanted", "weight", "clipped", "left_out"))
        return Evidence(
            found["colours"],
            found["wanted"],
            found["weight"],
            found["clipped"],
            *(float(share) for share in found["left_out"]),
        )

    def laid(self, photo: Photo, export: Path) -> Laid:
        found = self._pair(photo, export, Laid.__slots__)
        return Laid(found["export"], found["inside"])

    def forget(self, *, renders: bool = False) -> None:
        """Remove the pairs, and with ``renders`` the reduced renders too."""
        kinds = ("render", "export") if renders else ("export",)
        with suppress(OSError):
            for path in list(self._folder.iterdir()):
                named = _OURS.fullmatch(path.name)
                if named and named[1] in kinds and not path.is_dir():
                    path.unlink(missing_ok=True)

    def _reduced(self, photo: Photo, fields: Collection[str]) -> Mapping[str, Any]:
        path = self._folder / f"render-{_key(photo.render.sha256, photo.render.recipe)}.npz"
        found = _load(path, fields)
        if found is None:
            found = _in_file(reduce_picture(read_rgb16(photo.render.path), clipping=True))
            _save(path, found)
        return found

    def _pair(self, photo: Photo, export: Path, fields: Collection[str]) -> Mapping[str, Any]:
        path = self._folder / f"export-{_key(photo.render.sha256, photo.render.recipe, export)}.npz"
        found = _load(path, fields)
        if found is None:
            found = self._read_pair(photo, export)
            _save(path, found)
        return found

    def _read_pair(self, photo: Photo, export: Path) -> dict[str, Any]:
        check_same_photo(photo, export)
        first = _from_file(self._reduced(photo, _PICTURE))
        second = reduce_picture(read_rgb16(export), clipping=True, step=first.step)
        alignment = align(first, second, photo.name)
        brought, inside = alignment.bring(second.colours, first.colours.shape)
        _check_whole(photo.name, inside)
        evidence = gather(first, second, alignment, photo.name, laid=(brought, inside))
        judged = halve(inside[..., None].astype(np.float32))[..., 0] == 1
        places = Places.among(halve(first.colours)[judged], halve(brought)[judged])
        return {
            "colours": evidence.colours,
            "wanted": evidence.wanted,
            "weight": evidence.weight,
            "clipped": evidence.clipped,
            "left_out": np.array([evidence.left_out_edges, evidence.left_out_clipped]),
            "render_places": places.render,
            "export_places": places.export,
            "export": _in_16_bits(brought),
            "inside": inside,
        }


#: What the file of a reduced render holds of the picture itself.
_PICTURE = ("pixels", "black", "white", "facts")


def _in_file(picture: Picture) -> dict[str, Any]:
    """A reduced render as it is kept: its colours take half the room in 16 bits."""
    pixels = _in_16_bits(picture.colours)
    tones = tones_of(pixels)
    return {
        "pixels": pixels,
        "black": picture.black,
        "white": picture.white,
        "facts": np.array([picture.step, *picture.size]),
        "tones": np.array([tones.light, tones.spread]),
    }


def _from_file(found: Mapping[str, Any]) -> Picture:
    step, width, height = (int(each) for each in found["facts"])
    colours = (found["pixels"] / np.float32(_WHITE)).astype(np.float32)
    return Picture(colours, step, (width, height), found["black"], found["white"])


def _check_whole(name: str, inside: Mask) -> None:
    """Refuse an export that lacks too much of the photo for the figures to speak for it."""
    height, width = inside.shape
    frame = round(max(height, width) * FRAME)
    lacking = 1 - float(inside[frame : height - frame, frame : width - frame].mean())
    if lacking > _MOST_LACKING:
        raise PairError(
            f"{name}: the export lacks {lacking:.1%} of the photo at its borders, and at most "
            f"{_MOST_LACKING:.0%} may be missing.",
            hint="Undo any crop and export the photo again.",
        )


def _in_16_bits(colours: NDArray[np.float32]) -> Pixels:
    return np.rint(np.clip(colours, 0, 1) * _WHITE).astype(np.uint16)


def _key(*parts: str | Path) -> str:
    """One name for all that a reduced picture is made from. A file counts by its size and time."""
    known: list[object] = [_FORM]
    for part in parts:
        if isinstance(part, Path):
            try:
                facts = part.stat()
            except OSError as error:
                raise LutError(
                    f"{part} cannot be read: {error.strerror}.", hint="Check the file."
                ) from error
            known += [os.fsencode(part), facts.st_size, facts.st_mtime_ns]
        else:
            known.append(part)
    return hashlib.sha256(repr(known).encode()).hexdigest()


def _load(path: Path, fields: Collection[str]) -> Mapping[str, Any] | None:
    """What an earlier read left, or ``None`` when it is not there or not whole."""
    try:
        # Given a path, numpy leaves the file open when it is not whole.
        with path.open("rb") as opened, np.load(opened, allow_pickle=False) as file:
            return {name: file[name] for name in fields}
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        return None


def _save(path: Path, content: Mapping[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("wb") as file:
            np.savez(file, **content)
        temporary.replace(path)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise ScratchError(
            f"{path} cannot be written: {error.strerror}.",
            hint="Check that the disk has space: 45 MB a photo are needed at one time.",
        ) from error
