"""Fit the LUT of one folder of exports, and judge it on photos it has not seen.

Every group of photos is judged by a LUT that was fitted to the other groups. The LUT that is
kept is fitted to all of them. With a preset, its chart is applied first and the fit corrects
what comes out. So a colour that no photo shows follows the chart. ``docs/matching.md`` §2.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from image_roll.lut.charts import Charts, PresetChart
from image_roll.lut.cube import Lut
from image_roll.lut.errors import LutError, MatchError
from image_roll.lut.exports import Exports
from image_roll.lut.files import write_whole
from image_roll.lut.fit import NODES, Coverage, Evidence, fit_lut, followed_by, seen_through
from image_roll.lut.groups import SAME_SCENE, Group, check_enough, scenes_among
from image_roll.lut.matching import Camera, FittedLut, Photo, Seen, one_kind
from image_roll.lut.pair import FRAME
from image_roll.lut.pairs import Pairs
from image_roll.lut.validate import Compared, PhotoReport, Tally, Verdict, compare_pair, limits

type Say = Callable[[str], None]

_FORMAT = 2


@dataclass(frozen=True, slots=True, eq=False)
class Fold:
    """A LUT with the photos it was fitted to, so that it can only judge others."""

    lut: Lut
    fitted: tuple[Photo, ...]
    coverage: Coverage

    def check_unseen(self, photo: Photo) -> None:
        """Raise ``MatchError`` when the LUT has seen this photo, or another of its scene."""
        for other in self.fitted:
            taken, near = photo.render.taken, other.render.taken
            same_time = taken and near and abs(taken - near) <= SAME_SCENE
            if other.render.sha256 == photo.render.sha256 or same_time:
                raise MatchError(
                    f"{photo.name} cannot be judged by a LUT that was fitted to {other.name}: "
                    "they show one scene.",
                    hint="This is a fault in image-roll. Report it.",
                )


class FolderFit:
    """The LUTs of one folder of exports. Call :meth:`read` first."""

    def __init__(
        self,
        exports: Exports,
        groups: Sequence[Group],
        chart: PresetChart | None,
        pairs: Pairs,
        *,
        nodes: int = NODES,
    ) -> None:
        self._exports = exports
        self._groups = groups
        self._chart = chart
        self._pairs = pairs
        self._nodes = nodes
        self._evidence: dict[str, Evidence] = {}
        #: The photos with an export that cannot be used, and why.
        self.refused: dict[str, LutError] = {}

    def read(self, say: Say = lambda text: None) -> None:
        """Read every pair. ``MatchError`` when those that can be used show too few scenes."""
        for group in self._groups:
            for photo in group.photos:
                if photo.name not in self._exports.exports:
                    continue
                try:
                    found = self._pairs.evidence(photo, self._exports.exports[photo.name])
                except LutError as error:
                    self.refused[photo.name] = error
                    continue
                self._evidence[photo.name] = found
                say(
                    f"{photo.name}: read. Left out of the fit: {found.left_out_edges:.0%} near "
                    f"edges and {found.left_out_clipped:.0%} clipped."
                )
        check_enough(scenes_among(self._groups, self._evidence))

    def judge(
        self, *, done: Collection[str] = (), on_fit: Callable[[], None] = lambda: None
    ) -> Iterator[tuple[Photo, Compared]]:
        """Compare every photo but those that are ``done``, each by a fit without its group.

        ``on_fit`` is called before each fit, which takes the longest.
        """
        for group in self._groups:
            waiting = [
                photo
                for photo in group.photos
                if photo.name in self._evidence and photo.name not in done
            ]
            if not waiting:
                continue
            on_fit()
            fold = self._fitted([other for other in self._groups if other is not group])
            for photo in waiting:
                yield photo, self.compare(photo, fold)

    def compare(self, photo: Photo, fold: Fold) -> Compared:
        fold.check_unseen(photo)
        found = compare_pair(
            self._pairs.render(photo),
            self._pairs.laid(photo, self._exports.exports[photo.name]),
            fold.lut,
            None if self._chart is None else self._chart.lut,
            fold.coverage,
        )
        named = replace(found.report, name=photo.name, sha256=photo.render.sha256)
        return replace(found, report=named)

    def kept(self) -> FittedLut:
        """The LUT for use, fitted to every photo. No photo is left to judge it on."""
        whole = self._fitted(self._groups)
        render = whole.fitted[0].render
        used = [
            tuple(Seen.of(photo) for photo in group.photos if photo.name in self._evidence)
            for group in self._groups
        ]
        return FittedLut(
            self._exports.name,
            whole.lut,
            render.camera,
            render.recipe,
            render.engine_version,
            tuple(group for group in used if group),
            tuple(sorted(self.refused)),
            whole.coverage,
            () if self._chart is None else self._chart.remarks,
        )

    def _fitted(self, groups: Sequence[Group]) -> Fold:
        photos = tuple(
            photo for group in groups for photo in group.photos if photo.name in self._evidence
        )
        evidence = [self._evidence[photo.name] for photo in photos]
        if self._chart is None:
            lut = fit_lut(evidence, title=self._exports.label, nodes=self._nodes)
        else:
            chart = self._chart.lut
            correction = fit_lut([seen_through(e, chart) for e in evidence], nodes=self._nodes)
            lut = followed_by(chart, correction, title=self._exports.label)
        return Fold(lut, photos, Coverage.of(evidence))


# --- all folders in one go -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Unjudged:
    """A photo that has no figures, and why."""

    name: str
    reason: str


@dataclass(frozen=True, slots=True)
class PresetReport:
    """The verdict on one preset, or on no preset when ``preset`` is ``None``."""

    preset: str | None
    #: ``None`` when no photo of it could be compared.
    verdict: Verdict | None
    #: How many photos it should have, how many do not pass, and how many of them may do so.
    count: int
    not_passing: int
    may_fail: int
    remarks: tuple[str, ...]
    photos: tuple[PhotoReport, ...]
    unjudged: tuple[Unjudged, ...]


@dataclass(frozen=True, slots=True)
class Report:
    """What became of every folder, ready for :func:`write_report`."""

    camera: Camera
    recipe: str
    engine_version: str
    groups: tuple[tuple[str, ...], ...]
    presets: tuple[PresetReport, ...]
    #: Files that belong to no preset.
    not_judged: tuple[str, ...]


def judge_folder(
    exports: Exports,
    groups: Sequence[Group],
    charts: Charts,
    pairs: Pairs,
    *,
    say: Say,
    nodes: int = NODES,
) -> tuple[PresetReport, FittedLut | None]:
    """Fit and judge one folder. Whatever stands in the way is a reason, and never a pass."""
    names = [photo.name for group in groups for photo in group.photos]
    unjudged = {path.name: "No RAW file has its name." for path in exports.strangers}
    for name in names:
        if (against := exports.against(name)) is not None:
            unjudged[name] = _why(against)
    photos: list[PhotoReport] = []
    remarks: tuple[str, ...] = ()
    kept = None
    if to_judge := [name for name in names if name not in unjudged]:
        try:
            chart = None if exports.name is None else charts.of(exports.folder)
            remarks = () if chart is None else chart.remarks
            fit = FolderFit(exports, groups, chart, pairs, nodes=nodes)
            try:
                fit.read(say)
            finally:
                unjudged |= {name: _why(error) for name, error in fit.refused.items()}
            for photo, compared in fit.judge():
                photos.append(compared.report)
                score = compared.report.score
                say(f"{photo.name}: compared, {score.median:.1f} and {score.p95:.1f}.")
            kept = fit.kept()
        except LutError as error:
            judged = {photo.name for photo in photos}
            unjudged |= {n: _why(error) for n in to_judge if n not in unjudged and n not in judged}
    passing = sum(photo.passes for photo in photos)
    tally = Tally(
        passing,
        len(photos) - passing,
        len(unjudged),
        badly=any(photo.badly for photo in photos),
    )
    report = PresetReport(
        exports.name,
        tally.verdict,
        tally.photos,
        tally.not_passing,
        tally.may_fail,
        remarks,
        tuple(sorted(photos, key=lambda photo: photo.name)),
        tuple(Unjudged(name, unjudged[name]) for name in sorted(unjudged)),
    )
    return report, kept


def _why(error: LutError) -> str:
    return " ".join(part for part in (error.message, error.hint) if part)


def make_report(
    photos: Sequence[Photo],
    groups: Sequence[Group],
    presets: Sequence[PresetReport],
    not_judged: Sequence[str],
) -> Report:
    camera, recipe = one_kind(photos)
    return Report(
        camera,
        recipe,
        photos[0].render.engine_version,
        tuple(tuple(photo.name for photo in group.photos) for group in groups),
        tuple(presets),
        tuple(not_judged),
    )


def write_report(path: Path, report: Report) -> None:
    """Write the report as JSON, in one step. ``docs/matching.md`` §6 has its fields."""
    content = {"format": _FORMAT, "limits": limits(), "frame_left_out": FRAME, **asdict(report)}
    write_whole(path, [json.dumps(content, indent=2, ensure_ascii=False), "\n"])
