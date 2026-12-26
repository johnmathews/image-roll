"""A shot's composition overlay as the review app draws it: boxes, outlines and lines.

The analysis keeps each photo's subject mask, detector boxes and depth bands in the preview
cache (``image_roll.analysis.preview.write_overlay``). This module reads that file and turns it
into what option A of the overlay draws (mockup 261218-composition-overlay): every position a
fraction of the photo's width and height, the subject's outline, the lines between the depth
bands and the area each band covers traced here, so the app draws paths and does no image work.
``docs/api.md`` §4.17.

The path of the file is never taken from the request. It comes from the shot's catalogue rows,
and must lie inside ``Settings.previews`` once every link is followed, as a preview must.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.analysis.depth import BAND_NAMES, DEPTH_BANDS, subject_band
from image_roll.analysis.detection import DETECTIONS, Role, subject_cells, unpack
from image_roll.analysis.preview import overlay_path, read_overlay
from image_roll.analysis.subject import SUBJECT_MASK
from image_roll.catalogue.models import ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.preview_cache import inside

type Json = dict[str, Any]
type Point = tuple[float, float]
type Line = list[Point]
#: A traced line as the payload carries it: ``[x, y]`` pairs, as JSON has no tuple.
type Path = list[list[float]]

#: The roles the overlay draws, in the mockup's words' order. Minor boxes, far from the subject
#: and small, and the boxes of a shot with no subject are not drawn (brand-design.md §10, 92).
DRAWN_ROLES: tuple[Role, ...] = (Role.SUBJECT, Role.SUPPORTING, Role.COMPETING)
#: The mask's level that is the subject's edge: half a cell (``composition.CELL_THRESHOLD``).
MASK_LEVEL = 128.0
#: How far a traced point may stray from the straight line that replaces it, as a fraction of
#: the photo: under a pixel of a 390px phone's photo, and it halves a mask outline's points.
TOLERANCE = 0.002
#: Places kept in every fraction: a tenth of a pixel on a 2048px preview is more than enough.
PLACES = 4
#: The sides of the photo, as the overlay's tags name them.
SIDES = ("top", "right", "bottom", "left")

_Key = tuple[str, int, int]


def overlay_response(settings: Settings, catalogue: Catalogue, shot_id: int) -> Json:
    """The shot's overlay, or ``{"overlay": null}`` when it has none to draw.

    An unknown shot raises the catalogue's not-found error. A video, a shot with no preview or
    no analysis, one analysed before the overlay was kept, and one whose file was deleted or is
    damaged all have none: that is a normal state of a shot, never an error.
    """
    shot = catalogue.get_shot(shot_id)
    if shot.shape is ShotShape.VIDEO:
        return {"overlay": None}
    path = overlay_path(settings, catalogue, shot.id)
    if path is None or not inside(settings, path):
        return {"overlay": None}
    parts = read_overlay(path)
    return {"overlay": overlay_payload(parts) if parts else None}


def overlay_payload(parts: dict[str, NDArray[Any]]) -> Json:
    """What the app draws from an overlay's parts. A part the file lacks is ``None``."""
    mask = parts.get(SUBJECT_MASK)
    bands = parts.get(DEPTH_BANDS)
    detections = parts.get(DETECTIONS)
    grid = mask if mask is not None else bands
    return {
        "aspect": None if grid is None else _round(grid.shape[1] / grid.shape[0]),
        "objects": None if detections is None else objects_of(detections),
        "subject": None if mask is None else subject_of(mask),
        "depth": None if bands is None else depth_of(bands, mask),
    }


def objects_of(detections: NDArray[Any]) -> list[Json]:
    """The boxes the overlay draws, in their order: corners, class and role."""
    drawn: list[Json] = []
    for found in unpack(detections):
        if found.role not in DRAWN_ROLES:
            continue
        box = found.box
        drawn.append(
            {
                "left": _round(box.left),
                "top": _round(box.top),
                "right": _round(box.right),
                "bottom": _round(box.bottom),
                "name": box.name,
                "role": str(found.role),
            }
        )
    return drawn


