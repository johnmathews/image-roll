"""The finished photos: what is frozen for each when its roll is approved, and how it stands.

A kept shot whose edit changes something gets one more photo in Immich (ADR-0048). What it is made
from is written in the transaction that approves the roll and never read anywhere else, so nothing
that happens later changes the photo. ``docs/promote-upload.md`` §17 has the states. Only
:class:`~image_roll.catalogue.store.Catalogue` reads and writes the two tables.
"""

from __future__ import annotations

import hashlib
import json
import math
import zlib
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from image_roll.catalogue.edit import Edit, InvalidEditError
from image_roll.catalogue.edit import as_json as edit_as_json
from image_roll.catalogue.edit import stored as stored_edit
from image_roll.catalogue.look import (
    NO_LOOK,
    InvalidLookError,
    Look,
    whole_number,
    whole_number_or_null,
)
from image_roll.catalogue.look import as_json as look_as_json
from image_roll.catalogue.look import checked as checked_look
from image_roll.catalogue.models import FileKind


class PhotoState(StrEnum):
    WAITING = "waiting"
    #: Its file is whole on the disk. Immich may have it already.
    MADE = "made"
    IN_IMMICH = "in_immich"
    FAILED = "failed"


class Fault(StrEnum):
    """Why a finished photo failed."""

    PROGRAM = "program"
    NO_ROOM = "no_room"
    DISK = "disk"
    MEMORY = "memory"
    NO_ANSWER = "no_answer"
    REFUSED = "refused"
    UNKNOWN = "unknown"
    PRESET_GONE = "preset_gone"
    PRESET_DAMAGED = "preset_damaged"
    ORIGINAL = "original"
    NO_PICTURE = "no_picture"
    RECIPE = "recipe"
    IN_TRASH = "in_trash"

    @property
    def passes(self) -> bool:
        """Whether it is worth another try with nobody doing anything about this photo."""
        return self not in _STAYS


#: The approval found no LUT to freeze, so the photo has none.
WITHOUT_ITS_LUT = frozenset({Fault.PRESET_GONE, Fault.PRESET_DAMAGED})
#: The faults that only another recipe or LUT helps against (``--with-new-recipe``).
NEEDS_NEW_RECIPE = WITHOUT_ITS_LUT | {Fault.RECIPE}
_STAYS = NEEDS_NEW_RECIPE | {Fault.ORIGINAL, Fault.NO_PICTURE, Fault.IN_TRASH}
#: How long after the first failure, the second and so on the next try is. The last one repeats.
PAUSES = (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=4), timedelta(days=1))


@dataclass(frozen=True, slots=True)
class FrozenOriginal:
    """One of the shot's files that Immich shows as a photo."""

    sha256: str
    name: str
    kind: FileKind


@dataclass(frozen=True, slots=True)
class Lies:
    """What the Edit view knew of where the shot's files lie in the frame (``docs/edit.md``)."""

    #: The size of the RAW as it is seen, for an edit that reads the JPG or HEIC beside it.
    raw_size: tuple[int, int] | None = None
    #: For an edit that reads the RAW beside a JPG or HEIC: whether the two were compared,
    measured: bool = False
    #: the size of the camera's preview they were compared on,
    camera_size: tuple[int, int] | None = None
    #: and the left, top, width and height that came out. ``None`` when it can't be told.
    place: tuple[float, float, float, float] | None = None


#: What reading a damaged row raises. Every field is checked, so nearly all of it is ``ValueError``.
NOT_READABLE = (ValueError, TypeError, AttributeError, LookupError, ArithmeticError)
#: Nobody has compared the files yet, or there is one alone.
NOT_COMPARED = Lies()


