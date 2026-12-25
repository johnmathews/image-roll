"""Two developments of one photo: measured, laid on one another, or refused."""

from __future__ import annotations

import numpy as np
import pytest

from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut
from image_roll.lut.errors import PairError
from image_roll.lut.pair import FRAME, align, fine_step, halve, reduce_picture
from tests.lut.colours import film_look, lut_of, random_image
from tests.lut.scenes import HEIGHT, WIDTH, Floats, Pixels, develop, picture, scene


def test_a_picture_is_reduced_by_plain_averages() -> None:
    pixels = random_image(1284, 3846)

    reduced = reduce_picture(pixels)

    assert reduced.step == 2
    assert reduced.size == (3846, 1284)
    assert reduced.colours.shape == (642, 1923, 3)
    corner = pixels[:2, :2].mean(axis=(0, 1)) / 65535
    np.testing.assert_allclose(reduced.colours[0, 0], corner, atol=1e-5)
    np.testing.assert_allclose(
        reduced.colours[-1, -1], pixels[-2:, -2:].mean(axis=(0, 1)) / 65535, atol=1e-5
    )


def test_a_40_megapixel_photo_is_compared_at_about_1000_pixels() -> None:
    step = fine_step((7728, 5152))

    assert step == 4
    assert halve(np.zeros((5152 // step, 7728 // step, 3), np.float32)).shape == (644, 966, 3)


def test_luts_are_applied_to_every_pixel_before_the_average() -> None:
    """A LUT on averages would hide what it does to noise and detail."""
    pixels = random_image(1000, 3900)
    look = lut_of(33)
    dark = Lut(Lut.identity(2).table * np.float32(0.5))

    both = reduce_picture(pixels, luts=[look, dark]).colours

    changed = film_look(pixels / 65535)
    np.testing.assert_allclose(both[3, 5], changed[6:8, 10:12].mean(axis=(0, 1)) / 2, atol=2e-3)


def test_clipped_pixels_are_counted_and_a_single_one_is_not_lost() -> None:
    pixels = np.full((400, 3900, 3), 30000, dtype=np.uint16)
    pixels[:2, :2] = 65535
    pixels[2, 0, 0] = 0

    reduced = reduce_picture(pixels, clipping=True)

    assert reduced.white is not None
    assert reduced.black is not None
    assert reduced.white[0, 0].tolist() == [255, 255, 255]
    assert reduced.white[1:].max() == 0
    assert 0 < reduced.black[1, 0, 0] < 255
    assert reduced.black[1, 0, 1:].max() == 0


@pytest.mark.parametrize("shift", [(0, 0), (2, -2), (-1.5, 0.5), (9, 6)])
def test_a_shift_is_measured_through_another_look_and_noise(shift: tuple[float, float]) -> None:
    photo = scene(1)
    first = picture(develop(photo, noise=0.01, seed=1))
    second = picture(develop(photo, film_look, shift=shift, noise=0.01, seed=2))

    found = align(first, second, "photo")

    np.testing.assert_allclose(found.movement[:, 0], shift, atol=0.1)
    assert found.left < 0.3
    assert found.alike > 0.95


def test_another_lens_correction_is_followed_into_the_corners() -> None:
    photo = scene(2)
    first = picture(develop(photo))
    second = picture(develop(photo, bend=0.004))

    found = align(first, second, "photo")
    brought, inside = found.bring(second.colours, first.colours.shape)

    assert found.largest == pytest.approx(0.004 * np.hypot(WIDTH, HEIGHT) / 2, abs=0.7)
    before = delta_e(second.colours[inside], first.colours[inside])
    after = delta_e(brought[inside], first.colours[inside])
    assert np.percentile(after, 95) < np.percentile(before, 95) / 4


def seen_from(photo: Floats, across: Floats, down: Floats) -> Pixels:
    """The scene's colours at these places, counted in pixels from its middle."""
    x, y = across + photo.shape[1] / 2, down + photo.shape[0] / 2
    left, top = x.astype(int), y.astype(int)
    right, lower = (x - left)[..., None], (y - top)[..., None]
    above = photo[top, left] * (1 - right) + photo[top, left + 1] * right
    below = photo[top + 1, left] * (1 - right) + photo[top + 1, left + 1] * right
    seen: Pixels = np.rint((above * (1 - lower) + below * lower) * 65535).astype(np.uint16)
    return seen


def from_the_middle() -> tuple[Floats, Floats]:
    down, across = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float64)
    return across - WIDTH / 2, down - HEIGHT / 2


def test_a_lens_corrected_about_another_centre_is_followed() -> None:
    """The X100VI's wide conversion lens: Lightroom bends the photo back about a point that is
    not the middle, so the leftover is no ring round the middle."""
    photo, bend, centre = scene(10), 0.04, (-45, -30)
    across, down = from_the_middle()
    x, y = across - centre[0], down - centre[1]
    further = bend * (x * x + y * y) / ((WIDTH / 2) ** 2 + (HEIGHT / 2) ** 2)
    first = picture(develop(photo, bend=bend))
    second = picture(seen_from(photo, across + x * further, down + y * further))

    found = align(first, second, "photo")
    brought, inside = found.bring(second.colours, first.colours.shape)

    assert found.left < 0.2
    assert np.percentile(delta_e(brought[inside], first.colours[inside]), 95) < 1


def test_a_photo_taken_after_turning_the_camera_a_little_is_refused() -> None:
    """Turning bends a picture much as a lens with another centre does, and moves all of it."""
    photo, turn, focal = scene(11), 15, 0.81 * WIDTH
    across, down = from_the_middle()
    nearer = 1 - across * turn / focal**2
    turned = seen_from(photo, (across + turn) / nearer, down / nearer)

    with pytest.raises(PairError, match="do not line up"):
        align(picture(develop(photo)), picture(turned), "photo")


@pytest.mark.parametrize("seed", [15, 16])
def test_no_bend_is_made_up_from_detail_in_one_corner(seed: int) -> None:
    """Noise is all that differs, and three quarters of the photo show nothing to measure by."""
    photo = scene(seed, texture=0.05)
    photo[:, 500:] = photo[500:] = 0.5
    first, second = (picture(develop(photo, noise=0.004, seed=each)) for each in (1, 2))

    found = align(first, second, "photo")

    assert found.patches < 20
    assert found.largest < 0.6


def test_the_frame_and_what_the_second_picture_lacks_are_not_used() -> None:
    photo = scene(3)
    first, second = picture(develop(photo)), picture(develop(photo, shift=(15, 0)))

    brought, inside = align(first, second, "photo").bring(second.colours, first.colours.shape)

    frame = round(WIDTH * FRAME)
    assert not inside[:frame].any()
    assert not inside[:, -14:].any()
    assert inside[frame:-frame, frame : -frame - 6].all()
    assert np.abs(brought - first.colours)[inside].max() < 0.02


def test_a_few_pixels_more_or_less_are_the_same_photo() -> None:
    pixels = develop(scene(4))

    assert align(picture(pixels), picture(pixels[4:, 3:-5]), "photo").left < 0.1


@pytest.mark.parametrize(("ours", "theirs"), [(3840, 3839), (3839, 3840)])
def test_a_pixel_less_across_a_step_of_the_reduction_is_the_same_photo(
    ours: int, theirs: int
) -> None:
    """3,840 pixels are reduced by 2 and 3,839 by 1, so the first picture's step holds for both."""
    pixels = develop(scene(4))[:140, :960].repeat(4, axis=0).repeat(4, axis=1)
    first = reduce_picture(pixels[:, :ours])
    assert first.step != reduce_picture(pixels[:, :theirs]).step

    second = reduce_picture(pixels[:, :theirs], step=first.step)

    assert align(first, second, "photo").left < 0.1


def test_pictures_reduced_by_two_steps_are_a_mistake_of_the_caller() -> None:
    pixels = develop(scene(4))

    with pytest.raises(ValueError, match="one step"):
        align(picture(pixels), reduce_picture(pixels, step=2), "photo")


def test_a_picture_stretched_further_than_a_lens_does_is_refused() -> None:
    """Every place in it lines up after the movement, so only the movement's size tells."""
    photo = scene(1)

    with pytest.raises(PairError, match="do not line up"):
        align(picture(develop(photo)), picture(develop(photo, bend=0.055)), "photo")


def turned(pixels: Pixels, how: str) -> Pixels:
    ways: dict[str, Pixels] = {
        "on its side": np.rot90(pixels),
        "upside down": pixels[::-1, ::-1],
        "mirrored": pixels[:, ::-1],
        "negative": 65535 - pixels,
        "cropped": pixels[60:, 60:],
        "half the size": pixels[::2, ::2],
    }
    return ways[how]


@pytest.mark.parametrize(
    ("how", "words"),
    [
        ("on its side", "on its side"),
        ("upside down", "same photo"),
        ("mirrored", "same photo"),
        ("negative", "same photo"),
        ("cropped", "not the same size"),
        ("half the size", "not the same size"),
    ],
)
def test_a_picture_that_was_changed_is_refused_and_says_how(how: str, words: str) -> None:
    pixels = develop(scene(5))

    with pytest.raises(PairError, match=words) as refused:
        align(picture(pixels), picture(turned(pixels, how).copy()), "DSCF0001")

    assert "DSCF0001" in refused.value.message
    assert refused.value.hint


def test_another_photo_is_refused() -> None:
    with pytest.raises(PairError, match="do not show the same photo"):
        align(picture(develop(scene(6))), picture(develop(scene(7))), "photo")


def test_the_next_photo_of_a_series_is_refused() -> None:
    """The same things, a little further on: near things moved more than far ones."""
    near, far = scene(8), scene(9)
    split = np.zeros(near.shape[:2], dtype=np.bool_)
    split[:, : near.shape[1] // 2] = True

    def frame(moved: int) -> Pixels:
        return develop(np.where(split[..., None], np.roll(near, moved, axis=1), far))

    with pytest.raises(PairError):
        align(picture(frame(0)), picture(frame(8)), "photo")


def test_a_photo_with_nothing_to_measure_by_is_refused() -> None:
    plain = np.full((HEIGHT, WIDTH, 3), 40000, dtype=np.uint16)

    with pytest.raises(PairError, match="too little detail"):
        align(picture(plain), picture(plain), "photo")
