"""A photo cut to its shape: the pixels that :func:`image_roll.edit.shape.cut` asks for.

A crop and quarter turns copy pixels. Straightening or a perspective puts each pixel of the result
between those of the photo, and is mixed from them with a Lanczos kernel of three lobes.
``docs/edit.md`` §1.6 says why, and has what was measured.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from numpy.typing import NDArray

from image_roll.edit.shape import Cut
from image_roll.edit.tones import Pixels, check_picture

type Floats = NDArray[np.float32]

#: The kernel reaches this many pixels to either side.
_LOBES = 3
#: The kernel is read from a table with this many values for each pixel of distance.
_FINE = 1 << 12
#: The pixels of the result worked on at once, in rows and columns.
_ROWS, _COLUMNS = 64, 1024
_WHITE = 65535


def _lanczos() -> Floats:
    away = np.arange((_LOBES + 1) * _FINE + 2) / _FINE
    return np.where(away < _LOBES, np.sinc(away) * np.sinc(away / _LOBES), 0).astype(np.float32)


_KERNEL = _lanczos()


def reshaped(photo: Pixels, cut: Cut, *, threads: int = 2) -> Pixels:
    """The part of ``photo`` that ``cut`` keeps, as a new picture of 16 bits a channel.

    ``photo`` is upright, with the size that ``cut`` was made for. The memory used beside the
    result does not grow with the picture, unless that is a view that was turned, which is copied
    once. The number of threads changes no pixel.
    """
    check_picture(photo)
    height, width = photo.shape[:2]
    if (width, height) != cut.of:
        raise ValueError(
            f"the cut is for a picture of {cut.of[0]} by {cut.of[1]} pixels, "
            f"and this one has {width} by {height}"
        )
    if cut.is_copy:
        across, down = zip(*cut.corners, strict=True)
        kept = photo[int(min(down)) : int(max(down)), int(min(across)) : int(max(across))]
        # Where one step to the right in the result leads in the photo says how it was turned.
        quarters = ((1, 0), (0, -1), (-1, 0), (0, 1)).index((cut.matrix[0], cut.matrix[3]))
        return np.rot90(kept, -quarters).copy()

    # Pixels are read by their number in one row. A turned view has none, and is copied once here
    # instead of for each tile.
    photo = np.ascontiguousarray(photo)
    result = np.empty((cut.height, cut.width, 3), dtype=np.uint16)

    def fill(tile: tuple[int, int]) -> None:
        top, left = tile
        rows = np.arange(top, min(top + _ROWS, cut.height), dtype=np.float64) + 0.5
        columns = np.arange(left, min(left + _COLUMNS, cut.width), dtype=np.float64) + 0.5
        result[top : top + _ROWS, left : left + _COLUMNS] = _mixed(photo, cut, columns, rows)

    tiles = [
        (top, left) for top in range(0, cut.height, _ROWS) for left in range(0, cut.width, _COLUMNS)
    ]
    with ThreadPoolExecutor(threads) as pool:
        for _ in pool.map(fill, tiles):
            pass
    return result


def _mixed(
    photo: Pixels, cut: Cut, columns: NDArray[np.float64], rows: NDArray[np.float64]
) -> Pixels:
    """The result's pixels whose middles are at ``columns`` and ``rows``."""
    a, b, c, d, e, f, g, h, k = cut.matrix
    down, across = np.meshgrid(rows, columns, indexing="ij")
    depth = g * across + h * down + k
    x = (a * across + b * down + c) / depth
    y = (d * across + e * down + f) / depth
    # How far apart in the photo two neighbours of the result lie. Where that is more than a
    # pixel the kernel gets as much wider, so that it averages what the result has no room for.
    wide = np.maximum(1, np.hypot((a - g * x) / depth, (b - h * x) / depth))
    high = np.maximum(1, np.hypot((d - g * y) / depth, (e - h * y) / depth))

    height, width = photo.shape[:2]
    column_at, column_weights = _weights(x - 0.5, wide)
    row_at, row_weights = _weights(y - 0.5, high)
    flat = photo.reshape(-1, 3)
    # The photo's border pixels stand in for those that the kernel asks for past the border.
    in_row = [np.clip(at, 0, width - 1) for at in column_at]
    total = np.zeros((*x.shape, 3), dtype=np.float32)
    for at, weight in zip(row_at, row_weights, strict=True):
        start = np.clip(at, 0, height - 1) * width
        line = np.zeros_like(total)
        for column, share in zip(in_row, column_weights, strict=True):
            part = flat.take(start + column, axis=0).astype(np.float32)
            part *= share[..., None]
            line += part
        line *= weight[..., None]
        total += line
    np.rint(total, out=total)
    np.clip(total, 0, _WHITE, out=total)
    return total.astype(np.uint16)


def _weights(
    place: NDArray[np.float64], wider: NDArray[np.float64]
) -> tuple[list[NDArray[np.int64]], list[Floats]]:
    """The pixels along one axis that each place is mixed from, and the share of each."""
    first = np.floor(place).astype(np.int64)
    reach = int(np.ceil(_LOBES * wider.max()))
    at = [first + step for step in range(1 - reach, reach + 1)]
    scale = _FINE / wider
    shares = [
        _KERNEL[
            np.minimum(np.rint(np.abs(place - each) * scale), _KERNEL.size - 1).astype(np.int64)
        ]
        for each in at
    ]
    whole = np.sum(shares, axis=0)
    return at, [share / whole for share in shares]
