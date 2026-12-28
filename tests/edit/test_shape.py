"""The maths of a shape: a turn, a perspective and a crop with no empty corner."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.edit.shape import (
    NO_SHAPE,
    RATIOS,
    WHOLE,
    Cut,
    Frame,
    Ratio,
    Rect,
    Shape,
    cut,
    frame_of,
    proportion,
    room,
    shown,
    turned,
    wanted,
)

type Floats = NDArray[np.float64]

CASES = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "shape-cases.json").read_text(encoding="utf-8")
)["cases"]
LYING, UPRIGHT = (7728, 5152), (5152, 7728)
#: The focal length that the module takes for granted, on a frame of 36 by 24 mm.
LENS = 1.62


def shape_of(document: dict[str, Any]) -> Shape:
    crop = document.get("crop")
    return Shape(**{**document, "crop": None if crop is None else Rect(**crop)})


def area(cut: Cut) -> float:
    """How much of the file's own area the result shows."""
    points = cut.corners
    pairs = zip(points, (*points[1:], points[0]), strict=True)
    return abs(sum(x * v - u * y for (x, y), (u, v) in pairs)) / 2


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_browser_and_the_server_cut_the_same(case: dict[str, Any]) -> None:
    frame = frame_of(tuple(case["raw"]), tuple(case["camera"]))
    is_camera = case["file"] == "camera"
    place = frame.camera if is_camera else Rect(**case["place"])

    ours = cut(shape_of(case["shape"]), tuple(case[case["file"]]), frame, place)

    assert [ours.width, ours.height] == case["size"]
    assert np.abs(np.array(ours.corners) - np.array(case["corners"])).max() < 0.01


@pytest.mark.parametrize(
    "size", [LYING, UPRIGHT, (1601, 1067), (1, 1), (1, 900), (3000, 7), (11648, 8736)]
)
def test_no_shape_is_the_whole_photo(size: tuple[int, int]) -> None:
    whole = cut(NO_SHAPE, size)

    assert (whole.width, whole.height, whole.is_copy) == (*size, True)
    assert whole.corners[0] == (0, 0)
    assert whole.corners[2] == size


@pytest.mark.parametrize("size", [LYING, UPRIGHT, (4032, 3024), (5000, 5000)])
@pytest.mark.parametrize("tenths", [1, 10, -33, 150])
def test_a_turned_photo_keeps_the_largest_crop_there_is(size: tuple[int, int], tenths: int) -> None:
    turned = cut(Shape(tenths), size)

    angle, long = math.radians(abs(tenths) / 10), max(size) / min(size)
    share = 1 / (math.cos(angle) + long * math.sin(angle))
    # Two edges are rounded inwards, and the long side then follows the short one's rounding.
    assert size[0] * share - 2 * max(1, size[0] / size[1]) < turned.width <= size[0] * share
    assert size[1] * share - 2 * max(1, size[1] / size[0]) < turned.height <= size[1] * share


@pytest.mark.parametrize("size", [LYING, UPRIGHT])
@pytest.mark.parametrize("lean", [(25, 0), (100, 0), (0, 50), (0, -100), (40, -30), (100, 100)])
def test_with_perspective_the_crop_is_within_a_hundredth_of_the_largest(
    size: tuple[int, int], lean: tuple[int, int]
) -> None:
    shape, frame = Shape(12, *lean), Frame(*size)
    half = frame.half
    sides = np.array(room(shape, frame, WHOLE))
    reach = np.abs(sides[:, 0]) * half[0] + np.abs(sides[:, 1]) * half[1]
    # The largest scale at each of many centres.
    x, y = np.meshgrid(np.linspace(-half[0], half[0], 401), np.linspace(-half[1], half[1], 401))
    left = sides[:, 2, None, None] - sides[:, 0, None, None] * x - sides[:, 1, None, None] * y
    largest = float((left / reach[:, None, None]).min(axis=0).max())

    assert shown(shape, frame, WHOLE).width == pytest.approx(largest, rel=0.01)


