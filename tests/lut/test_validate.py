"""The report must let nothing pass that a person would call wrong, and must say what is wrong."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from image_roll.lut.colour import srgb_decode, srgb_encode, srgb_to_lab
from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.errors import MatchError
from image_roll.lut.fit import NODES, Coverage
from image_roll.lut.matching import (
    UNTOUCHED,
    Camera,
    MatchingLut,
    Seen,
    find_photos,
)
from image_roll.lut.pair import Colours, halve, reduce_picture
from image_roll.lut.validate import PASS_MARK, PhotoReport, Report, Score, compare, make_report
from image_roll.lut.words import KINDS, kinds
from image_roll.render.recipe import RECIPE
from tests.lut.colours import film_look, lut_of
from tests.lut.scenes import Floats, Shoot, develop, scene

EVERYTHING = Coverage(np.ones((NODES - 1,) * 3, dtype=np.bool_))


def seen(photo: Floats, look: object = None, **changes: float) -> Colours:
    pixels = develop(photo, film_look if look is None else look, **changes)  # type: ignore[arg-type]
    return halve(reduce_picture(pixels).colours)


@pytest.fixture(scope="module")
def photo() -> Floats:
    return scene(30)


@pytest.fixture(scope="module")
def plain(photo: Floats) -> Colours:
    return seen(photo, lambda colours: colours)


@pytest.fixture(scope="module")
def theirs(photo: Floats) -> Colours:
    return seen(photo, noise=0.01, seed=1)


@pytest.fixture(scope="module")
def ours(photo: Floats) -> Colours:
    """A good match: the same look, with noise of its own."""
    return seen(photo, noise=0.01, seed=2)


def judge(
    ours: Colours, plain: Colours, theirs: Colours, cover: Coverage = EVERYTHING
) -> PhotoReport:
    return compare(ours, plain, plain, theirs, np.ones(ours.shape[:2], dtype=np.bool_), cover)


def stops(colours: Colours, change: float | Colours) -> Colours:
    return np.clip(srgb_encode(srgb_decode(colours) * 2.0**change), 0, 1).astype(np.float32)


# --- what must fail ------------------------------------------------------------------------


def test_a_good_match_passes_and_the_gain_shows(
    ours: Colours, plain: Colours, theirs: Colours
) -> None:
    report = judge(ours, plain, theirs)

    assert report.passes
    assert not report.look
    assert report.reasons == ()
    assert report.without_matching.median > 2 * report.score.median


def test_the_matching_lut_left_out_fails(plain: Colours, theirs: Colours) -> None:
    report = judge(plain, plain, theirs)

    assert not report.passes
    assert report.score == report.without_matching
    assert report.best_lut.passes


def test_a_lut_for_another_look_fails(ours: Colours, plain: Colours, theirs: Colours) -> None:
    assert not judge(film_look(ours).astype(np.float32), plain, theirs).passes


def test_a_picture_that_is_darker_by_a_third_of_a_stop_fails_and_is_called_darker(
    ours: Colours, plain: Colours, theirs: Colours
) -> None:
    report = judge(stops(ours, -0.3), plain, theirs)

    assert not report.passes
    assert "darker" in report.kinds[0].direction
    assert any("darker" in reason for reason in report.reasons)


def test_one_kind_of_colour_wrong_on_a_tenth_of_the_photo_fails_and_is_named(
    ours: Colours, plain: Colours, theirs: Colours
) -> None:
    kind = kinds(srgb_to_lab(theirs))
    shares = [(abs(float((kind == place).mean()) - 0.1), place) for place in range(3, len(KINDS))]
    _, place = min(shares)
    wrong = np.where((kind == place)[..., None], ours[..., [2, 0, 1]], ours)
    assert 0.05 < float((kind == place).mean()) < 0.2

    report = judge(wrong, plain, theirs)

    assert not report.passes
    assert report.kinds[0].name == KINDS[place]
    assert report.score.median <= PASS_MARK.median


def test_dark_corners_fail_and_no_lut_is_blamed_for_them(
    photo: Floats, plain: Colours, theirs: Colours
) -> None:
    report = judge(seen(photo, falloff=2.5), plain, theirs)

    assert not report.passes
    assert not report.best_lut.passes
    assert report.worst_spot.across < 0.15 or report.worst_spot.across > 0.85
    assert report.worst_spot.down < 0.15 or report.worst_spot.down > 0.85
    assert any("No LUT could make this photo pass" in reason for reason in report.reasons)


def test_a_small_place_that_is_plainly_wrong_passes_with_a_warning_and_its_position(
    ours: Colours, plain: Colours, theirs: Colours
) -> None:
    """The size of a face. The pass mark does not see it, so the report has to say it."""
    height, width = ours.shape[:2]
    wrong = ours.copy()
    place = np.s_[height // 2 : height // 2 + 80, width // 4 : width // 4 + 80]
    wrong[place] = stops(ours[place], -1.2)

    report = judge(wrong, plain, theirs)

    assert report.passes
    assert report.look
    assert report.worst_spot.mean > 5
    assert report.worst_spot.across == pytest.approx((width // 4 + 40) / width, abs=0.07)
    assert report.worst_spot.down == pytest.approx((height // 2 + 40) / height, abs=0.1)
    assert any("still see the difference" in reason for reason in report.reasons)


def test_noise_alone_is_told_from_a_wrong_colour(
    ours: Colours, plain: Colours, theirs: Colours
) -> None:
    noise = np.random.default_rng(3).normal(0, 0.05, ours.shape).astype(np.float32)

    report = judge(np.clip(ours + noise, 0, 1), plain, theirs)

    assert not report.passes
    assert report.broad.passes
    assert any("noise or fine detail" in reason for reason in report.reasons)


def test_colours_the_fit_had_not_seen_are_counted(plain: Colours, theirs: Colours) -> None:
    cells = np.zeros((NODES - 1,) * 3, dtype=np.bool_)

    report = judge(plain, plain, theirs, Coverage(cells))

    assert report.covered == 0
    assert any("the colours of 100%" in reason for reason in report.reasons)
    assert any("more photos with them would help" in reason for reason in report.reasons)


def test_nothing_inside_the_frame_is_left_out(
    ours: Colours, plain: Colours, theirs: Colours
) -> None:
    """Not at edges, and not where a picture is clipped."""
    spoiled = theirs.copy()
    spoiled[:, ::10] = 1.0

    report = judge(ours, plain, spoiled)

    assert not report.passes
    assert report.score.p95 > 15


@pytest.mark.parametrize(
    ("median", "p95", "passes"),
    [(2.0, 5.0, True), (2.04, 5.04, True), (2.06, 1, False), (1, 5.06, False)],
)
def test_the_verdict_agrees_with_the_decimal_that_is_shown(
    median: float, p95: float, passes: bool
) -> None:
    assert Score(median, p95).passes is passes


# --- a folder of exports -------------------------------------------------------------------


def look_of(size: int = 33) -> MatchingLut:
    return MatchingLut(
        lut_of(size), Camera("ACME", "One"), RECIPE.identity, "5.8.0", (), (), EVERYTHING
    )


class Judged:
    """Three photos, of which one was in the fit, and presets on two of them."""

    def __init__(self, root: Path) -> None:
        self.shoot, self.presets = Shoot(root), root / "luts"
        self.presets.mkdir()
        self.scenes = {name: scene(40 + place) for place, name in enumerate(("P1", "P2", "P3"))}
        self.shas = {
            name: self.shoot.add_raw(name, develop(photo)) for name, photo in self.scenes.items()
        }
        for name in self.scenes:
            self.export(UNTOUCHED, name)
        self.match = MatchingLut(
            lut_of(33),
            Camera("ACME", "One"),
            RECIPE.identity,
            "5.8.0",
            (Seen("P3", self.shas["P3"], None),),
            (Seen("P1", self.shas["P1"], None), Seen("P2", self.shas["P2"], None)),
            EVERYTHING,
        )

    def export(self, folder: str, name: str, *, warm: bool = False, **changes: float) -> None:
        def look(colours: Floats) -> Floats:
            result = film_look(colours)
            return np.clip(result * np.array([1.1, 1.0, 0.85]), 0, 1) if warm else result

        pixels = develop(self.scenes[name], look, **changes)  # type: ignore[arg-type]
        self.shoot.add_export(folder, name, pixels)

    def preset(self, name: str, red: float, blue: float) -> None:
        table = Lut.identity(17).table * np.array([red, 1.0, blue], dtype=np.float32)
        write_cube(self.presets / f"{name}.cube", Lut(table))

    def report(self) -> Report:
        photos = find_photos(self.shoot.raws, self.shoot.renders, RECIPE.identity)
        return make_report(self.match, photos, self.shoot.exports, self.presets)


@pytest.fixture
def judged(tmp_path: Path) -> Judged:
    return Judged(tmp_path)


def test_a_preset_is_judged_on_the_photos_held_out_and_the_matching_lut_beside_it(
    judged: Judged,
) -> None:
    for name in ("P1", "P2"):
        judged.export("Warm", name, warm=True)
        judged.export("Cold", name)
    judged.preset("Warm", 1.1, 0.85)
    judged.preset("Cold", 0.85, 1.1)

    alone, cold, warm = judged.report().presets

    assert (alone.preset, alone.verdict) == (None, "passes")
    assert [photo.name for photo in alone.photos] == ["P1", "P2"]
    assert (warm.preset, warm.verdict) == ("Warm", "passes")
    assert warm.photos[0].without_matching.median > warm.photos[0].score.median
    assert (cold.preset, cold.verdict) == ("Cold", "fails")
    assert any("the preset's own LUT" in reason for reason in cold.reasons)


def test_a_photo_of_the_fit_proves_nothing_and_is_not_judged(judged: Judged) -> None:
    judged.preset("Warm", 1.1, 0.85)
    for name in ("P1", "P3"):
        judged.export("Warm", name, warm=True)

    _, warm = judged.report().presets

    assert [photo.name for photo in warm.photos] == ["P1"]
    assert warm.verdict == "undecided"
    assert any("P3 was in the fit" in reason for reason in warm.reasons)


def test_an_export_that_cannot_be_compared_leaves_the_verdict_open(judged: Judged) -> None:
    judged.scenes["P1"] = scene(99)
    judged.export(UNTOUCHED, "P1")

    (alone,) = judged.report().presets

    assert alone.verdict == "undecided"
    assert [photo.name for photo in alone.photos] == ["P2"]
    assert any("do not show the same photo" in reason for reason in alone.reasons)


def test_a_photo_held_out_that_is_gone_leaves_the_verdict_open(judged: Judged) -> None:
    (judged.shoot.raws / "P1.RAF").unlink()
    (judged.shoot.exports / UNTOUCHED / "P2.tif").unlink()

    (alone,) = judged.report().presets

    assert alone.verdict == "undecided"
    assert any("P1 was held out" in reason for reason in alone.reasons)
    assert any("P2 has no export" in reason for reason in alone.reasons)


def test_presets_without_a_lut_or_an_export_are_named(judged: Judged) -> None:
    judged.export("Lost", "P1")
    (judged.shoot.exports / "Empty").mkdir()

    report = judged.report()

    assert [preset.preset for preset in report.presets] == [None]
    assert any(problem.startswith("Lost: ") for problem in report.problems)
    assert any(problem.startswith("Empty: ") for problem in report.problems)
    photos = find_photos(judged.shoot.raws, judged.shoot.renders, RECIPE.identity)
    without = make_report(judged.match, photos, judged.shoot.exports)
    assert any("no folder with the presets' LUTs" in problem for problem in without.problems)


def test_a_lut_of_another_camera_or_with_nothing_held_out_is_refused(judged: Judged) -> None:
    photos = find_photos(judged.shoot.raws, judged.shoot.renders, RECIPE.identity)

    with pytest.raises(MatchError, match="held out"):
        make_report(look_of(), photos, judged.shoot.exports)
    judged.shoot.add_raw("P4", develop(scene(1)), model="Two")
    with pytest.raises(MatchError, match="this matching LUT is for a"):
        judged.report()
