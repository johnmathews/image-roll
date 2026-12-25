"""A small preset check for the demo dataset, so the Presets page shows without an editor.

The photos are the demo's drawn scenes, "exported" by a made-up editor with a look of its own,
and run through the real check. Only darktable is stood in for: this module writes what it
would have rendered. The check then holds one of each: a preset that passes with one photo that
fails, one that fails on a bad photo, one with a photo that cannot be judged, and one with an
export that is missing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import numpy as np
import tifffile
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from image_roll.config import Settings
from image_roll.demo.scenes import SCENES
from image_roll.lut.chart import chart_pixels
from image_roll.lut.colour import srgb_profile
from image_roll.lut.matching import CHART_NAME, UNTOUCHED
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

#: Each photo with the scene it is drawn from and the hour it was taken. The check needs five
#: scenes for its groups, and one photo may then lack an export or be no good.
PHOTOS = {
    "DSCF4103": ("portrait", 9),
    "DSCF4112": ("beach", 10),
    "DSCF4120": ("street", 12),
    "DSCF4131": ("forest", 14),
    "DSCF4140": ("cafe", 16),
    "DSCF4155": ("mountain", 18),
}
#: The photo that Warm evening does a little more to, and the one that Faded green does much
#: more to. One that Soft mono has under another photo's name, and one Clean sky has not.
FAILS, FAILS_BADLY = "DSCF4120", "DSCF4103"
NOT_JUDGED, MISSING = "DSCF4112", "DSCF4131"

#: Small tables and pictures, so that the demo is built in seconds. Its looks are smooth.
_NODES = 9
_SIZE = (900, 600)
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


def _warm_and_more(colours: Colours) -> Colours:
    """The same preset where it makes a photo a little lighter than the others."""
    return np.clip(_warm(colours) ** 0.84, 0, 1)


def _mono(colours: Colours) -> Colours:
    grey: Colours = np.repeat((colours @ _LIGHT)[..., None], 3, axis=-1)
    return grey * 0.94 + 0.03


def _faded(colours: Colours) -> Colours:
    return np.clip(0.06 + 0.86 * colours * [0.96, 1.03, 0.94], 0, 1)


def _faded_and_more(colours: Colours) -> Colours:
    """The same preset where it does more to a photo than the chart showed."""
    # The whole change in warm colours and none in blues: the map then shows all three steps.
    warm = np.clip(1 - 6 * (colours[..., 2] - colours[..., 0]), 0, 1)[..., None]
    return np.clip(_faded(colours) * (1 - warm * [0.155, 0.0, 0.085]), 0, 1)


def _clean(colours: Colours) -> Colours:
    return np.clip(colours * [0.95, 1.0, 1.05], 0, 1)


def build_demo_presets(settings: Settings, seed: int = 1) -> Done | None:
    """Write the shoot and check it. Does nothing in a dataset that has a presets folder."""
    if settings.presets.exists() or settings.presets.is_symlink():
        return None
    settings.preset_raws.mkdir(parents=True)
    photos = {name: _photo(scene, seed + n) for n, (name, (scene, _)) in enumerate(PHOTOS.items())}
    for name in photos:
        (settings.preset_raws / f"{name}.RAF").write_bytes(_raw(name))

    def export(folder: str, look: Look, but: dict[str, Look] | None = None) -> None:
        """The chart and all photos with one preset, some of them with another look."""
        to = settings.preset_exports / folder
        _write(to / CHART_NAME, look(np.asarray(chart_pixels() / _WHITE, dtype=np.float64)))
        for name, photo in photos.items():
            # The editor crops a little differently, so its picture lies a few pixels off.
            moved = np.roll(photo, (-1, 2), axis=(0, 1))
            does = (but or {}).get(name, look)
            _write(to / f"{name}.tif", does(_editor(moved)), taken=_taken(name))

    export(UNTOUCHED, lambda colours: colours)
    export("Warm evening", _warm, {FAILS: _warm_and_more})
    export("Faded green", _faded, {FAILS_BADLY: _faded_and_more})
    export("Soft mono", _mono)
    # Another photo under this one's name, as a slip in a folder makes it.
    _write(
        settings.preset_exports / "Soft mono" / f"{NOT_JUDGED}.tif",
        _mono(_editor(photos["DSCF4131"])),
        taken=_taken(NOT_JUDGED),
    )
    export("Clean sky", _clean)
    (settings.preset_exports / "Clean sky" / f"{MISSING}.tif").unlink()

    def render(
        settings: Settings, raws: Path, turn: int, on_file: Callable[[FileResult], None]
    ) -> RenderSummary:
        results: list[FileResult] = []
        for name, photo in photos.items():
            path = render_file(settings, OUTSIDE, hashlib.sha256(_raw(name)).hexdigest())
            _write(path, photo, taken=_taken(name))
            results.append(Rendered(f"{name}.RAF", path, None))
        return RenderSummary(settings.previews / AREA / OUTSIDE, tuple(results))

    return check_presets(settings, render=render, nodes=_NODES)


def _taken(name: str) -> str:
    return f"2026:12:11 {PHOTOS[name][1]:02}:00:00"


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


def _write(path: Path, colours: Colours, *, taken: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tags: list[tuple[int, str, int, str, bool]] = [
        (271, "s", 0, _MAKE, True),
        (272, "s", 0, _MODEL, True),
    ]
    if taken is not None:
        tags.append((36867, "s", 0, taken, True))
    tifffile.imwrite(
        path,
        np.rint(np.clip(colours, 0, 1) * _WHITE).astype(np.uint16),
        photometric="rgb",
        iccprofile=srgb_profile(),
        metadata=None,
        extratags=tags,
        # As a render is.
        compression="adobe_deflate",
        predictor=True,
    )
