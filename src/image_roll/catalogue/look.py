"""How a preset looks: its three sliders, its curve and its black and white points, what each
takes and a check of them (ADR-0039, ADR-0041, ADR-0042).

A preset has one look, the same for all of its photos. The catalogue's ``preset_sliders``,
``preset_curves`` and ``preset_points`` tables hold it (``docs/catalogue.md`` §15). What it does to
a picture is one table of tones, whose formula is in the three ADRs. With a black or a white point
each photo has its own table. The browser draws it, ``image_roll.edit`` has it for the server, and
nothing here does.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from image_roll.catalogue.db import CatalogueError

#: Each slider goes this far to either side of 0, in whole numbers. A black or white point goes
#: from 0, where it is off, to this.
FURTHEST = 100
#: The lightest tone. The darkest is 0.
WHITE = 255
#: How many points a curve has at most, its two ends not counted.
MOST_POINTS = 5

#: The tones in that a point can have. The two ends stand at 0 and 255, and nearer to them the
#: curve has no room for a point (ADR-0041 §2 item 5).
LEAST_IN = 2
MOST_IN = WHITE - 2

#: One point of a curve: the tone in, the tone out.
type Point = tuple[int, int]

SLIDERS = ("shadows", "midtone_contrast", "highlights")
LEVELS = ("darkest", "lightest")
POINTS = "points"
#: How far the darkest tones of each photo go to black, and its lightest to white. A curve's points
#: are another thing.
END_POINTS = ("black_point", "white_point")
NAMES: tuple[str, ...] = (*SLIDERS, *LEVELS, POINTS, *END_POINTS)


class InvalidLookError(CatalogueError):
    """A part of a look is missing, does not exist, or has a value that it does not take."""


@dataclass(frozen=True, slots=True)
class Look:
    """The look of one preset. As it is made here, with nothing given, it changes nothing."""

    shadows: int = 0
    midtone_contrast: int = 0
    highlights: int = 0
    #: What the darkest and the lightest tone become. None leaves them as they come.
    darkest: int | None = None
    lightest: int | None = None
    points: tuple[Point, ...] = ()
    #: In hundredths of the way. 0 is off.
    black_point: int = 0
    white_point: int = 0

    def __post_init__(self) -> None:
        for name in SLIDERS:
            if not -FURTHEST <= getattr(self, name) <= FURTHEST:
                raise ValueError(f"{name} is {getattr(self, name)}, over {FURTHEST} from 0")
        for name in END_POINTS:
            if not 0 <= getattr(self, name) <= FURTHEST:
                raise ValueError(f"{name} is {getattr(self, name)}, not from 0 to {FURTHEST}")
        for name in LEVELS:
            level = getattr(self, name)
            if level is not None and not 0 <= level <= WHITE:
                raise ValueError(f"{name} is {level}, and no tone from 0 to {WHITE}")
        fault = _points_fault(self.points) or _order_fault(self.darkest, self.lightest, self.points)
        if fault is not None:
            raise ValueError(fault)

    @property
    def sliders(self) -> tuple[int, int, int]:
        return (self.shadows, self.midtone_contrast, self.highlights)

    @property
    def curve(self) -> tuple[int | None, int | None, tuple[Point, ...]]:
        return (self.darkest, self.lightest, self.points)

    @property
    def end_points(self) -> tuple[int, int]:
        return (self.black_point, self.white_point)

    def __str__(self) -> str:
        """For the event log: the sliders always, and what the curve and the points have."""
        said = [f"{name} {getattr(self, name)}" for name in SLIDERS]
        said += [
            f"{name} {getattr(self, name)}" for name in LEVELS if getattr(self, name) is not None
        ]
        said += [f"point {tone_in} to {tone_out}" for tone_in, tone_out in self.points]
        said += [f"{name} {getattr(self, name)}" for name in END_POINTS if getattr(self, name)]
        return ", ".join(said)


_EXAMPLE = (
    '{"shadows": 20, "midtone_contrast": 35, "highlights": -25, '
    '"darkest": 10, "lightest": null, "points": [[72, 74], [180, 190]], '
    '"black_point": 40, "white_point": 0}'
)
#: The longest name or value quoted back in a message, in characters.
_QUOTED = 80


def checked(values: Mapping[str, object]) -> Look:
    """The look in a request, all eight parts of it, or :class:`InvalidLookError`."""
    try:
        for name in values:
            if name not in NAMES:
                raise ValueError(f"{quoted(name)} is no part of a preset's look")
        for name in NAMES:
            if name not in values:
                raise ValueError(f"{name} is missing")
        shadows, midtone_contrast, highlights = (
            whole_number(name, values[name], -FURTHEST, FURTHEST) for name in SLIDERS
        )
        black_point, white_point = (
            whole_number(name, values[name], 0, FURTHEST) for name in END_POINTS
        )
        darkest, lightest, points = curve_in(values)
    except ValueError as fault:
        raise _refused(str(fault)) from None
    return Look(
        shadows, midtone_contrast, highlights, darkest, lightest, points, black_point, white_point
    )


# What an edit of a photo shares with a look (``edit.py``). Each raises ``ValueError``, whose
# text says what is wrong and fits after a colon.


def whole_number(name: str, value: object, least: int, most: int) -> int:
    """A whole number in this range."""
    taken = _whole(value, least, most)
    if taken is None:
        raise ValueError(
            f"{name} was given {quoted(value)}, and takes a whole number from {least} to {most}"
        )
    return taken


def whole_number_or_null(name: str, value: object, least: int, most: int) -> int | None:
    if value is None:
        return None
    try:
        return whole_number(name, value, least, most)
    except ValueError as fault:
        raise ValueError(f"{fault}, or null") from None


def curve_in(values: Mapping[str, object]) -> tuple[int | None, int | None, tuple[Point, ...]]:
    """The curve in a request: ``darkest``, ``lightest`` and ``points``, by ADR-0041's rules."""
    darkest, lightest = (whole_number_or_null(name, values[name], 0, WHITE) for name in LEVELS)
    points = _points(values[POINTS])
    fault = _points_fault(points) or _order_fault(darkest, lightest, points)
    if fault is not None:
        raise ValueError(fault)
    return darkest, lightest, points


