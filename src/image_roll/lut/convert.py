"""From an editor's exports of the chart to a preset's LUT."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from image_roll.lut.chart import Undo, read_chart
from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut
from image_roll.lut.errors import ExportError

#: The chart's file name. The editor keeps it, so it is the same in every folder of exports.
CHART_NAME = "image-roll-chart.tif"


@dataclass(frozen=True, slots=True, eq=False)
class Converted:
    """A preset's LUT, and what is worth saying about it."""

    lut: Lut
    #: How much the preset changes colours: the mean difference (CIEDE2000) over the chart.
    effect: float
    #: The largest error that is left where the editor's own change was taken out.
    left: float


def read_exported_chart(folder: Path, *, title: str = "") -> Lut:
    """The chart in a folder of exports. ``ExportError`` when there is a second one beside it."""
    chart = folder / CHART_NAME
    # The editor numbers a second export.
    others = sorted(chart.parent.glob(f"{chart.stem}-*{chart.suffix}"))
    if others:
        raise ExportError(
            f"{chart} has another chart beside it, {others[-1]}, which is probably newer.",
            hint="Empty the folder and export into it again, or keep only the right chart, "
            f"named {CHART_NAME}.",
        )
    return read_chart(chart, title=title)


def convert_chart(folder: Path, untouched: Lut, undo: Undo | None) -> Converted:
    """The LUT of the preset a folder of exports is named for, with ``undo`` taken out of it."""
    preset = read_exported_chart(folder, title=folder.name)
    effect = float(delta_e(untouched.table, preset.table).mean())
    lut, left = undo.correct(preset) if undo else (preset, 0.0)
    return Converted(lut, effect, left)
