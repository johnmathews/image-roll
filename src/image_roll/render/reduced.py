"""The reduced picture of a render, which the browser edits (``docs/render.md`` §10.3).

2048 px on the long side, 16 bits a channel, sRGB-encoded, before any LUT. The file is a header
of 16 bytes and then the plain numbers, row by row from the top left: red, green and blue, each
two bytes, the low one first. That is what WebGL2 takes for a texture of whole numbers, so a page
hands the bytes over as they come. No browser gives a page all 16 bits of a PNG, and half floats
hold 11. Packing the numbers saves 10% as they are, and 15 to 40% once they are laid out for it,
which the page would then have to undo.

Beside it is a small file with what only the full render tells (:class:`Measured`).

It is reduced as the app's JPG previews are (``image_roll.analysis.preview``), to the same size,
so a change from the JPG to the RAW changes the look and not the sharpness.
"""

from __future__ import annotations

import contextlib
import json
import math
import multiprocessing
import os
import struct
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.config import Settings
from image_roll.edit.place import PlaceError, find_place
from image_roll.edit.shape import WHOLE, Rect, frame_of
from image_roll.lut.errors import ExportError
from image_roll.lut.own_change import Tones, tones_of
from image_roll.lut.tiff import read_rgb16
from image_roll.preview_cache import REDUCED_RAWS, cache_file
from image_roll.render.errors import FileNotRenderedError, Why
from image_roll.render.recipe import RECIPE, Recipe

LONG_SIDE = 2048
#: What the file starts with: these 8 bytes, then the width and the height, 4 bytes each.
MAGIC = b"imgroll1"
_HEADER = struct.Struct("<8sII")
_BYTES_A_PIXEL = 6
_WHITE = 65535
#: How many rows or columns are reduced in one go.
_AT_ONCE = 256
#: The form of the file of what was measured. One of another form is made again.
_MEASURED_FORMAT = 1
_SIDES = ("left", "top", "width", "height")


class Unplaced(StrEnum):
    """Why nobody can tell where a RAW lies beside the camera's own picture."""

    #: The two could not be laid on one another (``image_roll.edit.place``).
    NO_MATCH = "no_match"
    #: The camera's picture has no preview: the roll is not analysed yet, or no preview could be
    #: made of the file.
    NO_PREVIEW = "no_preview"
    #: It has one that can't be read.
    PREVIEW_DAMAGED = "preview_damaged"


@dataclass(frozen=True, slots=True)
class Measured:
    """What was read from the full render when its reduced picture was made."""

    #: What a preset's rule goes by. Those of the reduced picture are not quite the same.
    tones: Tones
    #: Where the RAW lies in the shot's frame (``docs/edit.md`` §1.2). ``None`` when nobody can
    #: tell, and then ``unplaced`` says why, with ``detail`` for the log.
    place: Rect | None
    unplaced: Unplaced | None = None
    detail: str = ""


def reduced_file(settings: Settings, roll: str, sha256: str, recipe: Recipe = RECIPE) -> Path:
    """Where the reduced picture of the RAW with this checksum is, or will be."""
    return cache_file(settings, REDUCED_RAWS, roll, sha256, f"{recipe.identity}.rgb16")


def size_of(path: Path) -> tuple[int, int] | None:
    """The width and the height of a whole reduced picture, or ``None`` when it is none."""
    try:
        with path.open("rb") as file:
            header = file.read(_HEADER.size)
            length = os.fstat(file.fileno()).st_size
    except OSError:
        return None
    if len(header) < _HEADER.size:
        return None
    magic, width, height = _HEADER.unpack(header)
    if magic != MAGIC or length != _HEADER.size + width * height * _BYTES_A_PIXEL:
        return None
    return width, height


def measured_file(picture: Path) -> Path:
    """Where the file that goes with a reduced picture is."""
    return picture.with_suffix(".json")


def measured_with(picture: Path, camera: Path | None) -> Measured | None:
    """What was measured for a reduced picture, or ``None`` when it is not there or damaged.

    ``camera`` is the preview of the camera's own picture, as for :func:`write_reduced`. When it
    was missing then and is there now, this is ``None`` too: the place can be measured after all.
    So it is for a RAW alone without a place, for it always has the whole frame.
    """
    try:
        data = json.loads(measured_file(picture).read_bytes())
        if data["format"] != _MEASURED_FORMAT:
            return None
        tones = Tones(float(data["tones"]["light"]), float(data["tones"]["spread"]))
        place, unplaced = data["place"], data["unplaced"]
        measured = Measured(
            tones,
            None if place is None else Rect(*(float(place[side]) for side in _SIDES)),
            None if unplaced is None else Unplaced(unplaced),
            str(data["detail"]),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if (measured.place is None) != (measured.unplaced is not None) or not all(
        math.isfinite(number) for number in _numbers_of(measured)
    ):
        return None
    if measured.unplaced is not None and camera is None:
        return None
    if measured.unplaced is Unplaced.NO_PREVIEW and camera is not None and camera.is_file():
        return None
    return measured


def _numbers_of(measured: Measured) -> list[float]:
    place = [] if measured.place is None else list(asdict(measured.place).values())
    return [*asdict(measured.tones).values(), *place]


def write_reduced_apart(render: Path, target: Path, camera: Path | None) -> None:
    """:func:`write_reduced` in a process of its own, which gives all its memory back.

    It takes half a gigabyte for 40 megapixels. darktable needs 1.9 of the 2.2 GB the queue may
    use, so nothing of it may be left when the next photo starts.
    """
    _apart(write_reduced, render, target, camera)


def _apart(work: Callable[..., None], *arguments: object) -> None:
    # Started afresh: a copy of this process would hold its locks too.
    fresh = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=1, mp_context=fresh) as apart:
        try:
            apart.submit(work, *arguments).result()
        except BrokenProcessPool as error:
            raise FileNotRenderedError(
                "the reduced picture was not made: the process that makes it was ended, most "
                "likely because it ran out of memory",
                why=Why.MEMORY,
            ) from error


