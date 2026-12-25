"""The figures must let nothing pass that a person would call wrong, and say what is wrong."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.lut import validate
from image_roll.lut.colour import srgb_decode, srgb_encode, srgb_to_lab
from image_roll.lut.cube import Lut
from image_roll.lut.fit import NODES, Coverage, Evidence
from image_roll.lut.own_change import NO_CHANGE, Change
from image_roll.lut.pair import Colours, halve, reduce_picture
from image_roll.lut.pairs import Laid
from image_roll.lut.validate import (
    BADLY,
    PASS_MARK,
    PhotoReport,
    Score,
    Tally,
    Verdict,
    compare,
    compare_pair,
    limits,
)
from image_roll.lut.words import KINDS, kinds
from tests.lut.colours import film_look, lut_of
from tests.lut.scenes import Floats, adapted, develop, scene

EVERYTHING = Coverage(np.ones((NODES - 1,) * 3, dtype=np.bool_))


def strong_look(colours: NDArray[np.floating]) -> Floats:
    """A look that a person sees at a glance. The film look alone is mild: without it a photo
    is off by 2.7 and 4.9, which passes with a warning."""
    return film_look(film_look(colours))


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
    inside = np.ones(ours.shape[:2], dtype=np.bool_)
    return compare(ours, plain, plain, theirs, inside, cover)[0]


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
    assert report.chart_alone.median > 2 * report.score.median


def test_a_render_with_no_lut_fails(photo: Floats, plain: Colours) -> None:
    report = judge(plain, plain, seen(photo, strong_look, noise=0.01, seed=1))

    assert not report.passes
    assert report.score == report.chart_alone
    assert report.best_lut.passes


def test_a_lut_for_another_look_fails(ours: Colours, plain: Colours, theirs: Colours) -> None:
    assert not judge(strong_look(ours).astype(np.float32), plain, theirs).passes


def test_a_mild_look_that_is_missing_passes_with_a_warning(plain: Colours, theirs: Colours) -> None:
    """What the limits allow (docs/matching.md §5.2), so the report has to say it."""
    report = judge(plain, plain, theirs)

    assert report.passes
    assert report.look
    assert any("still see the difference" in reason for reason in report.reasons)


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
    report = judge(seen(photo, falloff=3.0), plain, theirs)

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


def test_colours_the_fit_had_not_seen_are_counted(photo: Floats, plain: Colours) -> None:
    cells = np.zeros((NODES - 1,) * 3, dtype=np.bool_)
    theirs = seen(photo, strong_look, noise=0.01, seed=1)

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


def score_of(median: float, p95: float) -> Score:
    """The score of a photo whose differences have these two figures, before any rounding."""
    return Score.of(np.repeat([median, p95], [90, 10]))


@pytest.mark.parametrize(
    ("raw", "shown"),
    [(3.0499, 3.0), (3.0549, 3.1), (6.0549, 6.1), (8.0499, 8.0), (8.0549, 8.1), (16.0549, 16.1)],
)
def test_a_score_is_rounded_once_and_that_figure_is_judged(raw: float, shown: float) -> None:
    """Rounded to 5.05 first, 5.0549 became 5.0 and passed."""
    score = score_of(raw, raw)

    assert (score.median, score.p95) == (shown, shown)
    assert Score(score.median, 0).passes is (shown <= PASS_MARK.median)
    assert Score(0, score.p95).passes is (shown <= PASS_MARK.p95)


@pytest.mark.parametrize(
    ("median", "p95", "passes"),
    [(3.0, 8.0, True), (3.04, 8.04, True), (3.06, 5, False), (1, 8.06, False)],
)
def test_the_verdict_agrees_with_the_decimal_that_is_shown(
    median: float, p95: float, passes: bool
) -> None:
    assert score_of(median, p95).passes is passes


@pytest.mark.parametrize(
    ("median", "p95", "badly"),
    [(6.0, 16.0, False), (6.04, 16.04, False), (6.06, 8, True), (1, 16.06, True), (4, 12, False)],
)
def test_a_photo_fails_badly_beyond_a_second_limit(median: float, p95: float, badly: bool) -> None:
    assert score_of(median, p95).badly is badly


def test_a_photo_that_fails_badly_says_so(plain: Colours, theirs: Colours, ours: Colours) -> None:
    assert judge(stops(ours, -1), plain, theirs).badly
    slightly = judge(stops(ours, -0.2), plain, theirs)
    assert not slightly.passes
    assert not slightly.badly


# --- the verdict on a preset ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("photos", "may_fail"), [(4, 0), (5, 1), (9, 1), (10, 2), (14, 2), (15, 3), (19, 3)]
)
def test_one_photo_in_five_may_fail_rounded_down(photos: int, may_fail: int) -> None:
    assert Tally(photos).may_fail == may_fail
    assert Tally(photos - may_fail, may_fail).verdict is Verdict.PASSES
    assert Tally(photos - may_fail - 1, may_fail + 1).verdict is Verdict.FAILS


def test_one_photo_that_fails_badly_fails_its_preset() -> None:
    assert Tally(14, 1).verdict is Verdict.PASSES
    assert Tally(14, 1, badly=True).verdict is Verdict.FAILS


def test_a_photo_that_was_not_compared_counts_as_not_passing() -> None:
    assert Tally(12, 0, uncompared=3).verdict is Verdict.PASSES
    assert Tally(11, 0, uncompared=4).verdict is Verdict.FAILS
    assert Tally(12, 2, uncompared=1).verdict is Verdict.PASSES
    assert Tally(11, 2, uncompared=2).verdict is Verdict.FAILS
    assert Tally(11, 2, uncompared=2).not_passing == 4


def test_there_is_no_verdict_while_a_photo_to_come_can_change_it() -> None:
    assert Tally(14, 0, waiting=1).verdict is None
    assert Tally(1, 3, waiting=11).verdict is None
    # Four of fifteen are too many, whatever the others do. So is one that is this bad.
    assert Tally(0, 4, waiting=11).verdict is Verdict.FAILS
    assert Tally(2, 1, waiting=12, badly=True).verdict is Verdict.FAILS


def test_a_preset_of_which_nothing_was_compared_has_no_verdict() -> None:
    """Its reason says more than "fails" would, and it can never read as a pass."""
    assert Tally().verdict is None
    assert Tally(uncompared=15).verdict is None


def test_the_limits_are_set_in_one_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever they are, every stored result names them."""
    before = limits()
    assert (before["typical"], before["worst"]) == (PASS_MARK.median, PASS_MARK.p95)
    assert before["badly"] == {"typical": BADLY.median, "worst": BADLY.p95}

    monkeypatch.setattr(validate, "BADLY", validate.Limit(4, 10))

    assert limits() != before
    assert Score(4.5, 9).badly


