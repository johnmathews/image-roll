"""A tiny DNG written by hand, so the real rawpy path runs without a camera file.

The file is a little-endian TIFF holding an uncompressed 16-bit Bayer mosaic,
with the DNG tags LibRaw needs to accept it. With ``preview`` it follows the
usual DNG layout: the JPEG preview in the first IFD and the mosaic in a SubIFD.
It is a synthetic file. It says nothing about what a real camera writes.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

_BYTE, _ASCII, _SHORT, _LONG, _RATIONAL, _SRATIONAL = 1, 2, 3, 4, 5, 10
_SIZES = {_BYTE: 1, _ASCII: 1, _SHORT: 2, _LONG: 4, _RATIONAL: 8, _SRATIONAL: 8}

_STRIP_OFFSETS = 273
_SUB_IFDS = 330

type _Tag = tuple[int, int, bytes]


def _short(*values: int) -> bytes:
    return struct.pack(f"<{len(values)}H", *values)


def _long(*values: int) -> bytes:
    return struct.pack(f"<{len(values)}I", *values)


def _ascii(text: str) -> bytes:
    return text.encode("ascii") + b"\0"


def _rationals(values: Sequence[tuple[int, int]], *, signed: bool) -> bytes:
    return b"".join(struct.pack("<ii" if signed else "<II", top, bottom) for top, bottom in values)


def _ifd(tags: Sequence[_Tag], at: int, late: dict[int, int]) -> tuple[bytes, int]:
    """One IFD placed at offset ``at``, with its out-of-line values after it.

    ``late`` gives the value of a LONG tag that is an offset known only once
    the layout is. Returns the bytes and the offset just past them.
    """
    ordered = sorted(tags, key=lambda tag: tag[0])
    offset = at + 2 + 12 * len(ordered) + 4
    entries = b""
    values = b""
    for number, kind, raw in ordered:
        data = _long(late[number]) if number in late else raw
        count = len(data) // _SIZES[kind]
        if len(data) > 4:
            entries += struct.pack("<HHII", number, kind, count, offset)
            padded = data + b"\0" * (len(data) % 2)
            values += padded
            offset += len(padded)
        else:
            entries += struct.pack("<HHI", number, kind, count) + data.ljust(4, b"\0")
    return struct.pack("<H", len(ordered)) + entries + _long(0) + values, offset


def dng_bytes(
    mosaic: NDArray[np.uint16],
    *,
    preview: bytes | None = None,
    preview_size: tuple[int, int] = (0, 0),
) -> bytes:
    """A DNG of ``mosaic`` (an RGGB Bayer pattern), optionally with a JPEG ``preview``."""
    height, width = mosaic.shape
    pixels = mosaic.astype("<u2").tobytes()
    raw_tags: list[_Tag] = [
        (254, _LONG, _long(0)),  # NewSubFileType: the full-resolution image
        (256, _LONG, _long(width)),
        (257, _LONG, _long(height)),
        (258, _SHORT, _short(16)),  # BitsPerSample
        (259, _SHORT, _short(1)),  # Compression: none
        (262, _SHORT, _short(32803)),  # PhotometricInterpretation: colour filter array
        (_STRIP_OFFSETS, _LONG, _long(0)),
        (277, _SHORT, _short(1)),  # SamplesPerPixel
        (278, _LONG, _long(height)),  # RowsPerStrip
        (279, _LONG, _long(len(pixels))),  # StripByteCounts
        (284, _SHORT, _short(1)),  # PlanarConfiguration
        (33421, _SHORT, _short(2, 2)),  # CFARepeatPatternDim
        (33422, _BYTE, bytes([0, 1, 1, 2])),  # CFAPattern: RGGB
        (50714, _SHORT, _short(0)),  # BlackLevel
        (50717, _SHORT, _short(65535)),  # WhiteLevel
    ]
    identity = [(1, 1), (0, 1), (0, 1), (0, 1), (1, 1), (0, 1), (0, 1), (0, 1), (1, 1)]
    shared: list[_Tag] = [
        (271, _ASCII, _ascii("Synthetic")),  # Make
        (272, _ASCII, _ascii("Test DNG")),  # Model
        (274, _SHORT, _short(1)),  # Orientation
        (50706, _BYTE, bytes([1, 4, 0, 0])),  # DNGVersion
        (50708, _ASCII, _ascii("Synthetic Test DNG")),  # UniqueCameraModel
        (50721, _SRATIONAL, _rationals(identity, signed=True)),  # ColorMatrix1
        (50728, _RATIONAL, _rationals([(1, 1)] * 3, signed=False)),  # AsShotNeutral
        (50778, _SHORT, _short(21)),  # CalibrationIlluminant1: D65
    ]
    header = struct.pack("<2sHI", b"II", 42, 8)
    if preview is None:
        _, end = _ifd(raw_tags + shared, 8, {_STRIP_OFFSETS: 0})
        only, _ = _ifd(raw_tags + shared, 8, {_STRIP_OFFSETS: end})
        return header + only + pixels

    preview_width, preview_height = preview_size
    main: list[_Tag] = [
        (254, _LONG, _long(1)),  # NewSubFileType: a reduced-resolution preview
        (256, _LONG, _long(preview_width)),
        (257, _LONG, _long(preview_height)),
        (258, _SHORT, _short(8, 8, 8)),
        (259, _SHORT, _short(7)),  # Compression: JPEG
        (262, _SHORT, _short(6)),  # PhotometricInterpretation: YCbCr
        (_STRIP_OFFSETS, _LONG, _long(0)),
        (277, _SHORT, _short(3)),
        (278, _LONG, _long(preview_height)),
        (279, _LONG, _long(len(preview))),
        (284, _SHORT, _short(1)),
        (_SUB_IFDS, _LONG, _long(0)),
        *shared,
    ]
    _, sub_at = _ifd(main, 8, {_STRIP_OFFSETS: 0, _SUB_IFDS: 0})
    _, preview_at = _ifd(raw_tags, sub_at, {_STRIP_OFFSETS: 0})
    padded_preview = preview + b"\0" * (len(preview) % 2)
    first, _ = _ifd(main, 8, {_STRIP_OFFSETS: preview_at, _SUB_IFDS: sub_at})
    second, _ = _ifd(raw_tags, sub_at, {_STRIP_OFFSETS: preview_at + len(padded_preview)})
    return header + first + second + padded_preview + pixels
