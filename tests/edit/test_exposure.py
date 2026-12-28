"""The exposure that A sets, on made-up pictures whose figures can be worked out by hand."""

from __future__ import annotations

from math import log2

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.catalogue.edit import MOST_EXPOSURE
from image_roll.edit.exposure import exposure_for as figure_for

type Photo = NDArray[np.uint8]


def exposure_for(picture: NDArray[np.uint8]) -> int:
    return figure_for(picture).exposure


def light(tone: int) -> float:
    """The light of a tone of 255, by sRGB's own definition."""
    value = tone / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def photo(*parts: tuple[float, tuple[int, int, int]]) -> Photo:
    """Colours side by side, each over its share of a picture of 1000 columns."""
    rows = [
        np.tile(np.array(colour, np.uint8), (round(share * 1000), 1)) for share, colour in parts
    ]
    return np.repeat(np.concatenate(rows)[None], 6, axis=0)


def grey(tone: int) -> tuple[int, int, int]:
    return tone, tone, tone


def three_quarters_of_the_way(of_the_tones: float) -> float:
    return 0.75 * (log2(0.18) - of_the_tones)


def test_a_dark_photo_with_a_small_bright_part_gets_as_light_as_it_wants() -> None:
    """The lamp turns plain white: it is 2% of the photo, and 8% may."""
    wants = three_quarters_of_the_way(log2(light(40) + 2**-9))
    assert 2.1 < wants < 2.3
    assert exposure_for(photo((0.98, grey(40)), (0.02, grey(250)))) == round(10 * wants) == 22


def test_a_dark_photo_with_a_large_bright_part_stops_where_that_would_turn_white() -> None:
    assert exposure_for(photo((0.9, grey(40)), (0.1, grey(200)))) == 8
    assert round(10 * log2(0.98 / light(200))) == 8


def test_eight_percent_of_the_photo_may_turn_white_and_no_more() -> None:
    """The bright part has 0.1 stops of room, and only counts from 8% on."""
    found = [
        exposure_for(photo((1 - share, grey(40)), (share, grey(245)))) for share in (0.075, 0.085)
    ]
    assert found == [19, 0]


def test_one_colour_at_its_lightest_counts_as_bright() -> None:
    """A red that is full already has no room, however little light it gives."""
    assert exposure_for(photo((0.8, grey(40)), (0.2, (255, 0, 0)))) == 0


@pytest.mark.parametrize("tone", [118, 105, 130])
def test_a_photo_that_is_fine_is_left_alone(tone: int) -> None:
    assert exposure_for(photo((1.0, grey(tone)))) == 0


def test_under_0_35_stops_either_way_the_photo_is_fine() -> None:
    found = {tone: exposure_for(photo((1.0, grey(tone)))) for tone in range(256)}
    assert not {-3, -2, -1, 1, 2, 3} & set(found.values())
    assert {-4, 0, 4} <= set(found.values())
    # Darker photos get no less, and lighter ones no more.
    assert list(found.values()) == sorted(found.values(), reverse=True)
    for tone, exposure in found.items():
        wants = three_quarters_of_the_way(log2(light(tone) + 2**-9))
        assert (exposure == 0) == (abs(wants) < 0.35)


def test_a_photo_that_is_too_bright_gets_darker() -> None:
    wants = three_quarters_of_the_way(log2(light(235) + 2**-9))
    assert exposure_for(photo((1.0, grey(235)))) == round(10 * wants) == -17


def test_black_and_white_stop_at_the_ends_of_the_rule() -> None:
    assert exposure_for(photo((1.0, grey(0)))) == 30
    assert exposure_for(photo((1.0, grey(255)))) == -19
    assert MOST_EXPOSURE >= 30


def test_the_darkest_and_lightest_twentieth_count_as_the_tones_beside_them() -> None:
    plain = exposure_for(photo((1.0, grey(60))))
    assert exposure_for(photo((0.04, grey(0)), (0.92, grey(60)), (0.04, grey(255)))) == plain


def test_the_three_colours_count_by_the_light_they_give() -> None:
    green, blue = (exposure_for(photo((1.0, each))) for each in ((0, 200, 0), (0, 0, 200)))
    assert green < blue == 8  # Blue gives little light, and has no more room than green.


@pytest.mark.parametrize(
    "wrong",
    [np.zeros((4, 4), np.uint8), np.zeros((0, 4, 3), np.uint8), np.zeros((4, 4, 3), np.uint16)],
)
def test_what_is_no_picture_of_8_bits_is_refused(wrong: NDArray[np.generic]) -> None:
    with pytest.raises(ValueError, match="8-bit"):
        figure_for(wrong)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("parts", "held_back"),
    [
        (((0.9, grey(20)), (0.1, grey(255))), True),
        (((0.9, grey(20)), (0.1, grey(118))), False),
        (((1.0, grey(118)),), False),
        (((0.8, grey(118)), (0.2, grey(255))), False),
        (((1.0, grey(235)),), False),
    ],
    ids=["dark with a bright part", "dark", "fine", "fine with a bright part", "too bright"],
)
def test_a_dark_photo_that_would_turn_white_is_told_from_a_fine_one(
    parts: tuple[tuple[float, tuple[int, int, int]], ...], held_back: bool
) -> None:
    figure = figure_for(photo(*parts))
    assert figure.held_back is held_back
    assert not (figure.held_back and figure.exposure)