@pytest.mark.parametrize("size", [LYING, UPRIGHT, (12000, 2500), (3000, 3000)])
def test_every_crop_lies_inside_the_photo_and_keeps_its_proportions(size: tuple[int, int]) -> None:
    generator = np.random.default_rng(4)
    for _ in range(250):
        width, height = generator.uniform(0.02, 1, 2)
        left, top = generator.uniform(0, 1 - width), generator.uniform(0, 1 - height)
        whole = generator.integers(-100, 101, 3)
        crop = Rect(float(left), float(top), float(width), float(height))
        shape = Shape(int(whole[0] * 1.5), int(whole[1]), int(whole[2]), crop, "free")
        kept, result = shown(shape, Frame(*size), WHOLE), cut(shape, size)

        assert kept.width / kept.height == pytest.approx(width / height)
        assert 0 < kept.width <= width + 1e-9
        corners = np.array(result.corners)
        assert corners.min() > -0.02
        assert (corners.max(axis=0) < np.array(size) + 0.02).all()


def test_which_way_each_slider_goes() -> None:
    """Right turns clockwise, makes the top wider, and makes the right side taller."""
    left, right, _, _ = cut(Shape(50), LYING).corners
    # A line that rose to the right in the photo is level in the result.
    assert left[1] > right[1] + 300

    a, b, c, d = cut(Shape(0, 50), LYING).corners
    assert b[0] - a[0] < 0.9 * (c[0] - d[0])
    a, b, c, d = cut(Shape(0, 0, 50), LYING).corners
    assert c[1] - b[1] < 0.9 * (d[1] - a[1])


def test_a_small_crop_moves_and_a_large_one_shrinks() -> None:
    small = shown(Shape(100, crop=Rect(0, 0, 0.05, 0.05)), Frame(*LYING), WHOLE)
    large = shown(Shape(100, crop=Rect(0, 0, 0.95, 0.95)), Frame(*LYING), WHOLE)

    assert small.width > 0.04
    assert small.top > 0.01
    assert large.width < 0.85


@pytest.mark.parametrize("size", [LYING, UPRIGHT, (4032, 3024), (20000, 1000), (1000, 20000)])
def test_no_point_of_a_photo_reaches_the_horizon(size: tuple[int, int]) -> None:
    for turn in (-150, 0, 150):
        for vertical in (-100, 100):
            for horizontal in (-100, 100):
                result = cut(Shape(turn, vertical, horizontal), size)
                back = np.linalg.inv(np.array(result.matrix).reshape(3, 3))
                ends = [[x, y, 1] for x in (0, size[0]) for y in (0, size[1])]
                depth = np.array(ends) @ back[2] / back[2, 2]
                assert (depth > 0).all() or (depth < 0).all()


@pytest.mark.parametrize("size", [LYING, UPRIGHT, (4032, 3024)])
def test_the_furthest_perspective_is_strong_and_usable(size: tuple[int, int]) -> None:
    whole = size[0] * size[1]
    for shape in (Shape(0, 100), Shape(0, -100), Shape(0, 0, 100), Shape(0, 0, -100)):
        assert 0.45 < area(cut(shape, size)) / whole < 0.6
    for shape in (Shape(0, 100, 100), Shape(0, -100, 100)):
        assert area(cut(shape, size)) / whole > 0.5


@pytest.mark.parametrize("size", [LYING, UPRIGHT])
@pytest.mark.parametrize(
    ("tenths", "vertical", "horizontal"), [(0, 60, 0), (0, 0, -80), (0, 50, 50), (-30, 70, -40)]
)
def test_a_wall_photographed_askew_comes_out_square(
    size: tuple[int, int], tenths: int, vertical: int, horizontal: int
) -> None:
    """A camera of 35 mm is aimed off a wall of square tiles. The tiles have to be square again.

    The camera is made here from a rotation in space, with none of the module's formulas.
    """
    lean = 0.4 * np.array([-horizontal, vertical]) / 100
    amount = math.atan(LENS * float(np.hypot(*lean)))
    x, y = lean / np.hypot(*lean)
    cross = np.array([[0, 0, x], [0, 0, y], [-x, -y, 0]])
    aim = np.eye(3) - math.sin(amount) * cross + (1 - math.cos(amount)) * cross @ cross
    turn = math.radians(tenths / 10)
    level = np.array(
        [[math.cos(turn), -math.sin(turn), 0], [math.sin(turn), math.cos(turn), 0], [0, 0, 1]]
    )
    # Tiles round the middle of the wall as the camera has them, in pixels.
    tile = np.array([[0, 0], [0.1, 0], [0, 0.1]])
    rays = np.column_stack([tile / LENS, np.ones(3)]) @ aim @ level
    half = math.hypot(*size) / 2
    seen = rays[:, :2] / rays[:, 2:] * LENS * half + np.array(size) / 2

    back = np.linalg.inv(
        np.array(cut(Shape(tenths, vertical, horizontal), size).matrix).reshape(3, 3)
    )
    out = np.column_stack([seen, np.ones(3)]) @ back.T
    corner, right, below = out[:, :2] / out[:, 2:]

    across, down = right - corner, below - corner
    assert abs(across[1]) < 1e-6 * abs(across[0])
    assert abs(down[0]) < 1e-6 * abs(down[1])
    assert across[0] == pytest.approx(down[1])


