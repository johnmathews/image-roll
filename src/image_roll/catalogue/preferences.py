"""The reviewer's preferences: which exist, the values each takes and its default (ADR-0030).

The catalogue's ``preferences`` table holds one row per preference the reviewer has set
(``docs/catalogue.md`` §14). This module is the one place that names them: the store checks
a change against it, the review API reports it, and a new preference or value is a new entry
here, with no migration.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from image_roll.catalogue.db import CatalogueError


@dataclass(frozen=True, slots=True)
class Preference:
    """One preference: its name, the values it takes and the value it has until set."""

    name: str
    values: tuple[str, ...]
    default: str

    def __post_init__(self) -> None:
        if self.default not in self.values:
            raise ValueError(f"{self.name}: the default {self.default!r} is not one of its values")

    def allowed(self) -> str:
        """The values in words: ``hues or ramp``."""
        quoted = [f"'{value}'" for value in self.values]
        if len(quoted) == 1:
            return quoted[0]
        return f"{', '.join(quoted[:-1])} or {quoted[-1]}"


#: How the depth overlay shades its bands (D36): three hues, or one ramp from pale to deep.
DEPTH_COLOURS = Preference("depth_colours", ("hues", "ramp"), "hues")

#: Every preference, by name, in the order the API lists them.
PREFERENCES: Mapping[str, Preference] = {each.name: each for each in (DEPTH_COLOURS,)}


class InvalidPreferenceError(CatalogueError):
    """A change names no known preference, a value the preference does not take, or nothing."""


#: The longest value quoted back in a message, in characters.
_QUOTED = 80


def _quoted(value: object) -> str:
    text = repr(value)
    return text if len(text) <= _QUOTED else text[:_QUOTED] + "…"


def known() -> str:
    """Every preference with its values, in words, for a message: ``depth_colours ('hues' or
    'ramp')``."""
    return "; ".join(f"{name} ({each.allowed()})" for name, each in PREFERENCES.items())


def _example() -> str:
    first = next(iter(PREFERENCES.values()))
    return f'{{"{first.name}": "{first.values[-1]}"}}'


def checked(changes: Mapping[str, object]) -> dict[str, str]:
    """``changes`` as names and values the catalogue takes, or :class:`InvalidPreferenceError`.

    Every change is checked before any is made, so a refused set changes nothing. The first
    problem, in the order given, is the one reported.
    """
    hint = (
        "Send a JSON object of one or more preferences, each with one of its values, for "
        f"example {_example()}."
    )
    if not changes:
        raise InvalidPreferenceError(
            f"Couldn't change the preferences: none was given. The preferences are {known()}. "
            "Nothing was changed.",
            hint=hint,
        )
    result: dict[str, str] = {}
    for name, value in changes.items():
        preference = PREFERENCES.get(name)
        if preference is None:
            raise InvalidPreferenceError(
                f"Couldn't change the preferences: {_quoted(name)} is not a preference. The "
                f"preferences are {known()}. Nothing was changed.",
                hint=hint,
            )
        if not isinstance(value, str) or value not in preference.values:
            raise InvalidPreferenceError(
                f"Couldn't change the preferences: {preference.name} takes "
                f"{preference.allowed()}, and was given {_quoted(value)}. Nothing was changed.",
                hint=hint,
            )
        result[name] = value
    return result


def filled(stored: Mapping[str, str]) -> dict[str, str]:
    """Every known preference: its stored value, or its default when it has none.

    A stored row a later release no longer knows, or a value it no longer takes, is ignored:
    the preference reads as its default.
    """
    return {
        name: stored[name]
        if name in stored and stored[name] in preference.values
        else preference.default
        for name, preference in PREFERENCES.items()
    }
