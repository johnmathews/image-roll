"""What a look does to the tones: the browser's formula, for pictures of 16 bits a channel."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.edit.tones import Ends, changes, ends_of, look_table, looked

CASES: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "look-cases.json").read_text()
)
#: The file has six places, so a value is up to half of the last one off. The rest is the last bit
#: of the arithmetic. The four places of the sliders' table are in both formulas alike.
SIX_PLACES = 0.5e-6 + 1e-9

FOG = Ends(87, 200)


def look_of(said: dict[str, Any]) -> Look:
    return Look(**{**said, "points": tuple((x, y) for x, y in said["points"])})


def ends_from(said: dict[str, int] | None) -> Ends | None:
    return None if said is None else Ends(**said)


def greys(*runs: tuple[int, int]) -> NDArray[np.uint16]:
    """A picture one pixel high: so many pixels of each tone of 255."""
    tones = np.concatenate([np.full(times, tone * 257, dtype=np.uint16) for times, tone in runs])
    return np.repeat(tones[None, :, None], 3, axis=2)


# --- the two formulas ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES["looks"], ids=lambda case: case["name"])
def test_a_tone_becomes_what_the_browser_makes_of_it(case: dict[str, Any]) -> None:
    look, ends = look_of(case["look"]), ends_from(case["ends"])
    tones = np.array(CASES["tones"])

    ours = looked(look, ends, tones / 255)

    assert np.abs(ours - case["out"]).max() <= SIX_PLACES
    # And so does the table that a picture goes through, on whole steps of 65,535.
    on_pixels = look_table(look, ends)[tones * 257] / 65535
    assert np.abs(on_pixels - case["out"]).max() <= SIX_PLACES + 0.5 / 65535


@pytest.mark.parametrize("case", CASES["pictures"], ids=lambda case: case["name"])
def test_a_picture_ends_where_the_browser_says(case: dict[str, Any]) -> None:
    picture = np.concatenate(
        [np.full((times, 3), colour, dtype=np.uint16) * 257 for times, *colour in case["runs"]]
    )
    assert ends_of(picture[None].astype(np.uint16)) == ends_from(case["ends"])


# --- 16 bits ------------------------------------------------------------------------------------


def test_a_value_between_two_tones_lies_on_the_straight_line_between_them() -> None:
    look = Look(shadows=60, midtone_contrast=-40, points=((96, 140),))
    # The table has 257 values, so two of its neighbours lie 65535 / 256 steps apart.
    before, after = looked(look, None, np.array([100 / 256, 101 / 256]))

    table = look_table(look, None)

    values = np.arange(65536)
    inside = values[(values * 256 >= 100 * 65535) & (values * 256 <= 101 * 65535)]
    share = inside * 256 / 65535 - 100
    assert len(inside) > 100
    wanted = (before + (after - before) * share) * 65535
    assert np.abs(table[inside] - wanted).max() <= 0.5 + 1e-6


def test_the_tones_of_a_16_bit_picture_are_not_stepped_to_256() -> None:
    table = look_table(Look(shadows=20, midtone_contrast=35, highlights=-25), FOG)
    assert len(np.unique(table)) > 50_000


def test_a_black_point_cuts_at_its_own_place_between_two_tones() -> None:
    """40% of the way from black to 87 is 34.8: the values under it are black, those over not."""
    table = look_table(Look(black_point=40), FOG)
    at = round(34.8 * 257)

    assert table[at] == 0
    assert 0 < table[at + 257 // 5] < 257


@pytest.mark.parametrize("ends", [None, FOG, Ends(0, 255), Ends(118, 118)])
@pytest.mark.parametrize("sign", [-100, 100])
def test_tones_never_change_places(sign: int, ends: Ends | None) -> None:
    look = Look(sign, -sign, sign, 5, 250, ((2, 5), (90, 5), (91, 200), (253, 250)), 100, 100)
    assert (np.diff(look_table(look, ends).astype(np.int64)) >= 0).all()


def test_a_grey_card_spreads_with_one_point_short_of_the_end_and_stays_with_both() -> None:
    card = Ends(118, 118)
    nearly = look_table(Look(black_point=100, white_point=99), card)
    both = look_table(Look(black_point=100, white_point=100), card)

    assert (nearly[118 * 257], nearly[120 * 257]) == (0, 65535)
    # The sliders' four places are all that is left.
    assert np.abs(both.astype(np.int64) - np.arange(65536)).max() <= 4


# --- a photo's own curve ------------------------------------------------------------------------


def test_a_curve_with_no_level_keeps_the_darkest_and_lightest_tone_of_the_preset() -> None:
    faded, point = Look(darkest=60, lightest=225), (None, None, ((110, 150),))
    ends = np.array([0.0, 1.0])

    ours = looked(faded, None, ends, point)

    assert np.abs(ours * 255 - [60, 225]).max() < 1e-9
    # Run as a second look, the same curve would lift the faded black.
    second = looked(Look(points=point[2]), None, looked(faded, None, ends))
    assert second[0] * 255 > 80


def test_a_level_of_the_photo_goes_before_that_of_the_preset() -> None:
    ours = looked(Look(darkest=60, lightest=225), None, np.array([0.0, 1.0]), (5, 250, ()))
    assert np.abs(ours * 255 - [5, 250]).max() < 1e-9


def test_a_curve_on_a_preset_of_one_tone_gives_one_tone() -> None:
    """``through`` in ``tone.ts`` gives its first knot there: the lowest tone the curve has."""
    values = np.linspace(0, 1, 9)
    flat = Look(darkest=90, lightest=90)

    assert np.array_equal(looked(flat, None, values, (None, None, ((9, 40),))), [40 / 255] * 9)
    assert np.array_equal(looked(flat, None, values, (20, 200, ())), [20 / 255] * 9)


# --- which looks change a photo -----------------------------------------------------------------


def test_a_look_changes_a_photo_unless_it_has_only_points_and_the_ends_are_unknown() -> None:
    assert not changes(NO_LOOK, FOG)
    assert changes(Look(black_point=1), FOG)
    assert not changes(Look(black_point=1), None)
    assert changes(Look(black_point=1, shadows=1), None)
    assert changes(Look(darkest=0), None)


# --- where a picture ends -----------------------------------------------------------------------


def test_a_brightness_is_rounded_to_a_whole_tone() -> None:
    def ends(value: int) -> Ends:
        return ends_of(np.full((1, 1, 3), value, dtype=np.uint16))

    assert ends(100 * 257 + 128) == Ends(100, 100)
    assert ends(100 * 257 + 129) == Ends(101, 101)
    assert (ends(0), ends(65535)) == (Ends(0, 0), Ends(255, 255))


def test_the_ends_are_those_of_the_whole_picture_whatever_the_strip() -> None:
    picture = np.random.default_rng(4).integers(0, 65536, (97, 41, 3), dtype=np.uint16)
    picture[:50] //= 3
    whole = ends_of(picture, strip_pixels=picture.size)

    assert whole.dark > 0
    assert {ends_of(picture, strip_pixels=pixels) for pixels in (1, 41, 1000)} == {whole}


@pytest.mark.parametrize(("dark", "light"), [(-1, 200), (87, 256), (201, 200)])
def test_ends_that_no_picture_has_are_refused(dark: int, light: int) -> None:
    with pytest.raises(ValueError, match=f"{dark} to {light}"):
        Ends(dark, light)


@pytest.mark.parametrize(
    "picture",
    [
        np.zeros((4, 4, 3), dtype=np.uint8),
        np.zeros((4, 4, 4), dtype=np.uint16),
        np.zeros((4, 4), dtype=np.uint16),
        np.zeros((0, 4, 3), dtype=np.uint16),
    ],
)
def test_a_picture_that_is_not_16_bit_rgb_or_is_empty_has_no_ends(
    picture: NDArray[np.uint16],
) -> None:
    with pytest.raises(ValueError, match="16-bit RGB"):
        ends_of(picture)
