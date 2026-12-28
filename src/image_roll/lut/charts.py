"""From an editor's exports of the chart to where each preset's LUT starts from."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from image_roll.lut.chart import (
    Change,
    Undo,
    change_from_chart,
    depends_on_place,
    read_chart,
    undo_change,
)
from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut
from image_roll.lut.errors import ExportError, LutError, Refusal, StrongTonesError
from image_roll.lut.matching import CHART_NAME, other_charts
from image_roll.lut.settings import ChartSettings, listed, settings_of

#: The mean difference (CIEDE2000) under which a preset is taken to have done nothing.
_NO_EFFECT = 0.05

#: For a chart whose file does not name its settings.
DEPENDS_ON_PLACE = (
    "The preset gives one colour different results in different places of the chart, as "
    "Highlights, Shadows, Whites, Blacks and Remove Chromatic Aberration do. No LUT copies that "
    "whole, and colours that no photo shows are less certain. A slight crop, sharpening or "
    "vignette of the chart looks the same. An export with all metadata would say which it is."
)
NO_EFFECT = "The preset changes no colour of the chart. Check that it was applied to it."


class ChartChange(StrEnum):
    """What to do when the editor changed the chart it exported with no preset."""

    CORRECT = "correct"
    AS_IS = "as-is"


@dataclass(frozen=True, slots=True, eq=False)
class PresetChart:
    """What a preset does to the chart, and what is worth saying about it."""

    #: Where the fit starts. ``None`` when the chart cannot be used and the photos can: the fit
    #: then starts from no change, as it does for the exports with no preset.
    lut: Lut | None
    remarks: tuple[str, ...]


@dataclass(frozen=True, slots=True, eq=False)
class _Untouched:
    lut: Lut
    change: Change
    undo: Undo | None


class Charts:
    """The presets' charts. Each is compared with the one that was exported with no preset."""

    def __init__(self, untouched: Path, chart_change: ChartChange | None) -> None:
        """``untouched`` is the folder of what was exported with no preset."""
        self._folder = untouched
        self._chart_change = chart_change
        self._untouched: _Untouched | Refusal | None = None

    def of(self, folder: Path) -> PresetChart:
        """The chart in a preset's folder. ``LutError`` says why it cannot be used."""
        if self._untouched is None:
            try:
                self._untouched = self._read_untouched()
            except LutError as error:
                self._untouched = Refusal.of(error)
        if isinstance(self._untouched, Refusal):
            raise ExportError(self._untouched.message, hint=self._untouched.hint)
        return self._corrected(folder, self._untouched)

    def _read_untouched(self) -> _Untouched:
        if not (self._folder / CHART_NAME).is_file():
            raise ExportError(
                f"{self._folder / CHART_NAME} is missing: the chart exported with no preset. "
                "Every preset's chart is compared with it.",
                hint="Export it as docs/presets.md §2 says.",
            )
        lut = read_exported_chart(self._folder)
        change = change_from_chart(lut)
        if not change.visible or self._chart_change is ChartChange.AS_IS:
            return _Untouched(lut, change, None)
        if self._chart_change is ChartChange.CORRECT:
            return _Untouched(lut, change, undo_change(lut))
        raise ExportError(
            f"{_changed(change)}. It changes every export the same way, so no preset can be read "
            "from its chart.",
            hint="Reset that chart's settings in the editor and export every chart again. Or run "
            "this again with --correct to take the change out of each preset's chart, or with "
            "--as-is to leave it in (docs/presets.md §4).",
        )

    def _corrected(self, folder: Path, untouched: _Untouched) -> PresetChart:
        try:
            lut = read_exported_chart(folder, title=folder.name, with_preset=True)
        except StrongTonesError as error:
            return PresetChart(None, (_without_chart(error.tones),))
        remarks = []
        if float(delta_e(untouched.lut.table, lut.table).mean()) < _NO_EFFECT:
            remarks.append(NO_EFFECT)
        if place := _about_place(lut, settings_of(folder / CHART_NAME)):
            remarks.append(place)
        if untouched.undo is not None:
            lut, left = untouched.undo.correct(lut)
            remarks.append(
                f"{_changed(untouched.change)}. That is taken out of this preset's chart, which is "
                f"then off by {left:.2f} at most. {untouched.undo.missed:.1%} of all colours were "
                f"missed, by up to {untouched.undo.worst:.2f}."
            )
        elif untouched.change.visible:
            remarks.append(f"{_changed(untouched.change)}. That is left in this preset's chart.")
        return PresetChart(lut, tuple(remarks))


def _without_chart(tones: tuple[str, ...]) -> str:
    return (
        "The preset was matched from the photos alone, without its chart. The chart looks damaged, "
        f"and {listed(tones)} can do that when set very strong. If they are not, look for a crop, "
        "Output Sharpening or a Watermark in the export, and export the chart again. A colour that "
        "no photo shows is a guess, and may stay close to the photo without the preset."
    )


def _about_place(lut: Lut, settings: ChartSettings | None) -> str | None:
    """What to say of a chart in which the place of a colour matters."""
    if settings is not None and settings.mixed:
        return (
            f"The chart was exported with {listed(settings.mixed)}, which no LUT can hold. Turn "
            "it off after the preset, as docs/presets.md §2 says, and export the preset again."
        )
    if not depends_on_place(lut):
        return None
    if settings is None:
        return DEPENDS_ON_PLACE
    if not settings.tones:
        return (
            "The chart gives one colour different results in different places, and its file names "
            "no setting that does so. Check that Output Sharpening and Watermark are off in the "
            "export, and export the chart again."
        )
    return (
        f"The preset uses {listed(settings.tones)}, and gives one colour different results in "
        "different places of the chart. No LUT copies that whole, and colours that no photo "
        "shows are less certain."
    )


def _changed(change: Change) -> str:
    return (
        "The editor changed the chart exported with no preset, by "
        f"{change.mean:.2f} on average and {change.largest:.2f} at most (dE00)"
    )


def read_exported_chart(folder: Path, *, title: str = "", with_preset: bool = False) -> Lut:
    """The chart in a folder of exports. ``ExportError`` when there is a second one beside it."""
    chart = folder / CHART_NAME
    if others := other_charts(folder):
        raise ExportError(
            f"{chart} has another chart beside it, {others[-1]}, which is probably newer.",
            hint="Empty the folder and export into it again, or keep only the right chart, "
            f"named {CHART_NAME}.",
        )
    return read_chart(chart, title=title, with_preset=with_preset)
