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
import io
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
from io import FileIO
from pathlib import Path
from typing import BinaryIO

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.config import Settings
from image_roll.edit.place import PlaceError, find_place
from image_roll.edit.shape import WHOLE, Rect, frame_of
from image_roll.lut.errors import ExportError
from image_roll.lut.own_change import Tones, tones_of
from image_roll.lut.tiff import read_rgb16
from image_roll.preview_cache import REDUCED_RAWS, cache_file, inside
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

#: What tells a file from the one that was there before: its bytes, and its time in ns.
type Stamp = tuple[int, int]


class Unplaced(StrEnum):
    """Why nobody can tell where a RAW lies beside the camera's own picture."""

    #: The two could not be laid on one another (``image_roll.edit.place``).
    NO_MATCH = "no_match"
    #: The camera's picture has no preview: the roll is not analysed yet, or no preview could be
    #: made of the file.
    NO_PREVIEW = "no_preview"
    #: It has one whose content makes no picture.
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
    #: The size and the time of the preview that this was measured on, or ``None`` without one.
    preview: Stamp | None = None


@dataclass(frozen=True, slots=True)
class Ready:
    """A RAW file that the Edit view opens at once."""

    width: int
    height: int
    measured: Measured


def ready_picture(settings: Settings, roll: str, sha256: str, camera: Path | None) -> Ready | None:
    """The reduced picture's size and what was measured, when both are whole and in the cache.

    This is what ready means, for the Edit view, for the work ahead of time and for the count of
    both. ``camera`` is as for :func:`measured_with`. Raises ``OSError`` when the disk does not
    say, which is no answer about the photo. A file that may not be read is one: it isn't ready.
    """
    picture = reduced_file(settings, roll, sha256)
    beside = measured_file(picture)
    # The folder once for both, and a file by itself only when it is a link: following every link
    # of 900 photos takes longer than all the rest. A folder that may not be entered raises here,
    # so below it is the file itself that may not be read.
    if not inside(settings, picture.parent) or any(
        file.is_symlink() and not inside(settings, file) for file in (picture, beside)
    ):
        return None
    try:
        with picture.open("rb", buffering=0) as file:
            size = _size_in(file)
        measured = None if size is None else _measured_in(beside.read_bytes(), camera)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError, PermissionError):
        return None
    return None if size is None or measured is None else Ready(*size, measured)


def reduced_file(settings: Settings, roll: str, sha256: str, recipe: Recipe = RECIPE) -> Path:
    """Where the reduced picture of the RAW with this checksum is, or will be."""
    return cache_file(settings, REDUCED_RAWS, roll, sha256, f"{recipe.identity}.rgb16")


def size_of(path: Path) -> tuple[int, int] | None:
    """The width and the height of a whole reduced picture, or ``None`` when it is none."""
    try:
        with path.open("rb", buffering=0) as file:
            return _size_in(file)
    except OSError:
        return None


def _size_in(file: BinaryIO | FileIO) -> tuple[int, int] | None:
    """:func:`size_of` for an open file, which is then at its first number.

    For the size alone it is opened without a buffer: that would read a whole block of the file
    system, up to 1 MiB on a network share. Such a file can give less than it is asked for.
    """
    header = b""
    while len(header) < _HEADER.size and (more := file.read(_HEADER.size - len(header))):
        header += more
    length = os.fstat(file.fileno()).st_size
    if len(header) < _HEADER.size:
        return None
    magic, width, height = _HEADER.unpack(header)
    if magic != MAGIC or length != _HEADER.size + width * height * _BYTES_A_PIXEL:
        return None
    return width, height


def read_picture(path: Path) -> NDArray[np.uint16] | None:
    """A reduced picture, or ``None`` when it is no whole one. Raises ``OSError`` when the disk
    does not give it, which says nothing about the file."""
    with path.open("rb") as file:
        size = _size_in(file)
        if size is None:
            return None
        width, height = size
        # Not numpy's own reading, which takes an error of the disk for the end of the file.
        content = bytearray(width * height * _BYTES_A_PIXEL)
        if file.readinto(content) != len(content):
            return None
    values = np.frombuffer(content, dtype="<u2")
    return values.astype(np.uint16, copy=False).reshape(height, width, 3)


def measured_file(picture: Path) -> Path:
    """Where the file that goes with a reduced picture is."""
    return picture.with_suffix(".json")


