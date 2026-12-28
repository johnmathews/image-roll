"""The edit of a photo: what its document holds, a check of it, and which file it reads.

A shot has at most one edit. It belongs to the checksum of the shot's RAW, or of its JPG or HEIC
when it has no RAW, and reads one of the two (ADR-0043). The catalogue's ``edits`` table holds it
as one JSON document (ADR-0046, ``docs/catalogue.md`` §16). Nothing here makes a picture.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, fields

from image_roll.catalogue.db import CatalogueError
from image_roll.catalogue.look import (
    FURTHEST,
    Point,
    curve_in,
    quoted,
    whole_number,
    whole_number_or_null,
)
from image_roll.catalogue.models import FileKind, FileRecord, ShotShape

#: Tenths of a stop, and tenths of a degree.
MOST_EXPOSURE = 50
MOST_STRAIGHTEN = 150
#: Quarter turns: a fourth one leads back to 0.
MOST_TURN = 3
RATIOS = ("free", "original", "3:2", "4:3", "1:1", "16:9")

#: A share of the frame has this many decimals at most.
_DECIMALS = 6


class InvalidEditError(CatalogueError):
    """A field of an edit is missing, does not exist, or has a value that it does not take."""


class UnreadableEditError(CatalogueError):
    """A stored edit is not one that this release takes."""


@dataclass(frozen=True, slots=True)
class Crop:
    """What a crop keeps, in shares of the turned and straightened frame."""

    left: float
    top: float
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class Edit:
    """The edit of one photo. As it is made here, with nothing given, it changes nothing.

    :func:`checked` holds the ranges. The catalogue checks each edit that it is given.
    """

    #: The name of a preset's folder, as ``preset_sliders`` has it.
    preset: str | None = None
    #: In tenths of a stop.
    exposure: int = 0
    contrast: int = 0
    shadows: int = 0
    highlights: int = 0
    darkest: int | None = None
    lightest: int | None = None
    points: tuple[Point, ...] = ()
    #: None is the preset's own. 0 switches it off.
    black_point: int | None = None
    white_point: int | None = None
    #: Quarter turns clockwise. The file is turned first, and the rest of the shape holds for the
    #: photo as it is seen after that (ADR-0053).
    turn: int = 0
    #: In tenths of a degree. Positive is clockwise.
    straighten: int = 0
    vertical: int = 0
    horizontal: int = 0
    crop: Crop | None = None
    ratio: str = "original"
    #: Whether the sides of the ratio are swapped, as for a portrait crop of a landscape photo.
    ratio_turned: bool = False
    #: Whether a hand drew the crop past the edge of the camera's own picture, which only the
    #: RAW has room for (ADR-0045). Never without a crop.
    beyond_camera: bool = False

    @property
    def needs_raw(self) -> bool:
        """Whether it has a preset or changes a tone, and not the shape alone (ADR-0043 §2)."""
        return any(
            getattr(self, field.name) != field.default
            for field in fields(self)
            if field.name not in _SHAPE
        )


_SHAPE = frozenset(
    {
        *("turn", "straighten", "vertical", "horizontal"),
        *("crop", "ratio", "ratio_turned", "beyond_camera"),
    }
)
_NAMES = tuple(field.name for field in fields(Edit))
_SIDES = tuple(field.name for field in fields(Crop))

#: Nothing changed.
NO_EDIT = Edit()
#: The fields that came after the first release with edits, as they change nothing. A page that is
#: open while the server is upgraded sends none of them, and :func:`named_by` leaves them out.
LATER_FIELDS: Mapping[str, object] = {"turn": NO_EDIT.turn}


def checked(values: Mapping[str, object]) -> Edit:
    """The edit in a document, which has every field, or :class:`InvalidEditError`."""
    try:
        return _edit(values)
    except ValueError as fault:
        raise InvalidEditError(
            f"Couldn't save the edit: {fault}. Nothing was changed.",
            hint=f"Send a document with all {len(_NAMES)} fields: {', '.join(_NAMES)}.",
        ) from None


def stored(values: Mapping[str, object]) -> Edit:
    """The edit in a document that was saved before, in the table or in the event log. A field
    that it lacks was not there yet when it was saved, so nothing was changed in it."""
    return checked({**as_json(NO_EDIT), **values})


def _edit(values: Mapping[str, object]) -> Edit:
    for name in values:
        if name not in _NAMES:
            raise ValueError(f"{quoted(name)} is no field of an edit")
    for name in _NAMES:
        if name not in values:
            raise ValueError(f"{name} is missing")

    def number(name: str, most: int = FURTHEST) -> int:
        return whole_number(name, values[name], -most, most)

    def end_point(name: str) -> int | None:
        return whole_number_or_null(name, values[name], 0, FURTHEST)

    def yes_or_no(name: str) -> bool:
        value = values[name]
        if not isinstance(value, bool):
            raise ValueError(f"{name} was given {quoted(value)}, and takes true or false")
        return value

    preset, ratio = values["preset"], values["ratio"]
    if preset is not None and not (isinstance(preset, str) and preset.strip()):
        raise ValueError(f"preset was given {quoted(preset)}, and takes a preset's name, or null")
    if not isinstance(ratio, str) or ratio not in RATIOS:
        raise ValueError(f"ratio was given {quoted(ratio)}, and takes one of {', '.join(RATIOS)}")
    turned, beyond = yes_or_no("ratio_turned"), yes_or_no("beyond_camera")
    crop = _crop(values["crop"])
    if beyond and crop is None:
        raise ValueError("beyond_camera is true, and there is no crop to go past the camera's edge")
    darkest, lightest, points = curve_in(values)
    return Edit(
        preset=preset,
        exposure=number("exposure", MOST_EXPOSURE),
        contrast=number("contrast"),
        shadows=number("shadows"),
        highlights=number("highlights"),
        darkest=darkest,
        lightest=lightest,
        points=points,
        black_point=end_point("black_point"),
        white_point=end_point("white_point"),
        turn=whole_number("turn", values["turn"], 0, MOST_TURN),
        straighten=number("straighten", MOST_STRAIGHTEN),
        vertical=number("vertical"),
        horizontal=number("horizontal"),
        crop=crop,
        ratio=ratio,
        ratio_turned=turned,
        beyond_camera=beyond,
    )


def _crop(value: object) -> Crop | None:
    """The crop. One of the whole frame stays one: no crop is the camera's own edge, which can
    lie inside the frame (ADR-0045)."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != set(_SIDES):
        raise ValueError(
            f"crop was given {quoted(value)}, and takes {', '.join(_SIDES)} together, or null"
        )
    crop = Crop(*(_share(name, value[name]) for name in _SIDES))
    for name in ("width", "height"):
        if getattr(crop, name) == 0:
            raise ValueError(f"the crop's {name} is 0, so nothing is left of the photo")
    for start, size, edge in (("left", "width", "right"), ("top", "height", "bottom")):
        # Two shares of 6 decimals that add up to 1 do so in floating point too.
        if getattr(crop, start) + getattr(crop, size) > 1:
            raise ValueError(
                f"the crop goes past the {edge} edge: its {start} and {size} are over 1 together"
            )
    return crop


