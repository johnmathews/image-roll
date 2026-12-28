"""Which part of a photo is kept, and how it lies: quarter turns, crop, straightening and
perspective.

``frontend/src/lib/shape.ts`` is the same maths, and one file of cases holds the two together
(``docs/edit.md`` §1.8): change both or neither. This module works on numbers alone.
:mod:`image_roll.edit.reshape` makes the picture.

Four systems of coordinates occur, all with y down:

- **file pixels**: a point of the file, upright by its EXIF, from 0 to its width and height;
- **shares**: 0 to 1 across and down the frame. The crop is kept in them;
- **the plane**: the frame's centre at 0 and its corners at a distance of 1. The turn and the
  perspective act here, so that they are the same for each size and proportion;
- **result pixels**.

The file's quarter turns come first, and the other three are of the photo as it is seen after them.
A :class:`Frame` and a place are of the file before them. :func:`cut` takes those. The functions
below it take the frame and the place after them: ``frame.turned(shape.turn)`` (ADR-0053).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from itertools import combinations
from typing import Final, Literal, get_args, overload

type Point = tuple[float, float]
type Matrix = tuple[float, float, float, float, float, float, float, float, float]
#: Points (x, y) with ``a x + b y <= c``.
type Side = tuple[float, float, float]
type Space = tuple[float, float, float]
type Ratio = Literal["free", "original", "3:2", "4:3", "1:1", "16:9"]

RATIOS: Final[tuple[Ratio, ...]] = get_args(Ratio.__value__)
_PROPORTIONS: Final[dict[str, float]] = {"3:2": 3 / 2, "4:3": 4 / 3, "1:1": 1.0, "16:9": 16 / 9}

#: The furthest turn, in tenths of a degree, and the furthest perspective.
FURTHEST_TURN = 150
FURTHEST_LEAN = 100

#: What a perspective of 100 is: how much nearer the frame's corner comes, as a share. Two at
#: 100 make 0.57, so no point of a photo of any proportion ever reaches the horizon, at 1.
_STRENGTH = 0.4
#: The focal length that the perspective takes for granted, in half diagonals of the frame:
#: 35 mm on a full-frame camera. Only the proportions of the result depend on it.
_LENS = 1.62
#: How much a change of a crop's size weighs against a move of its centre.
_SIZE_WEIGHT = 2.0
_DECIMALS = 6
#: Shares are kept with those decimals. An edge this little off a whole pixel, in shares, is on it.
_ROUNDING = 1.5e-6
#: How far past a side a point may lie and still count as inside, in the plane.
_TOUCHING = 1e-9


@dataclass(frozen=True, slots=True)
class Rect:
    """A rectangle in shares of a frame."""

    left: float
    top: float
    width: float
    height: float

    def turned(self, quarters: int = 1) -> Rect:
        """Where it lies once its frame is turned clockwise by so many quarters."""
        rect = self
        for _ in range(quarters % 4):
            rect = Rect(1 - rect.top - rect.height, rect.left, rect.height, rect.width)
        return rect


WHOLE = Rect(0.0, 0.0, 1.0, 1.0)


@dataclass(frozen=True, slots=True)
class Shape:
    """The part of an edit that says where, and nothing of tones. The fields are the document's."""

    straighten: int = 0
    vertical: int = 0
    horizontal: int = 0
    crop: Rect | None = None
    ratio: Ratio = "original"
    ratio_turned: bool = False
    #: Whether a hand drew the crop past the camera's own picture, which only the RAW has room for.
    beyond_camera: bool = False
    #: Quarter turns clockwise, 0 to 3. The file is turned first, and all else holds after that.
    turn: int = 0

    def __post_init__(self) -> None:
        if self.turn not in range(4):
            raise ValueError(f"turn is {self.turn}: it goes from 0 to 3")
        for name, value, most in (
            ("straighten", self.straighten, FURTHEST_TURN),
            ("vertical", self.vertical, FURTHEST_LEAN),
            ("horizontal", self.horizontal, FURTHEST_LEAN),
        ):
            if not -most <= value <= most:
                raise ValueError(f"{name} is {value}: it goes from -{most} to {most}")
        if self.ratio not in RATIOS:
            raise ValueError(f"the ratio is {self.ratio!r}: it is one of {', '.join(RATIOS)}")
        crop = self.crop
        if crop is not None and not (
            crop.left >= 0
            and crop.top >= 0
            and crop.width > 0
            and crop.height > 0
            and crop.left + crop.width <= 1 + _ROUNDING
            and crop.top + crop.height <= 1 + _ROUNDING
        ):
            raise ValueError(f"the crop {crop} does not lie inside the frame, from 0 to 1")
        if crop is None and self.beyond_camera:
            raise ValueError("beyond_camera is true, and there is no crop to lie beyond")

    @property
    def is_straight(self) -> bool:
        """True where the photo is neither straightened nor leaned, so its pixels stay as they
        are. Quarter turns only change their order."""
        return self.straighten == self.vertical == self.horizontal == 0


