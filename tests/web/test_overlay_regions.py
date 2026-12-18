"""The depth bands as filled areas: ``depth.regions`` of the overlay (D36, ``docs/api.md`` §4.17).

Each region is a list of closed outlines that SVG's ``evenodd`` rule fills as exactly that
band's area. The tests fill them here the same way, by the crossing rule at the centre of each
cell of a fine grid, and check three things on generated band maps: each region covers about
its band's cells, the regions tile the photo with no overlap and no gap, and every point of an
outline off the photo's edge is a point of a line in ``lines``.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.web.overlay import (
    PHOTO,
    TOLERANCE,
    _around,
    _corners_between,
    closed_along_edge,
    depth_of,
    evenodd,
)

type Outline = list[list[float]]

#: The fine grid the regions are filled on, in samples down and across.
GRID = (400, 600)
#: How far a region's area may be from its band's cells, as a share of the photo. Softening
#: rounds a band's corners by about a cell, and a cell of a 40 by 60 map is 0.0004.
AREA = 0.006


def filled(outlines: list[Outline], grid: tuple[int, int] = GRID) -> NDArray[np.bool_]:
    """Which samples ``evenodd`` puts inside: an odd count of edges to their left."""
    rows, columns = grid
    x, y = np.meshgrid((np.arange(columns) + 0.5) / columns, (np.arange(rows) + 0.5) / rows)
    inside = np.zeros(grid, dtype=bool)
    for outline in outlines:
        points = np.asarray(outline, dtype=np.float64)
        for (x1, y1), (x2, y2) in pairwise(points):
            if y1 == y2:
                continue
            crosses = (y1 > y) != (y2 > y)
            across = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            inside ^= crosses & (x < across)
    return inside


def regions_of(labels: NDArray[np.uint8]) -> tuple[dict[str, Any], dict[str, NDArray[np.bool_]]]:
    depth = depth_of(labels, None)
    return depth, {region["band"]: filled(region["outlines"]) for region in depth["regions"]}


def assert_tiles(labels: NDArray[np.uint8], *, area: float = AREA) -> dict[str, Any]:
    """The regions cover their bands, tile the photo and follow the lines. Returns the depth."""
    depth, areas = regions_of(labels)
    names = [band["band"] for band in depth["bands"]]
    assert [region["band"] for region in depth["regions"]] == names
    for region in depth["regions"]:
        for outline in region["outlines"]:
            assert outline[0] == outline[-1], "every outline is closed"
            assert len(outline) >= 4
            assert all(0.0 <= value <= 1.0 for point in outline for value in point)
    # Each region about its band's cells.
    for band in depth["bands"]:
        assert areas[band["band"]].mean() == pytest.approx(band["share"], abs=area), band
    # The regions tile the photo: every sample in exactly one, but for slivers no wider than
    # the simplification's tolerance where two separately simplified lines run side by side.
    times = np.sum([area.astype(np.int64) for area in areas.values()], axis=0)
    slivers = float(np.mean(times != 1))
    assert slivers <= 4 * TOLERANCE, slivers
    # Every outline point off the photo's edge lies on one of the lines.
    on_lines = {tuple(point) for line in depth["lines"] for point in line}
    for region in depth["regions"]:
        for outline in region["outlines"]:
            for point in outline:
                x, y = point
                assert x in (0.0, 1.0) or y in (0.0, 1.0) or tuple(point) in on_lines, point
    return depth


def blank(band: int, shape: tuple[int, int] = (40, 60)) -> NDArray[np.uint8]:
    return np.full(shape, band, dtype=np.uint8)


# --- shapes -----------------------------------------------------------------------------------


def test_three_horizontal_bands_are_three_strips() -> None:
    labels = blank(1)
    labels[:10] = 2
    labels[30:] = 0

    depth = assert_tiles(labels)

    foreground, middle, background = depth["regions"]
    assert foreground["band"] == "foreground" and background["band"] == "background"
    # Each strip is one outline: two lines' worth of points and the photo's corners.
    assert len(foreground["outlines"]) == 1
    assert len(background["outlines"]) == 1
    assert len(middle["outlines"]) == 2
    (strip,) = foreground["outlines"]
    assert [0.0, 1.0] in strip and [1.0, 1.0] in strip
    assert all(y >= 0.74 for _, y in strip)


def test_a_wavy_ground_tiles_as_well() -> None:
    rows, columns = np.mgrid[0:48, 0:72]
    wave = 3 * np.sin(columns / 7)
    labels = np.ones((48, 72), dtype=np.uint8)
    labels[rows < 14 + wave] = 2
    labels[rows >= 34 - wave] = 0

    assert_tiles(labels)


def test_a_hole_in_a_band_is_left_out_of_it_and_filled_by_the_band_inside() -> None:
    labels = blank(1)
    labels[:10] = 2
    labels[18:26, 20:35] = 0  # a foreground island inside the middle
    labels[32:] = 0

    depth = assert_tiles(labels)

    _, areas = regions_of(labels)
    # The island's middle is the foreground's, not the middle band's.
    assert areas["foreground"][220, 275] and not areas["middle"][220, 275]
    foreground = depth["regions"][0]
    assert len(foreground["outlines"]) == 2  # the strip at the bottom and the island


def test_a_background_hole_through_two_bands_alone() -> None:
    labels = blank(0)
    labels[12:28, 18:42] = 2

    depth = assert_tiles(labels)

    assert [region["band"] for region in depth["regions"]] == ["foreground", "background"]
    foreground, background = depth["regions"]
    (ring,) = background["outlines"]
    # The foreground is the photo with the ring cut out of it.
    assert foreground["outlines"] == [PHOTO, ring]
    assert [0.0, 0.0] not in ring and [1.0, 1.0] not in ring


def test_a_band_that_touches_one_side_only_is_closed_along_that_side() -> None:
    labels = blank(2)
    labels[:, :] = 1
    labels[:8] = 2
    labels[12:30, 44:] = 0

    depth = assert_tiles(labels)

    (outline,) = depth["regions"][0]["outlines"]
    assert max(x for x, _ in outline) == 1.0
    assert min(x for x, _ in outline) > 0.7
    # It touches no corner of the photo.
    assert all(point not in outline for point in ([1.0, 0.0], [1.0, 1.0]))


def test_a_band_across_a_corner_walks_round_the_other_three() -> None:
    rows, columns = np.mgrid[0:40, 0:60]
    labels = np.where(rows + columns < 20, 0, 2).astype(np.uint8)

    depth = assert_tiles(labels)

    foreground, background = depth["regions"]
    (corner,) = foreground["outlines"]
    assert [0.0, 0.0] in corner
    (rest,) = background["outlines"]
    assert all(point in rest for point in ([1.0, 0.0], [1.0, 1.0], [0.0, 1.0]))
    assert [0.0, 0.0] not in rest


def test_bands_down_the_sides_wrap_past_the_top_left_corner() -> None:
    labels = blank(1)
    labels[:, :15] = 0
    labels[:, 45:] = 2

    assert_tiles(labels)


def test_with_the_middle_band_empty_there_are_two_regions_that_share_one_line() -> None:
    labels = blank(2)
    labels[25:] = 0

    depth = assert_tiles(labels)

    assert len(depth["lines"]) == 1
    foreground, background = depth["regions"]
    assert (foreground["band"], background["band"]) == ("foreground", "background")
    (line,) = depth["lines"]
    for region in (foreground, background):
        (outline,) = region["outlines"]
        assert all(point in outline for point in line)


@pytest.mark.parametrize(("band", "name"), [(0, "foreground"), (1, "middle"), (2, "background")])
def test_one_band_alone_is_the_whole_photo(band: int, name: str) -> None:
    depth = assert_tiles(blank(band))

    assert depth["lines"] == []
    assert depth["regions"] == [{"band": name, "outlines": [PHOTO]}]


def test_a_band_too_small_to_survive_the_softening_has_no_outline() -> None:
    labels = blank(2)
    labels[20, 30] = 0

    depth = depth_of(labels, None)

    assert [band["band"] for band in depth["bands"]] == ["foreground", "background"]
    assert depth["regions"] == [
        {"band": "foreground", "outlines": []},
        {"band": "background", "outlines": [PHOTO]},
    ]


def test_a_map_of_odd_shape_tiles_too() -> None:
    generator = np.random.default_rng(7)
    small = generator.integers(0, 3, size=(6, 9)).astype(np.uint8)
    labels = np.kron(small, np.ones((6, 6), dtype=np.uint8))

    # Many small blocks: softening rounds every one of their corners, so the areas drift more.
    assert_tiles(labels, area=0.02)


# --- the pieces -------------------------------------------------------------------------------


def test_a_point_stands_round_the_edge_clockwise_from_the_top_left() -> None:
    assert _around([0.25, 0.0]) == 0.25
    assert _around([1.0, 0.5]) == 1.5
    assert _around([0.25, 1.0]) == 2.75
    assert _around([0.0, 0.5]) == 3.5
    with pytest.raises(ValueError, match="not on the photo's edge"):
        _around([0.5, 0.5])


def test_the_corners_passed_between_two_points_of_the_edge() -> None:
    assert _corners_between(0.2, 0.8) == []
    assert _corners_between(0.5, 2.5) == [[1.0, 0.0], [1.0, 1.0]]
    assert _corners_between(3.5, 0.5) == [[0.0, 0.0]]
    assert _corners_between(2.5, 1.5) == [[0.0, 1.0], [0.0, 0.0], [1.0, 0.0]]


def test_no_line_closes_the_whole_photo_or_nothing_by_its_corner() -> None:
    ring = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.4]]
    assert closed_along_edge([ring], corner_inside=True) == [PHOTO, ring]
    assert closed_along_edge([ring], corner_inside=False) == [ring]
    # A ring too small to enclose anything is left out.
    assert closed_along_edge([[[0.5, 0.5], [0.5, 0.5]]], corner_inside=False) == []


def test_a_run_simplified_flat_onto_the_edge_encloses_nothing_and_is_left_out() -> None:
    # A bump of a band at the top edge, lower than the tolerance, simplifies to the edge itself.
    flat = [[0.2, 0.0], [0.8, 0.0]]
    assert closed_along_edge([flat], corner_inside=False) == []
    assert closed_along_edge([flat], corner_inside=True) == [
        [[0.2, 0.0], [0.8, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0], [0.2, 0.0]]
    ]


def test_equal_outlines_cancel_in_pairs() -> None:
    ring = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.4]]
    assert evenodd([PHOTO, PHOTO]) == []
    assert evenodd([PHOTO, ring, PHOTO]) == [ring]
    assert evenodd([ring, PHOTO, ring, ring]) == [PHOTO, ring]