def _share(name: str, value: object) -> float:
    # True is an int in Python, and no share of anything.
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not 0 <= value <= 1
        or round(value, _DECIMALS) != value
    ):
        raise ValueError(
            f"the crop's {name} is {quoted(value)}, and takes a share of the frame from 0 to 1, "
            f"with {_DECIMALS} decimals at most"
        )
    # A zero is written in one way, whether it came as 0, 0.0 or -0.0.
    return float(value) + 0.0


def as_json(edit: Edit) -> dict[str, object]:
    """The document of an edit, as the API and the event log write it."""
    return {**asdict(edit), "points": [list(point) for point in edit.points]}


def as_text(edit: Edit) -> str:
    """The document as the catalogue stores it. One edit always gives the same text."""
    return json.dumps(as_json(edit))


def version_of(edit: Edit | None) -> str | None:
    """What stands for an edit when a save says what it was made on. ``None`` for no edit."""
    if edit is None:
        return None
    return hashlib.sha256(json.dumps(named_by(edit)).encode()).hexdigest()[:16]


def named_by(edit: Edit) -> dict[str, object]:
    """What a hash of an edit is made from: the document, without a field that is later than the
    first ones and changes nothing in it. So the hash of an edit from before such a field stays,
    and an edit that is open in a tab while the server is upgraded can still be saved."""
    document = as_json(edit)
    for name, unchanged in LATER_FIELDS.items():
        if document[name] == unchanged:
            del document[name]
    return document


@dataclass(frozen=True, slots=True)
class Originals:
    """The files of a shot that an edit can read. There is one at least."""

    raw: FileRecord | None
    rendered: FileRecord | None

    @property
    def owner(self) -> FileRecord:
        """The file whose checksum the edit belongs to."""
        return self._first(self.raw, self.rendered)

    def read_by(self, edit: Edit) -> FileRecord:
        """The file this edit reads. A shot with one of the two uses what it has."""
        if edit.needs_raw:
            return self._first(self.raw, self.rendered)
        return self._first(self.rendered, self.raw)

    @staticmethod
    def _first(wanted: FileRecord | None, other: FileRecord | None) -> FileRecord:
        found = wanted or other
        assert found is not None  # originals() makes none without a file
        return found


def originals(shape: ShotShape, files: Sequence[FileRecord]) -> Originals | None:
    """What of a shot can be edited, from its files as catalogued. ``None`` for a video, also one
    with a picture beside it, and for a shot with no RAW, JPG or HEIC."""
    if shape is ShotShape.VIDEO:
        return None
    raw, rendered = (
        next((record for record in files if record.kind is kind), None)
        for kind in (FileKind.RAW, FileKind.RENDERED)
    )
    return None if raw is None and rendered is None else Originals(raw, rendered)
