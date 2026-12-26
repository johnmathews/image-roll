"""The whole way from a render to a finished picture."""

from __future__ import annotations

import tracemalloc
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.catalogue.edit import NO_EDIT, Edit
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.edit.finish import contrast_factor, edited, finished, look_with
from image_roll.edit.tones import Ends, ends_of, look_table
from image_roll.lut.apply import apply_lut
from image_roll.lut.cube import Lut
from image_roll.lut.own_change import MOST_STOPS, Change, Part, Rule, Tones, tones_of
from image_roll.lut.pair import fine_step
from tests.lut.colours import lut_of
from tests.lut.scenes import develop, scene

type Pixels = NDArray[np.uint16]

LOOK = Look(20, 35, -25, 10, 240, ((72, 74), (180, 190)), 40, 15)


def always(stops: float, contrast: float) -> Rule:
    """A rule that gives every photo this change. Its two figures count for next to nothing."""
    tones = tones_of(develop(scene(1)))
    light = Part(tones.light - 1, 1.0, stops, contrast - 1)
    return Rule(light, Part(0.0, 1.0, 0.0, 0.0))


def ramp(step: int = 1) -> Pixels:
    """Every value of 16 bits, or one in so many, as greys."""
    values = np.arange(0, 65536, step, dtype=np.uint16)
    return np.repeat(values[None, :, None], 3, axis=2)


def test_with_nothing_asked_the_picture_comes_back_as_a_new_one() -> None:
    render = develop(scene(1))
    result = finished(render)

    assert np.array_equal(result, render)
    assert not np.shares_memory(result, render)


def test_the_steps_come_in_their_order_and_the_look_starts_from_the_finished_picture() -> None:
    render, lut = develop(scene(1)), lut_of(17)
    rule = Rule(Part(-1.5, 0.5, 0.2, -0.05), Part(1.4, 0.4, 0.1, -0.1))
    own = rule.change_for(tones_of(render))
    assert own.stops != 0

    through_lut = apply_lut(own.on_pixels(render), lut)
    wanted = look_table(LOOK, ends_of(through_lut))[through_lut]

    assert np.array_equal(finished(render, rule=rule, lut=lut, look=LOOK), wanted)


def test_a_person_adds_stops_to_the_rule_and_multiplies_its_contrast() -> None:
    render = develop(scene(1))
    wanted = Change(0.2 + 0.7, 1.2 * 0.9).on_pixels(render)

    ours = finished(render, rule=always(0.2, 1.2), stops=0.7, contrast=0.9)

    assert np.abs(ours.astype(np.int64) - wanted).max() <= 1


def test_a_person_can_go_past_the_bounds_of_the_rule() -> None:
    render = develop(scene(1))
    ours = finished(render, rule=always(MOST_STOPS, 1.0), stops=1.0)
    assert np.abs(ours.astype(np.int64) - Change(1.6).on_pixels(render)).max() <= 1


def test_a_person_can_take_back_what_the_rule_did_with_no_tone_lost() -> None:
    """Made one after the other, what the rule puts over white would come back as one tone."""
    render = develop(scene(1))
    render[:4] = np.linspace(50_000, 65_535, render[:4].size).reshape(render[:4].shape)
    rule = always(0.6, 1.0)
    own = rule.change_for(tones_of(render))
    assert own.stops > 0.4

    back = finished(render, rule=rule, stops=-own.stops)

    assert np.array_equal(back, render)
    in_a_row = Change(-own.stops).on_pixels(own.on_pixels(render))
    assert np.abs(in_a_row.astype(np.int64) - render).max() > 5_000


def test_a_reduced_picture_can_go_by_the_tones_of_the_full_one() -> None:
    render = develop(scene(1))
    rule, full = Rule(Part(0, 1, 0.1, 0), Part(0, 1, 0, 0.1)), Tones(-3.0, 1.5)

    ours = finished(render, rule=rule, tones=full)

    own = rule.change_for(full)
    assert np.array_equal(ours, finished(render, stops=own.stops, contrast=own.contrast))
    assert not np.array_equal(ours, finished(render, rule=rule))


# --- an edit ------------------------------------------------------------------------------------


def test_an_edit_goes_by_the_same_steps() -> None:
    render, lut, rule = develop(scene(1)), lut_of(17), always(0.1, 1.1)
    edit = Edit(exposure=-7, contrast=50, darkest=5, points=((90, 120),))

    ours = edited(render, edit, look=LOOK, rule=rule, lut=lut)

    curve = (5, None, ((90, 120),))
    wanted = finished(
        render, rule=rule, stops=-0.7, contrast=2**0.5, lut=lut, look=LOOK, curve=curve
    )
    assert np.array_equal(ours, wanted)
    assert not np.array_equal(ours, finished(render, rule=rule, lut=lut, look=LOOK))


def test_an_edit_with_a_preset_is_refused_without_what_makes_the_preset() -> None:
    """The finished photo comes from here, and it would come out without its preset."""
    render, edit, lut = develop(scene(1)), Edit(preset="Warm evening"), lut_of(17)
    with pytest.raises(ValueError, match="'Warm evening' came without its LUT and its look"):
        edited(render, edit)
    with pytest.raises(ValueError, match=r"came without its LUT$"):
        edited(render, edit, look=LOOK)
    with pytest.raises(ValueError, match=r"came without its look$"):
        edited(render, edit, lut=lut)
    assert np.array_equal(edited(render, edit, look=NO_LOOK, lut=lut), finished(render, lut=lut))


def test_contrast_goes_from_a_half_to_twice() -> None:
    assert [contrast_factor(each) for each in (-100, 0, 100)] == [0.5, 1.0, 2.0]


