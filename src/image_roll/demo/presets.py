"""A small preset check for the demo dataset, so the Presets page shows without an editor.

The photos are the demo's drawn scenes, "exported" by a made-up editor with a look of its own,
and run through the real check. Only darktable is stood in for: this module writes what it
would have rendered. The check then holds one of each: a preset that passes, one that fails on
one photo, one with a photo that cannot be judged, and one with an export that is missing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import tifffile
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from image_roll.config import Settings
from image_roll.demo.scenes import SCENES
from image_roll.lut.chart import chart_pixels
from image_roll.lut.colour import srgb_profile
from image_roll.lut.convert import CHART_NAME
from image_roll.lut.matching import UNTOUCHED
from image_roll.presets.check import Done, check_presets
from image_roll.render.run import (
    AREA,
    OUTSIDE,
    FileResult,
    Rendered,
    RenderSummary,
    render_file,
)

type Colours = NDArray[np.float64]
type Look = Callable[[Colours], Colours]

#: The two photos every preset is exported with, and the three the matching LUT is fitted to.
JUDGED = {"DSCF4103": "portrait", "DSCF4112": "beach"}
_FITTED = {"DSCF4120": "street", "DSCF4131": "forest", "DSCF4140": "cafe"}
_PHOTOS = {**JUDGED, **_FITTED}

_SIZE = (1080, 720)
_MAKE, _MODEL = "Demo", "Demo Camera"
_LIGHT = np.array([0.3, 0.6, 0.1])
_WHITE = 65535


def _editor(colours: Colours) -> Colours:
    """What the made-up editor does to every photo: a soft curve and a little more colour."""
    curved = colours + 0.12 * colours * (1 - colours) * (2 * colours - 0.8)
    light: Colours = (curved @ _LIGHT)[..., None]
    richer: Colours = np.clip(light + 1.08 * (curved - light), 0, 1)
    return richer


def _warm(colours: Colours) -> Colours:
    return np.clip(colours * [1.06, 1.0, 0.86] + [0.01, 0.005, 0.0], 0, 1)


def _mono(colours: Colours) -> Colours:
    grey: Colours = np.repeat((colours @ _LIGHT)[..., None], 3, axis=-1)
    return grey * 0.94 + 0.03


def _faded(colours: Colours) -> Colours:
    return np.clip(0.06 + 0.86 * colours * [0.96, 1.03, 0.94], 0, 1)


def _faded_and_more(colours: Colours) -> Colours:
    """The same preset where it does more to a photo than the chart showed."""
    # The whole change in warm colours and none in blues: the map then shows all three steps.
    warm = np.clip(1 - 6 * (colours[..., 2] - colours[..., 0]), 0, 1)[..., None]
    return np.clip(_faded(colours) * (1 - warm * [0.09, 0.0, 0.05]), 0, 1)


def _clean(colours: Colours) -> Colours:
    return np.clip(colours * [0.95, 1.0, 1.05], 0, 1)


def build_demo_presets(settings: Settings, seed: int = 1) -> Done | None:
    """Write the shoot and check it. Does nothing in a dataset that has a presets folder."""
    if settings.presets.exists() or settings.presets.is_symlink():
        return None
    settings.preset_raws.mkdir(parents=True)
    photos = {name: _photo(scene, seed + place) for place, (name, scene) in _enumerated()}
    for name in photos:
        (settings.preset_raws / f"{name}.RAF").write_bytes(_raw(name))

    def export(folder: str, name: str, look: Look) -> None:
        # The editor crops a little differently, so its picture lies a few pixels off.
        moved = np.roll(photos[name], (-1, 2), axis=(0, 1))
        _write(settings.preset_exports / folder / f"{name}.tif", look(_editor(moved)))

    def chart(folder: str, look: Look) -> None:
        colours = np.asarray(chart_pixels() / _WHITE, dtype=np.float64)
        _write(settings.preset_exports / folder / CHART_NAME, look(colours))

    chart(UNTOUCHED, lambda colours: colours)
    for name in photos:
        export(UNTOUCHED, name, lambda colours: colours)
    first, second = JUDGED
    chart("Warm evening", _warm)
    export("Warm evening", first, _warm)
    export("Warm evening", second, _warm)
    chart("Faded green", _faded)
    export("Faded green", first, _faded_and_more)
    export("Faded green", second, _faded)
    chart("Soft mono", _mono)
    export("Soft mono", first, _mono)
    # Another photo under this one's name.
    photos["other"] = photos["DSCF4131"]
    export("Soft mono", "other", _mono)
    folder = settings.preset_exports / "Soft mono"
    (folder / "other.tif").replace(folder / f"{second}.tif")
    chart("Clean sky", _clean)
    export("Clean sky", first, _clean)

    def render(
        settings: Settings, raws: Path, turn: int, on_file: Callable[[FileResult], None]
    ) -> RenderSummary:
        results: list[FileResult] = []
        for name in _PHOTOS:
            path = render_file(settings, OUTSIDE, hashlib.sha256(_raw(name)).hexdigest())
            _write(path, photos[name])
            results.append(Rendered(f"{name}.RAF", path, None))
        return RenderSummary(settings.previews / AREA / OUTSIDE, tuple(results))

    return check_presets(settings, render=render)


def _enumerated() -> Sequence[tuple[int, tuple[str, str]]]:
    return list(enumerate(_PHOTOS.items()))


def _raw(name: str) -> bytes:
    return f"image-roll demo: a stand-in for the RAW file {name}\n".encode()


def _photo(scene: str, seed: int) -> Colours:
    """A drawn scene with the fine detail a photo has, which is what two versions line up by."""
    drawn = SCENES[scene](0).convert("RGB").resize(_SIZE, Image.Resampling.LANCZOS)
    drawn = drawn.filter(ImageFilter.GaussianBlur(1.5))
    generator = np.random.default_rng(seed)
    coarse = Image.fromarray(generator.normal(0, 1, (_SIZE[1] // 3, _SIZE[0] // 3)).astype("f4"))
    detail = np.asarray(coarse.resize(_SIZE, Image.Resampling.BICUBIC), dtype=np.float64)
    colours = np.asarray(drawn, dtype=np.float64) / 255
    return np.clip(0.04 + 0.9 * colours + 0.02 * detail[..., None], 0, 1)


def _write(path: Path, colours: Colours) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(
        path,
        np.rint(np.clip(colours, 0, 1) * _WHITE).astype(np.uint16),
        photometric="rgb",
        iccprofile=srgb_profile(),
        metadata=None,
        extratags=[(271, "s", 0, _MAKE, True), (272, "s", 0, _MODEL, True)],
        # As a render is.
        compression="adobe_deflate",
        predictor=True,
    )