def subject_of(mask: NDArray[np.uint8]) -> Json:
    """The subject's outline, its box and where it meets the photo's edge, or no subject."""
    cells = subject_cells(mask)
    if cells is None:
        return {"outlines": [], "box": None, "edges": []}
    rows, columns = mask.shape
    padded = np.pad(np.asarray(mask, dtype=np.float64), 1, constant_values=0.0)
    found_rows = np.flatnonzero(cells.any(axis=1))
    found_columns = np.flatnonzero(cells.any(axis=0))
    return {
        "outlines": _traced(padded, MASK_LEVEL, (rows, columns)),
        "box": [
            _round(found_columns[0] / columns),
            _round(found_rows[0] / rows),
            _round((found_columns[-1] + 1) / columns),
            _round((found_rows[-1] + 1) / rows),
        ],
        "edges": edges_of(cells),
    }


def edges_of(cells: NDArray[np.bool_]) -> list[Json]:
    """Each stretch of a photo's side the subject's cells touch, as fractions along that side."""
    sides = {
        "top": cells[0, :],
        "right": cells[:, -1],
        "bottom": cells[-1, :],
        "left": cells[:, 0],
    }
    found: list[Json] = []
    for side in SIDES:
        along = sides[side]
        length = along.size
        start: int | None = None
        for index, touches in enumerate([*along.tolist(), False]):
            if touches and start is None:
                start = index
            elif not touches and start is not None:
                found.append(
                    {"side": side, "from": _round(start / length), "to": _round(index / length)}
                )
                start = None
    return found


