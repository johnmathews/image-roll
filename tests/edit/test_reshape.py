"""A photo cut to its shape, pixel by pixel."""

from __future__ import annotations

import tracemalloc
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageOps

from image_roll.edit.reshape import _mixed, reshaped
from image_roll.edit.shape import NO_SHAPE, Cut, Frame, Rect, Shape, cut, frame_of, turned

type Pixels = NDArray[np.uint16]
type Floats = NDArray[np.float64]

SIZE = (900, 600)
GREY, SWING = 32768, 20000


def places(result: Cut) -> tuple[Floats, Floats]:
    """Where the middle of each pixel of the result lies in the photo."""
    down, across = np.mgrid[0 : result.height, 0 : result.width] + 0.5
    points = np.stack([across, down, np.ones_like(across)])
    x, y, depth = np.tensordot(np.array(result.matrix).reshape(3, 3), points, axes=1)
    return x / depth, y / depth


def waves(x: Floats, y: Floats, across: float, down: float) -> Floats:
    """A pattern with this many waves for each pixel, in each direction."""
    swing: Floats = np.sin(2 * np.pi * (across * x + down * y))
    return GREY + SWING * swing


def photo_of(across: float, down: float, size: tuple[int, int] = SIZE) -> Pixels:
    y, x = np.mgrid[0 : size[1], 0 : size[0]] + 0.5
    return np.repeat(np.rint(waves(x, y, across, down))[..., None], 3, axis=2).astype(np.uint16)


def noise(size: tuple[int, int] = SIZE) -> Pixels:
    generator = np.random.default_rng(3)
    return generator.integers(0, 65536, (size[1], size[0], 3), dtype=np.uint16)


def test_no_shape_leaves_the_pixels_alone() -> None:
    photo = noise()
    result = reshaped(photo, cut(NO_SHAPE, SIZE))

    assert np.array_equal(result, photo)
    assert not np.shares_memory(result, photo)


