"""The reduced picture of a render, which the browser edits (``docs/render.md`` §10.3).

2048 px on the long side, 16 bits a channel, sRGB-encoded, before any LUT. The file is a header
of 16 bytes and then the plain numbers, row by row from the top left: red, green and blue, each
two bytes, the low one first. That is what WebGL2 takes for a texture of whole numbers, so a page
hands the bytes over as they come. No browser gives a page all 16 bits of a PNG, and half floats
hold 11. Packing the numbers saves 10% as they are, and 15 to 40% once they are laid out for it,
which the page would then have to undo.

It is reduced as the app's JPG previews are (``image_roll.analysis.preview``), to the same size,
so a change from the JPG to the RAW changes the look and not the sharpness.
"""

from __future__ import annotations

import contextlib
import multiprocessing
import os
import struct
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.config import Settings
from image_roll.lut.errors import ExportError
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


def write_reduced_apart(render: Path, target: Path) -> None:
    """:func:`write_reduced` in a process of its own, which gives all its memory back.

    It takes half a gigabyte for 40 megapixels. darktable needs 1.9 of the 2.2 GB the queue may
    use, so
    nothing of it may be left when the next photo starts.
    """
    _apart(write_reduced, render, target)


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


def write_reduced(render: Path, target: Path) -> None:
    """Make the reduced picture of a render. It gets its name once it is whole and on the disk.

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
    target.parent.mkdir(parents=True, exist_ok=True)
    #: Named for the checksum too, so the cache's clean-up finds one a killed run left.
    unfinished = target.with_name(f".{target.name}.part")
    try:
        with unfinished.open("wb") as file:
            file.write(_HEADER.pack(MAGIC, width, height))
            file.write(small.astype("<u2").tobytes())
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