# ---- One shape for a shot's two files ------------------------------------------------------------


@pytest.mark.parametrize("camera", [(7728, 5152), (7728, 4344), (5152, 5152), (2576, 2576)])
@pytest.mark.parametrize(
    "shape",
    [
        NO_SHAPE,
        Shape(25, 30, -20),
        Shape(crop=Rect(0.3, 0.3, 0.3, 0.4)),
        Shape(-15, crop=Rect(0.3, 0.3, 0.3, 0.4)),
        Shape(turn=1),
        Shape(25, 30, -20, Rect(0.3, 0.3, 0.4, 0.3), "3:2", turn=1),
        Shape(turn=2, ratio="1:1"),
        Shape(-15, crop=Rect(0.3, 0.3, 0.4, 0.3), ratio="free", turn=3),
    ],
)
def test_both_files_show_the_same_part_of_the_scene(shape: Shape, camera: tuple[int, int]) -> None:
    frame = frame_of(LYING, camera)
    on_camera, on_raw = cut(shape, camera, frame, frame.camera), cut(shape, LYING, frame, WHOLE)

    scale = frame.camera.width * LYING[0] / camera[0]
    start = np.array([frame.camera.left * LYING[0], frame.camera.top * LYING[1]])
    laid = np.array(on_camera.corners) * scale + start
    if shape == Shape(turn=1):
        # The JPG's bottom left comes to the top left.
        assert on_camera.corners[0] == (0, camera[1])
        assert (on_camera.width, on_camera.height) == (camera[1], camera[0])
    # Each is rounded inwards by less than a pixel of its own, along two sides.
    assert np.abs(laid - np.array(on_raw.corners)).max() < 1.6 * scale


def test_a_crop_larger_than_the_cameras_picture_shrinks_on_it_and_returns_with_the_raw() -> None:
    camera = (7728, 4344)
    frame = frame_of(LYING, camera)
    shape = Shape(crop=Rect(0.1, 0, 0.8, 1), ratio="free", beyond_camera=True)

    on_raw, on_camera = cut(shape, LYING, frame, WHOLE), cut(shape, camera, frame, frame.camera)

    assert (on_raw.width, on_raw.height) == (6182, 5152)
    # It is cut there. In a ratio it gets smaller, and keeps the ratio.
    assert (on_camera.width, on_camera.height) == (6182, 4344)
    drawn = Shape(crop=Rect(0.2, 0, 2 / 3, 1), ratio="1:1", beyond_camera=True)
    square = cut(drawn, camera, frame, frame.camera)
    assert square.width == square.height
    assert 4342 <= square.height <= 4344


@pytest.mark.parametrize("ratio", ["free", "original", "1:1", "4:3"])
@pytest.mark.parametrize("lean", [(30, 0, 0), (-110, 40, 0), (15, -60, 80)])
def test_a_crop_inside_the_cameras_edge_is_the_same_on_both_files(
    ratio: Ratio, lean: tuple[int, int, int]
) -> None:
    frame = frame_of(LYING, (7728, 4344))
    camera = frame.camera
    for left, top, width, height in ((0, 0, 1, 1), (0, 0.4, 0.7, 0.6), (0.5, 0.1, 0.2, 0.3)):
        crop = Rect(left, camera.top + top * camera.height, width, height * camera.height)
        shape = Shape(*lean, crop, ratio)
        assert shown(shape, frame, WHOLE) == shown(shape, frame, camera)


