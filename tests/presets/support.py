"""A made-up shoot for the preset check: RAW copies, their renders and an editor's exports."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.config import Settings
from image_roll.lut.chart import chart_pixels
from image_roll.lut.matching import CHART_NAME, UNTOUCHED
from image_roll.presets.check import Done, check_presets
from image_roll.presets.record import Check, PhotoCheck, PresetCheck
from image_roll.render.run import (
    AREA,
    OUTSIDE,
    FileResult,
    NotRendered,
    Rendered,
    RenderSummary,
    render_file,
)
from tests.lut.colours import film_look
from tests.lut.scenes import Floats, Look, Pixels, develop, same, scene
from tests.render.stub import write_tiff as write_render

#: One more than the five scenes a check needs, so that one may be missing or no good.
NAMES = ("P1", "P2", "P3", "P4", "P5", "P6")
#: The fitted tables are small, which is quicker.
NODES = 9


def warm(colours: NDArray[np.floating]) -> Floats:
    """What the preset does to a picture that has the editor's look already."""
    result: Floats = np.clip(np.asarray(colours) * np.array([1.1, 1.0, 0.85]), 0, 1)
    return result


def green(colours: NDArray[np.floating]) -> Floats:
    result: Floats = np.clip(np.asarray(colours) * np.array([0.8, 1.05, 0.8]), 0, 1)
    return result


def dark(colours: NDArray[np.floating]) -> Floats:
    """What no photo of a preset may look like when the others are light."""
    result: Floats = np.asarray(colours, dtype=np.float64) * 0.55
    return result


def tags_of(name: str) -> list[tuple[int, str, int, str, bool]]:
    """The camera, and a capture time an hour from the next photo's."""
    taken = f"2026:12:01 {int(name[1:]) + 8:02}:00:00" if name[1:].isdigit() else None
    camera = [(271, "s", 0, "ACME", True), (272, "s", 0, "One", True)]
    return camera if taken is None else [*camera, (36867, "s", 0, taken, True)]


def after(look: Look) -> Look:
    return lambda colours: look(film_look(colours))


def content(name: str) -> bytes:
    return f"the RAW file {name}".encode()


def sha256(name: str) -> str:
    return hashlib.sha256(content(name)).hexdigest()


def write_export(path: Path, pixels: Pixels) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tags = tags_of(path.stem.split("-")[0])
    write_render(path, pixels, extratags=tags, compression=None, predictor=False)


class Shoot:
    """The person's two folders on the dataset, and what a render of each RAW copy looks like."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.renders: dict[str, Pixels] = {}
        #: RAW files whose render fails, by name, and why.
        self.fails: dict[str, str] = {}
        self.rendered: list[str] = []
        settings.preset_raws.mkdir(parents=True, exist_ok=True)

    def photo(self, name: str, seed: int) -> None:
        """A RAW copy with its export with no preset."""
        (self.settings.preset_raws / f"{name}.RAF").write_bytes(content(name))
        self.renders[name] = develop(scene(seed), noise=0.004, seed=seed)
        self.export(UNTOUCHED, name, develop(scene(seed), film_look, shift=(1.5, -1), bend=0.001))

    def export(self, folder: str, name: str, pixels: Pixels) -> Path:
        path = self.settings.preset_exports / folder / f"{name}.tif"
        write_export(path, pixels)
        return path

    def chart(self, folder: str, look: Look = same) -> Path:
        pixels = np.rint(look(chart_pixels() / 65535) * 65535).astype(np.uint16)
        path = self.settings.preset_exports / folder / CHART_NAME
        write_export(path, pixels)
        return path

    def preset(self, folder: str, look: Look, but: dict[str, Look] | None = None) -> None:
        """A preset that does ``look`` to the chart and to all photos ``but`` some."""
        self.chart(folder, look)
        for name in NAMES:
            self.with_look(folder, name, (but or {}).get(name, look))

    def with_look(self, folder: str, name: str, look: Look) -> Path:
        """A photo as the editor exports it when the preset does ``look`` to it."""
        photo = scene(60 + NAMES.index(name))
        return self.export(folder, name, develop(photo, after(look), shift=(1.5, -1), bend=0.001))

    def render(
        self,
        settings: Settings,
        folder: Path,
        turn: int,
        on_file: Callable[[FileResult], None],
    ) -> RenderSummary:
        """In place of darktable: writes the renders where the render stage would."""
        results: list[FileResult] = []
        for raw in sorted(folder.glob("[!.]*.RAF")):
            result: FileResult
            if raw.name in self.fails:
                result = NotRendered(raw.name, self.fails[raw.name])
            else:
                path = render_file(settings, OUTSIDE, sha256(raw.stem))
                seconds = None
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    write_render(path, self.renders[raw.stem], extratags=tags_of(raw.stem))
                    self.rendered.append(raw.stem)
                    seconds = 1.0
                result = Rendered(raw.name, path, seconds)
            results.append(result)
            on_file(result)
        return RenderSummary(settings.previews / AREA / OUTSIDE, tuple(results))

    def check(self, **options: Any) -> Done:
        return check_presets(self.settings, render=self.render, nodes=NODES, **options)


def standard(settings: Settings) -> Shoot:
    """Six photos and two presets. Warm does one thing to all. Green makes one far too dark."""
    shoot = Shoot(settings)
    for number, name in enumerate(NAMES):
        shoot.photo(name, 60 + number)
    shoot.chart(UNTOUCHED)
    shoot.preset("Warm", warm)
    shoot.preset("Green", green, {"P2": dark})
    return shoot


def preset(check: Check, name: str | None) -> PresetCheck:
    (found,) = [each for each in check.presets if each.name == name]
    return found


def photo(check: Check, name: str | None, of: str) -> PhotoCheck:
    (found,) = [each for each in preset(check, name).photos if each.name == of]
    return found


def tree(folder: Path) -> dict[str, tuple[bytes, int, int]]:
    """Every file in a folder, with its content, mode and time."""
    return {
        str(path.relative_to(folder)): (
            path.read_bytes(),
            path.stat().st_mode,
            path.stat().st_mtime_ns,
        )
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
