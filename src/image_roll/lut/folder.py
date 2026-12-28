"""Fit the LUT of one folder of exports, and judge it on photos it has not seen.

Every group of photos is judged by a LUT that was fitted to the other groups. The LUT that is
kept is fitted to all of them. With a preset, its chart is applied first and the fit corrects
what comes out. So a colour that no photo shows follows the chart. A preset whose chart cannot
be used starts from no change, as the exports with no preset do. ``docs/matching.md`` §2.

Before the LUT every photo gets a change of its own, by a rule that is learned with the LUT and
from the same photos (:mod:`image_roll.lut.own_change`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from image_roll.lut.charts import Charts, PresetChart
from image_roll.lut.cube import Lut
from image_roll.lut.errors import LutError, MatchError, Refusal
from image_roll.lut.exports import Exports
from image_roll.lut.files import write_whole
from image_roll.lut.fit import NODES, Coverage, Evidence, fit_lut, followed_by, seen_through
from image_roll.lut.groups import SAME_SCENE, Group, check_enough, scenes_among
from image_roll.lut.matching import Camera, FittedLut, Photo, Seen, one_kind
from image_roll.lut.own_change import (
    FEWEST_SCENES,
    NO_CHANGE,
    Change,
    Lesson,
    Rule,
    learn_rule,
)
from image_roll.lut.pair import FRAME
from image_roll.lut.pairs import Pairs
from image_roll.lut.validate import Compared, PhotoReport, Tally, Verdict, compare_pair, limits

type Say = Callable[[str], None]

#: 2 had no change of a photo before the LUT.
_FORMAT = 3
#: The steps of the tables a rule is learned with. ``docs/matching.md`` §4.3 has what it costs.
_LEARNING_NODES = 17


@dataclass(frozen=True, slots=True, eq=False)
class Fold:
    """A LUT and a rule with the photos both are from, so that they can only judge others."""

    lut: Lut
    #: ``None`` when too few scenes were there to learn one.
    rule: Rule | None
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
        self._start = None if chart is None else chart.lut
        self._remarks = () if chart is None else chart.remarks
        self._pairs = pairs
        self._nodes = nodes
        self._evidence: dict[str, Evidence] = {}
        self._lessons: dict[str, Lesson] = {}
        self._learns = False
        #: The photos with an export that cannot be used, and why.
        self.refused: dict[str, Refusal] = {}

    def read(self, say: Say = lambda text: None) -> None:
        """Read every pair. ``MatchError`` when those that can be used show too few scenes."""
        for group in self._groups:
            for photo in group.photos:
                if photo.name not in self._exports.exports:
                    continue
                export = self._exports.exports[photo.name]
                try:
                    found = self._pairs.evidence(photo, export)
                    places = self._pairs.places(photo, export)
                except LutError as error:
                    self.refused[photo.name] = Refusal.of(error)
                    continue
                self._evidence[photo.name] = found
                self._lessons[photo.name] = Lesson(self._pairs.tones(photo), places)
                say(
                    f"{photo.name}: read. Left out of the fit: {found.left_out_edges:.0%} near "
                    f"edges and {found.left_out_clipped:.0%} clipped."
                )
        check_enough(scenes_among(self._groups, self._evidence))
        # The LUT for use sees more scenes than any that judges. With a rule in it alone, nobody
        # would know what the rule is worth.
        fewest = min(scenes_among(self._without(group), self._evidence) for group in self._groups)
        self._learns = fewest >= FEWEST_SCENES
        if not self._learns:
            say(self._no_rule(fewest))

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
            fold = self._fitted(self._without(group))
            for photo in waiting:
                yield photo, self.compare(photo, fold)

    def compare(self, photo: Photo, fold: Fold) -> Compared:
        fold.check_unseen(photo)
        change = NO_CHANGE
        if fold.rule is not None:
            change = fold.rule.change_for(self._lessons[photo.name].tones)
        found = compare_pair(
            self._pairs.render(photo),
            change,
            self._pairs.laid(photo, self._exports.exports[photo.name]),
            fold.lut,
            self._start,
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
            self._remarks,
            whole.rule,
        )

    def _no_rule(self, fewest: int) -> str:
        count = sum(len(group.photos) for group in self._groups)
        text = (
            "No photo gets its own exposure and contrast before the LUT. That takes "
            f"{FEWEST_SCENES} scenes in every fit, and here one has {fewest}"
        )
        if lacking := count - len(self._evidence):
            have = "has" if lacking == 1 else "have"
            text += f": {lacking} of the {count} photos {have} no export that can be used"
        return f"{text}."

    def _without(self, group: Group) -> list[Group]:
        return [other for other in self._groups if other is not group]

    def _fitted(self, groups: Sequence[Group]) -> Fold:
        photos = tuple(
            photo for group in groups for photo in group.photos if photo.name in self._evidence
        )
        lessons = [self._lessons[photo.name] for photo in photos]
        rule = None
        if self._learns:
            # Every round needs a LUT, and a small table teaches the rule as much as a large one.
            nodes = min(_LEARNING_NODES, self._nodes)
            rule = learn_rule(lessons, lambda changes: self._lut(photos, changes, nodes)[0])
        changes = [rule.change_for(each.tones) if rule else NO_CHANGE for each in lessons]
        lut, evidence = self._lut(photos, changes, self._nodes)
        return Fold(lut, rule, photos, Coverage.of(evidence))

    def _lut(
        self, photos: Sequence[Photo], changes: Sequence[Change], nodes: int
    ) -> tuple[Lut, list[Evidence]]:
        """The LUT for when each photo is changed so first, and what it was fitted to."""
        evidence = [
            change.on_evidence(self._evidence[photo.name])
            for photo, change in zip(photos, changes, strict=True)
        ]
        if (start := self._start) is None:
            return fit_lut(evidence, title=self._exports.label, nodes=nodes), evidence
        correction = fit_lut([seen_through(each, start) for each in evidence], nodes=nodes)
        return followed_by(start, correction, title=self._exports.label), evidence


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
            unjudged[name] = str(against)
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
                unjudged |= {name: str(why) for name, why in fit.refused.items()}
            for photo, compared in fit.judge():
                photos.append(compared.report)
                score = compared.report.score
                say(f"{photo.name}: compared, {score.median:.1f} and {score.p95:.1f}.")
            kept = fit.kept()
        except LutError as error:
            # Without the rest of its photos and a LUT for use, those that were judged say little.
            photos.clear()
            unjudged |= {n: str(Refusal.of(error)) for n in to_judge if n not in unjudged}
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