NO_SHAPE = Shape()


def turned(shape: Shape, quarters: int = 1) -> Shape:
    """The shape whose picture is that of ``shape``, turned clockwise by so many quarters.

    The crop turns with the photo, and what was a lean of one side is one of the next. It is
    exact: four quarters give the same shape again.
    """
    for _ in range(quarters % 4):
        crop = None if shape.crop is None else shape.crop.turned()
        if crop is not None:
            # A crop is kept with 6 decimals. `+ 0.0` makes a -0.0 a plain one.
            crop = Rect(round(crop.left, _DECIMALS) + 0.0, crop.top, crop.width, crop.height)
        shape = replace(
            shape,
            turn=(shape.turn + 1) % 4,
            crop=crop,
            vertical=-shape.horizontal,
            horizontal=shape.vertical,
        )
    return shape


@dataclass(frozen=True, slots=True)
class Frame:
    """What a shape is measured in: the picture of the shot's RAW, or of its only file.

    ``camera`` is where the camera's own JPG or HEIC lies in it. The camera can have cropped it.
    """

    width: int
    height: int
    camera: Rect = WHOLE

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError(f"a frame of {self.width} by {self.height} pixels holds no photo")

    @property
    def half(self) -> Point:
        """Half the frame's sides in the plane."""
        diagonal = math.sqrt(self.width * self.width + self.height * self.height)
        return self.width / diagonal, self.height / diagonal

    def turned(self, quarters: int) -> Frame:
        """The frame of the photo turned clockwise by so many quarters."""
        across, down = self.width, self.height
        if quarters % 2:
            across, down = down, across
        return Frame(across, down, self.camera.turned(quarters))


def frame_of(raw: tuple[int, int], camera: tuple[int, int]) -> Frame:
    """The frame of a shot with both files, from the sizes of its pictures as they are seen.

    The camera's picture is taken to lie in the middle, as large as it can. That is a definition,
    so a shape on the camera's picture never moves. How the RAW truly lies beside it is a matter
    of the RAW alone: :func:`image_roll.edit.place.find_place`.
    """
    width, height = raw
    scale = min(width / camera[0], height / camera[1])
    across, down = camera[0] * scale / width, camera[1] * scale / height
    return Frame(width, height, Rect((1 - across) / 2, (1 - down) / 2, across, down))


@dataclass(frozen=True, slots=True)
class Cut:
    """A shape on one file: the size of the result, and where each point of it is in the file."""

    #: The width and height of the file, and those of the result.
    of: tuple[int, int]
    width: int
    height: int
    #: From result pixels to file pixels, row by row.
    matrix: Matrix
    #: True where the matrix only moves, by whole pixels, and makes quarter turns: the result has
    #: pixels of the file, and none is mixed.
    is_copy: bool

    @property
    def corners(self) -> tuple[Point, Point, Point, Point]:
        """The result's corners in the file: top left, top right, bottom right, bottom left."""
        w, h = self.width, self.height
        at = self.matrix
        return (_put(at, (0, 0)), _put(at, (w, 0)), _put(at, (w, h)), _put(at, (0, h)))