def quoted(value: object) -> str:
    """A name or a value as a message repeats it, cut when it is long."""
    text = repr(value)
    return text if len(text) <= _QUOTED else text[:_QUOTED] + "…"


def _whole(value: object, least: int, most: int) -> int | None:
    # True is an int in Python, and no number in a request.
    return value if type(value) is int and least <= value <= most else None


def _points(value: object) -> tuple[Point, ...]:
    if not isinstance(value, list):
        raise ValueError(f"points was given {quoted(value)}, and takes a list of points")
    taken: list[Point] = []
    for number, each in enumerate(value, start=1):
        pair = [_whole(tone, 0, WHITE) for tone in each] if isinstance(each, list) else []
        if len(pair) != 2 or pair[0] is None or pair[1] is None:
            raise ValueError(
                f"point {number} is {quoted(each)}, and takes a tone in and a tone out, "
                f"both whole numbers from 0 to {WHITE}"
            )
        taken.append((pair[0], pair[1]))
    return tuple(taken)


def _points_fault(points: tuple[Point, ...]) -> str | None:
    """What is wrong with the points among themselves, or None."""
    if len(points) > MOST_POINTS:
        return f"there are {len(points)} points, and a curve has {MOST_POINTS} at most"
    before: Point | None = None
    for number, (tone_in, tone_out) in enumerate(points, start=1):
        if not LEAST_IN <= tone_in <= MOST_IN:
            return (
                f"point {number} has {tone_in} in, and a point lies between the ends, "
                f"from {LEAST_IN} to {MOST_IN}"
            )
        if not 0 <= tone_out <= WHITE:
            return f"point {number} has {tone_out} out, and no tone from 0 to {WHITE}"
        if before is not None and tone_in <= before[0]:
            return (
                f"point {number} has {tone_in} in, and the one before it {before[0]}: "
                "each point has a higher tone in than the one before it"
            )
        if before is not None and tone_out < before[1]:
            return (
                f"point {number} has {tone_out} out, and the one before it {before[1]}: "
                "a tone out never falls from one point to the next"
            )
        before = (tone_in, tone_out)
    return None


def _order_fault(
    darkest: int | None, lightest: int | None, points: tuple[Point, ...]
) -> str | None:
    """Whether the two ends keep the order the points have: no tone out falls. Or None."""
    if darkest is not None and points and darkest > points[0][1]:
        return f"darkest is {darkest}, over the {points[0][1]} out of point 1"
    if lightest is not None and points and lightest < points[-1][1]:
        return f"lightest is {lightest}, under the {points[-1][1]} out of point {len(points)}"
    if darkest is not None and lightest is not None and darkest > lightest:
        return f"darkest is {darkest}, over lightest, which is {lightest}"
    return None


def _refused(what: str) -> InvalidLookError:
    return InvalidLookError(
        f"Couldn't save the changes to the preset: {what}. Nothing was changed.",
        hint=f"Send a JSON object with all eight parts, for example {_EXAMPLE}.",
    )


def as_json(look: Look) -> dict[str, object]:
    """The look as the API writes it: a point is a list of two."""
    return {**asdict(look), POINTS: [list(point) for point in look.points]}


#: Nothing changed.
NO_LOOK = Look()
