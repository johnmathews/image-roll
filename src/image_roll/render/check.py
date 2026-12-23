"""Whether a file darktable wrote is a whole 16-bit sRGB picture of the right size.

darktable's exit code does not answer that, so every render is read back before it counts.
"""

from __future__ import annotations

import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import rawpy
import tifffile

from image_roll.lut.colour import is_srgb

#: The least share of the RAW's pixels a render holds. A crop set in the camera and the edges
#: a lens correction loses stay well above it, and a preview-sized picture well below.
MIN_SHARE = 0.5
#: The least pixels a render holds when the RAW does not say how many it has.
MIN_PIXELS = 1_000_000

#: The recipe's compression, under its two names.
_DEFLATE = frozenset({tifffile.COMPRESSION.ADOBE_DEFLATE, tifffile.COMPRESSION.DEFLATE})


def raw_pixels(path: Path) -> int | None:
    """How many pixels a RAW file says it has, or ``None`` when LibRaw cannot tell."""
    try:
        with rawpy.imread(str(path)) as raw:
            return int(raw.sizes.width) * int(raw.sizes.height)
    except Exception:  # LibRaw raises many kinds, and darktable reads files it does not
        return None


def tiff_fault(path: Path, *, expected_pixels: int | None) -> str | None:
    """What is wrong with a new TIFF, in a few words, or ``None`` when nothing is.

    Every strip is unpacked, so a picture cut short or damaged is found. ``expected_pixels``
    is what the RAW file says it has (:func:`raw_pixels`).
    """
    return _fault(
        path,
        lambda page: (
            _header_fault(page, path)
            or _size_fault(page, expected_pixels)
            or _strip_fault(page, path)
        ),
    )


def header_fault(path: Path) -> str | None:
    """What the header and the length of a finished render say is wrong, or ``None``.

    For a render that passed :func:`tiff_fault` when it was made. It finds a file that is cut
    short or is no render. It does not judge the size in pixels again, and it does not find
    damage inside the picture: that would take reading all 200 MB.
    """
    return _fault(path, lambda page: _header_fault(page, path))


def _fault(path: Path, look: Callable[[Any], str | None]) -> str | None:
    try:
        with tifffile.TiffFile(path) as tiff:
            return look(tiff.pages.first)
    except Exception as error:  # tifffile raises many kinds on a file that is damaged
        return f"it is not a TIFF that can be read ({error})"


def _header_fault(page: Any, path: Path) -> str | None:
    if page.bitspersample != 16 or page.sampleformat != tifffile.SAMPLEFORMAT.UINT:
        return f"it has {page.bitspersample} bits a channel, not 16"
    if page.photometric != tifffile.PHOTOMETRIC.RGB or page.axes != "YXS":
        return "it does not hold ordinary RGB pixels"
    if page.samplesperpixel != 3:
        return f"it has {page.samplesperpixel} channels, not 3"
    if page.compression not in _DEFLATE:
        return "it is not compressed as the recipe says"
    if not page.iccprofile or not is_srgb(page.iccprofile):
        return "it is not marked as sRGB"
    size = path.stat().st_size
    strips = list(zip(page.dataoffsets, page.databytecounts, strict=True))
    if not strips or any(count == 0 or offset + count > size for offset, count in strips):
        return "part of the picture is missing"
    return None


def _size_fault(page: Any, expected_pixels: int | None) -> str | None:
    least = MIN_PIXELS if expected_pixels is None else expected_pixels * MIN_SHARE
    if page.imagewidth * page.imagelength >= least:
        return None
    whole = "" if expected_pixels is None else f", and the RAW has {expected_pixels:,} pixels"
    return f"it is only {page.imagewidth} by {page.imagelength} pixels{whole}"


def _strip_fault(page: Any, path: Path) -> str | None:
    """Unpack every strip. Each ends in a checksum, which tifffile's own reader skips."""
    unpacked = 0
    with path.open("rb") as file:
        for offset, count in zip(page.dataoffsets, page.databytecounts, strict=True):
            file.seek(offset)
            try:
                unpacked += len(zlib.decompress(file.read(count)))
            except zlib.error as error:
                return f"part of the picture is damaged ({error})"
    if unpacked != page.imagewidth * page.imagelength * page.samplesperpixel * 2:
        return "part of the picture is missing"
    return None