@overload
def cut(shape: Shape, size: tuple[int, int]) -> Cut: ...
@overload
def cut(shape: Shape, size: tuple[int, int], frame: Frame, place: Rect) -> Cut: ...
def cut(
    shape: Shape, size: tuple[int, int], frame: Frame | None = None, place: Rect = WHOLE
) -> Cut:
    """What ``shape`` makes of a file with ``size``, its width and height once it is upright.

    ``frame`` is the shot's, and ``place`` where this file lies in it: ``frame.camera`` for the
    JPG of a shot with a RAW, and what was measured for the RAW. Without the two the file is the
    frame. All three are those of the file before the shape's quarter turns.

    The result has the file's own scale in the middle of a photo without perspective. Its size is
    whole pixels, no larger than the crop, and the nearest to its ratio.
    """
    # The picture is that of the same shape before the quarter turns, turned. Worked out so, both
    # have the same pixels: the maths is the same for a turned photo, but not how it rounds.
    flat = _cut(turned(shape, -shape.turn), size, frame or Frame(*size), place)
    return _turned_cut(flat, shape.turn)


def _turned_cut(flat: Cut, quarters: int) -> Cut:
    """The same picture, turned clockwise by so many quarters."""
    across, down = flat.width, flat.height
    # From pixels of the turned result to those of the result as it was.
    back: Matrix
    match quarters:
        case 0:
            return flat
        case 1:
            back = (0, 1, 0, -1, 0, down, 0, 0, 1)
        case 2:
            back = (-1, 0, across, 0, -1, down, 0, 0, 1)
        case _:
            back = (0, -1, across, 1, 0, 0, 0, 0, 1)
    if quarters % 2:
        across, down = down, across
    return Cut(flat.of, across, down, _times(flat.matrix, back), flat.is_copy)


def _cut(shape: Shape, size: tuple[int, int], frame: Frame, place: Rect) -> Cut:
    kept = shown(shape, frame, place)
    width, height = size
    left, across = _whole(
        (kept.left - place.left) / place.width * width,
        (kept.left + kept.width - place.left) / place.width * width,
        _ROUNDING * width / place.width,
    )
    top, down = _whole(
        (kept.top - place.top) / place.height * height,
        (kept.top + kept.height - place.top) / place.height * height,
        _ROUNDING * height / place.height,
    )
    across, down = _in_ratio(across, down, proportion(shape, frame))
    if shape.is_straight:
        only_moved: Matrix = (1, 0, left, 0, 1, top, 0, 0, 1)
        return Cut(size, across, down, only_moved, True)
    half = frame.half
    plane: Matrix = (
        2 * half[0] * place.width / width,
        0,
        2 * half[0] * (place.left - 0.5),
        0,
        2 * half[1] * place.height / height,
        2 * half[1] * (place.top - 0.5),
        0,
        0,
        1,
    )
    back = _times(_inverse(plane), _times(_inverse(_bend(shape, half)), plane))
    matrix = _times(back, (1, 0, left, 0, 1, top, 0, 0, 1))
    return Cut(size, across, down, matrix, False)


def _whole(start: float, end: float, slack: float) -> tuple[int, int]:
    """The first of the whole pixels between two edges, and how many there are.

    Where there is none it is the one pixel of the file that the middle lies in.
    """
    first, last = math.ceil(start - slack), math.floor(end + slack)
    return (first, last - first) if last > first else (math.floor((start + end) / 2), 1)


