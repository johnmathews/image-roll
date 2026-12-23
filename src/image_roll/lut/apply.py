"""Apply a LUT to pixels, with tetrahedral interpolation.

Each cell of the table is split into six tetrahedra along its grey diagonal, and a colour is
mixed from the four corners of the one it lies in. Greys are then mixed from grey nodes only,
which is why this is preferred to mixing all eight corners.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.cube import Lut

#: The pixels worked on at once. The working arrays take about 100 bytes a pixel, so this is
#: some 25 MB whatever the image, and small enough to stay near the processor's cache.
TILE_PIXELS = 1 << 18

_WHITE = 65535


def sample(lut: Lut, colours: NDArray[np.floating]) -> NDArray[np.float32]:
    """The LUT's result for each colour of ``colours``, an array of any shape ending in 3.

    A colour outside 0 to 1 is clamped first. The result is not: it is what the table says.
    """
    scaled = np.clip(colours, 0.0, 1.0).astype(np.float32).reshape(-1, 3) * (lut.size - 1)
    return _interpolate(lut, scaled).reshape(colours.shape)


def apply_lut(
    image: NDArray[np.uint16], lut: Lut, *, tile_pixels: int = TILE_PIXELS
) -> NDArray[np.uint16]:
    """The image with the LUT applied, as a new array of the same shape.

    ``image`` is height by width by 3, 16 bits a channel and sRGB-encoded, as the LUT is.
    Beside the result itself, the memory used does not grow with the image.
    """
    if image.dtype != np.uint16 or image.ndim != 3 or image.shape[2] != 3:
        raise ValueError(
            f"a LUT is applied to a 16-bit RGB image, not {image.dtype} of shape {image.shape}"
        )
    result = np.empty_like(image)
    height, width = image.shape[:2]
    rows = max(1, tile_pixels // max(1, width))
    scale = np.float32((lut.size - 1) / _WHITE)
    for top in range(0, height, rows):
        tile = image[top : top + rows]
        colours = _interpolate(lut, tile.reshape(-1, 3) * scale)
        colours *= _WHITE
        np.rint(colours, out=colours)
        np.clip(colours, 0, _WHITE, out=colours)
        result[top : top + rows] = colours.reshape(tile.shape)
    return result


def _interpolate(lut: Lut, scaled: NDArray[np.float32]) -> NDArray[np.float32]:
    """Look up colours, one a row, given in steps of the table: 0 to ``lut.size - 1``."""
    nodes = lut.table.reshape(-1, 3)
    (near, near_weight), *others = corners(lut.size, scaled)
    result: NDArray[np.float32] = nodes[near]
    result *= near_weight[:, None]
    for index, weight in others:
        corner = nodes[index]
        corner *= weight[:, None]
        result += corner
    return result


def corners(
    size: int, scaled: NDArray[np.float32]
) -> list[tuple[NDArray[np.int32], NDArray[np.float32]]]:
    """The four nodes each colour is mixed from, and the share of each: the near corner first.

    ``scaled`` holds one colour a row, in steps of a table with ``size`` steps a side. A node
    is given by its row in the table laid flat.
    """
    # How far apart two neighbours along red, green and blue lie in the flat table.
    red_step, green_step, blue_step = 1, size, size**2
    whole_cell = red_step + green_step + blue_step

    cell = np.minimum(scaled.astype(np.int32), size - 2)
    red, green, blue = (scaled - cell).T
    near = cell[:, 0] * red_step + cell[:, 1] * green_step + cell[:, 2] * blue_step

    red_green, green_blue, red_blue = red >= green, green >= blue, red >= blue
    # The path from the near corner to the far one goes along the largest part first and the
    # smallest last. On a tie either order gives the same colour, but the two must differ.
    largest_step = np.where(
        red_green & red_blue, red_step, np.where(~red_green & green_blue, green_step, blue_step)
    )
    smallest_step = np.where(
        red_blue & green_blue, blue_step, np.where(red_green & ~green_blue, green_step, red_step)
    )
    low, high = np.minimum(red, green), np.maximum(red, green)
    largest, smallest = np.maximum(high, blue), np.minimum(low, blue)
    middle = np.maximum(low, np.minimum(high, blue))
    return [
        (near, 1 - largest),
        (near + largest_step, largest - middle),
        (near + whole_cell - smallest_step, middle - smallest),
        (near + whole_cell, smallest),
    ]