@pytest.mark.parametrize("place", [Rect(0, 0, 1, 1), Rect(-0.0013, 0.0007, 1.0021, 1.0021)])
def test_a_crop_alone_copies_pixels(place: Rect, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr("image_roll.edit.reshape._mixed")
    photo = noise()
    asked = cut(Shape(crop=Rect(0.123456, 0.2, 0.5, 0.512345)), SIZE, Frame(*SIZE), place)
    result = reshaped(photo, asked)

    left, top = (round(at) for at in asked.corners[0])
    assert asked.is_copy
    assert 100 < left < 120
    assert np.array_equal(result, photo[top : top + asked.height, left : left + asked.width])


@pytest.mark.parametrize("quarters", [1, 2, 3])
@pytest.mark.parametrize(
    "crop", [None, Rect(0.123456, 0.2, 0.5, 0.512345), Rect(0.9999, 0.0001, 1e-4, 1e-4)]
)
def test_quarter_turns_copy_pixels(
    quarters: int, crop: Rect | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr("image_roll.edit.reshape._mixed")
    photo = noise()
    shape = Shape(crop=crop, ratio="free")
    before = reshaped(photo, cut(shape, SIZE))
    result = reshaped(photo, cut(turned(shape, quarters), SIZE))

    assert np.array_equal(result, np.rot90(before, -quarters))
    assert result.flags.c_contiguous
    assert not np.shares_memory(result, photo)
    if crop is None:
        assert np.array_equal(result, np.rot90(photo, -quarters))


#: How far a picture of the turned shape can be from the picture turned, of 65,535. Each pixel is
#: worked out at the same place of the photo, and only the last digits of that place differ. They
#: can lead to the next line of the kernel's table, which is so much at most. On an Apple laptop
#: 450 pictures had no such pixel.
KERNEL = 40


@pytest.mark.parametrize(
    "shape",
    [
        Shape(1),
        Shape(-37, crop=Rect(0.1, 0.05, 0.7, 0.8), ratio="free"),
        Shape(0, 60, 0),
        Shape(0, 0, -45, ratio="16:9"),
        Shape(26, 46, -12, Rect(0.2, 0.1, 0.6, 0.6), "4:3"),
        Shape(150, -100, 100, Rect(0, 0, 0.5, 1), "3:2", True),
    ],
)
def test_the_picture_of_a_turned_shape_is_the_picture_turned(shape: Shape) -> None:
    photo = noise()
    before = reshaped(photo, cut(shape, SIZE)).astype(np.int64)
    for quarters in (1, 2, 3, 4):
        result = reshaped(photo, cut(turned(shape, quarters), SIZE))
        assert np.abs(result - np.rot90(before, -quarters)).max() <= KERNEL * (quarters < 4)


def test_a_file_that_was_turned_before_shows_the_same() -> None:
    """The definition, and no formula of the turn: the photo is turned first, then all the rest."""
    photo, shape = photo_of(0.013, 0.021), Shape(26, 46, -12, Rect(0.2, 0.1, 0.6, 0.6), "free")
    on_its_side = np.rot90(photo, -1)
    there = reshaped(on_its_side, cut(shape, (SIZE[1], SIZE[0])))
    ours = reshaped(photo, cut(replace(shape, turn=1), SIZE))

    assert ours.shape == there.shape
    assert np.abs(ours.astype(np.int64) - there).max() < 0.1 * SWING


@pytest.mark.parametrize(
    "shape",
    [Shape(1), Shape(-150), Shape(0, 100), Shape(0, 0, -70), Shape(40, 60, 30, Rect(0, 0, 0.5, 1))],
)
def test_each_pixel_comes_from_its_place(shape: Shape) -> None:
    asked = cut(shape, SIZE)
    result = reshaped(photo_of(0.013, 0.021), asked)

    wanted = waves(*places(asked), 0.013, 0.021)
    assert result.shape == (asked.height, asked.width, 3)
    assert np.abs(result[3:-3, 3:-3, 1] - wanted[3:-3, 3:-3]).max() < 0.01 * SWING
    # Up to the border too, so there is no empty corner.
    assert np.abs(result[..., 1] - wanted).max() < 0.1 * SWING


@pytest.mark.parametrize("waves_a_pixel", [(0.3, 0.0), (0.0, 0.3), (0.2, 0.2)])
def test_a_fine_pattern_stays_as_sharp_as_it_was(waves_a_pixel: tuple[float, float]) -> None:
    """A wave of about 3.3 pixels, turned by 3.3 degrees."""
    asked = cut(Shape(33), SIZE)
    result = reshaped(photo_of(*waves_a_pixel), asked)[8:-8, 8:-8, 0] - float(GREY)

    wanted = waves(*places(asked), *waves_a_pixel)[8:-8, 8:-8] - GREY
    kept = float((result * wanted).sum() / (wanted * wanted).sum())
    assert 0.97 < kept < 1.03
    assert float(np.sqrt(((result - wanted) ** 2).mean() / (wanted**2).mean())) < 0.05


def test_a_pattern_too_fine_for_a_part_that_shrinks_fades_and_makes_no_other() -> None:
    asked = cut(Shape(0, 100, crop=Rect(0, 0.8, 1, 0.2), ratio="free"), SIZE)
    x, _ = places(asked)
    apart = float(np.diff(x[-1])[0])
    assert apart > 1.3

    fine, coarse = reshaped(photo_of(0.48, 0), asked), reshaped(photo_of(0.05, 0), asked)

    # 0.48 waves a pixel are 0.63 here, where a picture can hold 0.5. What stays shows as a
    # coarser pattern that the photo does not have.
    assert fine[-20:].std() < 0.13 * coarse[-20:].std()
    assert abs(float(fine[-20:].mean()) - GREY) < 0.01 * GREY


def test_a_hard_edge_stays_within_black_and_white() -> None:
    photo = np.zeros((SIZE[1], SIZE[0], 3), dtype=np.uint16)
    photo[:, 450:] = 65535
    result = reshaped(photo, cut(Shape(20), SIZE))

    assert (result[:, :300] == 0).all()
    assert (result[:, -300:] == 65535).all()
    # The kernel swings a little past both ends beside the edge. It must not come round again.
    x, _ = places(cut(Shape(20), SIZE))
    assert result[x < 449].max() < 8000
    assert result[x > 451].min() > 57000


def test_the_number_of_threads_changes_no_pixel() -> None:
    photo, asked = noise((1500, 1000)), cut(Shape(-21, 30), (1500, 1000))
    assert np.array_equal(reshaped(photo, asked, threads=1), reshaped(photo, asked, threads=3))


@pytest.mark.parametrize("size", [(1, 1), (1, 40), (40, 1), (5, 4)])
def test_a_tiny_photo_has_a_result(size: tuple[int, int]) -> None:
    photo = np.full((size[1], size[0], 3), 4321, dtype=np.uint16)
    result = reshaped(photo, cut(Shape(50, 50, 50), size))
    assert result.size > 0
    assert (result == 4321).all()


def test_the_memory_beside_the_result_does_not_grow_with_the_photo() -> None:
    def extra(width: int) -> int:
        photo = np.full((1000, width, 3), 9000, dtype=np.uint16)
        asked = cut(Shape(5, 100), (width, 1000))
        tracemalloc.start()
        try:
            result = reshaped(photo, asked, threads=2)
            return tracemalloc.get_traced_memory()[1] - result.nbytes
        finally:
            tracemalloc.stop()

    small, large = extra(2000), extra(6000)

    assert large < 100 * 2**20
    assert large < small * 1.3


@pytest.mark.parametrize("orientation", [3, 6, 8])
def test_a_photo_that_the_camera_marked_as_turned_is_cut_as_it_is_seen(
    tmp_path: Path, orientation: int
) -> None:
    """The sensor's rows are stored, and a tag says how to turn them."""
    seen = (noise((300, 200)) >> 8).astype(np.uint8)
    quarters = {3: 2, 6: 1, 8: 3}[orientation]
    exif = Image.Exif()
    exif[0x0112] = orientation
    Image.fromarray(np.rot90(seen, quarters)).save(tmp_path / "a.png", exif=exif)

    with Image.open(tmp_path / "a.png") as file:
        stored, upright = file.size, ImageOps.exif_transpose(file)
    assert (stored == (300, 200)) is (orientation == 3)
    asked = cut(Shape(20, 40, 0, Rect(0, 0, 0.6, 0.6)), upright.size)
    photo = np.asarray(upright).astype(np.uint16) * 257

    assert np.array_equal(reshaped(photo, asked), reshaped(seen.astype(np.uint16) * 257, asked))
    # A person's own turn comes on top of the camera's.
    once_more = reshaped(photo, cut(Shape(turn=1), upright.size))
    assert np.array_equal(once_more, np.rot90(seen, -1).astype(np.uint16) * 257)


def test_a_turned_view_is_copied_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """``np.rot90`` gives a view whose pixels do not lie in one row."""
    seen: list[Pixels] = []

    def mixed(photo: Pixels, *rest: Any) -> Pixels:
        seen.append(photo)
        return _mixed(photo, *rest)

    monkeypatch.setattr("image_roll.edit.reshape._mixed", mixed)
    photo = np.rot90(noise())
    asked = cut(Shape(20), (SIZE[1], SIZE[0]))
    result = reshaped(photo, asked)

    assert len(seen) > 5
    assert all(each is seen[0] and each.flags.c_contiguous for each in seen)
    assert np.array_equal(result, reshaped(photo.copy(), asked))


def test_a_crop_under_a_pixel_gives_a_picture() -> None:
    frame = frame_of((200, 300), (200, 113))
    shape = Shape(crop=Rect(0.284256, 0.861866, 0.006125, 0.001983), ratio="1:1")
    photo = noise((200, 113))
    result = reshaped(photo, cut(shape, (200, 113), frame, frame.camera))
    assert np.array_equal(result, photo[112:113, 57:58])


def test_a_cut_for_another_picture_is_refused() -> None:
    with pytest.raises(ValueError, match="for a picture of 600 by 900 pixels, and this one has"):
        reshaped(noise(), cut(Shape(10), (600, 900)))
    with pytest.raises(ValueError):
        reshaped(noise().astype(np.uint8), cut(Shape(10), SIZE))