def _in_ratio(across: int, down: int, asked: float | None) -> tuple[int, int]:
    """The size nearest to the ratio that is no larger, with one of the two sides kept."""
    if asked is None:
        return across, down
    wanted_down = max(1, math.floor(across / asked + 0.5))
    if wanted_down <= down:
        return across, wanted_down
    return max(1, min(across, math.floor(down * asked + 0.5))), down


def is_upright(frame: Frame, turn: int) -> bool:
    """Whether the photo stands upright. ``frame`` is as it is seen after ``turn`` quarters.

    A square lies on its side, and stands once it is turned, as any lying photo does.
    """
    camera = frame.camera
    across, down = frame.width * camera.width, frame.height * camera.height
    return across < down or (across == down and turn % 2 == 1)


def proportion(shape: Shape, frame: Frame) -> float | None:
    """The width of the crop for each pixel of its height, or None where it is free.

    A ratio lies as the photo does, on its side or upright, and the other way when turned. A free
    crop that nobody has drawn yet has the photo's own.
    """
    camera = frame.camera
    own = frame.width * camera.width / (frame.height * camera.height)
    if shape.ratio == "free" and shape.crop is not None:
        return None
    asked = _PROPORTIONS.get(shape.ratio, own)
    if shape.ratio in _PROPORTIONS and is_upright(frame, shape.turn):
        asked = 1 / asked
    return 1 / asked if shape.ratio_turned else asked


def wanted(shape: Shape, frame: Frame) -> Rect:
    """The crop as it was asked for, whatever the photo has room for.

    Without a crop it is the largest of the ratio in the middle of the camera's picture. The
    document keeps a crop as a hand drew it. Another ratio, or its sides swapped, is worked out
    from that each time, so going back gives what was there.
    """
    if shape.crop is not None:
        return _refitted(shape.crop, shape, frame)
    asked, camera = proportion(shape, frame), frame.camera
    if asked is None or (shape.ratio in ("free", "original") and not shape.ratio_turned):
        return camera
    across = asked * frame.height / frame.width
    width = min(camera.width, camera.height * across)
    height = width / across
    return Rect(
        camera.left + (camera.width - width) / 2,
        camera.top + (camera.height - height) / 2,
        width,
        height,
    )


def _refitted(crop: Rect, shape: Shape, frame: Frame) -> Rect:
    """A drawn crop in the ratio asked for: the same area and centre, as far as there is room.

    There is room up to the camera's edge, and up to the frame's for a crop drawn beyond that.
    """
    asked = proportion(shape, frame)
    if asked is None:
        if not shape.ratio_turned:
            return crop
        asked = crop.height * frame.height / (crop.width * frame.width)
    across = asked * frame.height / frame.width
    if abs(crop.width - crop.height * across) <= _ROUNDING * (1 + across):
        return crop
    limits = WHOLE if shape.beyond_camera else frame.camera
    width = min(math.sqrt(crop.width * crop.height * across), limits.width, limits.height * across)
    height = width / across
    left = crop.left + (crop.width - width) / 2
    top = crop.top + (crop.height - height) / 2
    return Rect(
        max(limits.left, min(limits.left + limits.width - width, left)),
        max(limits.top, min(limits.top + limits.height - height, top)),
        width,
        height,
    )


def shown(shape: Shape, frame: Frame, place: Rect) -> Rect:
    """The crop with no empty corner that is nearest to the one asked for.

    It is the same crop where that has none. Otherwise it moves and shrinks in one go and keeps
    its proportions. The document keeps the crop that was asked for, so it comes back by itself
    when the photo is turned back.

    A crop is kept inside the camera's picture on both files, turned or not, so both show the same
    part. Only one that a hand drew beyond that picture has the RAW's room. On the camera's
    picture it is cut to the edge, and it returns with the RAW.
    """
    crop, camera = wanted(shape, frame), frame.camera
    if shape.beyond_camera and place == camera and proportion(shape, frame) is None:
        crop = _cut_to(crop, camera)
    # The RAW can lack a pixel that the camera's picture has.
    for space in (place,) if shape.beyond_camera else (camera, place):
        crop = _fitted(crop, frame, room(shape, frame, space))
    return crop