# --- a pair ----------------------------------------------------------------------------------


def laid(look: object, seed: int = 0) -> Laid:
    pixels = develop(scene(30), look, noise=0.004, seed=seed)  # type: ignore[arg-type]
    inside = np.ones(pixels.shape[:2], dtype=np.bool_)
    inside[:12] = inside[-12:] = False
    return Laid(pixels, inside)


def test_a_render_goes_through_the_lut_before_it_is_compared() -> None:
    render = develop(scene(30))
    export = laid(film_look)
    half = Lut((Lut.identity(17).table * 0.5).astype(np.float32))

    with_lut = compare_pair(render, NO_CHANGE, export, lut_of(33), None, EVERYTHING)
    with_chart = compare_pair(render, NO_CHANGE, export, lut_of(33), half, EVERYTHING)

    assert with_lut.report.score.median < 0.5
    assert with_lut.report.chart_alone.median > 2, "with no preset, the render as it is"
    assert with_chart.report.score == with_lut.report.score
    assert with_chart.report.chart_alone.median > 10, "with one, what its chart does alone"
    assert with_lut.report.judged == pytest.approx(0.97, abs=0.005)
    assert with_lut.off[:5].max() == 0, "nothing was judged there"


def test_a_photo_gets_its_own_change_before_the_lut() -> None:
    render = develop(scene(30))
    export = laid(lambda colours: film_look(adapted(colours, 0.4, 0.85)))

    without = compare_pair(render, NO_CHANGE, export, lut_of(33), None, EVERYTHING).report
    found = compare_pair(render, Change(0.4001, 0.85), export, lut_of(33), None, EVERYTHING).report

    assert without.score.median > 3
    assert found.score.median < 0.5
    assert found.change == Change(0.4, 0.85), "on the two decimals that are shown"
    assert without.change == NO_CHANGE
    assert found.chart_alone == without.chart_alone, "what there was before the fit"


def test_the_colours_a_fit_has_seen_are_those_after_the_change() -> None:
    """The LUT is given the changed picture, and was fitted to changed pictures."""
    render = np.full((800, 1200, 3), round(0.2 * 65535), dtype=np.uint16)
    render += np.random.default_rng(1).integers(0, 300, render.shape, dtype=np.uint16)
    brighter = Change(stops=1.0)
    evidence = Evidence(
        brighter.of(halve(reduce_picture(render).colours).reshape(-1, 3)),
        np.zeros((240_000, 3), dtype=np.float32),
        np.ones(240_000, dtype=np.float32),
        np.zeros((240_000, 3), dtype=np.int8),
        0,
        0,
    )
    seen_by_the_fit = Coverage.of([evidence])
    export = laid(lambda colours: colours)

    with_it = compare_pair(render, brighter, export, lut_of(9), None, seen_by_the_fit).report
    without = compare_pair(render, NO_CHANGE, export, lut_of(9), None, seen_by_the_fit).report

    assert (with_it.covered, without.covered) == (1, 0)


def test_the_pictures_to_show_are_the_two_that_were_compared() -> None:
    render = develop(scene(30))

    found = compare_pair(render, NO_CHANGE, laid(film_look), lut_of(33), None, EVERYTHING)

    assert found.ours.dtype == np.uint8
    assert found.ours.shape == render.shape
    np.testing.assert_allclose(found.ours / 255, film_look(render / 65535), atol=0.005)
    np.testing.assert_allclose(found.theirs / 255, film_look(render / 65535), atol=0.03)
    assert found.off.shape == found.inside.shape == (400, 600)