def depth_of(bands: NDArray[np.uint8], mask: NDArray[np.uint8] | None) -> Json:
    """Where one band meets the next, the area each band covers, and each band's share and place.

    ``lines`` and ``regions`` come from the same traces: the softened maps of ``labels >= 1``
    (the middle and the background) and ``labels >= 2`` (the background). Each region's
    outlines are built from those lines, closed along the photo's edge, so a fill never
    disagrees with its line and two neighbouring regions share the line between them.
    """
    labels = np.asarray(bands, dtype=np.uint8)
    rows, columns = labels.shape
    held = None if mask is None or mask.shape != labels.shape else subject_band(labels, mask)
    lines: list[Path] = []
    # The line round the foreground, then the line round the background: between them every
    # place where two bands meet. Each map is softened a cell so the line follows the bands'
    # shape and not the cells' steps.
    # With the middle band empty the two are one line, traced once.
    splits = [labels >= 1, labels >= 2]
    if np.array_equal(splits[0], splits[1]):
        splits.pop()
    # Each split's area, and the rest of the photo beside it, as outlines for ``evenodd``.
    areas: list[list[Path]] = []
    rests: list[list[Path]] = []
    for split in splits:
        field = _softened(split.astype(np.float64))
        traced = _traced(np.pad(field, 1, mode="edge"), 0.5, (rows, columns))
        lines += traced
        corner = bool(field[0, 0] >= 0.5)
        areas.append(closed_along_edge(traced, corner_inside=corner))
        rests.append(closed_along_edge(traced, corner_inside=not corner))
    near, far = areas[0], areas[-1]
    # Near to far: the photo less the first area, the first area less the second, the second.
    outlines_of = (rests[0], evenodd([*near, *far]), far)
    listed: list[Json] = []
    regions: list[Json] = []
    for band, name in enumerate(BAND_NAMES):
        inside_band = labels == band
        count = int(inside_band.sum())
        if count == 0:
            continue
        held_rows = np.flatnonzero(inside_band.mean(axis=1) >= 0.5)
        top = held_rows[0] if held_rows.size else float(np.flatnonzero(inside_band)[0] // columns)
        listed.append(
            {
                "band": name,
                "share": _round(count / labels.size),
                "top": _round(float(top) / rows),
                "subject": held == band,
            }
        )
        regions.append({"band": name, "outlines": outlines_of[band]})
    return {"lines": lines, "bands": listed, "regions": regions}


#: The photo's own outline, clockwise from the top left, closed.
PHOTO: Path = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
#: The photo's corners by where they stand on its edge, clockwise from the top left (``_around``).
_CORNERS: tuple[list[float], ...] = ([0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0])


def closed_along_edge(lines: list[Path], *, corner_inside: bool) -> list[Path]:
    """The closed outlines of the area on one side of ``lines``, for ``evenodd``.

    ``lines`` are what :func:`_traced` makes of a map padded with its own edge: each runs from
    edge to edge or closes on itself. A line that closes on itself is an outline as it is. The
    others are joined into outlines along the photo's edge: walking the edge clockwise from
    the top left corner, the edge is inside the area at the start when ``corner_inside`` says
    so, and in and out by turns past each line's end. So every outline is made of the lines'
    own points and the photo's edge and corners, and nothing else. The same lines with
    ``corner_inside`` turned over give the rest of the photo.
    """
    rings = [line for line in lines if line[0] == line[-1] and len(line) >= 4]
    runs = [line for line in lines if line[0] != line[-1]]
    if not runs:
        return [PHOTO, *rings] if corner_inside else rings
    # Each run's two ends, by where they stand on the edge.
    ends = sorted(
        (_around(run[-1 if end else 0]), index, end)
        for index, run in enumerate(runs)
        for end in (0, 1)
    )
    # The stretch of edge from one end to the next, with the corners it passes, for each end
    # that starts or finishes a stretch inside the area.
    along: dict[tuple[int, int], tuple[tuple[int, int], list[list[float]]]] = {}
    for step, (start, index, end) in enumerate(ends):
        if corner_inside == (step % 2 == 0):
            continue  # the stretch after this end is outside the area
        finish, other, other_end = ends[(step + 1) % len(ends)]
        corners = _corners_between(start, finish)
        along[(index, end)] = ((other, other_end), corners)
        along[(other, other_end)] = ((index, end), corners[::-1])
    outlines: list[Path] = []
    used: set[int] = set()
    for first in range(len(runs)):
        if first in used:
            continue
        points: Path = []
        index, end = first, 0
        while True:
            used.add(index)
            run = runs[index]
            points += run if end == 0 else run[::-1]
            (index, end), corners = along[(index, 1 - end)]
            points += corners
            if (index, end) == (first, 0):
                break
        points.append(points[0])
        outline = [point for at, point in enumerate(points) if at == 0 or point != points[at - 1]]
        if len(outline) >= 4:
            outlines.append(outline)
    return outlines + rings


def _around(point: list[float]) -> float:
    """How far round the photo's edge ``point`` stands, clockwise from the top left: 0 to 4."""
    x, y = point
    if y == 0.0:
        return x
    if x == 1.0:
        return 1.0 + y
    if y == 1.0:
        return 3.0 - x
    if x == 0.0:
        return 4.0 - y
    raise ValueError(f"{point} is not on the photo's edge: a traced line ends only there")


def _corners_between(start: float, finish: float) -> list[list[float]]:
    """The photo's corners passed walking its edge clockwise from ``start`` to ``finish``."""
    if finish > start:
        passed = [corner for corner in (1, 2, 3) if start < corner < finish]
    else:  # past the top left corner
        passed = [
            *(corner for corner in (1, 2, 3) if corner > start),
            0,
            *(corner for corner in (1, 2, 3) if corner < finish),
        ]
    return [list(_CORNERS[corner]) for corner in passed]


def evenodd(outlines: list[Path]) -> list[Path]:
    """The outlines with each pair of equal ones taken out: under ``evenodd`` they cancel."""
    kept: list[Path] = []
    for outline in outlines:
        if outline in kept:
            kept.remove(outline)
        else:
            kept.append(outline)
    return kept


def _softened(field: NDArray[np.float64]) -> NDArray[np.float64]:
    """Each cell the mean of the 3 by 3 cells round it, the edges repeated."""
    padded = np.pad(field, 1, mode="edge")
    rows, columns = field.shape
    total = np.zeros_like(field)
    for down in range(3):
        for across in range(3):
            total += padded[down : down + rows, across : across + columns]
    return total / 9.0


def _traced(field: NDArray[np.float64], level: float, size: tuple[int, int]) -> list[Path]:
    """The lines where ``field`` crosses ``level``, as fractions of a photo of ``size`` cells.

    ``field`` is the map padded by one cell on every side; each cell's value stands at its
    centre. A line that closes on itself ends where it began.
    """
    rows, columns = size
    traced: list[Path] = []
    for chain in contours(field, level):
        points = [
            (
                min(1.0, max(0.0, (x - 0.5) / columns)),
                min(1.0, max(0.0, (y - 0.5) / rows)),
            )
            for x, y in chain
        ]
        simple = simplified(points, TOLERANCE)
        if len(simple) >= 2:
            traced.append([[_round(x), _round(y)] for x, y in simple])
    return traced


def contours(field: NDArray[np.float64], level: float) -> list[Line]:
    """Marching squares: the lines where ``field`` crosses ``level``, in its cell coordinates.

    ``x`` counts columns and ``y`` rows, each value at its cell's whole coordinates. A crossing
    lies between two neighbouring cells, placed in proportion to their values. A cell square
    whose two above-level corners face each other is read by the mean of its four corners, so
    the lines never cross. A closed line repeats its first point last.
    """
    values = np.asarray(field, dtype=np.float64)
    above = values >= level
    rows, columns = values.shape

    def point(key: _Key) -> Point:
        kind, row, column = key
        if kind == "h":
            first, second = values[row, column], values[row, column + 1]
            share = 0.5 if second == first else (level - first) / (second - first)
            return (column + share, float(row))
        first, second = values[row, column], values[row + 1, column]
        share = 0.5 if second == first else (level - first) / (second - first)
        return (float(column), row + share)

    neighbours: dict[_Key, list[_Key]] = defaultdict(list)
    for row in range(rows - 1):
        for column in range(columns - 1):
            for start, end in _square(above, values, row, column, level):
                neighbours[start].append(end)
                neighbours[end].append(start)

    lines: list[Line] = []
    # Open lines first, from an end, then the closed ones from anywhere on them.
    for starts_open in (True, False):
        for key in sorted(neighbours):
            if not neighbours[key] or (starts_open and len(neighbours[key]) != 1):
                continue
            chain = [key]
            current = key
            while neighbours[current]:
                following = neighbours[current].pop()
                neighbours[following].remove(current)
                chain.append(following)
                current = following
            lines.append([point(each) for each in chain])
    return lines


def _square(
    above: NDArray[np.bool_], values: NDArray[np.float64], row: int, column: int, level: float
) -> list[tuple[_Key, _Key]]:
    """The one or two pieces of line in the square of four cells from ``(row, column)``."""
    sides: dict[str, _Key] = {
        "top": ("h", row, column),
        "bottom": ("h", row + 1, column),
        "left": ("v", row, column),
        "right": ("v", row, column + 1),
    }
    case = (
        8 * bool(above[row, column])
        + 4 * bool(above[row, column + 1])
        + 2 * bool(above[row + 1, column + 1])
        + bool(above[row + 1, column])
    )
    pieces = _CASES.get(case, ())
    if case in (5, 10):
        # Two corners above the level face each other: the square's mean says whether they
        # join through its middle, and so which two corners the pieces cut off.
        centre_above = bool(values[row : row + 2, column : column + 2].mean() >= level)
        pieces = _SADDLES[(case, centre_above)]
    return [(sides[start], sides[end]) for start, end in pieces]


#: Each square's pieces of line by which of its corners are above the level: top left 8, top
#: right 4, bottom right 2, bottom left 1. A piece joins the crossings on two of its sides.
_CASES: dict[int, tuple[tuple[str, str], ...]] = {
    1: (("left", "bottom"),),
    2: (("bottom", "right"),),
    3: (("left", "right"),),
    4: (("top", "right"),),
    6: (("top", "bottom"),),
    7: (("left", "top"),),
    8: (("left", "top"),),
    9: (("top", "bottom"),),
    11: (("top", "right"),),
    12: (("left", "right"),),
    13: (("bottom", "right"),),
    14: (("left", "bottom"),),
}
#: The two squares whose opposite corners are above the level, by whether the middle is too.
_SADDLES: dict[tuple[int, bool], tuple[tuple[str, str], ...]] = {
    (5, True): (("left", "top"), ("bottom", "right")),
    (5, False): (("top", "right"), ("left", "bottom")),
    (10, True): (("top", "right"), ("left", "bottom")),
    (10, False): (("left", "top"), ("bottom", "right")),
}


def simplified(points: Sequence[Point], tolerance: float) -> Line:
    """Ramer-Douglas-Peucker: the fewest points that keep the line within ``tolerance``."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = points[first], points[last]
        span = max(np.hypot(x2 - x1, y2 - y1), 1e-12)
        farthest, distance = first, 0.0
        for index in range(first + 1, last):
            x0, y0 = points[index]
            if span <= 1e-12:
                away = float(np.hypot(x0 - x1, y0 - y1))
            else:
                away = abs((x2 - x1) * (y1 - y0) - (x1 - x0) * (y2 - y1)) / span
            if away > distance:
                farthest, distance = index, away
        if distance > tolerance:
            keep[farthest] = True
            stack += [(first, farthest), (farthest, last)]
    return [each for each, kept in zip(points, keep, strict=True) if kept]


def _round(value: float) -> float:
    return round(float(value), PLACES)