def _cut_to(crop: Rect, camera: Rect) -> Rect:
    """The part of a free crop that the camera's picture has. A crop with less than half of its
    width or height there stays as it is, and is moved in instead."""
    left, top = max(crop.left, camera.left), max(crop.top, camera.top)
    width = min(crop.left + crop.width, camera.left + camera.width) - left
    height = min(crop.top + crop.height, camera.top + camera.height) - top
    if width < crop.width / 2 or height < crop.height / 2:
        return crop
    return Rect(left, top, width, height)


def _fitted(crop: Rect, frame: Frame, sides: list[Side]) -> Rect:
    half = frame.half
    across, down = crop.width * half[0], crop.height * half[1]
    start: Space = (
        (2 * crop.left + crop.width - 1) * half[0],
        (2 * crop.top + crop.height - 1) * half[1],
        _SIZE_WEIGHT,
    )
    x, y, weighed = nearest = _nearest(
        start,
        [
            ((a, b, (abs(a) * across + abs(b) * down) / _SIZE_WEIGHT), limit)
            for a, b, limit in sides
        ],
    )
    if nearest == start:
        return crop
    size = weighed / _SIZE_WEIGHT
    width, height = crop.width * size, crop.height * size
    return Rect((x / half[0] + 1 - width) / 2, (y / half[1] + 1 - height) / 2, width, height)


def room(shape: Shape, frame: Frame, place: Rect) -> list[Side]:
    """Where a crop may lie, in the plane: inside ``place`` before and after it is straightened.

    It never leaves the frame, whatever ``place`` is. A strong perspective can move a small place
    off itself. The room then goes as far as where the place's middle went, so there is always some.
    """
    half = frame.half
    bend = _bend(shape, half)
    left, top = (2 * place.left - 1) * half[0], (2 * place.top - 1) * half[1]
    right = left + 2 * place.width * half[0]
    bottom = top + 2 * place.height * half[1]
    corners = [
        _put(bend, corner)
        for corner in ((left, top), (right, top), (right, bottom), (left, bottom))
    ]
    x, y = _put(bend, ((left + right) / 2, (top + bottom) / 2))
    sides: list[Side] = [
        (1.0, 0.0, min(max(right, x), half[0])),
        (-1.0, 0.0, min(max(-left, -x), half[0])),
        (0.0, 1.0, min(max(bottom, y), half[1])),
        (0.0, -1.0, min(max(-top, -y), half[1])),
    ]
    for each, (x, y) in enumerate(corners):
        to_x, to_y = corners[(each + 1) % 4]
        length = math.sqrt((to_x - x) * (to_x - x) + (to_y - y) * (to_y - y))
        a, b = (to_y - y) / length, (x - to_x) / length
        sides.append((a, b, a * x + b * y))
    return sides


def _bend(shape: Shape, half: Point) -> Matrix:
    """What the shape does to a point of the plane: the turn, the perspective, then the fit.

    The perspective is what aiming the camera elsewhere would have done, with a lens of
    :data:`_LENS`. The fit makes the picture as much smaller as it takes for the middles of the
    frame's four sides to stay inside the frame, so that a crop can reach them.
    """
    angle = math.radians(shape.straighten / 10)
    turn: Matrix = (
        math.cos(angle),
        -math.sin(angle),
        0,
        math.sin(angle),
        math.cos(angle),
        0,
        0,
        0,
        1,
    )
    if shape.vertical == 0 and shape.horizontal == 0:
        return turn
    p = -_STRENGTH * shape.horizontal / 100
    q = _STRENGTH * shape.vertical / 100
    steep = p * p + q * q
    longer = (math.sqrt(1 + _LENS * _LENS * steep) - 1) / steep
    both = longer * p * q
    aimed: Matrix = (1 + longer * p * p, both, 0, both, 1 + longer * q * q, 0, p, q, 1)
    middles = [
        _put(aimed, middle) for middle in ((0, -half[1]), (0, half[1]), (-half[0], 0), (half[0], 0))
    ]
    low_x, high_x = min(x for x, _ in middles), max(x for x, _ in middles)
    low_y, high_y = min(y for _, y in middles), max(y for _, y in middles)
    smaller = max(1.0, (high_x - low_x) / (2 * half[0]), (high_y - low_y) / (2 * half[1]))
    fit: Matrix = (
        1 / smaller,
        0,
        -(low_x + high_x) / 2 / smaller,
        0,
        1 / smaller,
        -(low_y + high_y) / 2 / smaller,
        0,
        0,
        1,
    )
    return _times(fit, _times(aimed, turn))


