"""Each photo's own change of exposure and contrast, and the rule that tells it from the tones."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

import numpy as np
import pytest

from image_roll.lut.colour import delta_e, srgb_decode, srgb_encode
from image_roll.lut.cube import Lut
from image_roll.lut.fit import Evidence
from image_roll.lut.own_change import (
    LEAST_CONTRAST,
    MOST_CONTRAST,
    MOST_STOPS,
    NO_CHANGE,
    Change,
    Lesson,
    Part,
    Places,
    Rule,
    Tones,
    _best_change,
    learn_rule,
    tones_of,
)
from image_roll.lut.pair import reduce_picture
from tests.lut.colours import film_look
from tests.lut.scenes import Floats, Pixels, adapted, develop, scene

RULE = Rule(Part(-1.5, 0.5, 0.2, -0.05), Part(1.4, 0.4, 0.1, -0.1))


def large(noise: float) -> Pixels:
    """A full-size picture: two of its pixels a side go into one of the reduced picture."""
    down, across = np.mgrid[0:2640, 0:3960] / 3960
    light = 0.1 + 0.6 * across + 0.15 * np.sin(9 * down)
    colours = light[..., None] * [1.0, 0.9, 0.8]
    colours += np.random.default_rng(3).normal(0, noise, colours.shape)
    pixels: Pixels = np.rint(np.clip(colours, 0, 1) * 65535).astype(np.uint16)
    return pixels


# --- the two figures of a render ----------------------------------------------------------------


def test_a_full_picture_and_its_reduced_form_have_the_same_figures() -> None:
    """The rule is learned on reduced pictures, and is for full ones."""
    full = large(noise=0.05)
    reduced = np.rint(reduce_picture(full).colours * 65535).astype(np.uint16)
    assert reduced.shape[1] == full.shape[1] // 2

    one, other = tones_of(full), tones_of(reduced)

    assert one.light == pytest.approx(other.light, abs=0.001)
    assert one.spread == pytest.approx(other.spread, abs=0.001)


def test_the_figures_say_how_light_a_photo_is_and_how_far_its_tones_spread() -> None:
    plain = develop(scene(1))
    darker = np.rint(srgb_encode(srgb_decode(plain / 65535) / 2) * 65535).astype(np.uint16)
    flat = develop(scene(1, low=0.4, high=0.5))

    assert tones_of(darker).light == pytest.approx(tones_of(plain).light - 1, abs=0.03)
    assert tones_of(flat).spread < tones_of(plain).spread / 2
    assert tones_of(np.zeros((80, 120, 3), dtype=np.uint16)) == Tones(-8.0, 0.0)


@pytest.mark.parametrize("size", [(1, 1), (1, 5000), (5000, 1)])
def test_a_picture_too_thin_to_average_is_read_as_it_is(size: tuple[int, int]) -> None:
    middle = np.full((*size, 3), round(0.5 * 65535), dtype=np.uint16)
    wide = np.full((80, 120, 3), round(0.5 * 65535), dtype=np.uint16)
    assert tones_of(middle).light == pytest.approx(tones_of(wide).light, abs=1e-6)


# --- a change -----------------------------------------------------------------------------------


def test_a_change_of_exposure_is_in_stops_of_light() -> None:
    colours = np.array([[0.1, 0.2, 0.3], [0.5, 0.04, 0.0]])

    brighter = Change(stops=1).of(colours)

    assert srgb_decode(brighter) == pytest.approx(2 * srgb_decode(colours), rel=1e-4)


def test_a_change_of_contrast_turns_about_a_middle_grey_and_stays_in_range() -> None:
    more = Change(contrast=1.2).of(np.array([0.0, 0.35, 0.45, 0.55, 1.0]))

    assert more == pytest.approx([0.0, 0.33, 0.45, 0.57, 1.0], abs=1e-6)


def test_what_the_exposure_puts_over_white_the_contrast_brings_back() -> None:
    """Clipped between the two steps, the lightest clouds would become one flat patch."""
    light = np.linspace(0.8, 1, 9)

    after = Change(stops=0.6, contrast=0.7).of(light)

    assert after == pytest.approx(adapted(light, 0.6, 0.7), abs=1e-6)
    assert np.diff(after).min() > 0.005


def test_no_change_leaves_every_value_of_a_picture() -> None:
    image = np.arange(65536, dtype=np.uint16).repeat(3).reshape(256, 256, 3)

    assert np.array_equal(NO_CHANGE.on_pixels(image), image)


def test_a_picture_and_colours_change_alike() -> None:
    image = develop(scene(2))
    change = Change(-0.3, 1.15)

    changed = change.on_pixels(image)

    assert (changed.dtype, changed.shape) == (image.dtype, image.shape)
    assert np.abs(changed / 65535 - change.of(image / 65535)).max() < 1e-5


def test_only_the_colours_of_the_render_change_in_what_a_pair_shows() -> None:
    colours = np.array([[0.2, 0.3, 0.4]], dtype=np.float32)
    weight, clipped = np.ones(1, dtype=np.float32), np.zeros((1, 3), dtype=np.int8)
    evidence = Evidence(colours, colours[:, ::-1], weight, clipped, 0.1, 0.2)

    changed = Change(0.5, 0.9).on_evidence(evidence)

    assert np.array_equal(changed.colours, Change(0.5, 0.9).of(colours))
    assert changed.wanted is evidence.wanted
    assert (changed.left_out_edges, changed.left_out_clipped) == (0.1, 0.2)


def test_a_change_reads_as_words() -> None:
    assert str(Change(0.2, 0.84)) == "+0.20 stops, contrast 0.84"
    assert str(Change(-0.2, 1.1)) == "-0.20 stops, contrast 1.10"
    assert str(NO_CHANGE) == "none"


# --- a rule -------------------------------------------------------------------------------------


def test_a_photo_like_the_middle_of_the_fit_is_not_changed() -> None:
    assert RULE.change_for(Tones(-1.5, 1.4)) == NO_CHANGE


def test_each_figure_adds_its_part() -> None:
    change = RULE.change_for(Tones(-1.0, 1.0))

    assert (change.stops, change.contrast) == pytest.approx((0.2 - 0.1, 1 - 0.05 + 0.1))


@pytest.mark.parametrize(
    ("tones", "change"),
    [
        (Tones(90, 1.4), Change(MOST_STOPS, LEAST_CONTRAST)),
        (Tones(-90, 1.4), Change(-MOST_STOPS, MOST_CONTRAST)),
    ],
)
def test_a_photo_unlike_all_of_the_fit_gets_a_bounded_change(tones: Tones, change: Change) -> None:
    assert RULE.change_for(tones) == change


def test_a_rule_comes_back_from_its_json_as_it_was() -> None:
    assert Rule.from_json(RULE.to_json()) == RULE


@pytest.mark.parametrize(
    "damage",
    [
        {"light": {"middle": 1, "scale": float("nan"), "stops": 0, "contrast": 0}},
        {"light": {"middle": 1, "scale": 0, "stops": 0, "contrast": 0}},
        {"light": {"middle": 1, "scale": 1, "stops": "0.1", "contrast": 0}},
        {"light": {"middle": 1, "scale": 1, "stops": 0}},
        {"dark": {"middle": 1, "scale": 1, "stops": 0, "contrast": 0}},
    ],
)
def test_a_damaged_rule_is_not_read(damage: dict[str, object]) -> None:
    with pytest.raises((ValueError, TypeError)):
        Rule.from_json({**RULE.to_json(), **damage})
    with pytest.raises((ValueError, TypeError)):
        Rule.from_json({"light": RULE.to_json()["light"]})


# --- learning one -------------------------------------------------------------------------------


def lessons(change_of: Callable[[Tones], Change], count: int = 14) -> list[Lesson]:
    """Photos of every brightness, each changed by the editor in its own way before one look."""
    generator = np.random.default_rng(5)
    found = []
    for _ in range(count):
        tones = Tones(generator.uniform(-2.5, -0.8), generator.uniform(0.5, 1.8))
        colours: Floats = generator.uniform(0.1, 0.75, (400, 3))
        change = change_of(tones)
        export = film_look(adapted(colours, change.stops, change.contrast))
        places = Places(colours.astype(np.float32), export.astype(np.float32))
        found.append(Lesson(tones, places))
    return found


def the_look(_: Sequence[Change]) -> Lut:
    return Lut(film_look(Lut.identity(33).table).astype(np.float32))


def test_a_look_that_adapts_to_each_photo_is_learned() -> None:
    def editor(tones: Tones) -> Change:
        return Change(0.4 * (tones.light + 1.65), 1 - 0.2 * (tones.spread - 1.15))

    rule = learn_rule(lessons(editor), the_look)

    # The rule is held back a little, so it goes most of the way and never beyond.
    for tones in (Tones(-2.4, 1.0), Tones(-1.0, 1.7), Tones(-1.2, 0.6)):
        found, right = rule.change_for(tones), editor(tones)
        assert 0.7 < found.stops / right.stops < 1.1
        assert found.contrast == pytest.approx(right.contrast, abs=0.05)


def test_a_look_that_does_not_adapt_gives_hardly_a_change() -> None:
    rule = learn_rule(lessons(lambda tones: NO_CHANGE), the_look)

    for tones in (Tones(-2.5, 0.5), Tones(-0.8, 1.8)):
        change = rule.change_for(tones)
        assert abs(change.stops) < 0.02
        assert abs(change.contrast - 1) < 0.01


@pytest.mark.parametrize("wanted", [(0.75, 1.0), (-0.75, 1.0), (0.0, 1.55), (0.0, 0.6)])
def test_the_search_goes_past_the_bounds_of_a_rule(wanted: tuple[float, float]) -> None:
    """One that ended at its own edge would take that edge for what the photo needs."""
    render = np.random.default_rng(2).uniform(0.25, 0.65, (400, 3)).astype(np.float32)
    export = adapted(render, *wanted).astype(np.float32)

    found = _best_change(Lut.identity(33), Places(render, export))

    assert found == pytest.approx(wanted, abs=0.06)


def test_a_photo_that_cannot_tell_does_not_steer_the_rule() -> None:
    """Fog has one grey, and no contrast changes that. Such photos count as asking for none."""
    learned = lessons(lambda tones: NO_CHANGE)
    fog = np.full((400, 3), 0.45, dtype=np.float32)
    mixed = [
        replace(each, places=Places(fog, film_look(fog).astype(np.float32)))
        if each.tones.light < -1.65
        else each
        for each in learned
    ]
    assert 3 < sum(each.places.render is fog for each in mixed) < len(mixed) - 3

    rule = learn_rule(mixed, the_look)

    for tones in (Tones(-2.5, 0.5), Tones(-0.8, 1.8)):
        assert rule.change_for(tones).contrast == pytest.approx(1, abs=0.02)


def test_figures_that_go_together_give_no_large_change_to_a_photo_where_they_do_not() -> None:
    """When all light photos are the contrasty ones, nobody can tell which figure it was."""
    generator = np.random.default_rng(8)
    spread = {each.tones.light: generator.normal(0, 0.01) for each in lessons(lambda _: NO_CHANGE)}
    chance = {light: generator.uniform(-0.15, 0.15) for light in spread}
    alike = [
        replace(each, tones=Tones(each.tones.light, 1.2 + 0.4 * each.tones.light + spread[light]))
        for each in lessons(lambda tones: Change(chance[tones.light], 1.0))
        for light in [each.tones.light]
    ]

    rule = learn_rule(alike, the_look)

    unlike = Tones(rule.light.middle, rule.spread.middle + 2 * rule.spread.scale)
    assert abs(rule.change_for(unlike).stops) < 0.2


def test_what_all_photos_need_alike_is_left_to_the_lut() -> None:
    rule = learn_rule(lessons(lambda tones: Change(0.4, 1.0)), the_look)

    middle = Tones(rule.light.middle, rule.spread.middle)
    assert rule.change_for(middle) == NO_CHANGE
    assert abs(rule.change_for(Tones(-2.5, 0.5)).stops) < 0.05


def test_the_lut_is_fitted_with_the_changes_the_rule_makes_so_far() -> None:
    given: list[list[Change]] = []

    def fit(changes: Sequence[Change]) -> Lut:
        given.append(list(changes))
        return the_look(changes)

    learned = lessons(lambda tones: Change(0.3 * (tones.light + 1.65), 1.0))
    rule = learn_rule(learned, fit)

    assert given[0] == [NO_CHANGE] * len(learned)
    for change, each in zip(given[-1], learned, strict=True):
        assert change.stops == pytest.approx(rule.change_for(each.tones).stops, abs=0.02)
    assert max(abs(change.stops) for change in given[-1]) > 0.15


def test_the_same_places_of_a_photo_are_taken_every_time() -> None:
    render = np.random.default_rng(1).random((5000, 3), dtype=np.float32)

    one, other = (Places.among(render, render[:, ::-1]) for _ in range(2))

    assert np.array_equal(one.render, other.render)
    assert np.array_equal(one.export, one.render[:, ::-1]), "a place is one in both pictures"
    assert 500 < len(np.unique(one.render, axis=0)) < 5000
    assert len(Places.among(render[:9], render[:9]).render) == 9
    assert float(delta_e(one.render, one.export).mean()) > 1