def test_only_a_crop_drawn_beyond_the_camera_has_the_room_of_the_raw() -> None:
    frame, crop = frame_of(LYING, (7728, 4344)), Rect(0.2, 0.06, 0.6, 0.6)
    inside = Shape(30, crop=crop, ratio="free")
    beyond = Shape(30, crop=crop, ratio="free", beyond_camera=True)

    assert shown(beyond, frame, WHOLE) == crop
    assert shown(inside, frame, WHOLE) == shown(inside, frame, frame.camera)
    assert shown(inside, frame, WHOLE).height < 0.6


def test_a_crop_stays_in_the_frame_where_the_raw_reaches_past_it() -> None:
    frame, raw = frame_of(LYING, (7728, 4344)), Rect(-0.05, -0.05, 1.1, 1.1)
    on_the_left = Shape(-72, 80, 68, Rect(0, 0, 0.32, 0.98), "free", False, True)
    on_the_right = Shape(-83, 74, 92, Rect(0.04, 0, 0.96, 0.1), "free", False, True)

    assert shown(on_the_left, frame, raw).left >= -1e-9
    kept = shown(on_the_right, frame, raw)
    assert kept.left + kept.width <= 1 + 1e-9


def test_a_small_jpg_moved_off_itself_still_has_a_crop() -> None:
    camera = (1500, 1500)
    frame = frame_of((12000, 1500), camera)
    for shape in (Shape(0, 26, 64), Shape(0, 26, -64), Shape(24, -86, -65), Shape(0, 100, 0)):
        corners = np.array(cut(shape, camera, frame, frame.camera).corners)
        assert np.ptp(corners, axis=0).min() > 100
        assert corners.min() > -0.02
        assert corners.max() < 1500.02


def test_a_raw_that_lacks_a_part_of_the_cameras_picture_stays_inside_itself() -> None:
    raw = Rect(0.004, 0.003, 0.992, 0.994)
    kept = shown(NO_SHAPE, Frame(*LYING), raw)
    assert kept.left >= raw.left - 1e-9
    assert kept.top + kept.height <= raw.top + raw.height + 1e-9


def test_original_means_the_cameras_edge_on_the_raw() -> None:
    frame = frame_of(LYING, (7728, 4344))
    assert cut(NO_SHAPE, LYING, frame, WHOLE).corners[0] == (0, 404)
    assert (
        cut(NO_SHAPE, LYING, frame, WHOLE).width,
        cut(NO_SHAPE, LYING, frame, WHOLE).height,
    ) == (7728, 4344)
    assert proportion(NO_SHAPE, frame) == pytest.approx(7728 / 4344)


# ---- Quarter turns ----------------------------------------------------------------------------


def drawn_by_hand(count: int, seed: int = 11) -> list[Shape]:
    """Shapes of all kinds as a document has them, with 6 decimals."""
    generator = np.random.default_rng(seed)
    shapes = []
    for each in range(count):
        left, top, right, bottom = (int(at) for at in generator.integers(0, 450_000, 4))
        width, height = 1_000_000 - left - right, 1_000_000 - top - bottom
        crop = Rect(*(share / 1_000_000 for share in (left, top, width, height)))
        straighten, vertical, horizontal = (int(at) for at in generator.integers(-100, 101, 3))
        shapes.append(
            Shape(
                straighten if each % 3 else 0,
                vertical if each % 3 else 0,
                horizontal if each % 3 else 0,
                None if each % 5 == 0 else crop,
                RATIOS[each % len(RATIOS)],
                bool(each % 2),
                bool(each % 5 and each % 4 == 0),
                int(generator.integers(0, 4)),
            )
        )
    return shapes


#: A frame, the file in it and where it lies: a file alone, a JPG that the camera cropped, a square
#: one, and the RAW beside each, which lies a little aside.
FILES = [
    (Frame(*size), size, WHOLE) for size in (LYING, UPRIGHT, (1601, 1067), (3000, 3000), (900, 7))
]
for beside in ((7728, 4344), (5152, 5152), (2576, 2576)):
    FILES.append((frame_of(LYING, beside), beside, frame_of(LYING, beside).camera))
    FILES.append((frame_of(LYING, beside), LYING, Rect(-0.0011, 0.0004, 1.0016, 1.0016)))