def _nearest(start: Space, sides: list[tuple[Space, float]]) -> Space:
    """The point nearest to ``start`` with ``normal . point <= limit`` for each of ``sides``.

    The nearest point lies on none of the sides, on one, on two or on three, and there are few
    enough to try them all.
    """

    def inside(point: Space) -> bool:
        return all(_dot(normal, point) <= limit + _TOUCHING for normal, limit in sides)

    if inside(start):
        return start
    best, least = start, math.inf
    for count in (1, 2, 3):
        for chosen in combinations(sides, count):
            point = _onto(start, chosen)
            if point is None or not inside(point):
                continue
            away = math.dist(point, start)
            if away < least - 1e-12:
                best, least = point, away
    return best


def _onto(start: Space, sides: tuple[tuple[Space, float], ...]) -> Space | None:
    """The point nearest to ``start`` that lies on each of up to three sides."""
    count = len(sides)
    over = [_dot(normal, start) - limit for normal, limit in sides]
    # The point is start less a mix of the normals. A 3 by 3 system, with ones for absent sides.
    rows = [
        _dot(sides[i][0], sides[j][0]) if i < count and j < count else float(i == j)
        for i in range(3)
        for j in range(3)
    ]
    a, b, c, d, e, f, g, h, k = rows
    if abs(a * (e * k - f * h) - b * (d * k - f * g) + c * (d * h - e * g)) < 1e-12:
        return None
    back = _inverse((a, b, c, d, e, f, g, h, k))
    off = [*over, 0.0, 0.0][:3]
    share = [sum(back[3 * i + j] * off[j] for j in range(3)) for i in range(count)]
    x, y, z = (
        start[axis] - sum(share[i] * sides[i][0][axis] for i in range(count)) for axis in range(3)
    )
    return x, y, z


def _dot(one: Space, other: Space) -> float:
    return one[0] * other[0] + one[1] * other[1] + one[2] * other[2]


def _put(matrix: Matrix, point: Point) -> Point:
    a, b, c, d, e, f, g, h, k = matrix
    x, y = point
    depth = g * x + h * y + k
    return (a * x + b * y + c) / depth, (d * x + e * y + f) / depth


def _times(one: Matrix, other: Matrix) -> Matrix:
    a, b, c, d, e, f, g, h, k = (
        one[3 * row] * other[column]
        + one[3 * row + 1] * other[3 + column]
        + one[3 * row + 2] * other[6 + column]
        for row in range(3)
        for column in range(3)
    )
    return a, b, c, d, e, f, g, h, k


def _inverse(matrix: Matrix) -> Matrix:
    a, b, c, d, e, f, g, h, k = matrix
    one, two, three = e * k - f * h, f * g - d * k, d * h - e * g
    size = a * one + b * two + c * three
    return (
        one / size,
        (c * h - b * k) / size,
        (b * f - c * e) / size,
        two / size,
        (a * k - c * g) / size,
        (c * d - a * f) / size,
        three / size,
        (b * g - a * h) / size,
        (a * e - b * d) / size,
    )
