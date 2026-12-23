"""Colours, images and a known transform for the LUT tests. No photo is involved."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.cube import Lut

with warnings.catch_warnings():
    # colour-science warns that SciPy and Matplotlib are absent. Nothing used here needs them.
    warnings.simplefilter("ignore")
    import colour as _colour

#: colour-science, the reference these tools are compared with. It ships no type information
#: that holds under strict checking, so it is ``Any`` here and nowhere else.
reference: Any = _colour


def random_image(height: int, width: int, *, seed: int = 0) -> NDArray[np.uint16]:
    generator = np.random.default_rng(seed)
    return generator.integers(0, 65536, (height, width, 3), dtype=np.uint16)


def smooth_image(height: int, width: int) -> NDArray[np.uint16]:
    """Gradients that cross every channel, as sky and skin do."""
    y, x = np.mgrid[0 : 1 : height * 1j, 0 : 1 : width * 1j]
    waves = np.stack(
        [x, 0.5 + 0.5 * np.sin(3 * y + 2 * x), 0.5 + 0.4 * np.cos(4 * x - y) * y], axis=-1
    )
    image: NDArray[np.uint16] = np.round(waves * 65535).astype(np.uint16)
    return image


def film_look(colours: NDArray[np.floating]) -> NDArray[np.float64]:
    """A made-up preset: an S-curve, lifted blacks, muted colour and a warm-and-teal split.

    Smooth, not separable by channel, and never near the identity.
    """
    rgb = np.asarray(colours, dtype=np.float64)
    curved = rgb + 0.35 * rgb * (1 - rgb) * (2 * rgb - 1)
    grey = curved @ np.array([0.25, 0.65, 0.10])
    muted = grey[..., None] + 0.75 * (curved - grey[..., None])
    shadows = np.array([-0.02, 0.015, 0.04]) * (1 - grey[..., None]) ** 2
    highlights = np.array([0.04, 0.01, -0.05]) * grey[..., None] ** 2
    look: NDArray[np.float64] = np.clip(0.03 + 0.94 * (muted + shadows + highlights), 0.0, 1.0)
    return look


def lut_of(size: int) -> Lut:
    """:func:`film_look` as a LUT."""
    return Lut(film_look(Lut.identity(size).table).astype(np.float32))


def reference_apply(lut: Lut, image: NDArray[np.uint16]) -> NDArray[np.float64]:
    """What colour-science's own tetrahedral interpolation makes of the image, 0 to 1."""
    table = np.transpose(lut.table, (2, 1, 0, 3)).astype(np.float64)
    result = reference.LUT3D(table).apply(
        image.astype(np.float64) / 65535,
        interpolator=reference.algebra.table_interpolation_tetrahedral,
    )
    return np.asarray(result, dtype=np.float64)


def reference_delta_e(
    first: NDArray[np.floating], second: NDArray[np.floating]
) -> NDArray[np.float64]:
    """CIEDE2000 between two sRGB-encoded arrays, by colour-science alone."""
    labs = [
        reference.XYZ_to_Lab(
            reference.sRGB_to_XYZ(np.asarray(array, dtype=np.float64)),
            reference.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["D65"],
        )
        for array in (first, second)
    ]
    return np.asarray(reference.delta_E(labs[0], labs[1], method="CIE 2000"), dtype=np.float64)
