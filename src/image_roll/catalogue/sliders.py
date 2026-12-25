"""The sliders that define a preset's look: their names, their range and a check (ADR-0039).

A preset has three, the same for all of its photos. The catalogue's ``preset_sliders`` table
holds them (``docs/catalogue.md`` §15). What they do to a picture is one tone curve, whose
formula is in the ADR: the browser draws it, and nothing here does.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields

from image_roll.catalogue.db import CatalogueError

#: Each slider goes this far to either side of 0, in whole numbers.
FURTHEST = 100


class InvalidSlidersError(CatalogueError):
    """A slider is missing, does not exist, or has a value that it does not take."""


@dataclass(frozen=True, slots=True)
class Sliders:
    """The three sliders of one preset. All at 0 is no adjustment."""

    shadows: int = 0
    midtone_contrast: int = 0
    highlights: int = 0

    def __post_init__(self) -> None:
        for name, value in asdict(self).items():
            if not -FURTHEST <= value <= FURTHEST:
                raise ValueError(f"{name} is {value}, over {FURTHEST} on one side of 0")

    def __str__(self) -> str:
        return ", ".join(f"{name} {value}" for name, value in asdict(self).items())


NO_SLIDERS = Sliders()
NAMES: tuple[str, ...] = tuple(each.name for each in fields(Sliders))

_EXAMPLE = '{"shadows": 20, "midtone_contrast": 35, "highlights": -25}'
#: The longest name or value quoted back in a message, in characters.
_QUOTED = 80


def checked(values: Mapping[str, object]) -> Sliders:
    """The sliders in a request, all three, or :class:`InvalidSlidersError`."""
    for name in values:
        if name not in NAMES:
            raise _refused(f"{_quoted(name)} is no slider")
    taken: dict[str, int] = {}
    for name in NAMES:
        if name not in values:
            raise _refused(f"{name} is missing")
        value = values[name]
        # True is an int in Python, and no number in a request.
        if type(value) is not int or not -FURTHEST <= value <= FURTHEST:
            raise _refused(f"{name} was given {_quoted(value)}")
        taken[name] = value
    return Sliders(**taken)


def _refused(what: str) -> InvalidSlidersError:
    return InvalidSlidersError(
        f"Couldn't save the sliders: {what}. A preset has {NAMES[0]}, {NAMES[1]} and {NAMES[2]}, "
        f"each a whole number from -{FURTHEST} to {FURTHEST}. Nothing was changed.",
        hint=f"Send a JSON object with all three, for example {_EXAMPLE}.",
    )


def _quoted(value: object) -> str:
    text = repr(value)
    return text if len(text) <= _QUOTED else text[:_QUOTED] + "…"
