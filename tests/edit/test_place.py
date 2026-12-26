"""Where the camera's own picture lies in the picture of its RAW, measured on made-up pairs."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.edit.place import PlaceError, find_place
from image_roll.edit.shape import WHOLE, Rect, Shape, cut, frame_of
from tests.lut.scenes import develop, scene

type Floats = NDArray[np.float64]

RAW = (1200, 800)
#: What the RAW shows of a scene, which is larger on each side.
SEEN = Rect(0.05, 0.05, 0.9, 0.9)


def view(photo: Floats, part: Rect, size: tuple[int, int]) -> Floats:
    """A part of a scene, in its shares, at ``size``."""
    height, width = photo.shape[:2]
    left, top = part.left * width, part.top * height
    edges = (left, top, left + part.width * width, top + part.height * height)
    bands = [
        Image.fromarray(photo[..., band].astype(np.float32)).resize(
            size, Image.Resampling.BICUBIC, box=edges
        )
        for band in range(3)
    ]
    return np.stack([np.asarray(band, dtype=np.float64) for band in bands], axis=-1)


def raw_of(photo: Floats) -> NDArray[np.uint16]:
    return np.rint(np.clip(view(photo, SEEN, RAW), 0, 1) * 65535).astype(np.uint16)


def jpg_of(photo: Floats, part: Rect, size: tuple[int, int]) -> NDArray[np.uint8]:
    """The camera's picture of ``part`` of the RAW: lighter, warmer and with more contrast."""
    inside = Rect(
        SEEN.left + part.left * SEEN.width,
        SEEN.top + part.top * SEEN.height,
        part.width * SEEN.width,
        part.height * SEEN.height,
    )
    colours = np.clip(view(photo, inside, size), 0, 1) ** 0.8
    colours = (colours - 0.5) * 1.2 + np.array([0.56, 0.54, 0.5])
    picture: NDArray[np.uint8] = np.rint(np.clip(colours, 0, 1) * 255).astype(np.uint8)
    return picture


def grainy(raw: NDArray[np.uint16]) -> NDArray[np.uint16]:
    """The RAW's picture with noise, which the camera takes out of its own."""
    noise = np.random.default_rng(2).normal(0, 0.01 * 65535, raw.shape)
    result: NDArray[np.uint16] = np.clip(raw + noise, 0, 65535).astype(np.uint16)
    return result


def pixels_off(found: Rect, true: Rect) -> float:
    """The furthest that an edge lies off, in pixels of the RAW."""
    edges = [
        [part.left, part.top, part.left + part.width, part.top + part.height]
        for part in (found, true)
    ]
    one, other = np.array(edges)
    return float((np.abs(one - other) * np.array(RAW * 2)).max())


@pytest.mark.parametrize(
    ("true", "size"),
    [
        pytest.param(WHOLE, (1200, 800), id="the same frame"),
        pytest.param(WHOLE, (600, 400), id="the same frame at half size"),
        pytest.param(Rect(0, 0.078125, 1, 0.84375), (1200, 675), id="16:9 out of 3:2"),
        pytest.param(Rect(1 / 6, 0, 2 / 3, 1), (800, 800), id="1:1 out of 3:2"),
        pytest.param(Rect(0.004, -0.003, 1.003, 1.003), (1200, 800), id="a small shift and scale"),
        pytest.param(Rect(-0.01, -0.012, 1.02, 1.02), (1200, 800), id="more than the RAW"),
        pytest.param(Rect(0.006, 0.082, 0.99, 0.8353125), (1200, 675), id="16:9, a little aside"),
        pytest.param(Rect(0.25, 0.25, 0.5, 0.5), (1200, 800), id="a zoom of 2 in the camera"),
        pytest.param(Rect(1 / 3, 1 / 3, 1 / 3, 1 / 3), (1200, 800), id="a zoom of 3"),
        pytest.param(Rect(0.395, 0.395, 0.21, 0.21), (1200, 800), id="a zoom of 4.8"),
        pytest.param(Rect(0.14, 0.19625, 0.72, 0.6075), (1200, 675), id="16:9 and a zoom of 1.4"),
        pytest.param(Rect(-0.018, -0.018, 1.036, 1.036), (1200, 800), id="1.8% past each edge"),
    ],
)
def test_the_place_is_found(true: Rect, size: tuple[int, int]) -> None:
    photo = scene(1)
    found = find_place(raw_of(photo), jpg_of(photo, true, size), "DSCF1")

    assert pixels_off(found.camera, true) < 0.3
    assert found.off * RAW[0] < 0.5


def test_pictures_larger_than_they_are_measured_at_are_reduced() -> None:
    photo, true = scene(1), Rect(0, 0.078125, 1, 0.84375)
    raw = np.repeat(np.repeat(raw_of(photo), 2, axis=0), 2, axis=1)
    found = find_place(raw, jpg_of(photo, true, (1920, 1080)), "DSCF1")
    assert pixels_off(found.camera, true) < 0.3


def test_a_bend_that_no_rectangle_can_say_is_reported() -> None:
    photo = scene(1)
    found = find_place(develop(photo), develop(photo, bend=0.004), "DSCF1")

    # The corners lie 2.9 pixels further out, and the nearest rectangle takes up most of that.
    assert 0.3 < found.off * RAW[0] < 2.9
    assert pixels_off(found.camera, WHOLE) < 3