def test_the_photo_adds_to_the_sliders_and_takes_the_place_of_the_points() -> None:
    assert look_with(LOOK, NO_EDIT) == LOOK

    ours = look_with(LOOK, Edit(shadows=90, highlights=-10, black_point=0, white_point=70))
    assert ours == replace(LOOK, shadows=100, highlights=-35, black_point=0, white_point=70)
    assert look_with(LOOK, Edit(highlights=-90)).highlights == -100
    # The photo's own curve comes on top, and does not take the place of the preset's.
    assert look_with(LOOK, Edit(darkest=1, lightest=2, points=((3, 2),))) == LOOK


# --- the ends -----------------------------------------------------------------------------------


def test_the_ends_that_the_screen_had_go_before_those_of_the_picture() -> None:
    render = develop(scene(1))
    look, shown = Look(black_point=100), Ends(60, 220)
    assert ends_of(render) != shown

    assert np.array_equal(finished(render, look=look, ends=shown), look_table(look, shown)[render])


@pytest.mark.parametrize("size", [(1, 1), (1, 700), (700, 1), (2, 3), (1, 5000), (61, 40)])
def test_a_picture_of_any_size_is_finished(size: tuple[int, int]) -> None:
    render = np.random.default_rng(2).integers(0, 65536, (*size, 3), dtype=np.uint16)
    result = finished(render, rule=always(0.1, 1.1), stops=0.2, lut=lut_of(9), look=LOOK)
    assert result.shape == render.shape
    assert result.dtype == np.uint16


def test_a_grey_card_stays_one_tone_and_one_with_both_points_all_the_way_stays_as_it_is() -> None:
    card = np.full((30, 40, 3), 118 * 257, dtype=np.uint16)

    assert len(np.unique(finished(card, stops=0.3, look=LOOK))) == 1
    kept = finished(card, look=Look(black_point=100, white_point=100))
    assert np.abs(kept.astype(np.int64) - card).max() <= 4


def test_strips_give_what_the_whole_picture_gives() -> None:
    render = np.random.default_rng(5).integers(0, 65536, (83, 47, 3), dtype=np.uint16)
    asked: dict[str, Any] = {
        "rule": always(0.2, 1.1),
        "stops": 0.3,
        "contrast": 1.1,
        "lut": lut_of(17),
        "look": LOOK,
    }
    whole = finished(render, **asked, strip_pixels=render.size)
    for pixels in (1, 47 * 10, 1000):
        assert np.array_equal(finished(render, **asked, strip_pixels=pixels), whole)


def test_the_picture_handed_in_is_left_alone() -> None:
    render = develop(scene(1))
    before = render.copy()
    render.setflags(write=False)

    finished(render, rule=always(0.2, 1.1), stops=0.3, lut=lut_of(9), look=LOOK)

    assert np.array_equal(render, before)


def test_values_between_two_of_the_256_tones_stay_apart() -> None:
    result = finished(ramp(), stops=0.1, contrast=1.05, lut=Lut.identity(33), look=Look(shadows=20))
    assert len(np.unique(result)) > 50_000


@pytest.mark.parametrize(
    "render",
    [
        np.zeros((4, 4, 3), dtype=np.uint8),
        np.zeros((4, 4, 4), dtype=np.uint16),
        np.zeros((4, 4), dtype=np.uint16),
        np.zeros((4, 0, 3), dtype=np.uint16),
    ],
)
def test_a_render_that_is_not_16_bit_rgb_or_is_empty_is_refused(render: Pixels) -> None:
    with pytest.raises(ValueError, match="16-bit RGB"):
        finished(render)


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        ({"stops": float("nan")}, "exposure of nan stops"),
        ({"stops": 21.0}, "exposure of 21"),
        ({"stops": -21.0}, "exposure of -21"),
        ({"contrast": 0.0}, "contrast of 0"),
        ({"contrast": -1.0}, "contrast of -1"),
        ({"contrast": float("inf")}, "contrast of inf"),
    ],
)
def test_an_exposure_or_contrast_that_makes_no_picture_is_refused(
    asked: dict[str, float], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        finished(ramp(257), **asked)  # type: ignore[arg-type]


@pytest.mark.parametrize("rule", [None, always(0.2, 1.1)], ids=["no rule", "a rule"])
def test_the_working_memory_does_not_grow_with_the_picture(rule: Rule | None) -> None:
    def extra(height: int) -> int:
        render = np.zeros((height, 1000, 3), dtype=np.uint16)
        return peak_of(render, rule) - render.nbytes

    small, large = extra(1000), extra(6000)

    assert large < 100 * 2**20
    assert large < small * 1.2


def test_the_figures_of_a_rule_take_so_much_for_each_pixel_they_are_read_from() -> None:
    """A long side under 3,840 is not reduced, so this picture takes more than one of 40 MP.

    The figures are read from its half, a quarter of the pixels. Each of those is held once in
    single precision and four times in double: 12 + 4 x 24 = 108 bytes, so 27 for each pixel here.
    The limit leaves 3 for what does not grow.
    """
    render = np.zeros((2000, 3837, 3), dtype=np.uint16)
    assert fine_step((3837, 2000)) == 1

    assert peak_of(render, always(0.2, 1.1)) < 30 * 2000 * 3837


def peak_of(render: Pixels, rule: Rule | None) -> int:
    """The most memory held at once on the way, the result included and the render not."""
    lut = lut_of(17)
    tracemalloc.start()
    try:
        finished(render, rule=rule, stops=0.1, lut=lut, look=LOOK)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