def test_four_quarters_give_the_same_shape_again() -> None:
    for shape in drawn_by_hand(2000):
        steps = [shape]
        for _ in range(4):
            steps.append(turned(steps[-1]))
        assert steps[4] == shape
        assert [each.turn for each in steps[:4]] == [(shape.turn + n) % 4 for n in range(4)]
        assert steps[3] == turned(shape, 3) == turned(shape, -1)
        crop = steps[1].crop
        if crop is not None:
            for name in ("left", "top", "width", "height"):
                share = getattr(crop, name)
                assert round(share, 6) == share
            assert crop.left + crop.width <= 1
            assert crop.top + crop.height <= 1


def test_a_quarter_turns_the_crop_and_makes_a_lean_of_one_side_one_of_the_next() -> None:
    """The top left goes to the top right, and what made the top wider makes the right side
    taller."""
    shape = Shape(12, 40, -30, Rect(0.1, 0.2, 0.5, 0.3), "3:2", True, True)

    assert turned(shape) == Shape(12, 30, 40, Rect(0.5, 0.1, 0.3, 0.5), "3:2", True, True, 1)
    assert turned(NO_SHAPE) == Shape(turn=1)


@pytest.mark.parametrize(("frame", "size", "place"), FILES)
def test_a_turned_shape_has_the_same_pixels_turned(
    frame: Frame, size: tuple[int, int], place: Rect
) -> None:
    for shape in drawn_by_hand(60):
        before, after = (cut(each, size, frame, place) for each in (shape, turned(shape)))

        assert after.of == size
        assert (after.width, after.height) == (before.height, before.width)
        assert after.is_copy == before.is_copy
        # The bottom left has come to the top left, and the others follow it.
        last, *others = reversed(before.corners)
        clockwise = (last, *reversed(others))
        assert np.abs(np.array(after.corners) - np.array(clockwise)).max() < 1e-6


@pytest.mark.parametrize(("frame", "size", "place"), FILES)
def test_all_of_a_shape_holds_for_the_photo_as_it_is_seen_after_the_turn(
    frame: Frame, size: tuple[int, int], place: Rect
) -> None:
    """What defines the turn (ADR-0053 §2): a file that somebody turned before, with the rest of
    the shape, shows the same. Only the odd pixel is left out at another side."""
    for shape in drawn_by_hand(60):
        ours = cut(shape, size, frame, place)
        n = shape.turn
        if frame.width * frame.camera.width == frame.height * frame.camera.height and n % 2:
            continue  # A square that somebody turned before is a square that lies on its side.
        seen = size if n % 2 == 0 else (size[1], size[0])
        there = cut(replace(shape, turn=0), seen, frame.turned(n), place.turned(n))

        assert abs(ours.width - there.width) <= 1
        assert abs(ours.height - there.height) <= 1
        # From the file as it was turned to the file itself, a quarter back each time.
        corners = np.array(there.corners)
        for width in (seen[0], seen[1], seen[0])[:n]:
            corners = np.column_stack([corners[:, 1], width - corners[:, 0]])
        assert np.abs(np.array(ours.corners) - corners).max() < 3.5


def test_a_ratio_lies_as_the_turned_photo_does() -> None:
    for size, upright in ((LYING, False), (UPRIGHT, True), ((3000, 3000), False)):
        for turn in range(4):
            for shape, long in (
                (Shape(ratio="3:2", turn=turn), 3 / 2),
                (Shape(ratio="4:3", turn=turn), 4 / 3),
                (Shape(ratio="16:9", turn=turn), 16 / 9),
            ):
                kept = cut(shape, size)
                stands = upright != (turn % 2 == 1)
                asked = 1 / long if stands else long
                assert kept.width / kept.height == pytest.approx(asked, rel=0.002)
                other = cut(replace(shape, ratio_turned=True), size)
                assert other.width / other.height == pytest.approx(1 / asked, rel=0.002)


def test_the_crop_on_the_screen_is_the_one_that_is_cut() -> None:
    """``shown`` works on the frame as it is seen, and ``cut`` on the file's."""
    for frame, _, place in FILES:
        for shape in drawn_by_hand(40):
            seen = shown(shape, frame.turned(shape.turn), place.turned(shape.turn))
            flat = shown(turned(shape, -shape.turn), frame, place).turned(shape.turn)
            for name in ("left", "top", "width", "height"):
                assert getattr(seen, name) == pytest.approx(getattr(flat, name), abs=1e-7)