def test_a_measured_raw_shows_what_the_cameras_picture_shows() -> None:
    """The shape stays put on the camera's picture, and the RAW is what moves."""
    photo, true = scene(1), Rect(0.004, 0.08, 0.992, 0.837)
    jpg, raw = jpg_of(photo, true, (1200, 675)), raw_of(photo)
    frame = frame_of(RAW, (1200, 675))
    place = find_place(raw, jpg, "DSCF1").raw_in(frame)
    shape = Shape(20, 30, crop=Rect(0.3, 0.3, 0.3, 0.3))

    on_jpg = np.array(cut(shape, (1200, 675), frame, frame.camera).corners)
    on_raw = np.array(cut(shape, RAW, frame, place).corners)

    laid = on_jpg / [1200, 675] * [true.width, true.height] + [true.left, true.top]
    assert np.abs(laid * RAW - on_raw).max() < 1.6
    # Without the measuring it would lie further off.
    assert np.abs(laid * RAW - np.array(cut(shape, RAW, frame, WHOLE).corners)).max() > 2


@pytest.mark.parametrize("other", [2, 3, 4, 5])
def test_two_photos_are_refused(other: int) -> None:
    with pytest.raises(PlaceError, match=r"^DSCF1: .* could not be laid on") as refused:
        find_place(raw_of(scene(1)), jpg_of(scene(other), WHOLE, RAW), "DSCF1")
    assert refused.value.hint is not None


@pytest.mark.parametrize(
    ("part", "size"),
    [
        pytest.param(Rect(0.01, 0, 1, 1), RAW, id="the whole frame, by 1%"),
        pytest.param(Rect(0.03, 0.02, 1, 1), RAW, id="the whole frame, by 3%"),
        pytest.param(Rect(0, 0.118125, 1, 0.84375), (1200, 675), id="16:9, by 4%"),
        pytest.param(Rect(0.046667, 0, 2 / 3, 1), (800, 800), id="1:1, by 12%"),
        pytest.param(Rect(0.26, 0.25, 0.5, 0.5), RAW, id="a zoom of 2, by 1%"),
    ],
)
def test_the_next_photo_of_a_series_is_refused_where_the_camera_moved(
    part: Rect, size: tuple[int, int]
) -> None:
    """A camera crops about the middle, so a picture from elsewhere is another photo's."""
    photo = scene(1)
    with pytest.raises(PlaceError, match=r"aside of the middle|could not be laid on"):
        find_place(raw_of(photo), jpg_of(photo, part, size), "DSCF1")


def test_a_picture_that_shows_much_more_than_the_raw_is_refused() -> None:
    photo = scene(1)
    larger = jpg_of(photo, Rect(-0.0235, -0.0235, 1.047, 1.047), RAW)
    with pytest.raises(PlaceError, match=r"reaches 2\.\d% past an edge"):
        find_place(raw_of(photo), larger, "DSCF1")


@pytest.mark.parametrize("bend", [0.015, 0.03])
def test_two_pictures_that_bend_differently_are_refused(bend: float) -> None:
    photo = scene(1)
    with pytest.raises(PlaceError, match="bend differently"):
        find_place(develop(photo), develop(photo, bend=bend), "DSCF1")


@pytest.mark.parametrize("part", [WHOLE, Rect(0.25, 0.25, 0.5, 0.5)])
def test_a_photo_with_little_to_hold_on_to_is_refused(part: Rect) -> None:
    empty = np.full_like(scene(1), 0.6)
    with pytest.raises(PlaceError, match="too little detail") as refused:
        find_place(grainy(raw_of(empty)), jpg_of(empty, part, RAW), "DSCF1")
    assert refused.value.hint is not None


def soft_scene(cells: tuple[int, int]) -> Floats:
    """Out of focus from edge to edge, as if it had this many pixels."""
    soft = scene(1)
    for band in range(3):
        light = Image.fromarray(soft[..., band].astype(np.float32)).resize(cells)
        soft[..., band] = np.asarray(light.resize((soft.shape[1], soft.shape[0])))
    return soft


@pytest.mark.parametrize("part", [WHOLE, Rect(0.25, 0.25, 0.5, 0.5)])
def test_a_soft_photo_is_measured(part: Rect) -> None:
    soft = soft_scene((60, 40))
    found = find_place(grainy(raw_of(soft)), jpg_of(soft, part, RAW), "DSCF1")
    assert pixels_off(found.camera, part) < 0.5


def test_a_photo_too_soft_to_measure_well_is_refused() -> None:
    """The nearest place lies 13 pixels off here."""
    soft = soft_scene((30, 20))
    with pytest.raises(PlaceError, match="too little detail"):
        find_place(grainy(raw_of(soft)), jpg_of(soft, Rect(0.25, 0.25, 0.5, 0.5), RAW), "DSCF1")


@pytest.mark.parametrize("part", [WHOLE, Rect(0.25, 0.25, 0.5, 0.5)])
def test_a_photo_that_is_mostly_sky_is_measured_by_the_rest(part: Rect) -> None:
    photo = scene(1)
    photo[: round(photo.shape[0] * 0.65)] = 0.6
    found = find_place(grainy(raw_of(photo)), jpg_of(photo, part, RAW), "DSCF1")
    assert pixels_off(found.camera, part) < 1


def test_what_is_no_photo_is_refused() -> None:
    with pytest.raises(ValueError, match="three colours of 8 or 16 bits"):
        find_place(np.zeros((9, 9), np.uint16), np.zeros((9, 9, 3), np.uint8), "DSCF1")
