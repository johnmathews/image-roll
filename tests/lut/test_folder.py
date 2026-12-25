"""One folder of exports: a LUT for use, and a judgement by LUTs that have not seen the photo."""

from __future__ import annotations

import weakref
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import numpy as np
import pytest

from image_roll.lut import folder as folder_module
from image_roll.lut import pairs as pairs_module
from image_roll.lut.apply import sample
from image_roll.lut.charts import PresetChart
from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut
from image_roll.lut.errors import MatchError
from image_roll.lut.exports import read_exports
from image_roll.lut.fit import Evidence, fit_lut
from image_roll.lut.folder import FolderFit, judge_folder
from image_roll.lut.groups import Group, groups_of
from image_roll.lut.matching import UNTOUCHED, Photo, find_photos
from image_roll.lut.own_change import FEWEST_SCENES, MOST_STOPS, NO_CHANGE, Tones, tones_of
from image_roll.lut.pair import Picture, reduce_picture
from image_roll.lut.pairs import Pairs
from image_roll.lut.tiff import read_rgb16
from image_roll.render.recipe import RECIPE
from tests.lut.colours import film_look
from tests.lut.scenes import Floats, Shoot, adapted, develop, scene

#: A and B are one scene. Every other photo is one of its own.
NAMES = ("A", "B", "C", "D", "E", "F")
TAKEN = ("10:00", "10:03", "11:00", "12:00", "13:00", "14:00")


def deep(colours: Any) -> Floats:
    """A preset that turns the light part of every photo greenish and dark."""
    result: Floats = np.clip(film_look(colours) * np.array([0.7, 0.95, 0.75]), 0, 1)
    return result


class Folders:
    """Six photos, exported with no preset and with one, and all that was read of them."""

    def __init__(self, root: Path) -> None:
        shoot = Shoot(root)
        for seed, (name, taken) in enumerate(zip(NAMES, TAKEN, strict=True)):
            shoot.add_raw(name, develop(scene(seed)), taken=f"2026:12:01 {taken}:00")
            for folder, look in ((UNTOUCHED, film_look), ("Deep", deep)):
                pixels = develop(scene(seed), look, shift=(1.5, -1), noise=0.004, seed=seed)
                shoot.add_export(folder, name, pixels)
        self.shoot = shoot
        self.photos = find_photos(shoot.raws, shoot.renders, RECIPE.identity)
        self.groups = groups_of(self.photos)
        (root / "kept").mkdir()
        self.pairs = Pairs(root / "kept")

    def fit(self, name: str | None, chart: PresetChart | None = None) -> FolderFit:
        folder = self.shoot.exports / (name or UNTOUCHED)
        exports = read_exports(folder, name, NAMES)
        fit = FolderFit(exports, self.groups, chart, self.pairs, nodes=17)
        fit.read()
        return fit


@pytest.fixture(scope="module")
def folders(tmp_path_factory: pytest.TempPathFactory) -> Folders:
    """Read it, never change it."""
    return Folders(tmp_path_factory.mktemp("folders"))


def by_name(folders: Folders, name: str) -> Photo:
    return next(photo for photo in folders.photos if photo.name == name)


def without(groups: Sequence[Group], name: str) -> list[Group]:
    return [group for group in groups if name not in {photo.name for photo in group.photos}]


def test_every_photo_is_judged_and_a_look_is_found_again(folders: Folders) -> None:
    judged = {photo.name: found.report for photo, found in folders.fit(None).judge()}

    assert sorted(judged) == sorted(NAMES)
    for name, report in judged.items():
        assert report.passes, name
        assert report.score.median < 0.6
        assert report.chart_alone.median > 2, "there was something to find"
        assert (report.name, report.sha256) == (name, by_name(folders, name).render.sha256)


