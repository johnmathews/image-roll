"""The fit against a known answer: what the pairs show is found, and the rest is left alone."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.lut.apply import sample
from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut
from image_roll.lut.errors import MatchError, PairError
from image_roll.lut.fit import (
    NODES,
    Coverage,
    Evidence,
    fit_lut,
    followed_by,
    gather,
    seen_through,
)
from image_roll.lut.pair import align
from tests.lut.colours import film_look
from tests.lut.scenes import WIDTH, Floats, Look, develop, picture, scene


def bold_look(colours: NDArray[np.floating]) -> Floats:
    """The made-up film look on a picture made half a stop brighter: a wide gap to close."""
    return film_look(np.asarray(colours, dtype=np.float64) ** 0.8)


def pair_of(seed: int, look: Look, *, awkward: bool = True, falloff: float = 0) -> Evidence:
    """One pair. An awkward one is noisy, shifted by 2 pixels and corrected by another lens."""
    photo, noise = scene(seed), 0.01 if awkward else 0
    first = picture(develop(photo, noise=noise, seed=seed))
    second = picture(
        develop(
            photo,
            look,
            noise=noise,
            seed=seed + 100,
            shift=(2, -1.5) if awkward else (0, 0),
            bend=0.002 if awkward else 0,
            falloff=falloff,
        )
    )
    return gather(first, second, align(first, second, "photo"), "photo")


@pytest.fixture(scope="module")
def shown() -> list[Evidence]:
    return [pair_of(seed, bold_look) for seed in range(3)]


@pytest.fixture(scope="module")
def fitted(shown: list[Evidence]) -> Lut:
    return fit_lut(shown)


def test_a_known_look_is_found_again_on_a_photo_the_fit_has_not_seen(
    shown: list[Evidence], fitted: Lut
) -> None:
    """Through noise, a shift and another lens correction."""
    colours = (develop(scene(20)) / 65535).astype(np.float32).reshape(-1, 3)[::20]
    covered = Coverage.of(shown).covers(colours)

    off = delta_e(sample(fitted, colours), bold_look(colours))

    assert covered.mean() > 0.95
    assert np.median(delta_e(colours, bold_look(colours))) > 5
    assert np.median(off[covered]) < 0.2
    assert np.percentile(off[covered], 95) < 0.5
    assert off[covered].max() < 1.5


def test_colours_far_from_the_photos_stay_close_to_unchanged(fitted: Lut) -> None:
    corners = np.array([[r, g, b] for r in (0, 1) for g in (0, 1) for b in (0, 1)])
    pure = corners[(corners.min(axis=1) == 0) & (corners.max(axis=1) == 1)].astype(np.float32)

    left_alone = np.abs(sample(fitted, pure) - pure).max()
    would_be = np.abs(bold_look(pure) - pure).max()

    assert left_alone < 0.08
    assert would_be > 0.2


def test_the_change_ends_without_a_jump(fitted: Lut) -> None:
    """From one node to the next the change never moves more than the look itself does."""

    def steepest(lut: Lut) -> float:
        change = lut.table - Lut.identity(NODES).table
        return max(float(np.abs(np.diff(change, axis=axis)).max()) for axis in range(3))

    look = Lut(bold_look(Lut.identity(NODES).table).astype(np.float32))

    assert steepest(fitted) < 0.02
    assert steepest(fitted) < steepest(look)


def test_little_and_noisy_evidence_does_not_shake_the_table() -> None:
    """Without the smoothness every node would follow the noise of its own few colours."""
    generator = np.random.default_rng(5)
    colours = generator.uniform(0.3, 0.6, (4000, 3)).astype(np.float32)
    noisy = (colours + 0.05 + generator.normal(0, 0.03, colours.shape)).astype(np.float32)
    evidence = Evidence(
        colours, noisy, np.full(4000, 0.5, np.float32), np.zeros((4000, 3), np.int8), 0, 0
    )

    lut = fit_lut([evidence], nodes=17)

    asked = generator.uniform(0.32, 0.58, (2000, 3)).astype(np.float32)
    change = sample(lut, asked) - asked
    np.testing.assert_allclose(change.mean(axis=0), 0.05, atol=0.004)
    assert change.std(axis=0).max() < 0.005


def brighter(colours: NDArray[np.floating]) -> Floats:
    """So much brighter that the light half of a photo is clipped."""
    return np.clip(np.asarray(colours, dtype=np.float64) * 1.6, 0, 1)


def test_clipped_pixels_do_not_bend_what_lies_below_them() -> None:
    evidence = pair_of(1, brighter, awkward=False)
    lut = fit_lut([evidence], nodes=17)
    greys = np.linspace(0.3, 0.8, 26, dtype=np.float32)[:, None].repeat(3, axis=1)

    result = np.clip(sample(lut, greys), 0, 1)

    assert (evidence.clipped == 1).any()
    np.testing.assert_allclose(result, brighter(greys), atol=0.012)
    # The table carries on above white, as the look does before it is cut off there.
    light = np.full((1, 3), 0.7, dtype=np.float32)
    assert sample(lut, light).min() > 1.03


def test_a_first_picture_that_is_clipped_is_no_evidence() -> None:
    """Many colours were made one there, so what the second makes of them says nothing."""
    photo = scene(2, high=1.0)
    first = picture(develop(photo, lambda colours: np.clip(colours * 1.3, 0, 1)))
    second = picture(develop(photo))

    evidence = gather(first, second, align(first, second, "photo"), "photo")

    assert evidence.left_out_clipped > 0.05
    assert evidence.colours.max() < 0.999


def test_a_mix_of_clipped_and_unclipped_pixels_is_no_evidence() -> None:
    """Its average is a colour that the second program gave to nothing."""
    pixels = develop(scene(2))
    first = picture(pixels)
    second = picture(pixels)
    assert second.white is not None
    white = second.white.copy()
    white[:, : WIDTH // 2, 0] = 100
    alignment = align(first, second, "photo")

    whole = gather(first, second, alignment, "photo")
    mixed = gather(first, dataclasses.replace(second, white=white), alignment, "photo")

    assert whole.left_out_clipped == 0
    assert mixed.left_out_clipped > 0.3
    white[..., 0] = 100
    with pytest.raises(PairError, match="nothing in this photo"):
        gather(first, dataclasses.replace(second, white=white), alignment, "photo")


def test_a_shift_nobody_noticed_does_not_lie_about_colours() -> None:
    """Beside an edge one pixel is enough to make a colour look like its neighbour."""
    photo = scene(3, texture=0.02)
    for column in range(3):
        photo[:, column::60] = 0.9
    first, second = picture(develop(photo)), picture(develop(photo, shift=(1, 0)))
    alignment = align(first, second, "photo")
    unnoticed = dataclasses.replace(alignment, movement=np.zeros_like(alignment.movement))

    evidence = gather(first, second, unnoticed, "photo")

    assert evidence.left_out_edges > 0.08
    assert np.abs(evidence.colours - evidence.wanted).max() < 0.02


def test_a_photo_with_nothing_usable_is_refused() -> None:
    photo = scene(4)
    first, second = picture(develop(photo)), picture(develop(photo))
    alignment = align(first, second, "photo")
    assert first.white is not None
    lost = dataclasses.replace(first, white=np.full_like(first.white, 255))

    with pytest.raises(PairError, match="nothing in this photo"):
        gather(lost, second, alignment, "photo")


def test_too_few_colours_are_refused() -> None:
    few = np.full((3, 3), 0.5, dtype=np.float32)
    evidence = Evidence(few, few, np.ones(3, np.float32), np.zeros((3, 3), np.int8), 0, 0)

    with pytest.raises(MatchError, match="too few colours"):
        fit_lut([evidence])


def test_coverage_knows_the_colours_that_were_shown(shown: list[Evidence]) -> None:
    coverage = Coverage.of(shown)
    unseen = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0], [1, 1, 1]], dtype=np.float32)

    assert coverage.covers(shown[0].colours[shown[0].weight > 0.5]).all()
    assert not coverage.covers(unseen).any()
    assert 0.02 < coverage.share < 0.5
    packed = np.packbits(coverage.cells).tobytes()
    np.testing.assert_array_equal(Coverage.unpacked(packed).cells, coverage.cells)


def test_two_luts_become_one_that_does_both_in_their_order() -> None:
    """The other way round, a steep curve and a cast give other colours."""
    steep = Lut((Lut.identity(33).table ** 2).astype(np.float32))
    cast = Lut(np.clip(Lut.identity(17).table * np.array([1.2, 1, 0.7], dtype=np.float32), 0, 1))
    colours = np.random.default_rng(3).random((5000, 3)).astype(np.float32)

    both = followed_by(steep, cast, title="both")

    assert (both.size, both.title) == (33, "both")
    one_by_one = sample(cast, sample(steep, colours))
    np.testing.assert_allclose(sample(both, colours), one_by_one, atol=0.01)
    assert np.abs(sample(steep, sample(cast, colours)) - one_by_one).max() > 0.1


def test_what_a_chart_leaves_is_what_the_correction_is_fitted_to(shown: list[Evidence]) -> None:
    """With the look itself as the chart there is nothing left to correct."""
    chart = Lut(bold_look(Lut.identity(64).table).astype(np.float32))

    left = [seen_through(each, chart) for each in shown]

    before = delta_e(shown[0].colours, shown[0].wanted)
    after = delta_e(left[0].colours, left[0].wanted)
    assert np.median(after) < np.median(before) / 10
    np.testing.assert_array_equal(left[0].wanted, shown[0].wanted)
    correction = fit_lut(left, nodes=17)
    assert np.abs(correction.table - Lut.identity(17).table).max() < 0.02