# ---- Whole pixels --------------------------------------------------------------------------------


def test_a_square_has_equal_sides_and_other_ratios_the_nearest_size() -> None:
    generator = np.random.default_rng(6)
    for each in range(1000):
        width, height = generator.uniform(0.05, 1, 2)
        left, top = generator.uniform(0, 1 - width), generator.uniform(0, 1 - height)
        crop = Rect(float(left), float(top), float(width), float(height))
        size = (int(generator.integers(200, 5000)), int(generator.integers(200, 5000)))
        ratio: Ratio = ("1:1", "3:2", "4:3", "16:9")[each % 4]
        shape = Shape(int(generator.integers(-150, 151)), crop=crop, ratio=ratio)
        result, asked = cut(shape, size), proportion(shape, Frame(*size))

        assert asked is not None
        if ratio == "1:1":
            assert result.width == result.height
        off = (result.width - result.height * asked, result.height - result.width / asked)
        assert min(abs(off[0]), abs(off[1])) <= 0.5 + 1e-9


@pytest.mark.parametrize("ratio", ["free", "1:1"])
@pytest.mark.parametrize(
    "crop", [Rect(0.284256, 0.861866, 0.006125, 0.001983), Rect(0.9999, 0.9999, 1e-4, 1e-4)]
)
def test_a_crop_under_a_pixel_is_one_pixel_of_the_file(ratio: Ratio, crop: Rect) -> None:
    file = (200, 113)
    frame = frame_of((200, 300), file)
    # A pixel is larger than the crop, so a turned one can reach past the photo with a part of it.
    for turn, past in ((0, 0.0), (3, 0.5)):
        result = cut(Shape(turn, crop=crop, ratio=ratio), file, frame, frame.camera)
        assert result.height == 1
        assert result.width == 1
        corners = np.array(result.corners)
        assert corners.min() >= -past
        assert (corners.max(axis=0) <= np.array(file) + past).all()


# ---- Ratios and what is refused ------------------------------------------------------------------


def test_a_ratio_lies_as_the_photo_does_and_the_other_way_when_turned() -> None:
    lying, upright = Frame(*LYING), Frame(*UPRIGHT)
    assert proportion(Shape(ratio="16:9"), lying) == pytest.approx(16 / 9)
    assert proportion(Shape(ratio="16:9"), upright) == pytest.approx(9 / 16)
    assert proportion(Shape(ratio="3:2", ratio_turned=True), upright) == pytest.approx(3 / 2)
    assert proportion(Shape(ratio="free", crop=WHOLE), lying) is None
    for ratio in RATIOS:
        for swapped in (False, True):
            shape = Shape(ratio=ratio, ratio_turned=swapped)
            asked, kept = proportion(shape, lying), wanted(shape, lying)
            assert kept.width * LYING[0] / (kept.height * LYING[1]) == pytest.approx(asked)
            assert max(kept.width, kept.height) == pytest.approx(1)


@pytest.mark.parametrize(
    ("asked", "said"),
    [
        ({"turn": 4}, "turn is 4"),
        ({"turn": -1}, "turn is -1"),
        ({"straighten": 151}, "straighten is 151"),
        ({"vertical": -101}, "vertical is -101"),
        ({"horizontal": 101}, "horizontal is 101"),
        ({"ratio": "5:4"}, "the ratio is '5:4'"),
        ({"crop": Rect(-0.1, 0, 0.5, 0.5)}, "does not lie inside"),
        ({"crop": Rect(0.6, 0, 0.5, 0.5)}, "does not lie inside"),
        ({"crop": Rect(0, 0, 0.5, 0)}, "does not lie inside"),
        ({"crop": Rect(0, 0, math.nan, 1)}, "does not lie inside"),
        ({"beyond_camera": True}, "there is no crop"),
    ],
)
def test_a_shape_out_of_bounds_is_refused(asked: dict[str, Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        Shape(**asked)


def test_a_frame_without_pixels_is_refused() -> None:
    with pytest.raises(ValueError, match="holds no photo"):
        Frame(0, 100)