@dataclass(frozen=True, slots=True)
class Frozen:
    """All that a finished photo is made from, but for the bytes of its LUT."""

    #: ``None`` for a stored edit that this release does not take. Such a photo fails.
    edit: Edit | None
    #: The SHA-256 of the original that the edit reads. It is one of ``originals``.
    reads: str
    originals: tuple[FrozenOriginal, ...]
    look: Look = NO_LOOK
    #: The rule of the LUT as ``Rule.to_json`` gives it.
    rule: Mapping[str, Any] | None = None
    #: The identity of the recipe, for an edit that reads a RAW.
    recipe: str | None = None
    lies: Lies = NOT_COMPARED
    rating: int | None = None
    #: The wall-clock time of capture, which has no zone.
    capture_time: datetime | None = None
    #: The camera's offset from UTC in minutes, when the catalogue knows it of one of the files.
    utc_offset: int | None = None
    make: str | None = None
    model: str | None = None

    @property
    def original(self) -> FrozenOriginal:
        """The file the edit reads."""
        return next(each for each in self.originals if each.sha256 == self.reads)

    @classmethod
    def unreadable(cls) -> Frozen:
        """What stands in for a damaged one. It has nothing to make a photo from."""
        return cls(edit=None, reads="", originals=())

    def as_text(self) -> str:
        return json.dumps(
            {
                **asdict(self),
                "edit": None if self.edit is None else edit_as_json(self.edit),
                "look": look_as_json(self.look),
                "capture_time": None
                if self.capture_time is None
                else self.capture_time.isoformat(),
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_text(cls, text: str) -> Frozen:
        """Raises :data:`NOT_READABLE` for what no release wrote. Each field is checked here, for
        the photo is read long before it is made, and by pages that show other photos too."""
        data = json.loads(text)
        try:
            edit = None if data["edit"] is None else stored_edit(data["edit"])
            look = checked_look(data["look"])
        except (InvalidEditError, InvalidLookError):
            # Of another release. The photo fails and says so, and the others go on.
            edit, look = None, NO_LOOK
        taken, lies = _text_or_null(data, "capture_time"), data["lies"]
        frozen = cls(
            edit=edit,
            reads=_text(data, "reads"),
            originals=tuple(_original(each) for each in _list(data["originals"], "originals")),
            look=look,
            rule=_rule(data["rule"]),
            recipe=_text_or_null(data, "recipe"),
            lies=Lies(
                raw_size=_size(lies, "raw_size"),
                measured=_yes_or_no(lies, "measured"),
                camera_size=_size(lies, "camera_size"),
                place=_place(lies["place"]),
            ),
            rating=whole_number_or_null("rating", data["rating"], 0, 5),
            capture_time=None if taken is None else datetime.fromisoformat(taken),
            utc_offset=whole_number_or_null("utc_offset", data["utc_offset"], -_DAY, _DAY),
            make=_text_or_null(data, "make"),
            model=_text_or_null(data, "model"),
        )
        if frozen.reads not in {each.sha256 for each in frozen.originals}:
            raise ValueError("the original that the edit reads is none of the photo's")
        return frozen


#: The most that a time zone can be off UTC, in minutes.
_DAY = 24 * 60 - 1
#: No picture has a longer side.
_LONGEST = 1_000_000


def _text(values: Mapping[str, Any], name: str) -> str:
    value = values[name]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} is no text")
    return value


def _text_or_null(values: Mapping[str, Any], name: str) -> str | None:
    return None if values[name] is None else _text(values, name)


def _yes_or_no(values: Mapping[str, Any], name: str) -> bool:
    value = values[name]
    if not isinstance(value, bool):
        raise ValueError(f"{name} is neither true nor false")
    return value


def _list(value: object, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{name} is no list")
    return value


def _number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError(f"{name} is no number")
    return value


def _original(value: Mapping[str, Any]) -> FrozenOriginal:
    if value.keys() != {"sha256", "name", "kind"}:
        raise ValueError("an original has other fields")
    kind = FileKind(value["kind"])
    if kind not in (FileKind.RAW, FileKind.RENDERED):
        raise ValueError("an original is no photo")
    return FrozenOriginal(_text(value, "sha256"), _text(value, "name"), kind)


def _rule(value: object) -> dict[str, dict[str, float]] | None:
    """The parts of a rule by their names. Which there are is for ``Rule.from_json``."""
    if value is None:
        return None
    if not isinstance(value, dict) or not all(isinstance(part, dict) for part in value.values()):
        raise ValueError("the rule is none")
    return {
        name: {each: _number(number, each) for each, number in part.items()}
        for name, part in value.items()
    }


def _size(values: Mapping[str, Any], name: str) -> tuple[int, int] | None:
    if values[name] is None:
        return None
    width, height = (whole_number(name, side, 1, _LONGEST) for side in _list(values[name], name))
    return width, height


def _place(value: object) -> tuple[float, float, float, float] | None:
    if value is None:
        return None
    left, top, width, height = (_number(each, "place") for each in _list(value, "place"))
    return left, top, width, height


@dataclass(frozen=True, slots=True)
class PackedLut:
    """The bytes of a ``.cube`` file as the catalogue keeps them."""

    sha256: str
    packed: bytes

    @classmethod
    def of(cls, content: bytes) -> PackedLut:
        return cls(hashlib.sha256(content).hexdigest(), zlib.compress(content))

    def content(self) -> bytes:
        """The file's bytes. Raises ``ValueError`` when they are not the ones that were kept."""
        try:
            content = zlib.decompress(self.packed)
        except zlib.error as error:
            raise ValueError(f"the LUT {self.sha256[:12]} is damaged: {error}") from error
        if hashlib.sha256(content).hexdigest() != self.sha256:
            raise ValueError(f"the LUT {self.sha256[:12]} is damaged: it has another checksum")
        return content


@dataclass(frozen=True, slots=True)
class PhotoDraft:
    """A finished photo to be frozen with the approval of its roll."""

    #: The shot's key, which is one of its kind in the roll.
    shot: str
    #: The name Immich shows.
    name: str
    frozen: Frozen
    lut: PackedLut | None = None
    #: Why it can't be made, when that is known at the approval already.
    fault: Fault | None = None
    why: str | None = None


@dataclass(frozen=True, slots=True)
class FinishedPhoto:
    """A finished photo as the catalogue has it. Every time is time zone aware, UTC."""

    id: int
    #: The names of its roll and its shot. Both can have left the catalogue.
    roll: str
    shot: str
    name: str
    frozen: Frozen
    lut_sha256: str | None
    state: PhotoState
    fault: Fault | None
    #: The sentence that says what happened and what to do.
    why: str | None
    #: How often its making was started without an outcome since the last one.
    starts: int
    #: How often it failed in a row.
    tries: int
    #: When it is tried again by itself. ``None`` for a failure that stays.
    next_try_at: datetime | None
    sha1: str | None
    #: The SHA-1 of the originals, by their SHA-256, as far as they are known.
    sha1s: Mapping[str, str]
    asset_id: str | None
    approved_at: datetime
    changed_at: datetime
    #: What was frozen can't be read, and ``frozen`` is empty. Such a photo is neither made nor
    #: sent, and the others go on.
    damaged: bool = False

    def helped_by_a_retry(self, recipe: str) -> bool:
        """Whether a failed photo can come out with what was frozen for it. ``recipe`` is the one
        that this release has. For the others there is ``--with-new-recipe``."""
        if self.damaged:
            return False
        if self.fault is Fault.RECIPE:
            return self.frozen.recipe == recipe
        return self.state is PhotoState.FAILED and self.fault not in WITHOUT_ITS_LUT