def test_no_photo_is_judged_by_a_fit_that_saw_it_or_its_scene(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    fit = folders.fit(None)
    size = {
        len(
            folders.pairs.evidence(p, folders.shoot.exports / UNTOUCHED / f"{p.name}.tif").colours
        ): p.name
        for p in folders.photos
    }
    assert len(size) == len(NAMES), "each photo is known by how much it shows"
    seen: list[set[str]] = []
    real = fit_lut

    def watched(evidence: Sequence[Evidence], **options: Any) -> Lut:
        seen.append({size[len(each.colours)] for each in evidence})
        return real(evidence, **options)

    monkeypatch.setattr(folder_module, "fit_lut", watched)

    judged = [(photo.name, seen[-1]) for photo, _ in fit.judge()]

    assert len(seen) == 5
    for name, fitted in judged:
        scene_of = {"A", "B"} if name in "AB" else {name}
        assert fitted.isdisjoint(scene_of)
        assert len(fitted) >= 4


def test_a_fit_refuses_to_judge_a_photo_it_saw_or_one_of_its_scene(folders: Folders) -> None:
    fit = folders.fit(None)
    whole = fit._fitted(folders.groups)
    with pytest.raises(MatchError, match="C cannot be judged by a LUT that was fitted to"):
        fit.compare(by_name(folders, "C"), whole)

    # B alone in the fit: A shows the same scene.
    only_b = [Group(((by_name(folders, "B"),),)), *without(folders.groups, "A")]
    with pytest.raises(MatchError, match=r"A cannot be judged .* fitted to B"):
        fit.compare(by_name(folders, "A"), fit._fitted(only_b))


def test_the_lut_for_use_is_fitted_to_every_photo(folders: Folders) -> None:
    chart = PresetChart(Lut.identity(17), ("Something to know.",))

    kept = folders.fit("Deep", chart).kept()

    assert sorted(each.name for group in kept.groups for each in group) == sorted(NAMES)
    assert len(kept.groups) == 5
    assert (kept.preset, kept.left_out) == ("Deep", ())
    assert kept.remarks == ("Something to know.",)
    colours = (develop(scene(20)) / 65535).astype(np.float32).reshape(-1, 3)[::50]
    covered = kept.coverage.covers(colours)
    off = delta_e(sample(kept.lut, colours), deep(colours))
    assert covered.mean() > 0.95
    assert np.median(off[covered]) < 0.4


def test_a_colour_that_no_photo_shows_follows_the_chart(folders: Folders) -> None:
    """The photos lie between 0.15 and 0.8. With no chart, a colour far off stays as it is."""
    chart = PresetChart(Lut(deep(Lut.identity(33).table).astype(np.float32)), ())
    far = np.array([[1, 0, 0], [0, 0, 1], [1, 1, 0], [0, 1, 1]], dtype=np.float32)

    with_chart = folders.fit("Deep", chart).kept().lut
    with_none = folders.fit("Deep").kept().lut

    assert float(delta_e(sample(with_chart, far), deep(far)).max()) < 3
    assert float(delta_e(sample(with_none, far), deep(far)).mean()) > 6
    assert np.abs(sample(with_none, far) - far).max() < 0.15


def test_the_photos_put_right_what_the_chart_has_wrong(folders: Folders) -> None:
    """As with a preset that treats a photo's shadows in another way than the chart's."""
    wrong = PresetChart(Lut(np.clip(Lut.identity(33).table * 0.8, 0, 1).astype(np.float32)), ())

    judged = [found.report for _, found in folders.fit("Deep", wrong).judge()]

    assert all(report.passes for report in judged)
    assert all(not report.chart_alone.passes for report in judged)


def test_photos_that_were_judged_already_cost_no_fit(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    fits = Mock(side_effect=fit_lut)
    monkeypatch.setattr(folder_module, "fit_lut", fits)

    judged = [photo.name for photo, _ in folders.fit(None).judge(done=set(NAMES) - {"D"})]

    assert judged == ["D"]
    assert fits.call_count == 1


def test_an_export_that_cannot_be_used_is_named_and_leaves_too_few_scenes(tmp_path: Path) -> None:
    folders = Folders(tmp_path)
    wrong = develop(scene(99), film_look)
    folders.shoot.add_export(UNTOUCHED, "A", wrong)

    fit = folders.fit(None)

    assert set(fit.refused) == {"A"}
    assert fit.kept().left_out == ("A",)
    assert "A" not in {photo.name for photo, _ in fit.judge()}

    # B still shows the scene of A. Without C there are four scenes, and one group has none.
    (folders.shoot.exports / UNTOUCHED / "C.tif").unlink()
    with pytest.raises(MatchError, match="show 4 scenes, and at least 5 are needed"):
        folders.fit(None)


def test_a_fit_that_breaks_off_leaves_no_verdict(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fit for use comes last. Without it there is no LUT that a verdict could be on."""
    fits = Mock(side_effect=[Lut.identity(2)] * 5 + [MatchError("No fit.", hint="Look.")])
    monkeypatch.setattr(folder_module, "fit_lut", fits)
    exports = read_exports(folders.shoot.exports / UNTOUCHED, None, NAMES)

    report, kept = judge_folder(
        exports, folders.groups, Mock(), folders.pairs, say=lambda text: None, nodes=17
    )

    assert (kept, report.verdict, report.photos) == (None, None, ())
    assert {each.name: each.reason for each in report.unjudged} == dict.fromkeys(
        NAMES, "No fit. Look."
    )


def test_a_refused_photo_leaves_its_reason_and_none_of_its_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error that is kept keeps its traceback, and so all that the call held: 150 MB a photo."""
    folders = Folders(tmp_path)
    folders.shoot.add_export(UNTOUCHED, "A", develop(scene(99), film_look))
    read: list[weakref.ref[Any]] = []

    def watched(path: Path) -> Any:
        pixels = read_rgb16(path)
        read.append(weakref.ref(pixels))
        return pixels

    def reduced_and_watched(*parts: Any, **options: Any) -> Picture:
        picture = reduce_picture(*parts, **options)
        read.append(weakref.ref(picture.colours))
        return picture

    monkeypatch.setattr(pairs_module, "read_rgb16", watched)
    monkeypatch.setattr(pairs_module, "reduce_picture", reduced_and_watched)

    fit = folders.fit(None)

    assert "do not show the same photo" in fit.refused["A"].message
    assert fit.refused["A"].hint
    assert len(read) == 4 * len(NAMES), "a render and an export of each, at full size and reduced"
    held = sum(each() is not None for each in read)
    assert held == 0, f"{held} pictures are still in memory"


# --- each photo's own change --------------------------------------------------------------------

#: Ten scenes, from dark to light and from flat to full of contrast: the least and the most of
#: each, before its detail. So every fit has eight.
TONES = {
    "K0": (0.05, 0.45),
    "K1": (0.30, 0.90),
    "K2": (0.15, 0.55),
    "K3": (0.08, 0.92),
    "K4": (0.35, 0.65),
    "K5": (0.10, 0.75),
    "K6": (0.45, 0.85),
    "K7": (0.05, 0.60),
    "K8": (0.20, 0.80),
    "K9": (0.12, 0.40),
}


def own(tones: Tones) -> tuple[float, float]:
    """What the made-up editor does to one photo more than to another."""
    return 0.3 * (tones.light + 2.0), 1 - 0.15 * (tones.spread - 0.9)


class Adapting:
    """The ten photos, by an editor that adapts to each, by one that does not, and by one that
    adapts the other way to the photos of one group."""

    def __init__(self, root: Path) -> None:
        shoot = Shoot(root)
        self.own: dict[str, tuple[float, float]] = {}
        drawn = {n: scene(30 + i, low=a, high=b) for i, (n, (a, b)) in enumerate(TONES.items())}
        for name, photo in drawn.items():
            render = develop(photo)
            shoot.add_raw(name, render)
            self.own[name] = own(tones_of(render))
            shoot.add_export("Alike", name, develop(photo, film_look, shift=(1.5, -1)))
        self.photos = find_photos(shoot.raws, shoot.renders, RECIPE.identity)
        self.groups = groups_of(self.photos)
        self.judged = tuple(photo.name for photo in self.groups[0].photos)
        for name, photo in drawn.items():
            stops, contrast = self.own[name]
            self._export(shoot, "Adapts", name, photo, stops, contrast)
            way = -1 if name in self.judged else 1
            self._export(shoot, "Odd group", name, photo, way * stops, 1 + way * (contrast - 1))
            if name not in self.judged:
                self._export(shoot, "No group", name, photo, stops, contrast)
        self.shoot = shoot
        (root / "kept").mkdir()
        self.pairs = Pairs(root / "kept")

    def _export(
        self, shoot: Shoot, folder: str, name: str, photo: Floats, stops: float, contrast: float
    ) -> None:
        def look(colours: Any) -> Floats:
            return np.asarray(film_look(adapted(colours, stops, contrast)), dtype=np.float64)

        shoot.add_export(folder, name, develop(photo, look, shift=(1.5, -1)))

    def fit(self, name: str) -> FolderFit:
        exports = read_exports(self.shoot.exports / name, name, list(TONES))
        fit = FolderFit(exports, self.groups, None, self.pairs, nodes=9)
        fit.read()
        return fit


@pytest.fixture(scope="module")
def adapting(tmp_path_factory: pytest.TempPathFactory) -> Adapting:
    """Read it, never change it."""
    return Adapting(tmp_path_factory.mktemp("adapting"))


def test_an_editor_that_adapts_to_each_photo_is_followed_on_photos_not_seen(
    adapting: Adapting,
) -> None:
    judged = {photo.name: found.report for photo, found in adapting.fit("Adapts").judge()}

    assert sorted(judged) == sorted(TONES)
    middle = float(np.mean([stops for stops, _ in adapting.own.values()]))
    asked = [abs(stops - middle) for stops, _ in adapting.own.values()]
    assert 0.3 < max(asked) < MOST_STOPS, "as far apart as real presets were"
    scores = {name: report.score.median for name, report in judged.items()}
    assert max(scores.values()) < 1.5, scores
    for name, report in judged.items():
        # The rule is held back a little, and the LUT itself makes dark colours darker where the
        # dark photos were made so. The two share the work.
        if abs(wanted := adapting.own[name][0] - middle) > 0.15:
            assert 0.33 < report.change.stops / wanted < 1.1, name


def test_an_editor_that_does_the_same_to_every_photo_leaves_hardly_a_change(
    adapting: Adapting,
) -> None:
    judged = [found.report for _, found in adapting.fit("Alike").judge()]

    assert all(abs(report.change.stops) <= 0.05 for report in judged)
    assert all(abs(report.change.contrast - 1) <= 0.03 for report in judged)
    assert all(report.score.median < 1 for report in judged)


def test_nothing_of_the_judged_group_reaches_its_change(adapting: Adapting) -> None:
    """Its exports ask for the opposite here, and it gets the change of a rule from the others."""
    rule = adapting.fit("No group").kept().rule
    assert rule is not None

    judged = {photo.name: found.report for photo, found in adapting.fit("Odd group").judge()}

    assert len(adapting.judged) >= 2
    for name in adapting.judged:
        photo = next(photo for photo in adapting.photos if photo.name == name)
        assert judged[name].change == rule.change_for(adapting.pairs.tones(photo)).shown
    # The other groups' fits do hold the odd exports, and so come to other changes.
    plain = {photo.name: found.report for photo, found in adapting.fit("Adapts").judge()}
    others = set(TONES) - set(adapting.judged)
    assert any(judged[name].change != plain[name].change for name in others)
    assert all(judged[name].change == plain[name].change for name in adapting.judged)


def test_the_rule_for_use_is_learned_from_every_photo(adapting: Adapting) -> None:
    kept = adapting.fit("Adapts").kept()

    assert kept.rule is not None
    tones = [adapting.pairs.tones(photo) for photo in adapting.photos]
    assert kept.rule.light.middle == pytest.approx(np.mean([each.light for each in tones]))
    assert kept.rule.spread.middle == pytest.approx(np.mean([each.spread for each in tones]))


def test_too_few_scenes_give_no_rule(folders: Folders) -> None:
    """Six photos of five scenes: a rule of six numbers would be guessed, so there is none."""
    fit = folders.fit(None)

    assert fit.kept().rule is None
    assert {found.report.change for _, found in fit.judge()} == {NO_CHANGE}


def test_a_rule_needs_enough_scenes_in_every_fit(adapting: Adapting, tmp_path: Path) -> None:
    """The LUT for use has the most scenes. A rule in it alone would be judged on no photo."""
    names = list(TONES)[:7]
    exports = read_exports(adapting.shoot.exports / "Adapts", "Adapts", names)
    exports.exports = {name: exports.exports[name] for name in names}
    photos = [photo for photo in adapting.photos if photo.name in names]
    fit = FolderFit(exports, groups_of(photos), None, adapting.pairs, nodes=9)
    fit.read()

    assert len(photos) >= FEWEST_SCENES
    assert fit.kept().rule is None
