"""Applying a LUT, compared with colour-science's own tetrahedral interpolation."""

from __future__ import annotations

import tracemalloc

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.lut.apply import apply_lut, sample
from image_roll.lut.cube import Lut
from tests.lut.colours import (
    lut_of,
    random_image,
    reference_apply,
    reference_delta_e,
    smooth_image,
)


def random_lut(size: int) -> Lut:
    """Neighbouring nodes have nothing in common: a wrong corner or weight cannot hide."""
    generator = np.random.default_rng(1)
    return Lut(generator.random((size, size, size, 3), dtype=np.float32))


@pytest.mark.parametrize("size", [2, 33, 52, 64])
def test_an_identity_lut_changes_no_value(size: int) -> None:
    greys = np.repeat(np.arange(65536, dtype=np.uint16), 3).reshape(256, 256, 3)
    identity = Lut.identity(size)

    np.testing.assert_array_equal(apply_lut(greys, identity), greys)
    image = random_image(200, 300)
    np.testing.assert_array_equal(apply_lut(image, identity), image)


@pytest.mark.parametrize("image", [random_image(300, 400), smooth_image(300, 400)])
@pytest.mark.parametrize("lut", [lut_of(64), random_lut(17)], ids=["look", "random"])
def test_the_result_matches_the_reference(image: NDArray[np.uint16], lut: Lut) -> None:
    ours = apply_lut(image, lut).astype(np.float64) / 65535
    theirs = reference_apply(lut, image)

    assert np.abs(ours - theirs).max() < 1e-4
    assert reference_delta_e(ours, theirs).mean() <= 0.01


def test_each_corner_of_a_cell_is_the_node_itself() -> None:
    lut = random_lut(5)
    nodes = Lut.identity(5).table

    np.testing.assert_allclose(sample(lut, nodes), lut.table, atol=1e-6)


def test_colours_and_results_outside_the_range_are_clamped() -> None:
    lut = lut_of(9)
    np.testing.assert_array_equal(
        sample(lut, np.array([[-0.5, 0.5, 7.0]])), sample(lut, np.array([[0.0, 0.5, 1.0]]))
    )

    wild = Lut(Lut.identity(5).table * 3 - 1)
    ends = np.array([[[0, 65535, 32768]]], dtype=np.uint16)
    assert apply_lut(ends, wild)[0, 0, :2].tolist() == [0, 65535]


def test_the_tile_size_changes_nothing() -> None:
    image = random_image(97, 61)
    lut = lut_of(17)

    np.testing.assert_array_equal(
        apply_lut(image, lut, tile_pixels=100), apply_lut(image, lut, tile_pixels=10**9)
    )


def test_the_image_handed_in_is_left_alone() -> None:
    image = random_image(20, 20)
    before = image.copy()

    result = apply_lut(image, lut_of(9))

    np.testing.assert_array_equal(image, before)
    assert not np.shares_memory(result, image)


@pytest.mark.parametrize(
    "image",
    [
        np.zeros((4, 4, 3), dtype=np.uint8),
        np.zeros((4, 4, 4), dtype=np.uint16),
        np.zeros((4, 4), dtype=np.uint16),
    ],
)
def test_an_image_that_is_not_16_bit_rgb_is_refused(image: NDArray[np.uint16]) -> None:
    with pytest.raises(ValueError, match="16-bit RGB"):
        apply_lut(image, lut_of(9))


def test_the_working_memory_does_not_grow_with_the_image() -> None:
    lut = lut_of(17)

    def extra(height: int) -> int:
        image = np.zeros((height, 1000, 3), dtype=np.uint16)
        tracemalloc.start()
        try:
            result = apply_lut(image, lut)
            return tracemalloc.get_traced_memory()[1] - result.nbytes
        finally:
            tracemalloc.stop()

    small, large = extra(1000), extra(6000)

    assert large < 100 * 2**20
    assert large < small * 1.2
