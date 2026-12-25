"""Made-up photos, and a second program that develops them a little differently."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import numpy as np
import tifffile
from numpy.typing import NDArray
from PIL import Image

from image_roll.lut.chart import chart_pixels
from image_roll.lut.colour import srgb_profile
from image_roll.lut.matching import CHART_NAME
from image_roll.lut.own_change import Part, Rule
from image_roll.lut.pair import Picture, reduce_picture
from image_roll.render.recipe import RECIPE

type Look = Callable[[NDArray[np.floating]], NDArray[np.float64]]
type Floats = NDArray[np.float64]
type Pixels = NDArray[np.uint16]

HEIGHT, WIDTH = 800, 1200
#: Room round a scene, so that a moved picture has something to show at its border.
_ROOM = 40
#: A rule for tests that only follow it to where it goes.
RULE = Rule(Part(-1.5, 0.4, 0.2, -0.05), Part(1.4, 0.3, 0.1, -0.1))


def same(colours: NDArray[np.floating]) -> Floats:
    return np.asarray(colours, dtype=np.float64)


def adapted(colours: NDArray[np.floating], stops: float, contrast: float) -> Floats:
    """What an editor does to one photo and not to the next: its exposure, then its contrast.

    sRGB's curve is close to a power of 2.4 with a straight start, and is written out here so that
    no test takes the word of the code it tests.
    """
    encoded = np.asarray(colours, dtype=np.float64)
    light = np.where(encoded <= 0.04045, encoded / 12.92, ((encoded + 0.055) / 1.055) ** 2.4)
    light = light * 2.0**stops
    encoded = np.where(light <= 0.0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - 0.055)
    result: Floats = np.clip(0.45 + (encoded - 0.45) * contrast, 0, 1)
    return result


def _smooth(generator: np.random.Generator, cells: tuple[int, int], channels: int) -> Floats:
    """Random values at a few places, with every place between them mixed from those."""
    size = (WIDTH + 2 * _ROOM, HEIGHT + 2 * _ROOM)
    coarse = generator.random((*cells, channels), dtype=np.float32)
    layers = [
        np.asarray(Image.fromarray(coarse[..., each]).resize(size, Image.Resampling.BICUBIC))
        for each in range(channels)
    ]
    return np.stack(layers, axis=-1).astype(np.float64)


def scene(seed: int, *, texture: float = 0.3, low: float = 0.15, high: float = 0.8) -> Floats:
    """A photo with muted colours between ``low`` and ``high``, and detail all over.

    It is ``_ROOM`` pixels larger than a photo on every side.
    """
    generator = np.random.default_rng(seed)
    light = _smooth(generator, (5, 7), 1)
    tint = _smooth(generator, (6, 8), 3) - 0.5
    detail = _smooth(generator, (100, 150), 1) - 0.5
    span = high - low
    colours = low + span * (0.15 + 0.7 * light + 0.45 * tint + texture * detail)
    return np.clip(colours, low, high)


def develop(
    photo: Floats,
    look: Look = same,
    *,
    shift: tuple[float, float] = (0, 0),
    bend: float = 0,
    noise: float = 0,
    seed: int = 0,
    falloff: float = 0,
) -> Pixels:
    """The scene as a program renders it.

    ``shift`` moves it across and down in pixels, ``bend`` moves the corners outward by that
    share of the distance from the middle, and ``falloff`` darkens the corners by that many
    stops.
    """
    down, across = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float64)
    x, y = across - WIDTH / 2, down - HEIGHT / 2
    out = (x * x + y * y) / ((WIDTH / 2) ** 2 + (HEIGHT / 2) ** 2)
    x, y = x * (1 + bend * out) - shift[0], y * (1 + bend * out) - shift[1]
    x, y = x + WIDTH / 2 + _ROOM, y + HEIGHT / 2 + _ROOM
    left, top = x.astype(int), y.astype(int)
    right, lower = (x - left)[..., None], (y - top)[..., None]
    pixels = (
        photo[top, left] * (1 - right) * (1 - lower)
        + photo[top, left + 1] * right * (1 - lower)
        + photo[top + 1, left] * (1 - right) * lower
        + photo[top + 1, left + 1] * right * lower
    )
    result = np.asarray(look(pixels), dtype=np.float64)
    if falloff:
        result = result * 2.0 ** (-falloff * out / 2.2)[..., None]
    if noise:
        result = result + np.random.default_rng(seed).normal(0, noise, result.shape)
    developed: Pixels = np.rint(np.clip(result, 0, 1) * 65535).astype(np.uint16)
    return developed


def picture(pixels: Pixels) -> Picture:
    return reduce_picture(pixels, clipping=True)


def write_tiff(
    path: Path,
    pixels: Pixels,
    *,
    make: str | None = "ACME",
    model: str = "One",
    taken: str | None = "2026:12:01 10:00:00",
) -> Path:
    """A 16-bit sRGB TIFF that names its camera and capture time, as both programs write."""
    tags: list[tuple[int, str, int, str, bool]] = []
    if make is not None:
        tags += [(271, "s", 0, make, True), (272, "s", 0, model, True)]
    if taken is not None:
        tags.append((36867, "s", 0, taken, True))
    path.parent.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(
        path, pixels, photometric="rgb", iccprofile=srgb_profile(), metadata=None, extratags=tags
    )
    return path


#: Stands for a capture time that :class:`Shoot` gives a photo, an hour after the one before.
OF_ITS_OWN = "of its own"


class Shoot:
    """Folders as they are after a render and an export: RAW files, renders and exports."""

    def __init__(self, root: Path) -> None:
        self.raws, self.renders, self.exports = root / "raws", root / "renders", root / "exports"
        self.raws.mkdir(parents=True)
        self._taken: dict[str, str | None] = {}

    def add_raw(
        self,
        name: str,
        pixels: Pixels,
        *,
        recipe: str = RECIPE.identity,
        model: str = "One",
        taken: str | None = OF_ITS_OWN,
    ) -> str:
        """A RAW file and its render. Returns the file's SHA-256."""
        content = f"the RAW file {name}".encode()
        (self.raws / f"{name}.RAF").write_bytes(content)
        sha256 = hashlib.sha256(content).hexdigest()
        if taken == OF_ITS_OWN:
            taken = self._taken.get(name) or f"2026:12:01 {len(self._taken):02}:00:00"
        self._taken[name] = taken
        write_tiff(self.renders / f"{sha256}.{recipe}.tif", pixels, model=model, taken=taken)
        return sha256

    def add_export(
        self, folder: str, name: str, pixels: Pixels, *, taken: str | None = OF_ITS_OWN
    ) -> Path:
        """An export, with the capture time of the RAW file of its name."""
        if taken == OF_ITS_OWN:
            taken = self._taken.get(name)
        return write_tiff(self.exports / folder / f"{name}.tif", pixels, taken=taken)

    def add_chart(self, folder: str, look: Look = same) -> Path:
        pixels = np.rint(np.clip(look(chart_pixels() / 65535), 0, 1) * 65535).astype(np.uint16)
        return write_tiff(self.exports / folder / CHART_NAME, pixels, taken=None)