def measured_with(picture: Path, camera: Path | None) -> Measured | None:
    """What was measured for a reduced picture, or ``None`` when it is not there or damaged.

    ``camera`` is the preview of the camera's own picture, as for :func:`write_reduced`. This is
    ``None`` too when there was no place to tell and the preview is another one now, or there at
    last: the place may be measured after all. A place that was found stays. A RAW alone without
    a place gets ``None`` as well, for it always has the whole frame.
    """
    try:
        content = measured_file(picture).read_bytes()
    except OSError:
        return None
    return _measured_in(content, camera)


def _measured_in(content: bytes, camera: Path | None) -> Measured | None:
    """:func:`measured_with` for the content of the file."""
    try:
        data = json.loads(content)
        if data["format"] != _MEASURED_FORMAT:
            return None
        tones = Tones(float(data["tones"]["light"]), float(data["tones"]["spread"]))
        place, unplaced, preview = data["place"], data["unplaced"], data["preview"]
        measured = Measured(
            tones,
            None if place is None else Rect(*(float(place[side]) for side in _SIDES)),
            None if unplaced is None else Unplaced(unplaced),
            str(data["detail"]),
            None if preview is None else (int(preview[0]), int(preview[1])),
        )
    except (ValueError, LookupError, TypeError, OverflowError):
        # The last one for a number of hundreds of digits, which a damaged file can hold.
        return None
    if (measured.place is None) != (measured.unplaced is not None) or not all(
        math.isfinite(number) for number in _numbers_of(measured)
    ):
        return None
    if measured.unplaced is not None and (camera is None or _is_another(camera, measured.preview)):
        return None
    return measured


def _is_another(preview: Path, before: Stamp | None) -> bool:
    """Whether this is not the preview that had this stamp. ``None`` stands for none at all."""
    try:
        now = _stamp(preview.stat())
    except FileNotFoundError:
        now = None
    except OSError:
        return False  # The disk does not answer. What was measured is as good as it was.
    return now != before


def _stamp(stat: os.stat_result) -> Stamp:
    return stat.st_size, stat.st_mtime_ns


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
    in_own_process(work, *arguments)


def in_own_process[T](work: Callable[..., T], *arguments: object) -> T:
    """What ``work`` gives, or raises, in a process of its own. Raises
    :class:`~image_roll.render.errors.FileNotRenderedError` when that process is ended."""
    # Started afresh: a copy of this process would hold its locks too.
    fresh = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=1, mp_context=fresh) as apart:
        try:
            return apart.submit(work, *arguments).result()
        except BrokenProcessPool as error:
            raise FileNotRenderedError(
                "the picture was not made: the process that makes it was ended, most "
                "likely because it ran out of memory",
                why=Why.MEMORY,
            ) from error


def write_reduced(render: Path, target: Path, camera: Path | None) -> None:
    """Make the reduced picture of a render, and before it the file of what was measured. Each
    gets its name once it is whole and on the disk.

    ``camera`` is the preview of the camera's own picture, whether it is there or not, and
    ``None`` for a shot with a RAW alone. No place to tell stops nothing: the reason is kept.

    Raises :class:`~image_roll.lut.errors.ExportError` for a render that is damaged, and
    ``OSError`` when a disk fails, also under the preview: nothing is written then, so the next
    try measures again. A passing failure is never kept as a damaged preview.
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
        with camera.open("rb") as file:
            stamp, content = _stamp(os.fstat(file.fileno())), file.read()
    except FileNotFoundError:
        return Measured(tones, None, Unplaced.NO_PREVIEW, f"{camera} is not there.")

    def without(why: Unplaced, detail: str) -> Measured:
        return Measured(tones, None, why, detail, stamp)

    try:
        with Image.open(io.BytesIO(content)) as image:
            seen = np.asarray(image.convert("RGB"))
    except MemoryError:
        raise
    except Exception as error:
        # The bytes are in memory, so it is their content. Pillow raises many kinds for it.
        return without(Unplaced.PREVIEW_DAMAGED, f"{camera}: {error}")
    try:
        found = find_place(small, seen, camera.name)
        place = found.raw_in(frame_of(size, (seen.shape[1], seen.shape[0])))
    except (PlaceError, ArithmeticError, ValueError) as error:
        # Also what a picture of a few pixels, or of nothing at all, runs into.
        return without(Unplaced.NO_MATCH, str(error))
    measured = Measured(tones, place, preview=stamp)
    if not all(math.isfinite(number) for number in _numbers_of(measured)):
        return without(Unplaced.NO_MATCH, "The measuring gave no numbers.")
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
