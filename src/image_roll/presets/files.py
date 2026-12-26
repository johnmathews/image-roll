"""The files of the preset check: the pictures the page shows, and a folder to keep them in.

Every result has a key made from all it depends on: the photos' bytes, the recipe, the limits
and every export with that preset, for the LUT that judges a photo is fitted to the others. Its
files are named for the key, so a changed export gives new files, and one that is there can be
used again. The figures are written after the pictures, so figures that are there have their
pictures.

What a page shows are JPEGs of 8 bits a channel. ``docs/presets.md`` §7.4 has what that costs.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import threading
from collections.abc import Collection, Iterable
from contextlib import suppress
from dataclasses import asdict
from enum import StrEnum
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.config import Settings
from image_roll.lut.colour import srgb_profile
from image_roll.lut.files import write_whole
from image_roll.lut.validate import PASS_MARK, Compared
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.record import KindOff, Result, SpotOff

_KEY = re.compile(r"[0-9a-f]{64}")
#: The folder of a LUT that is being removed. The name keeps it from counting as one.
_GOING = re.compile(rf"\.{_KEY.pattern}\.going")
_OURS = re.compile(r"\.?([0-9a-f]{64})\.[a-z.0-9]+")
#: The typical loss at the size that is judged is 0.3 to 0.5 (CIEDE2000), against 0.8 at quality
#: 92 for a noisy photo. No channel is averaged. ``docs/presets.md`` §7.4 has the measurements.
_JPEG = {"quality": 98, "subsampling": 0}
#: The small picture goes in a place of 84 by 56 px on the page, and a phone's screen has three
#: pixels in each of them. Nobody judges a colour by it.
_SMALL = (3 * 84, 3 * 56)
_SMALL_JPEG = {"quality": 90, "subsampling": 0}
#: The long side of a reduced picture. A place in the view of all photos is about 230 px wide on
#: a laptop and 460 on a large screen, with two pixels in each.
_REDUCED = 960
#: So many are made at once, and the other requests wait: a page asks for up to 30, and the
#: server it runs on is small.
_REDUCING = threading.BoundedSemaphore(2)


class PictureKind(StrEnum):
    """The pictures of one result, each a file."""

    #: image-roll's version and the editor's, pixel on pixel.
    OURS = "ours"
    LIGHTROOM = "lightroom"
    #: image-roll's version again, for the page's row of small pictures.
    SMALL = "small"
    #: The two parts of the difference map: opaque where a score is over the typical limit of a
    #: pass, and where it is over the one for the worst spots.
    SEEN = "seen"
    OVER = "over"

    @property
    def suffix(self) -> str:
        return ".png" if self in (PictureKind.SEEN, PictureKind.OVER) else ".jpg"

    @property
    def media_type(self) -> str:
        return "image/jpeg" if self.suffix == ".jpg" else "image/png"


class ReducedKind(StrEnum):
    """The same two versions, made smaller when they are asked for. None of them is a file."""

    OURS = "ours-reduced"
    LIGHTROOM = "lightroom-reduced"

    @property
    def whole(self) -> PictureKind:
        return PictureKind.OURS if self is ReducedKind.OURS else PictureKind.LIGHTROOM

    @property
    def media_type(self) -> str:
        return self.whole.media_type


def key_of(parts: Iterable[object]) -> str:
    """One key for everything a result depends on."""
    return hashlib.sha256(json.dumps([str(part) for part in parts]).encode()).hexdigest()


def results_folder(settings: Settings) -> Path:
    return settings.preset_check / "results"


def luts_folder(settings: Settings) -> Path:
    return settings.preset_check / "luts"


def reduced_folder(settings: Settings) -> Path:
    """The reduced pictures a run works with. A finished run leaves it empty."""
    return settings.preset_check / "reduced"


def lut_path(settings: Settings, key: str) -> Path:
    """The LUT that was fitted to the files a key stands for. Its record lies beside it."""
    return luts_folder(settings) / key / "preset.cube"


def picture_path(settings: Settings, key: str, kind: PictureKind) -> Path:
    """Where a picture of a result is. ``ValueError`` for a key that is none."""
    if _KEY.fullmatch(key) is None:
        raise ValueError(f"{key!r} is no key of a result")
    return results_folder(settings) / f"{key}.{kind.value}{kind.suffix}"


def stored_result(settings: Settings, key: str) -> Result | None:
    """The result with this key when an earlier check has it whole."""
    if not all(picture_path(settings, key, kind).is_file() for kind in PictureKind):
        return None
    try:
        text = (results_folder(settings) / f"{key}.json").read_text(encoding="utf-8")
        result = Result.from_json(json.loads(text))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return result if result.key == key else None


def store_result(settings: Settings, key: str, compared: Compared) -> Result:
    """Write the pictures and then the figures of one comparison."""
    report, inside = compared.report, compared.inside
    # Two pixels of the pictures are one that was judged. Odd ones at the edge were not.
    height, width = 2 * inside.shape[0], 2 * inside.shape[1]
    # By the one decimal shown, as the verdict is.
    off = np.round(compared.off, 1)
    seen = inside & (off > PASS_MARK.median) & (off <= PASS_MARK.p95)
    over = inside & (off > PASS_MARK.p95)
    judged = max(1, int(inside.sum()))
    result = Result(
        key=key,
        width=width,
        height=height,
        typical=report.score.median,
        worst=report.score.p95,
        judged=round(float(inside.mean()), 3),
        within=round(1 - float((seen | over).sum()) / judged, 4),
        seen=round(float(seen.sum()) / judged, 4),
        over=round(float(over.sum()) / judged, 4),
        kinds=tuple(KindOff(kind.name, kind.median, kind.direction) for kind in report.kinds),
        spot=SpotOff(**asdict(report.worst_spot)),
        change=report.change,
    )
    for kind, content in (
        (PictureKind.OURS, _jpeg(compared.ours[:height, :width])),
        (PictureKind.SMALL, _small(compared.ours[:height, :width])),
        (PictureKind.LIGHTROOM, _jpeg(compared.theirs[:height, :width])),
        (PictureKind.SEEN, _mask(seen)),
        (PictureKind.OVER, _mask(over)),
    ):
        _write(picture_path(settings, key, kind), content)
    figures = results_folder(settings) / f"{key}.json"
    write_whole(figures, [json.dumps(asdict(result)), "\n"], failure=PresetCheckError)
    return result


def _jpeg(pixels: NDArray[np.uint8]) -> bytes:
    """A JPEG that says it is sRGB, so every browser shows the colours that were judged."""
    return _saved(Image.fromarray(np.ascontiguousarray(pixels)), _JPEG)


def _small(pixels: NDArray[np.uint8]) -> bytes:
    """The whole photo, as large as fits the row, whatever its shape."""
    picture = Image.fromarray(np.ascontiguousarray(pixels))
    picture.thumbnail(_SMALL, Image.Resampling.LANCZOS)
    return _saved(picture, _SMALL_JPEG)


def reduced_picture(path: Path) -> bytes:
    """A picture of a result, 960 pixels on the long side at most. ``OSError`` when it is none.

    The view of all photos shows 30 at once. Whole they are about 1.5 MB each, and 0.15 MB so.
    """
    with _REDUCING, Image.open(path) as whole:
        # The decoder halves the picture as long as no side gets smaller than asked for. So it is
        # asked for this picture's own shape: a square would keep one of 2000 by 1333 whole.
        share = min(1.0, _REDUCED / max(whole.size))
        whole.draft("RGB", (int(whole.width * share), int(whole.height * share)))
        picture = whole.convert("RGB")
        picture.thumbnail((_REDUCED, _REDUCED), Image.Resampling.LANCZOS)
        return _saved(picture, _SMALL_JPEG)


def _saved(picture: Image.Image, how: dict[str, int]) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", icc_profile=srgb_profile(), **how)
    return buffer.getvalue()


def _mask(where: NDArray[np.bool_]) -> bytes:
    """A picture that is opaque there and clear elsewhere. The page gives it its colour."""
    pixels = np.zeros((*where.shape, 2), dtype=np.uint8)
    pixels[where, 1] = 255
    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def _write(path: Path, content: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise PresetCheckError(
            f"{path} cannot be written: {error.strerror}.",
            hint="Check that the disk has space and that this user can write to the folder.",
        ) from error


def lut_keys(settings: Settings) -> list[str]:
    """The keys that a LUT's folder is there for. ``OSError`` when the disk does not say."""
    return [path.name for path in luts_folder(settings).iterdir() if _KEY.fullmatch(path.name)]


def drop_unused(settings: Settings, results: Collection[str], luts: Collection[str]) -> None:
    """Remove the results and LUTs with other keys. Anything else in there stays."""
    with suppress(OSError):
        for path in list(results_folder(settings).iterdir()):
            named = _OURS.fullmatch(path.name)
            if named and named[1] not in results and not path.is_dir():
                path.unlink(missing_ok=True)
        for path in list(luts_folder(settings).iterdir()):
            if path.is_symlink():
                continue
            if _GOING.fullmatch(path.name):  # of a run that was killed here
                shutil.rmtree(path, ignore_errors=True)
            elif _KEY.fullmatch(path.name) and path.name not in luts:
                # Under another name first: half a LUT would count as a damaged one.
                going = path.with_name(f".{path.name}.going")
                with suppress(OSError):
                    shutil.rmtree(path.rename(going), ignore_errors=True)
