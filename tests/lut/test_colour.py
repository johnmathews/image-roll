"""Colour difference and the sRGB profile, against colour-science and published values."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import ImageCms

from image_roll.lut.colour import (
    delta_e,
    delta_e_lab,
    is_srgb,
    profile_name,
    srgb_decode,
    srgb_profile,
)
from tests.lut.colours import film_look, reference, reference_delta_e
from tests.lut.icc import WIDE_GAMUTS, matrix_profile


def test_the_formula_matches_the_reference_on_any_two_colours() -> None:
    generator = np.random.default_rng(3)
    first, second = generator.uniform([0, -90, -90], [100, 90, 90], (2, 50_000, 3))

    np.testing.assert_allclose(
        delta_e_lab(first, second), reference.delta_E(first, second, method="CIE 2000"), atol=1e-6
    )


def test_the_difference_between_srgb_colours_matches_the_reference() -> None:
    generator = np.random.default_rng(3)
    first = generator.random((50_000, 3))
    near = np.clip(first + generator.normal(0, 0.01, first.shape), 0, 1)

    for second in (near, film_look(first)):
        np.testing.assert_allclose(
            delta_e(first, second), reference_delta_e(first, second), atol=0.02
        )


def test_the_same_colour_has_no_difference() -> None:
    colours = np.random.default_rng(4).random((1000, 3))

    assert delta_e(colours, colours).max() == 0


def test_neutral_greys_do_not_upset_the_hue() -> None:
    greys = np.repeat(np.linspace(0, 1, 11), 3).reshape(-1, 3)

    np.testing.assert_allclose(
        delta_e(greys, greys[::-1]), reference_delta_e(greys, greys[::-1]), atol=0.02
    )


def test_the_profile_is_srgb_by_the_numbers() -> None:
    assert is_srgb(srgb_profile())


@pytest.mark.parametrize("name", WIDE_GAMUTS)
def test_another_colour_space_is_told_apart(name: str) -> None:
    assert not is_srgb(WIDE_GAMUTS[name])
    assert profile_name(WIDE_GAMUTS[name]) == name


def test_srgb_primaries_with_a_plain_gamma_are_not_srgb() -> None:
    """The nearest thing to sRGB that is not: off by 9 steps of 255 in the shadows."""
    colourants = [[0.4361, 0.2225, 0.0139], [0.3851, 0.7169, 0.0971], [0.1431, 0.0606, 0.7141]]

    assert not is_srgb(matrix_profile("Gamma 2.2", colourants, 2.2))


def test_a_curve_a_little_off_srgb_is_not_srgb() -> None:
    """Off by 5 steps of 255: a picture read as sRGB would be visibly wrong."""
    colourants = [[0.4361, 0.2225, 0.0139], [0.3851, 0.7169, 0.0971], [0.1431, 0.0606, 0.7141]]
    curve = [round(float(srgb_decode(np.array(i / 1023))) ** 1.05 * 65535) for i in range(1024)]

    assert not is_srgb(matrix_profile("Nearly sRGB", colourants, curve))


def test_a_profile_of_another_kind_is_not_srgb() -> None:
    assert not is_srgb(ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes())


def test_an_older_srgb_profile_with_rounded_numbers_is_srgb() -> None:
    """Editors embed other sRGB profiles than ours. The colourants are the usual ones."""
    colourants = [[0.4361, 0.2225, 0.0139], [0.3851, 0.7169, 0.0971], [0.1431, 0.0606, 0.7141]]
    curve = [round(float(srgb_decode(np.array(i / 1023))) * 65535) for i in range(1024)]

    assert is_srgb(matrix_profile("sRGB of another make", colourants, curve))


def test_bytes_that_are_no_profile_are_not_srgb() -> None:
    assert not is_srgb(b"not a profile")


@pytest.mark.parametrize("length", [0, 40, 300])
def test_a_cut_off_profile_is_not_srgb(length: int) -> None:
    assert not is_srgb(srgb_profile()[:length])
