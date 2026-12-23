"""The names of colours, and which way a difference goes."""

from __future__ import annotations

import numpy as np
import pytest

from image_roll.lut.colour import srgb_to_lab
from image_roll.lut.words import KINDS, direction, kinds


@pytest.mark.parametrize(
    ("colour", "name"),
    [
        ((20, 20, 22), "blacks and dark greys"),
        ((128, 126, 125), "greys"),
        ((245, 245, 245), "whites and light greys"),
        ((200, 30, 30), "reds"),
        ((225, 175, 150), "oranges, browns and skin"),
        ((110, 75, 50), "oranges, browns and skin"),
        ((235, 215, 60), "yellows"),
        ((70, 120, 50), "greens"),
        ((40, 140, 140), "teals"),
        ((110, 160, 215), "blues"),
        ((20, 30, 200), "blues"),
        ((120, 50, 140), "purples and pinks"),
        ((230, 130, 180), "purples and pinks"),
    ],
)
def test_a_colour_gets_the_name_a_person_would_give_it(
    colour: tuple[int, int, int], name: str
) -> None:
    lab = srgb_to_lab(np.array([colour]) / 255)

    assert KINDS[int(kinds(lab)[0])] == name


@pytest.mark.parametrize(
    ("ours", "theirs", "words"),
    [
        ((100, 100, 100), (140, 140, 140), "darker"),
        ((140, 140, 150), (140, 140, 140), "bluer"),
        ((150, 132, 132), (136, 136, 136), "redder"),
        ((200, 80, 80), (200, 40, 40), "paler"),
        ((130, 140, 128), (136, 136, 136), "greener"),
        ((100, 100, 100), (100, 100, 100), "off in no one direction"),
    ],
)
def test_a_difference_is_said_from_our_side(
    ours: tuple[int, int, int], theirs: tuple[int, int, int], words: str
) -> None:
    ours_lab, theirs_lab = srgb_to_lab(np.array([ours, theirs]) / 255)

    assert words in direction(ours_lab - theirs_lab, theirs_lab)