def write_reduced(render: Path, target: Path, camera: Path | None) -> None:
    """Make the reduced picture of a render, and before it the file of what was measured. Each
    gets its name once it is whole and on the disk.

    ``camera`` is the preview of the camera's own picture, whether it is there or not, and
    ``None`` for a shot with a RAW alone. No place to tell stops nothing: the reason is kept.

    Raises :class:`~image_roll.lut.errors.ExportError` for a render that is damaged, and
    ``OSError`` when a disk fails.
    """
    try:
        pixels = read_rgb16(render)
    except ExportError as error:
        if isinstance(error.__cause__, OSError):
            raise error.__cause__ from None
        raise
    small = reduced(pixels)
    height, width = small.shape[:2]
    tones, size = tones_of(pixels), (pixels.shape[1], pixels.shape[0])
    del pixels  # A quarter of a gigabyte, and more is to come.
    measured = {"format": _MEASURED_FORMAT, **asdict(_measured(tones, small, size, camera))}
    target.parent.mkdir(parents=True, exist_ok=True)
    _write(measured_file(target), json.dumps(measured).encode())
    _write(target, _HEADER.pack(MAGIC, width, height), small.astype("<u2").tobytes())


def _measured(
    tones: Tones, small: NDArray[np.uint16], size: tuple[int, int], camera: Path | None
) -> Measured:
    """The tones with the place: that of a render of this size, measured on its small picture."""
    if camera is None:
        return Measured(tones, WHOLE)
    try:
        with Image.open(camera) as image:
            seen = np.asarray(image.convert("RGB"))
    except FileNotFoundError:
        return Measured(tones, None, Unplaced.NO_PREVIEW, f"{camera} is not there.")
    except OSError as error:
        return Measured(tones, None, Unplaced.PREVIEW_DAMAGED, f"{camera}: {error}")
    try:
        found = find_place(small, seen, camera.name)
        place = found.raw_in(frame_of(size, (seen.shape[1], seen.shape[0])))
    except (PlaceError, ArithmeticError, ValueError) as error:
        # Also what a picture of a few pixels, or of nothing at all, runs into.
        return Measured(tones, None, Unplaced.NO_MATCH, str(error))
    measured = Measured(tones, place)
    if not all(math.isfinite(number) for number in _numbers_of(measured)):
        return Measured(tones, None, Unplaced.NO_MATCH, "The measuring gave no numbers.")
    return measured


def _write(target: Path, *parts: bytes) -> None:
    #: Named for the checksum too, so the cache's clean-up finds one a killed run left.
    unfinished = target.with_name(f".{target.name}.part")
    try:
        with unfinished.open("wb") as file:
            for part in parts:
                file.write(part)
            file.flush()
            os.fsync(file.fileno())
        unfinished.replace(target)
    except BaseException:
        with contextlib.suppress(OSError):
            unfinished.unlink()
        raise


def reduced(pixels: NDArray[np.uint16]) -> NDArray[np.uint16]:
    """The picture at :data:`LONG_SIDE`. A smaller one keeps its size."""
    height, width = pixels.shape[:2]
    share = LONG_SIDE / max(width, height)
    if share >= 1:
        return pixels
    size = max(1, round(width * share)), max(1, round(height * share))
    small = np.empty((size[1], size[0], 3), dtype=np.uint16)
    # Pillow holds no picture of 3 channels of 16 bits, so each is reduced alone. It makes the
    # rows short first and the columns after that, each number from one row or one column. Done
    # here in those two steps, a strip at a time, the numbers are the same, and no whole
    # channel is held a second time.
    short_rows = np.empty((height, size[0]), dtype=np.float32)
    for channel in range(3):
        for strip in _strips(height):
            rows = pixels[strip, :, channel].astype(np.float32)
            short_rows[strip] = _resized(rows, size[0], len(rows))
        for strip in _strips(size[0]):
            columns = short_rows[:, strip]
            values = _resized(columns, columns.shape[1], size[1])
            small[:, strip, channel] = np.clip(np.rint(values), 0, _WHITE)
    return small


def _strips(length: int) -> Iterator[slice]:
    for start in range(0, length, _AT_ONCE):
        yield slice(start, start + _AT_ONCE)


def _resized(values: NDArray[np.float32], width: int, height: int) -> NDArray[np.float32]:
    picture = Image.fromarray(values).resize((width, height), Image.Resampling.LANCZOS)
    return np.asarray(picture)
