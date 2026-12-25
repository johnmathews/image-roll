"""How far apart two colours look, and whether an embedded profile is sRGB."""

from __future__ import annotations

import io

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageCms

#: sRGB's primaries, its white (D65) as their sum, from IEC 61966-2-1.
_SRGB_TO_XYZ = np.array(
    [[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]
)

#: How far, in 8-bit steps, a profile may take a colour from where sRGB puts it. The sRGB
#: profiles in use differ by a step in rounding and in how they store the curve.
_PROFILE_TOLERANCE = 2


def srgb_decode(encoded: NDArray[np.floating]) -> NDArray[np.float64]:
    """sRGB-encoded values to linear light."""
    values = np.asarray(encoded, dtype=np.float64)
    curve = ((np.maximum(values, 0.04045) + 0.055) / 1.055) ** 2.4
    return np.where(values <= 0.04045, values / 12.92, curve)


def srgb_encode(linear: NDArray[np.floating]) -> NDArray[np.float64]:
    """Linear light to sRGB-encoded values."""
    values = np.asarray(linear, dtype=np.float64)
    curve = 1.055 * np.maximum(values, 0.0031308) ** (1 / 2.4) - 0.055
    return np.where(values <= 0.0031308, values * 12.92, curve)


def srgb_to_lab(encoded: NDArray[np.floating]) -> NDArray[np.float64]:
    """sRGB-encoded colours to CIE Lab, against sRGB's own white."""
    ratio = srgb_decode(encoded) @ (_SRGB_TO_XYZ / _SRGB_TO_XYZ.sum(axis=1, keepdims=True)).T
    root = np.where(
        ratio > (6 / 29) ** 3,
        np.cbrt(ratio),
        ratio / (3 * (6 / 29) ** 2) + 4 / 29,
    )
    x, y, z = np.moveaxis(root, -1, 0)
    return np.stack([116 * y - 16, 500 * (x - y), 200 * (y - z)], axis=-1)


def delta_e(first: NDArray[np.floating], second: NDArray[np.floating]) -> NDArray[np.float64]:
    """CIEDE2000 between sRGB-encoded colours, 0 to 1. About 1 is where a difference shows."""
    return delta_e_lab(srgb_to_lab(first), srgb_to_lab(second))


def delta_e_lab(first: NDArray[np.floating], second: NDArray[np.floating]) -> NDArray[np.float64]:
    """CIEDE2000 between CIE Lab colours.

    Written from Sharma, Wu and Dalal, *The CIEDE2000 Color-Difference Formula* (2005).
    """
    l1, a1, b1 = np.moveaxis(first, -1, 0)
    l2, a2, b2 = np.moveaxis(second, -1, 0)

    chroma7 = ((np.hypot(a1, b1) + np.hypot(a2, b2)) / 2) ** 7
    stretch = 1.5 - 0.5 * np.sqrt(chroma7 / (chroma7 + 25.0**7))
    c1, c2 = np.hypot(a1 * stretch, b1), np.hypot(a2 * stretch, b2)
    h1 = np.degrees(np.arctan2(b1, a1 * stretch)) % 360
    h2 = np.degrees(np.arctan2(b2, a2 * stretch)) % 360

    # A grey has no hue, so it takes the other colour's.
    grey = c1 * c2 == 0
    turn = np.where(grey, 0.0, (h2 - h1 + 180) % 360 - 180)
    mean_hue = np.where(grey, h1 + h2, h1 + turn / 2)
    mean_l, mean_c = (l1 + l2) / 2, (c1 + c2) / 2

    def cosine(degrees: NDArray[np.floating]) -> NDArray[np.float64]:
        return np.asarray(np.cos(np.radians(degrees)), dtype=np.float64)

    hue_weight = (
        1
        - 0.17 * cosine(mean_hue - 30)
        + 0.24 * cosine(2 * mean_hue)
        + 0.32 * cosine(3 * mean_hue + 6)
        - 0.20 * cosine(4 * mean_hue - 63)
    )
    offset = (mean_l - 50) ** 2
    lightness = (l2 - l1) / (1 + 0.015 * offset / np.sqrt(20 + offset))
    chroma = (c2 - c1) / (1 + 0.045 * mean_c)
    hue = 2 * np.sqrt(c1 * c2) * np.sin(np.radians(turn / 2)) / (1 + 0.015 * mean_c * hue_weight)
    blue_turn = 60 * np.exp(-((((mean_hue % 360) - 275) / 25) ** 2))
    rotation = -2 * np.sqrt(mean_c**7 / (mean_c**7 + 25.0**7)) * np.sin(np.radians(blue_turn))
    squared = lightness**2 + chroma**2 + hue**2 + rotation * chroma * hue
    return np.asarray(np.sqrt(np.maximum(squared, 0)), dtype=np.float64)


def srgb_profile() -> bytes:
    """An sRGB ICC profile, made by LittleCMS from sRGB's published numbers."""
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def is_srgb(profile: bytes) -> bool:
    """Whether an embedded ICC profile is sRGB, by what it does to colours, not by its name."""
    steps = np.linspace(0, 255, 17).round().astype(np.uint8)
    grid = np.stack(np.meshgrid(steps, steps, steps), axis=-1).reshape(17, -1, 3)
    try:
        converted = ImageCms.profileToProfile(
            Image.fromarray(grid),
            ImageCms.ImageCmsProfile(io.BytesIO(profile)),
            ImageCms.createProfile("sRGB"),
            renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
        )
    except (ImageCms.PyCMSError, OSError, ValueError):
        return False
    assert converted is not None  # None is only for a conversion in place
    difference = np.asarray(converted, dtype=np.int16) - grid
    return int(np.abs(difference).max()) <= _PROFILE_TOLERANCE


def profile_name(profile: bytes) -> str:
    """The name an ICC profile gives itself, for a message."""
    try:
        name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(profile)))
    except (ImageCms.PyCMSError, OSError, ValueError):
        return "an unreadable profile"
    return " ".join(name.split())[:80] or "a profile without a name"
