"""The catalogue store: the only code that reads or writes catalogue rows.

Every stage, decision and roll-state change is a method on :class:`Catalogue`.
Each one checks the move against the legal sets in ``models.py``, makes the
change and writes its row to the ``events`` table in one transaction
(ADR-0003). A refused change writes nothing.

Setting a decision, a stage or a roll state to the value it already has is not
a change: nothing is written and no event is logged.

Retention (ADR-0010) has its own methods: :meth:`Catalogue.mark_archived`,
:meth:`Catalogue.close_roll`, :meth:`Catalogue.deletable_files`,
:meth:`Catalogue.mark_deleted` and :meth:`Catalogue.retire_roll`.
``deletable_files`` is the single source of truth for which files may be deleted.
:meth:`Catalogue.remove_roll` backs a roll out while it is under review.
:meth:`Catalogue.record_upload` records a roll's upload together with the files
immich-go left out of it, which are not in Immich (ADR-0014).

The login's password, once it is changed, is a row of its own:
:meth:`Catalogue.stored_password`, :meth:`Catalogue.store_password` and
:meth:`Catalogue.forget_password` (ADR-0016). The store keeps the hash as text and
never reads it, and no event holds it.

The reviewer's preferences are rows of their own too: :meth:`Catalogue.preferences` and
:meth:`Catalogue.set_preferences` (ADR-0030). Which preferences exist and the values each
takes are named in ``preferences.py``, never here.

How a preset looks, its sliders, its curve and its black and white points, is kept by the
preset's name:
:meth:`Catalogue.preset_looks` and :meth:`Catalogue.set_preset_look` (ADR-0039, ADR-0041,
ADR-0042).

The edit of a photo is a row by the checksum of the original it belongs to, so it outlives the
roll: :meth:`Catalogue.edit_of` and :meth:`Catalogue.set_edit` (ADR-0046).

The finished photos of those edits are frozen by :meth:`Catalogue.approve_roll`, in the transaction
that approves the roll. Their rows outlive it too (ADR-0048).

``docs/catalogue.md`` describes the tables and the event log.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from collections.abc import Callable, Collection, Container, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import TracebackType
from typing import Any, Self

from image_roll.catalogue import db
from image_roll.catalogue.analysis_models import (
    AnalysisGroup,
    AnalysisGroupDraft,
    GroupKind,
    ShotAnalysis,
    ShotAnalysisDraft,
    ShotRanking,
    SignalValue,
    Suggestion,
)
from image_roll.catalogue.db import CatalogueError
from image_roll.catalogue.edit import (
    NO_EDIT,
    Edit,
    InvalidEditError,
    Originals,
    UnreadableEditError,
    originals,
    version_of,
)
from image_roll.catalogue.edit import as_json as edit_as_json
from image_roll.catalogue.edit import as_text as edit_as_text
from image_roll.catalogue.edit import checked as checked_edit
from image_roll.catalogue.edit import stored as stored_edit
from image_roll.catalogue.finished import (
    NEEDS_NEW_RECIPE,
    NOT_READABLE,
    PAUSES,
    Fault,
    FinishedPhoto,
    Frozen,
    PackedLut,
    PhotoDraft,
    PhotoState,
)
from image_roll.catalogue.look import (
    LEVELS,
    NO_LOOK,
    POINTS,
    InvalidLookError,
    Look,
    quoted,
)
from image_roll.catalogue.look import as_json as look_as_json
from image_roll.catalogue.look import checked as checked_look
from image_roll.catalogue.models import (
    CLOSABLE_ROLL_STATES,
    LEGAL_ROLL_MOVES,
    LEGAL_STAGE_MOVES,
    MAX_RATING,
    MIN_RATING,
    REJECT_RETENTION,
    RETENTION_STAGES,
    REVIEWABLE_ROLL_STATES,
    STAGE_MOVES_BY_ROLL_STATE,
    Decision,
    DeletableFile,
    FileFate,
    FileKind,
    FileMetadata,
    FileRecord,
    RetiredFile,
    RetiredOutcome,
    RetiredRoll,
    Roll,
    RollState,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
    StoredPassword,
    is_rating,
)
from image_roll.catalogue.preferences import checked as checked_preferences
from image_roll.catalogue.preferences import filled as filled_preferences

_logger = logging.getLogger("image_roll.catalogue")

ROLL_CREATED = "roll_created"
DECISION_CHANGED = "decision_changed"
RATING_CHANGED = "rating_changed"
SHOTS_VIEWED = "shots_viewed"
STAGE_CHANGED = "stage_changed"
ROLL_STATE_CHANGED = "roll_state_changed"
ROLL_RETIRED = "roll_retired"
ROLL_REMOVED = "roll_removed"
ROLL_BROUGHT_BACK = "roll_brought_back"
PASSWORD_CHANGED = "password_changed"
PASSWORD_FORGOTTEN = "password_forgotten"
PREFERENCE_CHANGED = "preference_changed"
#: A change of a preset's look, its curve too. The name is from before the curve, and the log
#: keeps one name for one thing.
PRESET_LOOK_CHANGED = "preset_sliders_changed"
EDIT_CHANGED = "edit_changed"
#: A finished photo was frozen, or came to another state. It names its roll in the detail alone, for
#: the roll's own events go when it retires.
FINISHED_PHOTO_CHANGED = "finished_photo_changed"

#: Actions only the store's own methods write. ``record_event`` refuses them, so an
#: event with one of these names always stands for a change that really happened.
STATE_CHANGE_ACTIONS: frozenset[str] = frozenset(
    {
        ROLL_CREATED,
        DECISION_CHANGED,
        RATING_CHANGED,
        SHOTS_VIEWED,
        STAGE_CHANGED,
        ROLL_STATE_CHANGED,
        ROLL_RETIRED,
        ROLL_REMOVED,
        ROLL_BROUGHT_BACK,
        PASSWORD_CHANGED,
        PASSWORD_FORGOTTEN,
        PREFERENCE_CHANGED,
        PRESET_LOOK_CHANGED,
        EDIT_CHANGED,
        FINISHED_PHOTO_CHANGED,
    }
)

#: The ``Catalogue`` method that takes a file to each retention stage.
_RETENTION_METHODS: Mapping[Stage, str] = {
    Stage.ARCHIVED: "mark_archived",
    Stage.SET_ASIDE: "close_roll",
    Stage.DELETED: "mark_deleted",
}

#: How many values go into one ``IN (...)`` list. SQLite caps bound parameters.
_CHUNK = 500

#: How a stored password hash starts: the one kind the login reads (``image_roll.web.passwords``).
_HASH_PREFIX = "scrypt:"


class UnknownRollError(CatalogueError):
    """No roll has that name or id."""


class UnknownShotError(CatalogueError):
    """No shot has that id."""


class InvalidRollError(CatalogueError):
    """A new roll has an unusable name, a repeated shot key or an unusable file path."""


class DuplicateRollError(CatalogueError):
    """A roll with that name is already catalogued."""


class DuplicateChecksumError(CatalogueError):
    """A file's content is already catalogued. A file that is no sidecar is catalogued once."""

    def __init__(self, message: str, *, sha256: str, hint: str | None = None) -> None:
        super().__init__(message, hint=hint)
        self.sha256 = sha256


class IllegalStageMoveError(CatalogueError):
    """A stage move outside ``LEGAL_STAGE_MOVES``, or one the roll's state does not allow."""


class IllegalRollMoveError(CatalogueError):
    """A roll state move outside ``LEGAL_ROLL_MOVES``."""


class RollNotReviewableError(CatalogueError):
    """A decision was set on a shot whose roll is past review."""


class InvalidAnalysisError(CatalogueError):
    """Analysis results the catalogue cannot hold: a wrong shot, file, score or rank."""


class UnknownFileError(CatalogueError):
    """No file has that id."""


class InvalidLibraryPathError(CatalogueError):
    """A library path that does not stay inside ``library/``, or a second one for a file."""


class RollNotClosableError(CatalogueError):
    """A roll whose upload is not recorded, or that has a keeper not yet archived."""


class ClockBehindError(CatalogueError):
    """The clock reads earlier than the newest time the event log holds."""


class FileNotDeletableError(CatalogueError):
    """A deletion that :meth:`Catalogue.deletable_files` does not allow."""


class RollNotRetirableError(CatalogueError):
    """A roll that is not closed, or that has a file neither archived nor deleted."""


class RollNotRemovableError(CatalogueError):
    """A roll that is past review, or that has a file at any stage but ``inbox``."""


class RollNotReturnableError(CatalogueError):
    """A roll that is not closed, or with nothing set aside, or with a file already deleted."""


class NoEditPossibleError(CatalogueError):
    """A shot that is a video, or has no RAW, JPG or HEIC."""


class PhotoMovedOnError(CatalogueError):
    """A finished photo is not in a state from which it can make this move."""


class EditConflictError(CatalogueError):
    """The stored edit is another one than the one a save was made on."""


@dataclass(frozen=True, slots=True)
class Event:
    """One row of the event log: a change, or a fact recorded with ``record_event``."""

    id: int
    #: Time zone aware, UTC.
    at: datetime
    actor: str
    action: str
    roll_id: int | None = None
    shot_id: int | None = None
    file_id: int | None = None
    #: The value before and after, for a change. ``None`` for a recorded fact.
    old: str | None = None
    new: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict, hash=False)


@dataclass(frozen=True, slots=True)
class DecisionChange:
    """One shot's decision, stars and whether it was viewed, before and after a call to
    :meth:`Catalogue.set_decisions`."""

    shot_id: int
    old: Decision
    new: Decision
    #: The stars before and after, 1 to 5, or ``None`` for none (ADR-0022).
    old_rating: int | None = None
    new_rating: int | None = None
    #: Whether the shot was viewed before, and is now (ADR-0056).
    old_viewed: bool = field(kw_only=True)
    new_viewed: bool = field(kw_only=True)


@dataclass(frozen=True, slots=True)
class CataloguedCopy:
    """Where the catalogue says a file with some content is.

    The stage says where the file belongs: ``00_inbox/<roll>/<rel_path>`` up to
    ``uploaded``, ``library/<library_path>`` at ``archived``,
    ``_rejected/<roll>/<rel_path>`` at ``set_aside``, and nowhere at ``deleted``.
    """

    sha256: str
    #: The name of the file's roll, which is also the roll's folder name.
    roll: str
    rel_path: PurePosixPath
    size: int
    kind: FileKind
    stage: Stage
    #: Where the keeper is under ``library/``. Set at stage ``archived``.
    library_path: PurePosixPath | None = None


@dataclass(frozen=True, slots=True)
class ShotMatch:
    """What :meth:`Catalogue.search_shots` looks for. A field left ``None`` asks nothing.

    ``text``, ``captured`` and ``clock`` are alternatives: a shot is found when any one of
    them matches. Every other field is a condition each shot found meets. Text is
    compared without regard to ASCII letter case. With no field set, every shot is found.
    """

    #: Part of the name of one of the shot's files, or of its camera's make and model with
    #: or without the spaces.
    text: str | None = None
    #: The start of the capture time as stored, ``2026-12-11T14:05`` or a part of it.
    captured: str | None = None
    #: The start of the time of day, ``14:05`` or a part of it.
    clock: str | None = None
    #: A reason one of the shot's signals gave, or the reason for its suggestion.
    reason: str | None = None
    #: Also find ``reason`` followed by a space and a count in brackets, as closed eyes
    #: gives it: "Eyes closed" then finds "Eyes closed (2 of 5 faces)" too.
    reason_counted: bool = False
    shape: ShotShape | None = None
    suggestion: Suggestion | None = None
    #: Leave out a shot that is alone in its group.
    has_company: bool = False


#: What follows a reason before its count: "Eyes closed" then " (2 of 5 faces)".
REASON_COUNT_OPENS = " ("


@dataclass(frozen=True, slots=True)
class FoundShot:
    """A shot a search found, with what the contact sheet says of it."""

    shot: Shot
    roll: Roll
    #: The shot's place in its roll by capture time, from 1, as the contact sheet numbers it.
    frame: int
    #: The shot's analysis: all ``None``, and ``has_preview`` false, without one.
    group_id: int | None
    group_position: int | None
    #: How many shots its group holds, itself included.
    group_size: int | None
    position: int | None
    rank: int | None
    suggestion: Suggestion | None
    suggestion_reason: str | None
    has_preview: bool
    #: Every signal's reasons, in the order the signals were measured.
    reasons: tuple[str, ...]
    #: The stages of the shot's files.
    stages: frozenset[Stage]


@dataclass(frozen=True, slots=True)
class KeptRaw:
    """The RAW file of a kept shot, or of an edited one, by what it takes to find the rest."""

    roll: str
    shot_id: int
    sha256: str


#: The one query behind :meth:`Catalogue.search_shots`. ``{where}`` is built from a
#: :class:`ShotMatch` and holds only placeholders for its values.
_SEARCH_SHOTS = """
WITH numbered AS (
    SELECT id, roll_id, key, shape, decision, capture_time, make, model, rating, viewed,
           ROW_NUMBER() OVER (
               PARTITION BY roll_id ORDER BY capture_time IS NULL, capture_time, key
           ) AS frame
    FROM shots
),
sizes AS (SELECT group_id, COUNT(*) AS shots FROM analysis_shots GROUP BY group_id)
SELECT n.id, n.roll_id, n.key, n.shape, n.decision, n.capture_time, n.make, n.model, n.rating,
       n.viewed, n.frame,
       rolls.name AS roll_name, rolls.source AS roll_source, rolls.state AS roll_state,
       rolls.created_at AS roll_created_at,
       a.group_id, g.position AS group_position, sizes.shots AS group_size, a.position, a.rank,
       a.suggestion,
       a.suggestion_reason, a.source_file_id,
       (SELECT json_group_array(DISTINCT stage) FROM files WHERE files.shot_id = n.id)
           AS stages,
       (SELECT json_group_array(value) FROM (
            SELECT reason.value AS value
            FROM analysis_signals AS signal, json_each(signal.reasons) AS reason
            WHERE signal.shot_id = n.id
            ORDER BY signal.rowid, reason.key
       )) AS reasons
FROM numbered AS n
JOIN rolls ON rolls.id = n.roll_id
LEFT JOIN analysis_shots AS a ON a.shot_id = n.id
LEFT JOIN analysis_groups AS g ON g.id = a.group_id
LEFT JOIN sizes ON sizes.group_id = a.group_id
{where}
ORDER BY n.roll_id DESC, g.position IS NULL, g.position, a.rank IS NULL, a.rank, a.position,
         n.frame
"""

#: The name of a file, the part of its path after the last slash.
_FILE_NAME = (
    "substr(files.rel_path, length(rtrim(files.rel_path, replace(files.rel_path, '/', ''))) + 1)"
)


class Catalogue:
    """The catalogue database, opened for reading and writing.

    A ``Catalogue`` belongs to the thread that opened it: SQLite raises
    ``ProgrammingError`` when another thread uses it. Open one per unit of work
    (the web API opens one per request) and close it afterwards. Opening an
    up-to-date database is cheap. Several processes may hold the same database
    open: a writer waits up to ``timeout`` seconds for the lock, then raises
    :class:`~image_roll.catalogue.db.CatalogueBusyError`.

    Use it as a context manager, or call :meth:`close`.
    """

    def __init__(
        self,
        connection: sqlite3.Connection,
        path: Path,
        *,
        migrations_applied: tuple[int, ...] = (),
    ) -> None:
        """Wrap a connection from :func:`image_roll.catalogue.db.open_database`.

        Callers use :meth:`open`.
        """
        connection.row_factory = sqlite3.Row
        self._connection = connection
        self._path = path
        self._migrations_applied = migrations_applied
        self._schema_version = db.schema_version(connection)

    @classmethod
    def open(cls, path: Path, *, timeout: float = db.DEFAULT_TIMEOUT) -> Self:
        """Open the catalogue at ``path``.

        Creates the parent folder and the file when they are missing and applies
        any pending migration. Refuses a database newer than this code.
        """
        connection, applied = db.open_database(path, timeout=timeout)
        return cls(connection, path, migrations_applied=applied)

    def close(self) -> None:
        """Close the connection. Closing twice is harmless."""
        self._connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def schema_version(self) -> int:
        """The number of the newest migration applied to this database."""
        return self._schema_version

    @property
    def migrations_applied(self) -> tuple[int, ...]:
        """The migrations this ``open`` applied. Empty when the database was up to date."""
        return self._migrations_applied

    # --- rolls -----------------------------------------------------------------------------

    def create_roll(
        self, name: str, source: str, shots: Sequence[ShotDraft], *, actor: str
    ) -> Roll:
        """Catalogue a new roll with its shots and their files.

        One transaction writes the roll (state ``ingested``), its shots
        (decision ``undecided``), their files (stage ``inbox``) and one
        ``roll_created`` event. Any failure leaves no rows.

        Raises :class:`DuplicateChecksumError` when a file's ``sha256`` is already
        catalogued or appears twice in ``shots``: ask :meth:`catalogued_copies`
        first and leave those files out. A sidecar is exempt, and a sidecar's
        bytes never make another kind of file a duplicate: two photos marked the
        same way have byte-identical sidecars, and each shot keeps its own.
        """
        _require_actor(actor)
        _check_new_roll(name, shots)
        files = [scanned for shot in shots for scanned in shot.files]
        with self._transaction():
            self._require_free_name(name)
            once = [scanned for scanned in files if scanned.kind is not FileKind.SIDECAR]
            catalogued = self.catalogued_copies(scanned.sha256 for scanned in once)
            for scanned in once:
                earlier = next(
                    (
                        copy
                        for copy in catalogued.get(scanned.sha256, ())
                        if copy.kind is not FileKind.SIDECAR
                    ),
                    None,
                )
                if earlier is not None:
                    raise DuplicateChecksumError(
                        f"Couldn't create roll {name!r}: {scanned.rel_path} has the same "
                        f"content (sha256 {scanned.sha256[:12]}…) as "
                        f"{earlier.roll}/{earlier.rel_path}, which is already in the catalogue. "
                        "A file is catalogued once, so nothing was written.",
                        sha256=scanned.sha256,
                        hint="Run the ingest again. It skips files that are already catalogued.",
                    )
            created_at = _now()
            roll_id = self._insert(
                "INSERT INTO rolls (name, source, state, created_at) VALUES (?, ?, ?, ?)",
                (name, source, RollState.INGESTED.value, _timestamp(created_at)),
            )
            for shot in shots:
                shot_id = self._insert(
                    "INSERT INTO shots (roll_id, key, shape, decision, capture_time, make, model) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        roll_id,
                        shot.key,
                        shot.shape.value,
                        Decision.UNDECIDED.value,
                        _optional_timestamp(shot.capture_time),
                        shot.make,
                        shot.model,
                    ),
                )
                for scanned in shot.files:
                    metadata = scanned.metadata
                    self._insert(
                        "INSERT INTO files (roll_id, shot_id, rel_path, size, sha256, kind, "
                        "format, stage, capture_time, utc_offset_minutes, make, model, width, "
                        "height, duration_seconds, codec, content_identifier, extra) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            roll_id,
                            shot_id,
                            str(scanned.rel_path),
                            scanned.size,
                            scanned.sha256,
                            scanned.kind.value,
                            scanned.format,
                            Stage.INBOX.value,
                            _optional_timestamp(metadata.capture_time),
                            metadata.utc_offset_minutes,
                            metadata.make,
                            metadata.model,
                            metadata.width,
                            metadata.height,
                            metadata.duration_seconds,
                            metadata.codec,
                            metadata.content_identifier,
                            _json(metadata.extra),
                        ),
                    )
            self._log(
                ROLL_CREATED,
                actor,
                roll_id=roll_id,
                detail={"source": source, "shots": len(shots), "files": len(files)},
            )
        return Roll(
            id=roll_id, name=name, source=source, state=RollState.INGESTED, created_at=created_at
        )

    def _require_free_name(self, name: str) -> None:
        """Refuse a roll name that a roll has or had."""
        if self._select("SELECT 1 FROM rolls WHERE name = ?", (name,)):
            raise DuplicateRollError(
                f"Couldn't create roll {name!r}: a roll with that name is already in the "
                f"catalogue at {self._path}.",
                hint="Choose a name no roll has yet. Roll names end in a counter for "
                "this reason: use the next number.",
            )
        if self._select("SELECT 1 FROM retired_rolls WHERE name = ?", (name,)):
            raise DuplicateRollError(
                f"Couldn't create roll {name!r}: a roll with that name has finished and "
                f"been retired from the catalogue at {self._path}, and a retired roll's "
                "name is never used again.",
                hint="Choose a name no roll has had. Roll names end in a counter for "
                "this reason: use the next number.",
            )

    def known_checksums(self, checksums: Iterable[str]) -> set[str]:
        """Which of these ``sha256`` values belong to a file already in the catalogue.

        A file of any kind counts. :meth:`catalogued_copies` also says where each
        file is, which a caller needs before it relies on the copy. A retired
        roll's files are not counted: :meth:`retired_copies` reads those.
        """
        return set(self.catalogued_copies(checksums))

    def catalogued_copies(self, checksums: Iterable[str]) -> dict[str, tuple[CataloguedCopy, ...]]:
        """Every catalogued file with one of these ``sha256`` values, by checksum.

        A checksum the catalogue does not hold has no entry. One that it holds
        has one file, or several when sidecars share their bytes, in the order
        catalogued. The catalogue only says where a file should be: whether it
        is there is for the caller to check on disk. A retired roll's files are
        not here: :meth:`retired_copies` reads those.
        """
        wanted = sorted(set(checksums))
        found: dict[str, list[CataloguedCopy]] = {}
        for start in range(0, len(wanted), _CHUNK):
            chunk = wanted[start : start + _CHUNK]
            rows = self._select(
                "SELECT files.sha256, files.rel_path, files.size, files.kind, files.stage, "
                "files.library_path, rolls.name "
                "FROM files JOIN rolls ON rolls.id = files.roll_id "
                f"WHERE files.sha256 IN ({', '.join('?' * len(chunk))}) ORDER BY files.id",
                chunk,
            )
            for row in rows:
                found.setdefault(row["sha256"], []).append(
                    CataloguedCopy(
                        sha256=row["sha256"],
                        roll=row["name"],
                        rel_path=PurePosixPath(row["rel_path"]),
                        size=row["size"],
                        kind=FileKind(row["kind"]),
                        stage=Stage(row["stage"]),
                        library_path=_optional_path(row["library_path"]),
                    )
                )
        return {sha256: tuple(copies) for sha256, copies in found.items()}

    def get_roll(self, name: str) -> Roll:
        """The roll with this name. Raises :class:`UnknownRollError` when there is none."""
        rows = self._select("SELECT * FROM rolls WHERE name = ?", (name,))
        if not rows:
            raise self._unknown_roll(f"No roll named {name!r}")
        return _roll(rows[0])

    def get_roll_by_id(self, roll_id: int) -> Roll:
        """The roll with this id. Raises :class:`UnknownRollError` when there is none."""
        rows = self._select("SELECT * FROM rolls WHERE id = ?", (roll_id,))
        if not rows:
            raise self._unknown_roll(f"No roll with id {roll_id}")
        return _roll(rows[0])

    def list_rolls(self) -> list[Roll]:
        """Every roll, newest first."""
        return [_roll(row) for row in self._select("SELECT * FROM rolls ORDER BY id DESC")]

    def set_roll_state(self, roll_id: int, state: RollState, *, actor: str) -> Roll:
        """Move a roll to ``state`` and log it. Returns the roll as it now is.

        Accepts the moves in ``LEGAL_ROLL_MOVES`` and raises
        :class:`IllegalRollMoveError` for any other. A roll already in ``state``
        is returned unchanged and nothing is logged.

        ``CLOSED`` is refused here too: :meth:`close_roll` closes a roll, because
        closing sets the roll's rejects aside in the same transaction. Promote approves a
        roll with :meth:`approve_roll`, which freezes its finished photos too.
        """
        _require_actor(actor)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state is state:
                return roll
            if state is RollState.CLOSED:
                raise IllegalRollMoveError(
                    f"Couldn't move roll {roll.name!r} from '{roll.state}' to '{state}': a "
                    "roll is closed together with its files not kept being set aside, and this "
                    "call "
                    "changes only the state. Nothing was changed.",
                    hint="This is a fault in the calling code: it should call "
                    "Catalogue.close_roll.",
                )
            _check_roll_move(roll, state)
            self._set_roll_state(roll, state, actor)
        return replace(roll, state=state)

    def approve_roll(
        self,
        roll_id: int,
        photos: Callable[[Roll], Sequence[PhotoDraft]],
        *,
        actor: str,
        event: tuple[str, Mapping[str, Any]] | None = None,
    ) -> Roll:
        """Approve a roll and freeze its finished photos, in one transaction (ADR-0048).

        ``photos`` is called inside the transaction, so what it reads of this catalogue is what the
        roll is approved with. It reads no file, for everybody else waits meanwhile. An exception
        of it changes nothing. ``event`` is an action and its detail, logged before the approval as
        :meth:`record_event` does it. A roll that is approved already is returned as it is.
        """
        _require_actor(actor)
        if event is not None:
            _require_recordable(event[0])
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state is RollState.APPROVED:
                return roll
            _check_roll_move(roll, RollState.APPROVED)
            if event is not None:
                self._log(event[0], actor, roll_id=roll.id, detail=event[1])
            for draft in photos(roll):
                self._freeze(roll, draft, actor)
            self._set_roll_state(roll, RollState.APPROVED, actor)
        return replace(roll, state=RollState.APPROVED)

    def _set_roll_state(
        self, roll: Roll, state: RollState, actor: str, *, at: datetime | None = None
    ) -> None:
        self._connection.execute("UPDATE rolls SET state = ? WHERE id = ?", (state.value, roll.id))
        self._log(
            ROLL_STATE_CHANGED,
            actor,
            roll_id=roll.id,
            old=roll.state.value,
            new=state.value,
            at=at,
        )

    def record_upload(
        self,
        roll_id: int,
        not_in_immich: Mapping[int, str],
        *,
        actor: str,
        action: str,
        detail: Mapping[str, Any] | None = None,
    ) -> Roll:
        """Record a roll's clean upload in one transaction (ADR-0014). Returns the roll as
        it now is.

        Marks each file ``not_in_immich`` names (a file id, and the reason immich-go's log
        gave for leaving it out) as not in Immich, logs ``action`` with ``detail`` and the
        list of those files, and moves the roll from ``approved`` to ``uploaded``. Every
        other file of the roll reads as in Immich. Each file named must be the roll's and at
        ``uploaded``: the caller moves the kept files there first.

        Raises :class:`IllegalRollMoveError` when the roll is not ``approved``,
        :class:`UnknownFileError` for a file id the catalogue does not have, and
        ``ValueError`` for a file of another roll, a file not at ``uploaded``, an empty
        reason or an action :meth:`record_event` refuses. A refusal changes nothing.
        """
        _require_actor(actor)
        _require_recordable(action)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state is not RollState.APPROVED:
                raise IllegalRollMoveError(
                    f"Couldn't record the upload of roll {roll.name!r}: the roll is "
                    f"'{roll.state}', and an upload is recorded only for a roll that is "
                    "'approved'. Nothing was changed.",
                    hint="The upload of this roll is recorded already."
                    if roll.state is RollState.UPLOADED
                    else "This is a fault in the calling code: a roll is uploaded only after "
                    "its approval.",
                )
            listed: list[dict[str, object]] = []
            for file_id in sorted(not_in_immich):
                reason = not_in_immich[file_id]
                record = self.get_file(file_id)
                if record.roll_id != roll.id:
                    raise ValueError(
                        f"file {file_id} ({record.rel_path}) is not a file of roll {roll.name!r}"
                    )
                if record.stage is not Stage.UPLOADED:
                    raise ValueError(
                        f"file {file_id} ({record.rel_path}) is at '{record.stage}': only a "
                        "file at 'uploaded' is recorded as not in Immich"
                    )
                if not reason.strip():
                    raise ValueError(
                        f"file {file_id} ({record.rel_path}) has an empty reason: say what "
                        "immich-go's log gave for leaving it out"
                    )
                listed.append({"file_id": file_id, "path": str(record.rel_path), "reason": reason})
            for each in listed:
                self._connection.execute(
                    "UPDATE files SET not_in_immich = ? WHERE id = ?",
                    (each["reason"], each["file_id"]),
                )
            self._log(
                action, actor, roll_id=roll.id, detail={**(detail or {}), "not_in_immich": listed}
            )
            self._set_roll_state(roll, RollState.UPLOADED, actor)
        return replace(roll, state=RollState.UPLOADED)

    # --- shots and files -------------------------------------------------------------------

    def get_shot(self, shot_id: int) -> Shot:
        """The shot with this id. Raises :class:`UnknownShotError` when there is none."""
        rows = self._select("SELECT * FROM shots WHERE id = ?", (shot_id,))
        if not rows:
            raise UnknownShotError(
                f"No shot with id {shot_id} is in the catalogue at {self._path}.",
                hint="Shot ids come from a roll's shot list. Load the roll again and "
                "pick the shot from it.",
            )
        return _shot(rows[0])

    def list_shots(self, roll_id: int) -> list[Shot]:
        """A roll's shots by capture time, those without one last, then by key.

        An unknown ``roll_id`` gives an empty list.
        """
        rows = self._select(
            "SELECT * FROM shots WHERE roll_id = ? "
            "ORDER BY capture_time IS NULL, capture_time, key",
            (roll_id,),
        )
        return [_shot(row) for row in rows]

    def search_shots(self, match: ShotMatch) -> list[FoundShot]:
        """The shots of every roll that ``match`` finds, in one query.

        The newest roll comes first. Inside a roll the shots come in the contact sheet's
        order: the analysis groups in order, best rank first, then the shots with no
        score, then the shots analysis left out, in capture order.
        """
        conditions: list[str] = []
        parameters: list[object] = []
        alternatives: list[str] = []
        if match.text is not None:
            text = match.text.lower()
            alternatives += [
                "EXISTS (SELECT 1 FROM files WHERE files.shot_id = n.id "
                f"AND instr(lower({_FILE_NAME}), ?) > 0)",
                "instr(lower(coalesce(n.make, '') || ' ' || coalesce(n.model, '')), ?) > 0",
                "instr(lower(replace(coalesce(n.make, '') || coalesce(n.model, ''), ' ', '')), ?)"
                " > 0",
            ]
            parameters += [text, text, text.replace(" ", "")]
        if match.captured is not None:
            alternatives.append("substr(lower(n.capture_time), 1, length(?)) = ?")
            parameters += [match.captured.lower()] * 2
        if match.clock is not None:
            alternatives.append("substr(n.capture_time, 12, length(?)) = ?")
            parameters += [match.clock] * 2
        if alternatives:
            conditions.append("(" + " OR ".join(alternatives) + ")")
        if match.reason is not None:
            # A counted reason is matched on its start with substr, never LIKE, so nothing in
            # the reason acts as a wildcard. The reason is only ever a parameter.
            is_reason = "{value} = ?"
            values: list[object] = [match.reason]
            if match.reason_counted:
                is_reason = "({value} = ? OR substr({value}, 1, length(?)) = ?)"
                values += [f"{match.reason}{REASON_COUNT_OPENS}"] * 2
            conditions.append(
                "("
                + is_reason.format(value="a.suggestion_reason")
                + " OR EXISTS (SELECT 1 FROM analysis_signals AS signal, "
                "json_each(signal.reasons) AS reason WHERE signal.shot_id = n.id AND "
                + is_reason.format(value="reason.value")
                + "))"
            )
            parameters += values * 2
        if match.shape is not None:
            conditions.append("n.shape = ?")
            parameters.append(match.shape.value)
        if match.suggestion is not None:
            conditions.append("a.suggestion = ?")
            parameters.append(match.suggestion.value)
        if match.has_company:
            conditions.append("sizes.shots > 1")
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        return [
            _found_shot(row) for row in self._select(_SEARCH_SHOTS.format(where=where), parameters)
        ]

    def kept_raws(self) -> list[KeptRaw]:
        """The RAW file of every kept shot of the rolls under review, in one query.

        The newest roll comes first, and a roll's shots in the contact sheet's order, as in
        :meth:`search_shots`. A shot with two RAW files counts with the first, which is the one
        the Edit view opens.
        """
        states = sorted(state.value for state in REVIEWABLE_ROLL_STATES)
        rows = self._select(
            "SELECT rolls.name AS roll, s.id, f.sha256 FROM shots AS s "
            "JOIN rolls ON rolls.id = s.roll_id "
            "JOIN files AS f ON f.id = (SELECT min(id) FROM files "
            "WHERE files.shot_id = s.id AND files.kind = ?) "
            "LEFT JOIN analysis_shots AS a ON a.shot_id = s.id "
            "LEFT JOIN analysis_groups AS g ON g.id = a.group_id "
            f"WHERE s.decision = ? AND rolls.state IN ({', '.join('?' * len(states))}) "
            "ORDER BY s.roll_id DESC, g.position IS NULL, g.position, a.rank IS NULL, a.rank, "
            "a.position, s.capture_time IS NULL, s.capture_time, s.key",
            [FileKind.RAW.value, Decision.KEEP.value, *states],
        )
        return [KeptRaw(row["roll"], row["id"], row["sha256"]) for row in rows]

    def edited_raws(self) -> list[KeptRaw]:
        """The RAW file of every shot of the rolls under review whose saved edit reads it, in one
        query. The newest edit comes first.

        An edit of the shape alone reads the JPG or HEIC where there is one. One that can't be read
        needs no file.
        """
        states = sorted(state.value for state in REVIEWABLE_ROLL_STATES)
        rows = self._select(
            "SELECT rolls.name AS roll, s.id, edits.sha256, edits.document, "
            "EXISTS (SELECT 1 FROM files WHERE files.shot_id = s.id AND files.kind = ?) AS paired "
            "FROM edits JOIN files AS f USING (sha256) JOIN shots AS s ON s.id = f.shot_id "
            "JOIN rolls ON rolls.id = s.roll_id "
            "WHERE f.id = (SELECT min(id) FROM files "
            "WHERE files.shot_id = s.id AND files.kind = ?) "
            f"AND s.shape != ? AND rolls.state IN ({', '.join('?' * len(states))}) "
            "ORDER BY edits.changed_at DESC, edits.rowid DESC",
            [FileKind.RENDERED.value, FileKind.RAW.value, ShotShape.VIDEO.value, *states],
        )
        return [
            KeptRaw(row["roll"], row["id"], row["sha256"])
            for row in rows
            if (edit := _edit_of_row(row)) is not None and (edit.needs_raw or not row["paired"])
        ]

    def list_files(
        self, *, roll_id: int | None = None, shot_id: int | None = None
    ) -> list[FileRecord]:
        """Files of a roll, of a shot, or of the whole catalogue, in the order catalogued.

        Within a shot the primary file comes first.
        """
        where, values = _where(roll_id=roll_id, shot_id=shot_id)
        rows = self._select(f"SELECT * FROM files{where} ORDER BY id", values)
        return [_file(row) for row in rows]

    def set_decision(self, shot_id: int, decision: Decision, *, actor: str) -> Shot:
        """Set the reviewer's decision on a shot and log it. Returns the shot as it now is.

        Raises :class:`RollNotReviewableError` when the shot's roll is not in
        ``REVIEWABLE_ROLL_STATES``, whatever the value. A shot that already has
        ``decision`` is returned unchanged and nothing is logged. ``Decision.REJECT``
        is a fault in the caller (``ValueError``): no decision is set to it (ADR-0013).
        Clearing a keep clears the shot's stars too, logged as ``rating_changed``
        (ADR-0022). Keep leaves the stars as they are. A change marks the shot viewed
        (ADR-0056).
        """
        _require_actor(actor)
        _require_current(decision)
        with self._transaction():
            shot = self.get_shot(shot_id)
            roll = self.get_roll_by_id(shot.roll_id)
            if roll.state not in REVIEWABLE_ROLL_STATES:
                raise RollNotReviewableError(
                    f"Couldn't set the decision on shot {shot.id} ({shot.key}): its roll "
                    f"{roll.name!r} is {roll.state}, and decisions change only while a roll is "
                    f"{_reviewable_states()}.",
                    hint="Decisions are fixed once a roll is approved. To drop a photo after "
                    "upload, remove it in Immich.",
                )
            if shot.decision is decision:
                return shot
            rating = shot.rating if decision is Decision.KEEP else None
            self._change_shot(shot, decision, rating, True, actor)
        return replace(shot, decision=decision, rating=rating, viewed=True)

    def set_decisions(
        self,
        roll_id: int,
        decisions: Sequence[tuple[int, Decision]],
        *,
        actor: str,
        action: str,
        detail: Mapping[str, Any] | None = None,
        always_record: bool = False,
        ratings: Mapping[int, int | None] | None = None,
        viewed: Mapping[int, bool | None] | None = None,
    ) -> tuple[DecisionChange, ...]:
        """Set the decisions and stars of several shots of one roll and log them as one action.

        ``ratings`` gives a shot named in ``decisions`` its stars, 1 to 5, or none
        (``None``). A shot it leaves out keeps its stars while it stays kept, and
        loses them when its keep is cleared: only a kept shot holds stars (ADR-0022).

        Each shot that changes is marked viewed (ADR-0056). ``viewed`` says otherwise for a
        shot named in ``decisions``: true or false, or ``None`` to leave it as it is, as an
        undo does. A kept shot is viewed whatever it says.

        One transaction makes every change, writes a ``decision_changed`` event for
        each decision that moves and a ``rating_changed`` event for each change of
        stars, and then one event named ``action`` for the roll. That event's
        detail is ``detail`` plus ``changes``: each real change as ``shot_id``,
        ``old``, ``new``, ``old_rating``, ``new_rating``, ``old_viewed`` and
        ``new_viewed``, in the order given. So a decision and the record of the action
        it belongs to exist together or not at all: any failure leaves no decision
        changed and no event written.

        Returns the real changes. A shot that already has its decision and its
        stars is not one, unless ``viewed`` names it and changes that. A change of
        stars alone is one. When nothing changes, nothing is logged, unless
        ``always_record`` asks for the ``action`` event anyway.

        Raises :class:`RollNotReviewableError` when the roll is not in
        ``REVIEWABLE_ROLL_STATES`` and :class:`UnknownShotError` for an unknown
        shot. A shot of another roll, the decision ``reject`` (ADR-0013), an
        ``action`` that is empty or in ``STATE_CHANGE_ACTIONS``, and stars that are
        not 1 to 5, are for a shot this call does not keep or are for a shot it
        does not name, are faults in the caller: ``ValueError``. So is ``viewed`` for
        a shot it does not name.
        """
        _require_actor(actor)
        _require_recordable(action)
        for _, decision in decisions:
            _require_current(decision)
        stars = dict(ratings or {})
        _require_ratings(decisions, stars)
        marks = dict(viewed or {})
        for shot_id in marks.keys() - {named for named, _ in decisions}:
            raise ValueError(f"viewed is given for shot {shot_id}, which is not in this call")
        changes: list[DecisionChange] = []
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state not in REVIEWABLE_ROLL_STATES:
                raise RollNotReviewableError(
                    f"Couldn't set the decision on {_count(len(decisions), 'shot')} of roll "
                    f"{roll.name!r}: the roll is {roll.state}, and decisions change only while "
                    f"a roll is {_reviewable_states()}. Nothing was changed.",
                    hint="Decisions are fixed once a roll is approved. To drop a photo after "
                    "upload, remove it in Immich.",
                )
            for shot_id, decision in decisions:
                shot = self.get_shot(shot_id)
                _require_roll(shot, roll)
                # Only a kept shot holds stars. A kept one not named in ``ratings`` keeps its own.
                rating = stars.get(shot.id, shot.rating) if decision is Decision.KEEP else None
                same = shot.decision is decision and shot.rating == rating
                # A decision marks the shot viewed, unless ``viewed`` names it. ``None`` leaves it.
                asked = marks.get(shot.id, shot.viewed if same else True)
                seen = decision is Decision.KEEP or (shot.viewed if asked is None else asked)
                if same and shot.viewed is seen:
                    continue
                self._change_shot(shot, decision, rating, seen, actor)
                changes.append(
                    DecisionChange(
                        shot.id,
                        shot.decision,
                        decision,
                        shot.rating,
                        rating,
                        old_viewed=shot.viewed,
                        new_viewed=seen,
                    )
                )
            if changes or always_record:
                self._log(
                    action,
                    actor,
                    roll_id=roll.id,
                    detail={
                        **(detail or {}),
                        "changes": [
                            {
                                "shot_id": change.shot_id,
                                "old": change.old.value,
                                "new": change.new.value,
                                "old_rating": change.old_rating,
                                "new_rating": change.new_rating,
                                "old_viewed": change.old_viewed,
                                "new_viewed": change.new_viewed,
                            }
                            for change in changes
                        ],
                    },
                )
        return tuple(changes)

    def set_viewed(
        self, roll_id: int, shot_ids: Sequence[int], viewed: bool, *, actor: str
    ) -> tuple[int, ...]:
        """Mark these shots of one roll as viewed, or take the mark away (ADR-0056).

        One transaction makes the changes and logs one ``shots_viewed`` event for the
        roll, with the ids that changed. Returns those ids. A shot that is so already is
        not a change, and neither is a kept shot whose mark would go: it stays viewed.
        When nothing changes, nothing is logged. No decision changes.

        Raises :class:`RollNotReviewableError` when the roll is past review and
        :class:`UnknownShotError` for an unknown shot. A shot of another roll is a fault
        in the caller: ``ValueError``.
        """
        _require_actor(actor)
        changed: list[int] = []
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state not in REVIEWABLE_ROLL_STATES:
                raise RollNotReviewableError(
                    f"Couldn't save which photos of roll {roll.name!r} were viewed: the roll is "
                    f"{roll.state}, and that changes only while a roll is "
                    f"{_reviewable_states()}. Nothing was changed.",
                    hint="Load the roll again to see it as it is now.",
                )
            for shot_id in shot_ids:
                shot = self.get_shot(shot_id)
                _require_roll(shot, roll)
                if shot.viewed is viewed or shot.decision is Decision.KEEP:
                    continue
                self._connection.execute(
                    "UPDATE shots SET viewed = ? WHERE id = ?", (viewed, shot.id)
                )
                changed.append(shot.id)
            if changed:
                self._log(
                    SHOTS_VIEWED,
                    actor,
                    roll_id=roll.id,
                    detail={"viewed": viewed, "shot_ids": changed},
                )
        return tuple(changed)

    def _change_shot(
        self, shot: Shot, decision: Decision, rating: int | None, viewed: bool, actor: str
    ) -> None:
        """Write a shot's new decision, stars and mark in one statement and log what moved.

        One statement, so the schema's check sees the keep and the stars together: a
        cleared keep never holds stars. A change of the mark has no event here: the
        caller's action holds it. The caller holds the transaction.
        """
        self._connection.execute(
            "UPDATE shots SET decision = ?, rating = ?, viewed = ? WHERE id = ?",
            (decision.value, rating, viewed, shot.id),
        )
        if shot.decision is not decision:
            self._log(
                DECISION_CHANGED,
                actor,
                roll_id=shot.roll_id,
                shot_id=shot.id,
                old=shot.decision.value,
                new=decision.value,
            )
        if shot.rating != rating:
            self._log(
                RATING_CHANGED,
                actor,
                roll_id=shot.roll_id,
                shot_id=shot.id,
                old=_stars(shot.rating),
                new=_stars(rating),
            )

    def move_shot_files(self, shot_id: int, to: Stage, *, actor: str) -> None:
        """Move every file of a shot to stage ``to``, logging one event per file.

        All or nothing: when any file's move is outside ``LEGAL_STAGE_MOVES``, or
        is not among the moves ``STAGE_MOVES_BY_ROLL_STATE`` allows for the state
        of the shot's roll, it raises :class:`IllegalStageMoveError` and no file
        moves. A shot whose files are all at ``to`` already is left alone and
        nothing is logged.

        The stages in ``RETENTION_STAGES`` are refused: each carries a place or a
        time, so each has its own method (:meth:`mark_archived`,
        :meth:`close_roll`, :meth:`mark_deleted`).
        """
        _require_actor(actor)
        with self._transaction():
            shot = self.get_shot(shot_id)
            roll = self.get_roll_by_id(shot.roll_id)
            files = self.list_files(shot_id=shot.id)
            self._move_shot(shot, roll, files, to, actor, unmoved="No file of the shot was moved.")

    def move_roll_files(
        self, roll_id: int, moves: Sequence[tuple[int, Stage]], *, actor: str
    ) -> None:
        """Make the stage moves of many shots of one roll in one transaction.

        ``moves`` holds ``(shot_id, to)`` pairs, made in the order given, each as
        :meth:`move_shot_files` makes it: the same checks, the same one
        ``stage_changed`` event per file, and nothing for a shot whose files are
        at ``to`` already. A later pair sees what an earlier one did, so
        ``(shot, inbox)`` then ``(shot, promoted)`` takes a shot at ``rejected``
        to ``promoted``.

        One commit for the whole roll: each commit of the rollback journal locks
        the database's readers out for a moment, so one per shot stalled the
        review app for as long as the moves took (#56).

        All or nothing: an :class:`IllegalStageMoveError` for any pair, an
        unknown roll or shot, or a shot of another roll (a fault in the caller:
        ``ValueError``) leaves every file of the roll where it was.
        """
        _require_actor(actor)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            shots = {shot.id: shot for shot in self.list_shots(roll.id)}
            files: dict[int, list[FileRecord]] = {}
            for record in self.list_files(roll_id=roll.id):
                files.setdefault(record.shot_id, []).append(record)
            for shot_id, to in moves:
                shot = shots.get(shot_id)
                if shot is None:
                    stranger = self.get_shot(shot_id)  # raises when there is no such shot
                    raise ValueError(
                        f"shot {stranger.id} ({stranger.key}) belongs to another roll than "
                        f"{roll.name!r}: one call moves shots of one roll"
                    )
                files[shot.id] = self._move_shot(
                    shot,
                    roll,
                    files.get(shot.id, []),
                    to,
                    actor,
                    unmoved="No file of the roll was moved.",
                )

    def _move_shot(
        self,
        shot: Shot,
        roll: Roll,
        files: Sequence[FileRecord],
        to: Stage,
        actor: str,
        *,
        unmoved: str,
    ) -> list[FileRecord]:
        """Move a shot's ``files`` to ``to`` inside the caller's transaction.

        Checks every file before it changes one, and returns the files as they
        now are. ``unmoved`` ends a refusal's message: what the caller's
        rollback leaves unmoved.
        """
        if all(record.stage is to for record in files):
            return list(files)
        allowed = STAGE_MOVES_BY_ROLL_STATE[roll.state]
        for record in files:
            if (record.stage, to) not in LEGAL_STAGE_MOVES:
                onward = [new for new in Stage if (record.stage, new) in LEGAL_STAGE_MOVES]
                raise IllegalStageMoveError(
                    f"Couldn't move shot {shot.id} ({shot.key}) to stage '{to}': its file "
                    f"{record.rel_path} is at stage '{record.stage}', and the catalogue "
                    f"does not allow a move from '{record.stage}' to '{to}'. {unmoved}",
                    hint=f"From '{record.stage}' a file can move to: {', '.join(onward)}."
                    if onward
                    else f"Nothing leaves '{record.stage}'. A file at this stage has "
                    "finished the pipeline.",
                )
            if to in RETENTION_STAGES:
                raise IllegalStageMoveError(
                    f"Couldn't move shot {shot.id} ({shot.key}) to stage '{to}': its file "
                    f"{record.rel_path} is at stage '{record.stage}', and a file reaches "
                    f"'{to}' only together with the place or the time that stage records, "
                    f"which this call does not take. {unmoved}",
                    hint="This is a fault in the calling code: it should call "
                    f"Catalogue.{_RETENTION_METHODS[to]}.",
                )
            if (record.stage, to) not in allowed:
                raise IllegalStageMoveError(
                    f"Couldn't move shot {shot.id} ({shot.key}) to stage '{to}': its file "
                    f"{record.rel_path} is at stage '{record.stage}' and its roll "
                    f"{roll.name!r} is {roll.state}, and a file does not move from "
                    f"'{record.stage}' to '{to}' while its roll is {roll.state}. {unmoved}",
                    hint=_stage_move_hint(roll, allowed),
                )
        for record in files:
            self._connection.execute(
                "UPDATE files SET stage = ? WHERE id = ?", (to.value, record.id)
            )
            self._log(
                STAGE_CHANGED,
                actor,
                roll_id=record.roll_id,
                shot_id=record.shot_id,
                file_id=record.id,
                old=record.stage.value,
                new=to.value,
            )
        return [replace(record, stage=to) for record in files]

    # --- retention -------------------------------------------------------------------------
    #
    # ADR-0010: keepers go to ``library/``, rejects are set aside when their roll is closed
    # and deleted after ``REJECT_RETENTION``, and a finished roll leaves the live tables.
    # The files on disk belong to the callers. ``docs/catalogue.md`` §11.

    def get_file(self, file_id: int) -> FileRecord:
        """The file with this id. Raises :class:`UnknownFileError` when there is none."""
        rows = self._select("SELECT * FROM files WHERE id = ?", (file_id,))
        if not rows:
            raise UnknownFileError(
                f"No file with id {file_id} is in the catalogue at {self._path}.",
                hint="File ids come from a roll's file list. A roll that has finished and "
                "been retired has no file rows any more: its files are in the retired record.",
            )
        return _file(rows[0])

    def mark_archived(self, file_id: int, library_path: PurePosixPath, *, actor: str) -> FileRecord:
        """Record that a keeper is in ``library/``. Returns the file as it now is.

        Moves the file from ``uploaded`` to ``archived`` and records
        ``library_path`` (relative to ``library/``) and the time, with one
        ``stage_changed`` event. The roll must be ``uploaded``: a keeper is
        archived once its roll's upload is recorded. The caller has put the copy
        there and checked it.

        A file already archived at ``library_path`` is returned unchanged and
        nothing is logged. Raises :class:`InvalidLibraryPathError` for a path
        that is absolute, empty or climbs out with ``..``, and for a second,
        different path, and :class:`IllegalStageMoveError` for a file or roll
        that is not ready.
        """
        _require_actor(actor)
        if library_path.is_absolute() or not library_path.parts or ".." in library_path.parts:
            raise InvalidLibraryPathError(
                f"Couldn't record file {file_id} as archived at '{library_path}': the path "
                "does not stay inside the library folder (it is absolute, empty, or climbs "
                "out with '..'). Nothing was changed.",
                hint="A library path is relative to the library folder, for example "
                "2026/12/01/DSCF0001.RAF. This is a fault in the calling code.",
            )
        with self._transaction():
            record = self.get_file(file_id)
            if record.stage is Stage.ARCHIVED:
                if record.library_path == library_path:
                    return record
                raise InvalidLibraryPathError(
                    f"Couldn't record {record.rel_path} (file {record.id}) as archived at "
                    f"'{library_path}': the catalogue already has it archived at "
                    f"'{record.library_path}', and an archived file does not move. Nothing "
                    "was changed.",
                    hint=f"Check which of the two paths under the library folder holds the "
                    f"file with sha256 {record.sha256[:12]}…. The catalogue expects it at "
                    f"'{record.library_path}'.",
                )
            roll = self.get_roll_by_id(record.roll_id)
            _check_file_move(record, roll, Stage.ARCHIVED)
            moment = _now()
            self._connection.execute(
                "UPDATE files SET stage = ?, library_path = ?, archived_at = ? WHERE id = ?",
                (Stage.ARCHIVED.value, str(library_path), _timestamp(moment), record.id),
            )
            self._log_stage(
                record, Stage.ARCHIVED, actor, moment, detail={"library_path": str(library_path)}
            )
        return replace(record, stage=Stage.ARCHIVED, library_path=library_path, archived_at=moment)

    def close_roll(self, roll_id: int, *, actor: str) -> Roll:
        """Set a roll's rejects aside and close the roll. Returns the roll as it now is.

        One transaction moves every ``rejected`` file to ``set_aside`` with one
        ``set_aside_at`` (now), logs a ``stage_changed`` event for each, moves
        the roll to ``closed`` and logs that. ``REJECT_RETENTION`` counts from
        that time. The caller has removed the keepers' inbox copies and moved
        what remained of the roll to ``_rejected/<roll>/``.

        Raises :class:`RollNotClosableError`, changing nothing, when the roll is
        not in ``CLOSABLE_ROLL_STATES`` (its upload is not recorded) or when a
        file is at any stage but ``archived`` or ``rejected`` (a keeper is not in
        ``library/`` yet). Raises :class:`ClockBehindError` when the clock reads
        earlier than the newest event. A roll already ``closed`` is returned
        unchanged and nothing is logged.
        """
        _require_actor(actor)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state is RollState.CLOSED:
                return roll
            if roll.state not in CLOSABLE_ROLL_STATES:
                raise RollNotClosableError(
                    f"Couldn't close roll {roll.name!r}: the roll is {roll.state}, and a roll "
                    f"is closed only once it is {_or(CLOSABLE_ROLL_STATES)}. Until then its "
                    "files stay where they are. Nothing was changed.",
                    hint=_not_closable_hint(roll),
                )
            files = self.list_files(roll_id=roll.id)
            waiting = [
                record for record in files if record.stage not in (Stage.ARCHIVED, Stage.REJECTED)
            ]
            if waiting:
                first = waiting[0]
                raise RollNotClosableError(
                    f"Couldn't close roll {roll.name!r}: {_count(len(waiting), 'file')} of it "
                    f"{'is' if len(waiting) == 1 else 'are'} neither archived nor at stage "
                    "'rejected' "
                    f"(the first is {first.rel_path}, at stage '{first.stage}'). A roll is "
                    "closed only when every kept file is in the library. Nothing was changed.",
                    hint="Archive the roll's kept files first, then close it again. Running "
                    f"the upload again finishes an interrupted run: image-roll upload "
                    f"{roll.name}",
                )
            moment = _now()
            self._require_clock(moment, f"close roll {roll.name!r}")
            for record in files:
                if record.stage is not Stage.REJECTED:
                    continue
                _check_file_move(record, roll, Stage.SET_ASIDE)
                self._connection.execute(
                    "UPDATE files SET stage = ?, set_aside_at = ? WHERE id = ?",
                    (Stage.SET_ASIDE.value, _timestamp(moment), record.id),
                )
                self._log_stage(record, Stage.SET_ASIDE, actor, moment)
            self._set_roll_state(roll, RollState.CLOSED, actor, at=moment)
        return replace(roll, state=RollState.CLOSED)

    def newest_recorded_time(self) -> datetime | None:
        """The newest time in the event log, or ``None`` when the log is empty.

        The clock check of :meth:`deletable_files` and :meth:`close_roll` reads
        it. Every change writes an event, and :meth:`retire_roll` writes one as
        it removes a roll's events, so the log always holds the catalogue's
        newest time.
        """
        newest = self._select("SELECT max(at) AS newest FROM events")[0]["newest"]
        return _optional_datetime(newest)

    def deletable_files(self, now: datetime) -> tuple[DeletableFile, ...]:
        """The files that may be deleted at ``now``, by file id. Nothing else may be.

        This is the single source of truth for deletion (ADR-0010). A file is
        returned exactly when all three hold:

        * its stage is ``set_aside``: the stage is read, never the shot's decision;
        * its roll is ``closed``, which a roll reaches only from
          ``CLOSABLE_ROLL_STATES``, so the roll's upload is recorded, or the roll
          had nothing to upload and the reviewer confirmed that;
        * its ``set_aside_at`` is ``REJECT_RETENTION`` or more before ``now``.

        ``now`` is time zone aware (a naive time is a fault in the caller:
        ``ValueError``). Raises :class:`ClockBehindError` when ``now`` is earlier
        than :meth:`newest_recorded_time`: a clock that went backwards would
        count the retention wrongly, so nothing is returned until it has passed
        that time. A clock that runs ahead cannot be seen from here.
        """
        moment = _aware_utc(now)
        self._require_clock(moment, "list the files that may be deleted")
        return tuple(_deletable_file(row) for row in self._deletable_rows(moment))

    def _deletable_rows(self, now: datetime, *, file_id: int | None = None) -> list[sqlite3.Row]:
        """The one query that decides a deletion. ``file_id`` narrows it to one file."""
        sql = (
            "SELECT files.id, files.roll_id, rolls.name AS roll, files.rel_path, files.size, "
            "files.sha256, files.kind, files.set_aside_at "
            "FROM files JOIN rolls ON rolls.id = files.roll_id "
            "WHERE files.stage = ? "
            "AND rolls.state = ? "
            "AND files.set_aside_at <= ?"
        )
        values: list[object] = [
            Stage.SET_ASIDE.value,
            RollState.CLOSED.value,
            _timestamp(now - REJECT_RETENTION),
        ]
        if file_id is not None:
            sql += " AND files.id = ?"
            values.append(file_id)
        return self._select(sql + " ORDER BY files.id", values)

    def mark_deleted(self, file_id: int, *, now: datetime, actor: str) -> FileRecord:
        """Record that a set-aside reject is gone from disk. Returns the file as it now is.

        Moves the file from ``set_aside`` to ``deleted`` and records the time,
        with one ``stage_changed`` event. ``now`` is the time the caller gave
        :meth:`deletable_files`: the store asks the same query about this one
        file at that time, and raises :class:`FileNotDeletableError` when the
        file is not in the answer. So the catalogue never records a deletion the
        rule did not allow.

        A file already ``deleted`` is returned unchanged and nothing is logged.
        Raises :class:`IllegalStageMoveError` for a file that is not set aside or
        whose roll is not closed.
        """
        _require_actor(actor)
        moment = _aware_utc(now)
        with self._transaction():
            record = self.get_file(file_id)
            if record.stage is Stage.DELETED:
                return record
            roll = self.get_roll_by_id(record.roll_id)
            _check_file_move(record, roll, Stage.DELETED)
            if not self._deletable_rows(moment, file_id=record.id):
                raise FileNotDeletableError(
                    f"Couldn't record {record.rel_path} of roll {roll.name!r} as deleted: it "
                    f"was set aside at {_shown(record.set_aside_at)}, which is less than "
                    f"{REJECT_RETENTION.days} days before {_shown(moment)}. A set-aside file is "
                    "deleted only after that time. Nothing was changed in the catalogue.",
                    hint="This is a fault in the calling code: it should delete only the "
                    "files Catalogue.deletable_files returns. If the file is already gone "
                    f"from _rejected/{roll.name}/, restore it from a snapshot of the dataset.",
                )
            recorded = _now()
            self._connection.execute(
                "UPDATE files SET stage = ?, deleted_at = ? WHERE id = ?",
                (Stage.DELETED.value, _timestamp(recorded), record.id),
            )
            self._log_stage(record, Stage.DELETED, actor, recorded)
        return replace(record, stage=Stage.DELETED, deleted_at=recorded)

    def retire_roll(self, roll_id: int, *, actor: str) -> RetiredRoll:
        """Move a finished roll out of the live tables. Returns what is kept of it.

        One transaction writes the roll to ``retired_rolls`` and each of its
        files to ``retired_files``, deletes the roll's analysis results, events,
        files, shots and the roll itself, and logs one ``roll_retired`` event.
        Any failure leaves the roll live and whole.

        Raises :class:`RollNotRetirableError` when the roll is not ``closed`` or
        a file is at any stage but ``archived`` or ``deleted``.

        This, :meth:`remove_roll` and :meth:`bring_back_roll` are the only code that
        deletes an event, a file row or a roll row. The schema's triggers hold that: they let those
        rows go only for a roll whose retired record is written, and accept a
        finished record only for a closed roll whose files are all archived or
        deleted (migration 0004).

        Kept: the roll's name, source, dates and counts, and for each file its
        checksum, size, kind, format, path, fate and times, and why Immich does
        not hold it (ADR-0049). Lost: decisions, the undo history, analysis
        results, file metadata and every other event.
        """
        _require_actor(actor)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state is not RollState.CLOSED:
                raise RollNotRetirableError(
                    f"Couldn't retire roll {roll.name!r}: the roll is {roll.state}, and a "
                    "roll leaves the catalogue only once it is closed. Nothing was changed.",
                    hint="A roll is closed after its upload is recorded and its kept files "
                    "are archived. Until then it stays in the catalogue.",
                )
            files = self.list_files(roll_id=roll.id)
            unfinished = [
                record for record in files if record.stage not in (Stage.ARCHIVED, Stage.DELETED)
            ]
            if unfinished:
                first = unfinished[0]
                raise RollNotRetirableError(
                    f"Couldn't retire roll {roll.name!r}: {_count(len(unfinished), 'file')} "
                    f"of it {'is' if len(unfinished) == 1 else 'are'} neither archived nor "
                    f"deleted (the first is {first.rel_path}, at stage '{first.stage}'). "
                    "Nothing was changed.",
                    hint=f"A set-aside file is deleted {REJECT_RETENTION.days} days after "
                    "the roll was closed. The roll can be retired after that.",
                )
            retired = self._retire(roll, files, RetiredOutcome.FINISHED, actor)
        return retired

    def retirable_rolls(self) -> list[Roll]:
        """The rolls :meth:`retire_roll` would accept now, oldest first.

        A roll is here exactly when it is ``closed`` and no file of it is at a
        stage other than ``archived`` or ``deleted``. The retention sweep reads
        it after its deletions.
        """
        rows = self._select(
            "SELECT * FROM rolls WHERE state = ? AND NOT EXISTS ("
            "SELECT 1 FROM files WHERE files.roll_id = rolls.id AND files.stage NOT IN (?, ?)"
            ") ORDER BY id",
            (RollState.CLOSED.value, Stage.ARCHIVED.value, Stage.DELETED.value),
        )
        return [_roll(row) for row in rows]

    def remove_roll(self, roll_id: int, *, actor: str) -> RetiredRoll:
        """Back a roll out of the catalogue while it is under review. Returns what is kept.

        The roll must be ``ingested`` or ``analysed`` and every file of it at
        stage ``inbox``: nothing of it has been promoted, uploaded, archived or
        set aside, so no file's whereabouts depend on its rows. One transaction
        writes the roll to ``retired_rolls`` with outcome ``removed`` and each
        file to ``retired_files`` with fate ``removed``, deletes the roll's
        analysis results, events, files, shots and the roll itself, and logs one
        ``roll_removed`` event. Any failure leaves the roll live and whole.

        No file on disk is touched: the caller says where they are. The roll's
        name stays taken. Its files' checksums are free again: a file with fate
        ``removed`` is not known to ingest, so the same card can be ingested
        into a new roll.

        Raises :class:`RollNotRemovableError` for any other roll. The schema's
        triggers hold the same rule (migration 0004): they accept a removed
        record only for a roll under review whose files are all in the inbox.

        Lost: the roll's decisions, the undo history, analysis results, file
        metadata and events.
        """
        _require_actor(actor)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            files = self._removable_files(roll)
            removed = self._retire(roll, files, RetiredOutcome.REMOVED, actor)
        return removed

    def check_removable(self, roll_id: int) -> None:
        """Raise what :meth:`remove_roll` would raise for this roll now. Changes nothing.

        For a caller that asks a person before it removes a roll.
        """
        self._removable_files(self.get_roll_by_id(roll_id))

    def _removable_files(self, roll: Roll) -> list[FileRecord]:
        """The roll's files, when the roll may be removed: under review, all in the inbox."""
        if roll.state not in REVIEWABLE_ROLL_STATES:
            raise RollNotRemovableError(
                f"Couldn't remove roll {roll.name!r} from the catalogue: the roll is "
                f"{roll.state}, and a roll is removed only while it is under review "
                f"({_reviewable_states()}). Nothing was changed.",
                hint=_not_removable_hint(roll),
            )
        files = self.list_files(roll_id=roll.id)
        moved = [record for record in files if record.stage is not Stage.INBOX]
        if moved:
            first = moved[0]
            raise RollNotRemovableError(
                f"Couldn't remove roll {roll.name!r} from the catalogue: "
                f"{_count(len(moved), 'file')} of it {'is' if len(moved) == 1 else 'are'} "
                f"past the inbox (the first is {first.rel_path}, at stage "
                f"'{first.stage}'), so the catalogue is the record of where "
                f"{'it' if len(moved) == 1 else 'they'} went. Nothing was changed.",
                hint="A roll under review has every file at stage 'inbox'. This one does "
                "not, which the catalogue's own methods never produce: tell the developer "
                "and keep the roll as it is.",
            )
        return files

    def bring_back_roll(self, roll_id: int, name: str, *, actor: str) -> Roll:
        """Put a closed roll's set-aside shots under review again, as the new roll ``name``.

        The roll must be ``closed``, with a file at ``set_aside`` and none at
        ``deleted``. One transaction makes the new roll (state ``ingested``),
        gives it every set-aside shot (``undecided``, no stars, not viewed) with its
        files back at stage ``inbox``, logs a ``stage_changed`` event for each
        file and one ``roll_brought_back`` event that names the old roll, and
        retires the old roll with its archived files, as :meth:`retire_roll`
        does. Any failure leaves the old roll live and whole.

        The caller then moves the roll's folder from ``_rejected/`` to the inbox.
        Until it has, :meth:`brought_back_as` finds the new roll by the old name.

        This is the one way out of ``set_aside`` but the deletion. It is no pair
        in ``LEGAL_STAGE_MOVES``: a file comes back only by leaving its roll,
        because a closed roll itself never opens again (ADR-0051).

        Raises :class:`RollNotReturnableError` for any other roll and
        :class:`DuplicateRollError` for a name that a roll has or had. Lost: what
        :meth:`retire_roll` loses, the set-aside shots' analysis results included.
        """
        _require_actor(actor)
        if not name.strip():
            raise ValueError("the new roll's name is empty")
        with self._transaction():
            old = self.get_roll_by_id(roll_id)
            files = self._returnable_files(old)
            self._require_free_name(name)
            moment = _now()
            new = Roll(
                id=self._insert(
                    "INSERT INTO rolls (name, source, state, created_at) VALUES (?, ?, ?, ?)",
                    (name, old.source, RollState.INGESTED.value, _timestamp(moment)),
                ),
                name=name,
                source=old.source,
                state=RollState.INGESTED,
                created_at=moment,
            )
            shots = sorted({record.shot_id for record in files})
            self._log(
                ROLL_BROUGHT_BACK,
                actor,
                roll_id=new.id,
                detail={"from": old.name, "shots": len(shots), "files": len(files)},
                at=moment,
            )
            for shot_id in shots:
                self._connection.execute(
                    "UPDATE shots SET roll_id = ?, decision = ?, rating = NULL, viewed = 0 "
                    "WHERE id = ?",
                    (new.id, Decision.UNDECIDED.value, shot_id),
                )
            for record in files:
                self._connection.execute(
                    "UPDATE files SET roll_id = ?, stage = ?, set_aside_at = NULL WHERE id = ?",
                    (new.id, Stage.INBOX.value, record.id),
                )
                self._log_stage(replace(record, roll_id=new.id), Stage.INBOX, actor, moment)
            # The old roll's events name the shots that moved, so it goes in the same step.
            self._retire(old, self.list_files(roll_id=old.id), RetiredOutcome.FINISHED, actor)
        return new

    def check_returnable(self, roll_id: int) -> None:
        """Raise what :meth:`bring_back_roll` would raise for this roll now. Changes nothing."""
        self._returnable_files(self.get_roll_by_id(roll_id))

    def brought_back_as(self, name: str) -> Roll | None:
        """The live roll that holds what :meth:`bring_back_roll` took from roll ``name``."""
        rows = self._select(
            "SELECT rolls.* FROM rolls JOIN events ON events.roll_id = rolls.id "
            "WHERE events.action = ? AND json_extract(events.detail, '$.from') = ?",
            (ROLL_BROUGHT_BACK, name),
        )
        return _roll(rows[0]) if rows else None

    def brought_back_from(self, roll_id: int) -> str | None:
        """The name of the closed roll this roll was made from, if it was brought back."""
        rows = self._select(
            "SELECT json_extract(detail, '$.from') AS name FROM events "
            "WHERE roll_id = ? AND action = ?",
            (roll_id, ROLL_BROUGHT_BACK),
        )
        return str(rows[0]["name"]) if rows else None

    def _returnable_files(self, roll: Roll) -> list[FileRecord]:
        """The roll's set-aside files, when the roll may be brought back."""
        why = f"Couldn't bring back roll {roll.name!r}: "
        if roll.state is not RollState.CLOSED:
            raise RollNotReturnableError(
                f"{why}the roll is {roll.state}, and only a closed roll has photos that were "
                "set aside. Nothing was changed.",
                hint="A roll under review needs nothing: open it in the app."
                if roll.state in REVIEWABLE_ROLL_STATES
                else "Its files not kept are set aside when it closes, after the upload. "
                "Bring it back then.",
            )
        files = self.list_files(roll_id=roll.id)
        deleted = sum(record.stage is Stage.DELETED for record in files)
        aside = [record for record in files if record.stage is Stage.SET_ASIDE]
        if deleted:
            raise RollNotReturnableError(
                f"{why}{_count(deleted, 'file')} of it {'is' if deleted == 1 else 'are'} "
                f"already deleted, and {_count(len(aside), 'file')} not kept "
                f"{'is' if len(aside) == 1 else 'are'} left. Nothing was changed.",
                hint="Copy what is left out of the roll's folder under _rejected/ by hand "
                "(docs/runbook.md §7.4). A snapshot of the dataset may hold the rest.",
            )
        if not aside:
            raise RollNotReturnableError(
                f"{why}every file of it was kept, so nothing was set aside. Nothing was changed.",
                hint="Its photos are in Immich and in library/.",
            )
        return aside

    def _retire(
        self, roll: Roll, files: Sequence[FileRecord], outcome: RetiredOutcome, actor: str
    ) -> RetiredRoll:
        """Move a roll's rows to the retired tables. The caller holds the transaction and
        has checked that the roll may go with this ``outcome``."""
        moment = _now()
        finished = outcome is RetiredOutcome.FINISHED
        retired = RetiredRoll(
            id=roll.id,
            name=roll.name,
            source=roll.source,
            created_at=roll.created_at,
            approved_at=self._state_reached(roll.id, {RollState.APPROVED}),
            upload_recorded_at=self._state_reached(roll.id, CLOSABLE_ROLL_STATES),
            closed_at=self._state_reached(roll.id, {RollState.CLOSED}),
            retired_at=moment,
            shots=self._count_rows("shots", roll.id),
            files_archived=sum(record.stage is Stage.ARCHIVED for record in files),
            files_deleted=sum(record.stage is Stage.DELETED for record in files),
            events=self._count_rows("events", roll.id),
            files_removed=0 if finished else len(files),
            outcome=outcome,
        )
        self._connection.execute(
            "INSERT INTO retired_rolls (id, name, source, created_at, approved_at, "
            "upload_recorded_at, closed_at, retired_at, shots, files_archived, "
            "files_deleted, files_removed, events, outcome) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                retired.id,
                retired.name,
                retired.source,
                _timestamp(retired.created_at),
                _optional_timestamp(retired.approved_at),
                _optional_timestamp(retired.upload_recorded_at),
                _optional_timestamp(retired.closed_at),
                _timestamp(retired.retired_at),
                retired.shots,
                retired.files_archived,
                retired.files_deleted,
                retired.files_removed,
                retired.events,
                retired.outcome.value,
            ),
        )
        for record in files:
            if finished:
                fate = FileFate(record.stage.value)
                fate_at = record.deleted_at or record.archived_at
                assert fate_at is not None  # the schema ties both times to the stage
            else:
                fate, fate_at = FileFate.REMOVED, moment
            self._connection.execute(
                "INSERT INTO retired_files (retired_roll_id, rel_path, size, sha256, kind, "
                "format, fate, library_path, set_aside_at, fate_at, immich_recorded, "
                "not_in_immich) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
                (
                    roll.id,
                    str(record.rel_path),
                    record.size,
                    record.sha256,
                    record.kind.value,
                    record.format,
                    fate.value,
                    None if record.library_path is None else str(record.library_path),
                    _optional_timestamp(record.set_aside_at),
                    _timestamp(fate_at),
                    record.not_in_immich,
                ),
            )
        # Children before parents: foreign keys are checked at each statement.
        self._connection.execute(
            "DELETE FROM analysis_signals WHERE shot_id IN "
            "(SELECT shot_id FROM analysis_shots WHERE roll_id = ?)",
            (roll.id,),
        )
        for table in ("analysis_shots", "analysis_groups", "events", "files", "shots"):
            self._connection.execute(f"DELETE FROM {table} WHERE roll_id = ?", (roll.id,))
        self._connection.execute("DELETE FROM rolls WHERE id = ?", (roll.id,))
        detail: dict[str, Any] = {"roll": retired.name, "shots": retired.shots}
        if finished:
            detail["files_archived"] = retired.files_archived
            detail["files_deleted"] = retired.files_deleted
        else:
            detail["files_removed"] = retired.files_removed
        detail["events"] = retired.events
        self._log(ROLL_RETIRED if finished else ROLL_REMOVED, actor, detail=detail, at=moment)
        return retired

    def list_retired_rolls(self) -> list[RetiredRoll]:
        """Every retired roll, newest first: the finished ones and the removed ones.

        A retired roll's name is never used again, whatever its outcome.
        """
        rows = self._select("SELECT * FROM retired_rolls ORDER BY id DESC")
        return [_retired_roll(row) for row in rows]

    def retired_copies(self, checksums: Iterable[str]) -> dict[str, tuple[RetiredFile, ...]]:
        """What became of every retired file with one of these ``sha256`` values, by checksum.

        A checksum no retired file has gets no entry. Each ``RetiredFile`` says
        whether the file was archived (and where under ``library/``) or deleted,
        and when, and which of the archived ones Immich does not hold (ADR-0049).
        With :meth:`catalogued_copies` this answers, for a card inserted again,
        whether a checksum is known and what became of it. A file with fate
        ``removed`` is here too, and it is not known: its roll was backed out
        before anything was decided, so ingest imports it again.
        """
        wanted = sorted(set(checksums))
        found: dict[str, list[RetiredFile]] = {}
        for start in range(0, len(wanted), _CHUNK):
            chunk = wanted[start : start + _CHUNK]
            rows = self._select(
                "SELECT retired_files.*, retired_rolls.name AS roll FROM retired_files "
                "JOIN retired_rolls ON retired_rolls.id = retired_files.retired_roll_id "
                f"WHERE retired_files.sha256 IN ({', '.join('?' * len(chunk))}) "
                "ORDER BY retired_files.id",
                chunk,
            )
            for row in rows:
                found.setdefault(row["sha256"], []).append(_retired_file(row))
        return {sha256: tuple(copies) for sha256, copies in found.items()}

    def recorded_sizes(
        self, rel_paths: Iterable[PurePosixPath]
    ) -> dict[PurePosixPath, frozenset[int]]:
        """The sizes the catalogue records for files at these paths, by path.

        A file of a live roll counts at any stage, and so does a retired file
        that was archived or deleted. A retired file with fate ``removed`` does
        not: its content is not known (:meth:`retired_copies`). A path no such
        file has gets no entry. Ingest asks this before it reads a card, to
        choose the files to read before the copy (``docs/ingest.md`` §3.3).
        """
        wanted = sorted({rel_path.as_posix() for rel_path in rel_paths})
        found: dict[PurePosixPath, set[int]] = {}
        for start in range(0, len(wanted), _CHUNK):
            chunk = wanted[start : start + _CHUNK]
            marks = ", ".join("?" * len(chunk))
            rows = self._select(
                f"SELECT rel_path, size FROM files WHERE rel_path IN ({marks}) "
                "UNION SELECT rel_path, size FROM retired_files "
                f"WHERE rel_path IN ({marks}) AND fate IN ('archived', 'deleted')",
                [*chunk, *chunk],
            )
            for row in rows:
                found.setdefault(PurePosixPath(row["rel_path"]), set()).add(row["size"])
        return {rel_path: frozenset(sizes) for rel_path, sizes in found.items()}

    def check_clock(self, now: datetime, doing: str) -> None:
        """Raise :class:`ClockBehindError` when ``now`` is earlier than the newest event.

        The check :meth:`deletable_files` and :meth:`close_roll` make, for a
        caller that wants it before it starts a run of several steps. ``doing``
        completes "Couldn't …" in the message, for example ``run the sweep``. A
        naive ``now`` is a fault in the caller (``ValueError``).
        """
        self._require_clock(_aware_utc(now), doing)

    def _require_clock(self, moment: datetime, doing: str) -> None:
        """Refuse a clock that reads earlier than the newest time the log holds."""
        newest = self.newest_recorded_time()
        if newest is None or moment >= newest:
            return
        raise ClockBehindError(
            f"Couldn't {doing}: the clock reads {_shown(moment)}, which is earlier than the "
            f"newest time in the catalogue's event log ({_shown(newest)}). A clock that "
            f"went backwards would count the {REJECT_RETENTION.days} days before a set-aside file "
            "is deleted wrongly, so nothing was changed.",
            hint="Check this machine's clock and its time sync (timedatectl), then run this "
            f"again once the clock has passed {_shown(newest)}. If the clock is right now, "
            "it was ahead when that event was written, and waiting until then is all it "
            "needs.",
        )

    def _state_reached(self, roll_id: int, states: Iterable[RollState]) -> datetime | None:
        """When the roll first moved to one of ``states``, as its events say."""
        wanted = sorted(state.value for state in states)
        row = self._select(
            "SELECT min(at) AS reached FROM events WHERE roll_id = ? AND action = ? "
            f"AND new IN ({', '.join('?' * len(wanted))})",
            (roll_id, ROLL_STATE_CHANGED, *wanted),
        )[0]
        return _optional_datetime(row["reached"])

    def _count_rows(self, table: str, roll_id: int) -> int:
        """How many rows of ``table`` (named by the caller) belong to the roll."""
        row = self._select(f"SELECT count(*) AS rows FROM {table} WHERE roll_id = ?", (roll_id,))
        return int(row[0]["rows"])

    def _log_stage(
        self,
        record: FileRecord,
        to: Stage,
        actor: str,
        at: datetime,
        *,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        self._log(
            STAGE_CHANGED,
            actor,
            roll_id=record.roll_id,
            shot_id=record.shot_id,
            file_id=record.id,
            old=record.stage.value,
            new=to.value,
            detail=detail,
            at=at,
        )

    # --- the event log ---------------------------------------------------------------------

    def record_event(
        self,
        action: str,
        *,
        actor: str,
        roll_id: int | None = None,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        """Log a fact that changes no state, for example ``duplicate_skipped`` during ingest.

        ``detail`` must be JSON-serialisable. The action names in
        ``STATE_CHANGE_ACTIONS`` are refused: only a real change writes those.
        """
        _require_actor(actor)
        _require_recordable(action)
        with self._transaction():
            if roll_id is not None:
                self.get_roll_by_id(roll_id)
            self._log(action, actor, roll_id=roll_id, detail=detail)

    def events(
        self,
        *,
        roll_id: int | None = None,
        shot_id: int | None = None,
        file_id: int | None = None,
    ) -> list[Event]:
        """Events that name every entity given, oldest first. No filter gives the whole log."""
        where, values = _where(roll_id=roll_id, shot_id=shot_id, file_id=file_id)
        rows = self._select(f"SELECT * FROM events{where} ORDER BY id", values)
        return [_event(row) for row in rows]

    # --- the login's password ----------------------------------------------------------------
    #
    # Once the review app's password is changed, the catalogue holds its hash (ADR-0016,
    # ``docs/catalogue.md`` §13). The login reads it at every check. The hash is text here:
    # the store neither hashes nor checks a password, and no event holds it.

    def stored_password(self) -> StoredPassword | None:
        """The password the catalogue holds, or ``None`` when none was changed."""
        rows = self._select("SELECT * FROM account WHERE id = 1")
        return _stored_password(rows[0]) if rows else None

    def store_password(self, username: str, password_hash: str, *, actor: str) -> StoredPassword:
        """Hold ``password_hash`` as the password of ``username``, replacing any held before.

        One transaction writes the row and one ``password_changed`` event, whose
        detail names the user and never the hash. An empty user name or actor, and a
        hash that does not start with ``scrypt:``, are faults in the caller
        (``ValueError``), and nothing is written.
        """
        _require_actor(actor)
        if not username.strip():
            raise ValueError("username is empty: a stored password is the password of a user")
        if not password_hash.startswith(_HASH_PREFIX):
            # The message never repeats the value: it may be a password typed by mistake.
            raise ValueError(
                f"password_hash does not start with {_HASH_PREFIX!r}: the catalogue holds the "
                "hash image-roll hash-password makes, never a password"
            )
        stored = StoredPassword(
            user=username, password_hash=password_hash, changed_at=_now(), changed_by=actor
        )
        with self._transaction():
            self._connection.execute(
                "INSERT INTO account (id, username, password_hash, changed_at, changed_by) "
                "VALUES (1, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
                "username = excluded.username, password_hash = excluded.password_hash, "
                "changed_at = excluded.changed_at, changed_by = excluded.changed_by",
                (username, password_hash, _timestamp(stored.changed_at), actor),
            )
            self._log(PASSWORD_CHANGED, actor, detail={"user": username}, at=stored.changed_at)
        return stored

    def forget_password(self, *, actor: str) -> StoredPassword | None:
        """Remove the password the catalogue holds, so the settings file's applies again.

        One transaction removes the row and logs one ``password_forgotten`` event.
        Returns the row it removed. With none held it writes nothing and returns ``None``.
        """
        _require_actor(actor)
        with self._transaction():
            rows = self._connection.execute("SELECT * FROM account WHERE id = 1").fetchall()
            if not rows:
                return None
            removed = _stored_password(rows[0])
            self._connection.execute("DELETE FROM account WHERE id = 1")
            self._log(PASSWORD_FORGOTTEN, actor, detail={"user": removed.user})
        return removed

    # --- the reviewer's preferences ----------------------------------------------------------
    #
    # A choice the reviewer makes in the app's Settings follows them to every browser, so the
    # catalogue holds it (ADR-0030, ``docs/catalogue.md`` §14). ``preferences.py`` names each
    # preference, its values and its default.

    def preferences(self) -> dict[str, str]:
        """Every known preference: the value set, or its default when none was set."""
        rows = self._select("SELECT name, value FROM preferences")
        return filled_preferences({row["name"]: row["value"] for row in rows})

    def set_preferences(self, changes: Mapping[str, object], *, actor: str) -> dict[str, str]:
        """Set each preference ``changes`` names to its value, all or none. Returns them all.

        Every change is checked first: no change, an unknown name or a value its preference
        does not take raises :class:`~image_roll.catalogue.preferences.InvalidPreferenceError`
        and writes nothing. One transaction writes each row and one ``preference_changed``
        event per preference whose value changes. Whether it changes is decided on the stored
        row, never on the value read back: a value the row holds already, or the default with no
        row, is not a change and writes nothing. A row holding text this release does not take
        reads as the default, yet setting the default rewrites it, and the event's ``old`` is
        that text.
        """
        _require_actor(actor)
        wanted = checked_preferences(changes)
        now = _now()
        with self._transaction():
            rows = self._connection.execute("SELECT name, value FROM preferences").fetchall()
            stored: dict[str, str] = {row["name"]: row["value"] for row in rows}
            # The defaults stand in only where no row is: an unknown stored text is kept as is.
            before = {**filled_preferences({}), **stored}
            for name, value in wanted.items():
                if before[name] == value:
                    continue
                self._connection.execute(
                    "INSERT INTO preferences (name, value, changed_at, changed_by) "
                    "VALUES (?, ?, ?, ?) ON CONFLICT (name) DO UPDATE SET "
                    "value = excluded.value, changed_at = excluded.changed_at, "
                    "changed_by = excluded.changed_by",
                    (name, value, _timestamp(now), actor),
                )
                self._log(
                    PREFERENCE_CHANGED,
                    actor,
                    old=before[name],
                    new=value,
                    detail={"name": name},
                    at=now,
                )
                stored[name] = value
        return filled_preferences(stored)

    # --- how a preset looks --------------------------------------------------------------------
    #
    # On top of what the preset check matched (ADR-0039, ADR-0041, ADR-0042,
    # ``docs/catalogue.md`` §15).
    # The check itself keeps files and has nothing here.

    def preset_looks(self) -> dict[str, Look]:
        """The look of every adjusted preset, by the name of its folder.

        A stored curve that cannot be read counts as none, with a warning in the log, until the
        next save of its preset replaces it.
        """
        looks, unreadable = self._read_looks()
        for preset, curve in unreadable.items():
            _logger.warning(
                "the stored curve of preset %r can't be read and counts as none: %.200s",
                preset,
                curve,
            )
        return looks

    def _read_looks(self) -> tuple[dict[str, Look], dict[str, str]]:
        """The looks, and by preset the text of each curve that cannot be read."""
        # One statement, so a save in between can't give the sliders of one look and the curve
        # or the points of another.
        rows = self._select(
            "SELECT preset, shadows, midtone_contrast, highlights, darkest, lightest, points, "
            "black_point, white_point "
            "FROM (SELECT preset FROM preset_sliders UNION SELECT preset FROM preset_curves "
            "UNION SELECT preset FROM preset_points) "
            "LEFT JOIN preset_sliders USING (preset) LEFT JOIN preset_curves USING (preset) "
            "LEFT JOIN preset_points USING (preset)"
        )
        looks: dict[str, Look] = {}
        unreadable: dict[str, str] = {}
        for row in rows:
            looks[row["preset"]], curve = _look(row)
            if curve is not None:
                unreadable[row["preset"]] = curve
        return looks, unreadable

    def set_preset_look(self, preset: str, look: Look, *, actor: str) -> Look:
        """Set the sliders, the curve and the black and white points of one preset, all of them.
        Returns them.

        One transaction writes them and one ``preset_sliders_changed`` event. A part that changes
        nothing has no row: three sliders at 0, a curve with no level and no point, or a black and
        a white point at 0.
        A look the preset has already is no change and writes nothing, unless its stored curve
        cannot be read: any save replaces that one, and the event keeps its text.
        Whether a check knows the preset is the caller's to ask: a row outlives every check.
        """
        _require_actor(actor)
        if not preset.strip():
            raise ValueError("a preset needs a name to have a look")
        now = _now()
        with self._transaction():
            looks, unreadable = self._read_looks()
            before = looks.get(preset, NO_LOOK)
            lost = unreadable.get(preset)
            if look == before and lost is None:
                return look
            if look.sliders != before.sliders:
                self._connection.execute("DELETE FROM preset_sliders WHERE preset = ?", (preset,))
                if look.sliders != NO_LOOK.sliders:
                    self._connection.execute(
                        "INSERT INTO preset_sliders (preset, shadows, midtone_contrast, "
                        "highlights, changed_at, changed_by) VALUES (?, ?, ?, ?, ?, ?)",
                        (preset, *look.sliders, _timestamp(now), actor),
                    )
            if look.curve != before.curve or lost is not None:
                self._connection.execute("DELETE FROM preset_curves WHERE preset = ?", (preset,))
                if look.curve != NO_LOOK.curve:
                    self._connection.execute(
                        "INSERT INTO preset_curves (preset, darkest, lightest, points, "
                        "changed_at, changed_by) VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            preset,
                            look.darkest,
                            look.lightest,
                            json.dumps(look.points),
                            _timestamp(now),
                            actor,
                        ),
                    )
            if look.end_points != before.end_points:
                self._connection.execute("DELETE FROM preset_points WHERE preset = ?", (preset,))
                if look.end_points != NO_LOOK.end_points:
                    self._connection.execute(
                        "INSERT INTO preset_points (preset, black_point, white_point, "
                        "changed_at, changed_by) VALUES (?, ?, ?, ?, ?)",
                        (preset, *look.end_points, _timestamp(now), actor),
                    )
            self._log(
                PRESET_LOOK_CHANGED,
                actor,
                old=str(before),
                new=str(look),
                detail={"preset": preset} | ({} if lost is None else {"unreadable_curve": lost}),
                at=now,
            )
        return look

    # --- the edit of a photo --------------------------------------------------------------------
    #
    # One document by the checksum of the original it belongs to, never by its shot or its roll
    # (ADR-0031, ADR-0046, ``docs/catalogue.md`` §16). ``edit.py`` names the fields.

    def edit_of(self, shot_id: int) -> Edit | None:
        """The shot's edit, or ``None``. It is there in every state of the roll.

        Raises :class:`~image_roll.catalogue.edit.UnreadableEditError` for a stored document that
        this release does not take.
        """
        shot = self.get_shot(shot_id)
        found = self._originals(shot)
        return None if found is None else self._stored_edit(shot, found)

    def edits_of_roll(self, roll_id: int) -> dict[str, Edit | None]:
        """The edits of the roll's photos, by the checksum of the file each belongs to.

        ``None`` for a stored document that this release does not take, so that one of them does
        not keep a whole roll from being shown.
        """
        rows = self._select(
            "SELECT DISTINCT edits.sha256, edits.document FROM edits JOIN files USING (sha256) "
            "WHERE files.roll_id = ?",
            (roll_id,),
        )
        return {row["sha256"]: _edit_of_row(row) for row in rows}

    def edits_of_shots(self, shot_ids: Iterable[int]) -> dict[int, dict[str, Edit | None]]:
        """The edits of these shots' photos: by shot, and then as :meth:`edits_of_roll` has them.

        A shot none of whose files has an edit gets no entry. The shots can be of any rolls.
        """
        wanted = sorted(set(shot_ids))
        found: dict[int, dict[str, Edit | None]] = {}
        for start in range(0, len(wanted), _CHUNK):
            chunk = wanted[start : start + _CHUNK]
            rows = self._select(
                "SELECT files.shot_id, edits.sha256, edits.document FROM files "
                "JOIN edits USING (sha256) "
                f"WHERE files.shot_id IN ({', '.join('?' * len(chunk))})",
                chunk,
            )
            for row in rows:
                found.setdefault(row["shot_id"], {})[row["sha256"]] = _edit_of_row(row)
        return found

    def editable(self, shot_id: int) -> Originals:
        """The files that an edit of this shot can read, for who has work to do before a save.

        Raises what :meth:`set_edit` raises, whatever the edit: :class:`RollNotReviewableError` and
        :class:`NoEditPossibleError`.
        """
        return self._editable(self.get_shot(shot_id))[1]

    def _editable(self, shot: Shot) -> tuple[Roll, Originals]:
        roll = self.get_roll_by_id(shot.roll_id)
        if roll.state not in REVIEWABLE_ROLL_STATES:
            raise RollNotReviewableError(
                f"Couldn't change the edit of shot {shot.id} ({shot.key}): its roll "
                f"{roll.name!r} is {roll.state}, and an edit changes only while a roll is "
                f"{_reviewable_states()}. Nothing was changed.",
                hint="An edit is fixed once its roll is approved, as a decision is. Load the "
                "roll again to see where it stands.",
            )
        found = self._originals(shot)
        if found is None:
            raise NoEditPossibleError(
                f"Couldn't change the edit of shot {shot.id} ({shot.key}): it has no photo "
                "to edit. Nothing was changed.",
                hint="Only a shot with a RAW, JPG or HEIC file has an edit. A video has none.",
            )
        return roll, found

    def set_edit(
        self,
        shot_id: int,
        edit: Edit | None,
        *,
        made_on: str | None,
        actor: str,
        action: str,
        detail: Mapping[str, Any] | None = None,
        presets: Container[str] | None = None,
        always_record: bool = False,
    ) -> bool:
        """Save the shot's edit, or remove it with ``None``. Returns whether anything changed.

        ``made_on`` is the version (:func:`~image_roll.catalogue.edit.version_of`) of the edit
        that this one was made on, ``None`` when there was none. When another one is stored it
        raises :class:`EditConflictError`. An edit that is stored already is no change, whatever
        ``made_on`` says, so the same save sent twice succeeds twice. An edit that changes nothing
        is no edit, and has no row.

        One transaction writes the row, one ``edit_changed`` event, and one event named ``action``
        with ``detail`` and ``shot_id``, ``old`` and ``new``, the two documents. With no change
        nothing is logged, unless ``always_record`` asks for the ``action`` event.

        Raises :class:`RollNotReviewableError` when the roll is past review,
        :class:`NoEditPossibleError` for a video, and
        :class:`~image_roll.catalogue.edit.InvalidEditError` for a preset without a RAW or a value
        out of its range. ``presets`` names those the photo can have: another one is refused in
        the same way, unless the stored edit has it already. Only the caller knows them, and
        ``None`` asks nothing.
        """
        _require_actor(actor)
        _require_recordable(action)
        if edit is not None:
            edit = checked_edit(edit_as_json(edit))
        wanted = None if edit == NO_EDIT else edit
        with self._transaction():
            shot = self.get_shot(shot_id)
            roll, found = self._editable(shot)
            if wanted is not None and wanted.preset is not None and found.raw is None:
                raise InvalidEditError(
                    f"Couldn't save the edit of shot {shot.id} ({shot.key}): it has a preset, and "
                    "the shot has no RAW file. Nothing was changed.",
                    hint="Presets need a RAW file. Save the edit with preset null.",
                )
            before = self._stored_edit(shot, found)
            changed = wanted != before
            if changed:
                if made_on != version_of(before):
                    raise EditConflictError(
                        f"Couldn't save the edit of shot {shot.id} ({shot.key}): the edit was "
                        "changed since it was opened here, for example in another tab. Nothing "
                        "was changed.",
                        hint="Load the photo again to see its edit as it is now, then make the "
                        "change again.",
                    )
                # A preset that is gone since stays with the edit that has it (ADR-0046).
                kept = None if before is None else before.preset
                chosen = None if wanted is None else wanted.preset
                if presets is not None and chosen not in (None, kept) and (chosen not in presets):
                    raise InvalidEditError(
                        f"Couldn't save the edit of shot {shot.id} ({shot.key}): there is no "
                        f"preset {quoted(chosen)} for the camera of this photo. Nothing was "
                        "changed.",
                        hint="Load the photo again to see which presets it can have. A preset "
                        "that was added, renamed or fitted anew is there once the preset check "
                        "has run.",
                    )
                self._write_edit(shot, found.owner, before, wanted, actor)
            if changed or always_record:
                self._log(
                    action,
                    actor,
                    roll_id=roll.id,
                    detail={
                        **(detail or {}),
                        "shot_id": shot.id,
                        "old": None if before is None else edit_as_json(before),
                        "new": None if wanted is None else edit_as_json(wanted),
                    },
                )
        return changed

    def _write_edit(
        self, shot: Shot, owner: FileRecord, before: Edit | None, wanted: Edit | None, actor: str
    ) -> None:
        """Write the row and its event. The caller holds the transaction."""
        now = _now()
        self._connection.execute("DELETE FROM edits WHERE sha256 = ?", (owner.sha256,))
        if wanted is not None:
            self._connection.execute(
                "INSERT INTO edits (sha256, document, changed_at, changed_by) VALUES (?, ?, ?, ?)",
                (owner.sha256, edit_as_text(wanted), _timestamp(now), actor),
            )
        self._log(
            EDIT_CHANGED,
            actor,
            roll_id=shot.roll_id,
            shot_id=shot.id,
            file_id=owner.id,
            old=None if before is None else edit_as_text(before),
            new=None if wanted is None else edit_as_text(wanted),
            at=now,
        )

    def _originals(self, shot: Shot) -> Originals | None:
        return originals(shot.shape, self.list_files(shot_id=shot.id))

    def _stored_edit(self, shot: Shot, found: Originals) -> Edit | None:
        rows = self._select("SELECT document FROM edits WHERE sha256 = ?", (found.owner.sha256,))
        if not rows:
            return None
        try:
            return stored_edit(json.loads(rows[0]["document"]))
        except InvalidEditError as error:
            raise UnreadableEditError(
                f"Couldn't read the edit of shot {shot.id} ({shot.key}): what the catalogue holds "
                "is not an edit that this version of image-roll knows. It was left as it is.",
                hint="Another program changed the catalogue, or another version of image-roll "
                f"wrote the edit. It is the row {found.owner.sha256} of the table edits. "
                "Restore the catalogue from its backup, or remove that row to start the edit anew.",
            ) from error

    # --- the finished photos --------------------------------------------------------------------
    #
    # One row for each edited photo of an approved roll, by the names of its roll and its shot
    # (ADR-0048, ``docs/catalogue.md`` §17). The row is the queue of the two halves that make the
    # photo and send it. ``finished.py`` names the states.

    def _freeze(self, roll: Roll, draft: PhotoDraft, actor: str) -> None:
        """Write one photo and its event. The caller holds the transaction."""
        if draft.lut is not None:
            self._connection.execute(
                "INSERT OR IGNORE INTO finished_luts (sha256, packed) VALUES (?, ?)",
                (draft.lut.sha256, draft.lut.packed),
            )
        now = _now()
        state = PhotoState.WAITING if draft.fault is None else PhotoState.FAILED
        photo = self._insert(
            "INSERT INTO finished_photos (roll, shot, name, frozen, lut_sha256, state, fault, "
            "why, approved_at, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                roll.name,
                draft.shot,
                draft.name,
                draft.frozen.as_text(),
                None if draft.lut is None else draft.lut.sha256,
                state.value,
                None if draft.fault is None else draft.fault.value,
                draft.why,
                _timestamp(now),
                _timestamp(now),
            ),
        )
        detail = {"photo": photo, "roll": roll.name, "shot": draft.shot, "name": draft.name}
        if draft.fault is not None:
            detail |= {"fault": draft.fault.value, "why": draft.why}
        self._log(FINISHED_PHOTO_CHANGED, actor, new=state.value, detail=detail, at=now)

    def finished_photos(
        self, roll: str | None = None, *, states: Collection[PhotoState] = frozenset(PhotoState)
    ) -> list[FinishedPhoto]:
        """The finished photos in these states, of the roll with this name or of all, in the order
        of their approval. The roll need not be in the catalogue any more."""
        marks = ", ".join("?" * len(states))
        only, names = ("", []) if roll is None else (" AND roll = ?", [roll])
        rows = self._select(
            f"SELECT * FROM finished_photos WHERE state IN ({marks}){only} ORDER BY id",
            [*states, *names],
        )
        return [_finished_photo(row) for row in rows]

    def finished_photo(self, photo_id: int) -> FinishedPhoto:
        """The finished photo with this id, which came from one of the other calls."""
        [row] = self._select("SELECT * FROM finished_photos WHERE id = ?", (photo_id,))
        return _finished_photo(row)

    def finished_lut(self, sha256: str) -> PackedLut:
        """A LUT that a finished photo names."""
        [row] = self._select("SELECT * FROM finished_luts WHERE sha256 = ?", (sha256,))
        return PackedLut(row["sha256"], row["packed"])

    def due_photos(self, now: datetime, *, made: bool) -> list[FinishedPhoto]:
        """The photos to make now, or with ``made`` those to send, the first approved first and
        then those that failed, the last to fail last: one that fails each time holds up no other.

        That is each one that waits for it, and each that failed at it and is to be tried again
        by now. A photo of a roll that is not closed yet is not due: its originals go first.
        """
        rows = self._select(
            "SELECT * FROM finished_photos WHERE (state = ? OR (state = 'failed' AND "
            "next_try_at <= ? AND (sha1 IS NOT NULL) = ?)) AND roll NOT IN "
            "(SELECT name FROM rolls WHERE state <> 'closed') ORDER BY next_try_at, id",
            (
                (PhotoState.MADE if made else PhotoState.WAITING).value,
                _timestamp(_aware_utc(now)),
                int(made),
            ),
        )
        return [_finished_photo(row) for row in rows]

    def library_copies(self, checksums: Iterable[str]) -> dict[str, PurePosixPath]:
        """Where under ``library/`` the archived files with these ``sha256`` values are, those of
        retired rolls included. One that is not archived gets no entry."""
        wanted = sorted(set(checksums))
        found: dict[str, PurePosixPath] = {}
        for start in range(0, len(wanted), _CHUNK):
            chunk = wanted[start : start + _CHUNK]
            marks = ", ".join("?" * len(chunk))
            rows = self._select(
                "SELECT sha256, library_path FROM retired_files WHERE fate = 'archived' "
                f"AND sha256 IN ({marks}) UNION ALL "
                f"SELECT sha256, library_path FROM files WHERE stage = 'archived' "
                f"AND sha256 IN ({marks})",
                [*chunk, *chunk],
            )
            found.update((row["sha256"], PurePosixPath(row["library_path"])) for row in rows)
        return found

    def photo_started(self, photo_id: int) -> None:
        """Note that the making of a photo starts, before it does, so that one that takes the whole
        run down with it is found out. This is no change of its state."""
        with self._transaction():
            self._connection.execute(
                "UPDATE finished_photos SET starts = starts + 1 WHERE id = ?", (photo_id,)
            )

    def note_sha1s(self, photo_id: int, sha1s: Mapping[str, str]) -> None:
        """Keep the SHA-1 of originals, by their SHA-256, so that each is read once for it."""
        with self._transaction():
            known = {**self.finished_photo(photo_id).sha1s, **sha1s}
            self._connection.execute(
                "UPDATE finished_photos SET sha1s = ? WHERE id = ?", (json.dumps(known), photo_id)
            )

    def photo_made(self, photo_id: int, sha1: str, *, actor: str) -> FinishedPhoto:
        """The photo's file is whole on the disk, with this SHA-1."""
        return self._move_photo(
            photo_id, PhotoState.MADE, actor, from_file=False, detail={"sha1": sha1}, sha1=sha1
        )

    def photo_in_immich(
        self, photo_id: int, asset_id: str, *, actor: str, detail: Mapping[str, Any] | None = None
    ) -> FinishedPhoto:
        """Immich has the photo, on top of its stack. This is the last change of a photo."""
        return self._move_photo(
            photo_id,
            PhotoState.IN_IMMICH,
            actor,
            from_file=True,
            detail={"asset_id": asset_id, **(detail or {})},
            asset_id=asset_id,
        )

    def photo_failed(
        self,
        photo_id: int,
        fault: Fault,
        why: str,
        *,
        now: datetime,
        actor: str,
        its_own: bool = True,
    ) -> FinishedPhoto:
        """Keep why a photo could not be made or sent, and when it is tried again.

        A failure that is not ``its_own`` would have met any other photo: Immich is away, say. It
        makes no pause of the photo longer, and the photo is due again with the next run. The same
        one twice is no change, so an outage of a day writes one event.
        """
        with self._transaction():
            photo = self.finished_photo(photo_id)
            tries = photo.tries + 1 if its_own else photo.tries
            pause = PAUSES[min(tries, len(PAUSES)) - 1] if its_own else timedelta()
            again = _timestamp(_aware_utc(now) + pause) if fault.passes else None
            if not its_own and (photo.fault, photo.why) == (fault, why):
                self._connection.execute(
                    "UPDATE finished_photos SET next_try_at = ? WHERE id = ?", (again, photo_id)
                )
                return self.finished_photo(photo_id)
            return self._photo_moved(
                photo_id,
                PhotoState.FAILED,
                actor,
                detail={"fault": fault.value, "why": why, "next_try_at": again},
                fault=fault.value,
                why=why,
                tries=tries,
                next_try_at=again,
            )

    def photo_file_gone(self, photo_id: int, *, actor: str) -> FinishedPhoto:
        """The photo's file has gone from the disk, and Immich lacks it: it is made again."""
        return self._move_photo(
            photo_id,
            PhotoState.WAITING,
            actor,
            from_file=True,
            detail={"why": "its file has gone from the disk"},
            sha1=None,
        )

    def retry_photos(self, roll: str, *, recipe: str, actor: str) -> list[FinishedPhoto]:
        """Put the roll's failed photos back to where they failed, and return them. Those that
        another try can't help stay failed, for :meth:`refreeze_photo`. ``recipe`` is the identity
        of the one that this release has."""
        with self._transaction():
            return [
                self._photo_moved(
                    photo.id,
                    PhotoState.WAITING if photo.sha1 is None else PhotoState.MADE,
                    actor,
                    detail={"retry": True, "fault": photo.fault},
                )
                for photo in self.finished_photos(roll, states={PhotoState.FAILED})
                if photo.helped_by_a_retry(recipe)
            ]

    def refreeze_photo(
        self, photo_id: int, frozen: Frozen, lut: PackedLut | None, *, actor: str
    ) -> FinishedPhoto:
        """Let a person have a photo made that failed for its recipe or its preset, from another
        recipe and LUT than it was approved with. The event has both."""
        with self._transaction():
            photo = self.finished_photo(photo_id)
            if photo.fault not in NEEDS_NEW_RECIPE:
                raise _moved_on(photo, "frozen anew")
            if lut is not None:
                self._connection.execute(
                    "INSERT OR IGNORE INTO finished_luts (sha256, packed) VALUES (?, ?)",
                    (lut.sha256, lut.packed),
                )
            given = None if lut is None else lut.sha256
            return self._photo_moved(
                photo_id,
                PhotoState.WAITING,
                actor,
                detail={
                    "retry": True,
                    "fault": photo.fault,
                    "recipe": [photo.frozen.recipe, frozen.recipe],
                    "lut": [photo.lut_sha256, given],
                },
                frozen=frozen.as_text(),
                lut_sha256=given,
            )

    def _move_photo(
        self,
        photo_id: int,
        to: PhotoState,
        actor: str,
        *,
        from_file: bool,
        detail: Mapping[str, Any],
        **columns: object,
    ) -> FinishedPhoto:
        """One change of state on its own. ``from_file`` says whether the photo has to have a file
        with a SHA-1 before it, or has to have none."""
        with self._transaction():
            photo = self.finished_photo(photo_id)
            if photo.state is PhotoState.IN_IMMICH or (photo.sha1 is not None) != from_file:
                raise _moved_on(photo, f"set to '{to}'")
            return self._photo_moved(photo_id, to, actor, detail=detail, **columns)

    def _photo_moved(
        self,
        photo_id: int,
        to: PhotoState,
        actor: str,
        *,
        detail: Mapping[str, Any],
        **columns: object,
    ) -> FinishedPhoto:
        """Write a photo's new state and its event. The caller holds the transaction."""
        _require_actor(actor)
        photo, now = self.finished_photo(photo_id), _now()
        written: dict[str, object] = {
            "state": to.value,
            "fault": None,
            "why": None,
            "starts": 0,
            "tries": 0,
            "next_try_at": None,
            "changed_at": _timestamp(now),
            **columns,
        }
        self._connection.execute(
            f"UPDATE finished_photos SET {', '.join(f'{name} = ?' for name in written)} "
            "WHERE id = ?",
            (*written.values(), photo_id),
        )
        self._log(
            FINISHED_PHOTO_CHANGED,
            actor,
            old=photo.state.value,
            new=to.value,
            detail={
                "photo": photo.id,
                "roll": photo.roll,
                "shot": photo.shot,
                "name": photo.name,
                **detail,
            },
            at=now,
        )
        return self.finished_photo(photo_id)

    # --- analysis --------------------------------------------------------------------------
    #
    # Analysis results are suggestions: groups, scores, a suggested pick and suggested
    # rejects. They are not a stage, a decision or a roll state, so these methods write no
    # event. The analysis run logs one with ``record_event``. ``docs/catalogue.md`` §10.

    def replace_roll_analysis(self, roll_id: int, groups: Sequence[AnalysisGroupDraft]) -> None:
        """Store a roll's analysis results, replacing any it had, in one transaction.

        ``groups`` are in display order and each group's shots are in capture
        order: the store records both as ``position``. An empty list clears the
        roll's results. A shot left out has no result afterwards.

        Raises :class:`InvalidAnalysisError` for a shot of another roll, a shot
        named twice, an empty group, a source file of another shot, or a score
        or rank out of range, and :class:`RollNotReviewableError` when the roll
        is past review. A refused or failed write leaves the previous results.
        """
        with self._transaction():
            roll = self._roll_with_open_analysis(roll_id, "store analysis results for")
            _check_analysis(roll, groups, self._files_by_shot(roll.id))
            self._connection.execute(
                "DELETE FROM analysis_signals WHERE shot_id IN "
                "(SELECT shot_id FROM analysis_shots WHERE roll_id = ?)",
                (roll.id,),
            )
            self._connection.execute("DELETE FROM analysis_shots WHERE roll_id = ?", (roll.id,))
            self._connection.execute("DELETE FROM analysis_groups WHERE roll_id = ?", (roll.id,))
            analysed_at = _timestamp(_now())
            for group_position, group in enumerate(groups):
                group_id = self._insert(
                    "INSERT INTO analysis_groups (roll_id, position, kind) VALUES (?, ?, ?)",
                    (roll.id, group_position, group.kind.value),
                )
                for position, draft in enumerate(group.shots):
                    self._insert(
                        "INSERT INTO analysis_shots (shot_id, roll_id, group_id, position, "
                        "source_file_id, no_preview_reason, dhash, proxy_digest, rank, score, "
                        "suggestion, suggestion_reason, analysed_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            draft.shot_id,
                            roll.id,
                            group_id,
                            position,
                            draft.source_file_id,
                            draft.no_preview_reason,
                            draft.dhash,
                            draft.proxy_digest,
                            draft.rank,
                            draft.score,
                            draft.suggestion.value,
                            draft.suggestion_reason,
                            analysed_at,
                        ),
                    )
                    for signal in draft.signals:
                        self._insert(
                            "INSERT INTO analysis_signals (shot_id, name, value, score, reasons) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (
                                draft.shot_id,
                                signal.name,
                                signal.value,
                                signal.score,
                                json.dumps(list(signal.reasons), ensure_ascii=False),
                            ),
                        )

    def update_rankings(self, roll_id: int, rankings: Sequence[ShotRanking]) -> None:
        """Rewrite rank, score and suggestion for the shots named, in one transaction.

        Groups, positions, signal readings and the analysis time stay as they
        are, and a shot not named keeps its ranking. This is what a re-rank
        writes: it needs no image.

        Raises :class:`InvalidAnalysisError` when a shot has no analysis result
        in this roll or a score or rank is out of range, and
        :class:`RollNotReviewableError` when the roll is past review. A refused
        update changes nothing.
        """
        with self._transaction():
            roll = self._roll_with_open_analysis(roll_id, "re-rank")
            analysed = {
                row["shot_id"]
                for row in self._select(
                    "SELECT shot_id FROM analysis_shots WHERE roll_id = ?", (roll.id,)
                )
            }
            for ranking in rankings:
                if ranking.shot_id not in analysed:
                    raise InvalidAnalysisError(
                        f"Couldn't re-rank roll {roll.name!r}: shot {ranking.shot_id} has no "
                        "analysis result in this roll, so there is no ranking to rewrite. "
                        "Nothing was changed.",
                        hint=f"Analyse the roll first: image-roll analyse {roll.name}",
                    )
                _check_ranking(roll, ranking.shot_id, ranking.rank, ranking.score)
            for ranking in rankings:
                self._connection.execute(
                    "UPDATE analysis_shots SET rank = ?, score = ?, suggestion = ?, "
                    "suggestion_reason = ? WHERE shot_id = ?",
                    (
                        ranking.rank,
                        ranking.score,
                        ranking.suggestion.value,
                        ranking.suggestion_reason,
                        ranking.shot_id,
                    ),
                )

    def list_analysis_groups(self, roll_id: int) -> list[AnalysisGroup]:
        """A roll's groups in display order, each with its shots' results in capture order.

        A roll that has not been analysed, and an unknown ``roll_id``, give an
        empty list. A video has no result, so it is in no group.
        """
        shots: dict[int, list[ShotAnalysis]] = {}
        for result in self._shot_analyses("analysis_shots.roll_id = ?", roll_id):
            shots.setdefault(result.group_id, []).append(result)
        rows = self._select(
            "SELECT * FROM analysis_groups WHERE roll_id = ? ORDER BY position", (roll_id,)
        )
        return [
            AnalysisGroup(
                id=row["id"],
                roll_id=row["roll_id"],
                position=row["position"],
                kind=GroupKind(row["kind"]),
                shots=tuple(shots.get(row["id"], ())),
            )
            for row in rows
        ]

    def get_shot_analysis(self, shot_id: int) -> ShotAnalysis | None:
        """One shot's analysis result, or ``None`` when it has none.

        A shot has none when it is a video, when its roll has not been analysed,
        or when no shot has that id.
        """
        found = self._shot_analyses("analysis_shots.shot_id = ?", shot_id)
        return found[0] if found else None

    def _shot_analyses(self, condition: str, value: int) -> list[ShotAnalysis]:
        """Results matching ``condition`` (written by the caller), by group then position."""
        signals: dict[int, list[SignalValue]] = {}
        for row in self._select(
            "SELECT analysis_signals.* FROM analysis_signals "
            "JOIN analysis_shots ON analysis_shots.shot_id = analysis_signals.shot_id "
            f"WHERE {condition} ORDER BY analysis_signals.rowid",
            (value,),
        ):
            signals.setdefault(row["shot_id"], []).append(_signal_value(row))
        rows = self._select(
            "SELECT analysis_shots.*, files.sha256 AS source_sha256 FROM analysis_shots "
            "LEFT JOIN files ON files.id = analysis_shots.source_file_id "
            f"WHERE {condition} ORDER BY analysis_shots.group_id, analysis_shots.position",
            (value,),
        )
        return [_shot_analysis(row, tuple(signals.get(row["shot_id"], ()))) for row in rows]

    def _roll_with_open_analysis(self, roll_id: int, doing: str) -> Roll:
        """The roll, when its analysis results may still change."""
        roll = self.get_roll_by_id(roll_id)
        if roll.state not in REVIEWABLE_ROLL_STATES:
            raise RollNotReviewableError(
                f"Couldn't {doing} roll {roll.name!r}: the roll is '{roll.state}', and analysis "
                "results change only while a roll is "
                f"{' or '.join(s for s in RollState if s in REVIEWABLE_ROLL_STATES)}. "
                "Nothing was changed.",
                hint="The results stored before the roll was approved are still there to read.",
            )
        return roll

    def _files_by_shot(self, roll_id: int) -> dict[int, set[int]]:
        """Every shot of a roll with the ids of its files."""
        found: dict[int, set[int]] = {
            row["id"]: set()
            for row in self._select("SELECT id FROM shots WHERE roll_id = ?", (roll_id,))
        }
        for row in self._select("SELECT id, shot_id FROM files WHERE roll_id = ?", (roll_id,)):
            found[row["shot_id"]].add(row["id"])
        return found

    # --- internals -------------------------------------------------------------------------

    @contextmanager
    def _failures_as_errors(self) -> Iterator[None]:
        """Turn the SQLite failures a person can act on into errors that say how.

        A lock held too long, a full disk and a read-only database each become a
        :class:`~image_roll.catalogue.db.CatalogueError` with a hint, and keep the
        SQLite error as ``__cause__``. Any other failure is a fault and stays as it is.
        """
        try:
            yield
        except sqlite3.OperationalError as error:
            if db.is_busy(error):
                raise db.busy_error(self._path) from error
            refused = db.storage_error(self._path, error)
            if refused is not None:
                raise refused from error
            raise

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """One write transaction: commit on success, roll back on any exception.

        ``BEGIN IMMEDIATE`` takes the write lock up front, so what the body
        reads cannot change before it writes.
        """
        with self._failures_as_errors():
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._connection.execute("COMMIT")
            except BaseException:
                # SQLite has already rolled back by itself after some failures (a full
                # disk, for one). A second ROLLBACK would raise and hide the real error.
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def _select(self, sql: str, parameters: Sequence[object] = ()) -> list[sqlite3.Row]:
        with self._failures_as_errors():
            return self._connection.execute(sql, parameters).fetchall()

    def _insert(self, sql: str, parameters: Sequence[object]) -> int:
        row_id = self._connection.execute(sql, parameters).lastrowid
        assert row_id is not None  # an INSERT always sets it
        return row_id

    def _log(
        self,
        action: str,
        actor: str,
        *,
        roll_id: int | None = None,
        shot_id: int | None = None,
        file_id: int | None = None,
        old: str | None = None,
        new: str | None = None,
        detail: Mapping[str, Any] | None = None,
        at: datetime | None = None,
    ) -> None:
        """Write one event. ``at`` is the time a change recorded with it, else now."""
        self._connection.execute(
            "INSERT INTO events (at, actor, action, roll_id, shot_id, file_id, old, new, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                _timestamp(at or _now()),
                actor,
                action,
                roll_id,
                shot_id,
                file_id,
                old,
                new,
                _json(detail),
            ),
        )

    def _unknown_roll(self, what: str) -> UnknownRollError:
        newest = [
            row["name"] for row in self._select("SELECT name FROM rolls ORDER BY id DESC LIMIT 5")
        ]
        return UnknownRollError(
            f"{what} is in the catalogue at {self._path}.",
            hint=f"The newest rolls are: {', '.join(newest)}."
            if newest
            else "The catalogue has no rolls yet. Ingest a card or folder first.",
        )


def _check_roll_move(roll: Roll, state: RollState) -> None:
    if (roll.state, state) not in LEGAL_ROLL_MOVES:
        onward = [
            new
            for new in RollState
            if new is not roll.state and (roll.state, new) in LEGAL_ROLL_MOVES
        ]
        raise IllegalRollMoveError(
            f"Couldn't move roll {roll.name!r} from '{roll.state}' to '{state}': the "
            "catalogue does not allow that move. Nothing was changed.",
            hint=f"From '{roll.state}' a roll can move to: {', '.join(onward)}."
            if onward
            else f"A roll that is '{roll.state}' has finished the pipeline.",
        )


def _require_actor(actor: str) -> None:
    if not actor.strip():
        raise ValueError("actor is empty: every catalogue change records who or what made it")


def _require_current(decision: Decision) -> None:
    """Refuse the one decision that is only read, never set (ADR-0013)."""
    if decision is Decision.REJECT:
        raise ValueError(
            "'reject' is no longer a decision: a shot is marked keep or left undecided, and "
            "every shot not marked keep is set aside when its roll is closed. Set "
            "Decision.KEEP or Decision.UNDECIDED"
        )


def _require_ratings(
    decisions: Sequence[tuple[int, Decision]], ratings: Mapping[int, object]
) -> None:
    """Refuse stars a shot of this call may not hold (ADR-0022)."""
    named = dict(decisions)
    for shot_id, rating in ratings.items():
        if rating is not None and not is_rating(rating):
            raise ValueError(
                f"stars for shot {shot_id} are {rating!r}: a rating is a whole number from "
                f"{MIN_RATING} to {MAX_RATING}, or None for none"
            )
        if shot_id not in named:
            raise ValueError(
                f"stars are given for shot {shot_id}, which is not in this call: each rating "
                "goes with its shot's decision"
            )
        if named[shot_id] is not Decision.KEEP:
            raise ValueError(
                f"stars are given for shot {shot_id}, which this call sets to "
                f"{named[shot_id].value!r}: only a kept shot holds stars"
            )


def _require_roll(shot: Shot, roll: Roll) -> None:
    if shot.roll_id != roll.id:
        raise ValueError(
            f"shot {shot.id} ({shot.key}) belongs to another roll than {roll.name!r}: one call "
            "changes shots of one roll"
        )


def _stars(rating: int | None) -> str | None:
    """A rating as the event log's ``old`` and ``new`` hold it: ``"3"``, or null for none."""
    return None if rating is None else str(rating)


def _require_recordable(action: str) -> None:
    if not action.strip() or action in STATE_CHANGE_ACTIONS:
        raise ValueError(
            f"action {action!r} cannot be recorded: it is empty or reserved for the "
            "store's own state changes"
        )


def _stage_move_hint(roll: Roll, allowed: frozenset[tuple[Stage, Stage]]) -> str:
    """What to do about a stage move the roll's state refuses."""
    if allowed:
        moves = ", ".join(
            f"'{old}' to '{new}'" for old in Stage for new in Stage if (old, new) in allowed
        )
        return f"While a roll is {roll.state} its files can make these moves: {moves}."
    if roll.state in REVIEWABLE_ROLL_STATES:
        return (
            "A file's stage changes once its roll is approved. To approve the roll, run: "
            f"image-roll promote {roll.name}"
        )
    return (
        f"A roll that is {roll.state} has finished the pipeline, and its files stay at the "
        "stage it finished with. The roll's events in the catalogue say how each file got "
        "there."
    )


def _check_file_move(record: FileRecord, roll: Roll, to: Stage) -> None:
    """Refuse a single file's move that the legal moves or the roll's state do not allow."""
    move = (record.stage, to)
    if move in LEGAL_STAGE_MOVES and move in STAGE_MOVES_BY_ROLL_STATE[roll.state]:
        return
    if move not in LEGAL_STAGE_MOVES:
        onward = [new for new in Stage if (record.stage, new) in LEGAL_STAGE_MOVES]
        hint = (
            f"From '{record.stage}' a file can move to: {', '.join(onward)}."
            if onward
            else f"Nothing leaves '{record.stage}'. A file at this stage has finished the pipeline."
        )
    else:
        states = [state for state in RollState if move in STAGE_MOVES_BY_ROLL_STATE[state]]
        hint = f"A file moves from '{record.stage}' to '{to}' while its roll is {_or(states)}."
    raise IllegalStageMoveError(
        f"Couldn't record {record.rel_path} (file {record.id}) of roll {roll.name!r} as "
        f"'{to}': the file is at stage '{record.stage}' and its roll is {roll.state}, and "
        f"the catalogue does not allow a move from '{record.stage}' to '{to}' then. Nothing "
        "was changed.",
        hint=hint,
    )


def _not_closable_hint(roll: Roll) -> str:
    """What has to happen before a roll's upload counts as recorded."""
    if roll.state in REVIEWABLE_ROLL_STATES:
        return f"Approve the roll and upload it first: image-roll promote {roll.name}"
    return f"Finish the roll's upload first: image-roll upload {roll.name}"


def _not_removable_hint(roll: Roll) -> str:
    """What happens to a roll that is past review, since it cannot be backed out."""
    if roll.state is RollState.APPROVED:
        return (
            "An approved roll is on its way to Immich. Let its upload finish: image-roll "
            f"upload {roll.name}. The files of its shots not kept are then set aside and "
            "deleted after "
            f"{REJECT_RETENTION.days} days, and a photo that should not be in Immich is "
            "removed there."
        )
    return (
        "The roll has been through the pipeline: its kept files are in Immich and in the "
        f"library, its other files are deleted {REJECT_RETENTION.days} days after it was "
        "closed, and the retention sweep then takes it out of the catalogue. Nothing needs "
        "removing by hand."
    )


def _or(states: Iterable[RollState]) -> str:
    """``uploaded or nothing_kept``, in the order the enum lists them."""
    wanted = set(states)
    return " or ".join(state for state in RollState if state in wanted)


def _aware_utc(moment: datetime) -> datetime:
    """``moment`` in UTC. A time without a zone is a fault in the caller."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError(
            f"{moment!r} has no time zone: the catalogue compares times in UTC, so pass a "
            "time zone aware datetime, for example datetime.now(UTC)"
        )
    return moment.astimezone(UTC)


def _shown(moment: datetime | None) -> str:
    """A time for an error message: UTC to the second, with the zone named."""
    return "an unknown time" if moment is None else f"{moment:%Y-%m-%d %H:%M:%S} UTC"


def _reviewable_states() -> str:
    return " or ".join(state for state in RollState if state in REVIEWABLE_ROLL_STATES)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _check_new_roll(name: str, shots: Sequence[ShotDraft]) -> None:
    """Refuse a roll the catalogue could not hold, before anything is written."""
    if (
        not name
        or name != name.strip()
        or name.startswith(".")
        or not name.isprintable()
        or any(separator in name for separator in "/\\")
    ):
        raise InvalidRollError(
            f"Couldn't create a roll named {name!r}: a roll's name is also its folder name "
            "under 00_inbox, so it cannot be empty, start with a dot, start or end with a "
            "space, or hold a slash or a control character.",
            hint="Use a name such as 2026-12-01_x100vi_01.",
        )
    keys: set[str] = set()
    paths: set[PurePosixPath] = set()
    checksums: dict[str, PurePosixPath] = {}
    for shot in shots:
        if shot.key in keys:
            raise InvalidRollError(
                f"Couldn't create roll {name!r}: two shots have the key {shot.key!r}. A shot's "
                "key is unique within its roll. Nothing was written.",
                hint="This is a fault in how the files were grouped into shots.",
            )
        keys.add(shot.key)
        for scanned in shot.files:
            path = scanned.rel_path
            if path.is_absolute() or not path.parts or ".." in path.parts:
                raise InvalidRollError(
                    f"Couldn't create roll {name!r}: the file path '{path}' does not stay "
                    "inside the roll folder (it is absolute, empty, or climbs out with '..'). "
                    "Nothing was written.",
                    hint="A file's path is relative to its roll folder, for example "
                    "DCIM/100_FUJI/DSCF0001.JPG.",
                )
            if path in paths:
                raise InvalidRollError(
                    f"Couldn't create roll {name!r}: two files have the path '{path}'. A path "
                    "is unique within its roll. Nothing was written.",
                    hint="This is a fault in how the source was scanned.",
                )
            paths.add(path)
            if scanned.kind is FileKind.SIDECAR:
                continue  # sidecars may share their bytes: each shot keeps its own
            if scanned.sha256 in checksums:
                raise DuplicateChecksumError(
                    f"Couldn't create roll {name!r}: {checksums[scanned.sha256]} and {path} "
                    f"have the same content (sha256 {scanned.sha256[:12]}…). A file is "
                    "catalogued once, so nothing was written.",
                    sha256=scanned.sha256,
                    hint="Leave one of the two copies out of the roll.",
                )
            checksums[scanned.sha256] = path


def _now() -> datetime:
    return datetime.now(UTC)


def _timestamp(moment: datetime) -> str:
    """ISO 8601 with microseconds always present, so text order is time order."""
    return moment.isoformat(timespec="microseconds")


def _optional_timestamp(moment: datetime | None) -> str | None:
    return None if moment is None else _timestamp(moment)


def _optional_datetime(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def _optional_path(text: str | None) -> PurePosixPath | None:
    return None if text is None else PurePosixPath(text)


def _json(value: Mapping[str, Any] | None) -> str:
    return json.dumps(dict(value or {}), ensure_ascii=False)


def _where(**columns: int | None) -> tuple[str, list[int]]:
    """A ``WHERE`` clause for the filters that were given. Column names come from the caller."""
    given = {column: value for column, value in columns.items() if value is not None}
    if not given:
        return "", []
    return " WHERE " + " AND ".join(f"{column} = ?" for column in given), list(given.values())


def _roll(row: sqlite3.Row) -> Roll:
    return Roll(
        id=row["id"],
        name=row["name"],
        source=row["source"],
        state=RollState(row["state"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _shot(row: sqlite3.Row) -> Shot:
    return Shot(
        id=row["id"],
        roll_id=row["roll_id"],
        key=row["key"],
        shape=ShotShape(row["shape"]),
        decision=Decision(row["decision"]),
        capture_time=_optional_datetime(row["capture_time"]),
        make=row["make"],
        model=row["model"],
        rating=row["rating"],
        viewed=bool(row["viewed"]),
    )


def _found_shot(row: sqlite3.Row) -> FoundShot:
    analysed = row["position"] is not None
    return FoundShot(
        shot=_shot(row),
        roll=Roll(
            id=row["roll_id"],
            name=row["roll_name"],
            source=row["roll_source"],
            state=RollState(row["roll_state"]),
            created_at=datetime.fromisoformat(row["roll_created_at"]),
        ),
        frame=row["frame"],
        group_id=row["group_id"],
        group_position=row["group_position"],
        group_size=row["group_size"],
        position=row["position"],
        rank=row["rank"],
        suggestion=Suggestion(row["suggestion"]) if analysed else None,
        suggestion_reason=row["suggestion_reason"],
        has_preview=row["source_file_id"] is not None,
        reasons=tuple(json.loads(row["reasons"])),
        stages=frozenset(Stage(stage) for stage in json.loads(row["stages"])),
    )


def _file(row: sqlite3.Row) -> FileRecord:
    return FileRecord(
        id=row["id"],
        roll_id=row["roll_id"],
        shot_id=row["shot_id"],
        rel_path=PurePosixPath(row["rel_path"]),
        size=row["size"],
        sha256=row["sha256"],
        kind=FileKind(row["kind"]),
        format=row["format"],
        stage=Stage(row["stage"]),
        metadata=FileMetadata(
            capture_time=_optional_datetime(row["capture_time"]),
            utc_offset_minutes=row["utc_offset_minutes"],
            make=row["make"],
            model=row["model"],
            width=row["width"],
            height=row["height"],
            duration_seconds=row["duration_seconds"],
            codec=row["codec"],
            content_identifier=row["content_identifier"],
            extra=json.loads(row["extra"]),
        ),
        library_path=_optional_path(row["library_path"]),
        archived_at=_optional_datetime(row["archived_at"]),
        set_aside_at=_optional_datetime(row["set_aside_at"]),
        deleted_at=_optional_datetime(row["deleted_at"]),
        not_in_immich=row["not_in_immich"],
    )


def _deletable_file(row: sqlite3.Row) -> DeletableFile:
    return DeletableFile(
        file_id=row["id"],
        roll_id=row["roll_id"],
        roll=row["roll"],
        rel_path=PurePosixPath(row["rel_path"]),
        size=row["size"],
        sha256=row["sha256"],
        kind=FileKind(row["kind"]),
        set_aside_at=datetime.fromisoformat(row["set_aside_at"]),
    )


def _edit_of_row(row: sqlite3.Row) -> Edit | None:
    """``None`` for a document that this release does not take."""
    try:
        return stored_edit(json.loads(row["document"]))
    except InvalidEditError:
        return None


def _retired_roll(row: sqlite3.Row) -> RetiredRoll:
    return RetiredRoll(
        id=row["id"],
        name=row["name"],
        source=row["source"],
        created_at=datetime.fromisoformat(row["created_at"]),
        approved_at=_optional_datetime(row["approved_at"]),
        upload_recorded_at=_optional_datetime(row["upload_recorded_at"]),
        closed_at=_optional_datetime(row["closed_at"]),
        retired_at=datetime.fromisoformat(row["retired_at"]),
        shots=row["shots"],
        files_archived=row["files_archived"],
        files_deleted=row["files_deleted"],
        events=row["events"],
        files_removed=row["files_removed"],
        outcome=RetiredOutcome(row["outcome"]),
    )


def _retired_file(row: sqlite3.Row) -> RetiredFile:
    return RetiredFile(
        sha256=row["sha256"],
        roll=row["roll"],
        rel_path=PurePosixPath(row["rel_path"]),
        size=row["size"],
        kind=FileKind(row["kind"]),
        format=row["format"],
        fate=FileFate(row["fate"]),
        fate_at=datetime.fromisoformat(row["fate_at"]),
        library_path=_optional_path(row["library_path"]),
        set_aside_at=_optional_datetime(row["set_aside_at"]),
        immich_recorded=row["immich_recorded"] is not None,
        not_in_immich=row["not_in_immich"],
    )


def _finished_photo(row: sqlite3.Row) -> FinishedPhoto:
    """One row, also when it is damaged: it may keep no other photo waiting."""

    def read[Value](name: str, reader: Callable[[Any], Value], instead: Value) -> Value:
        try:
            return reader(row[name])
        except NOT_READABLE:
            return instead

    frozen = read("frozen", Frozen.from_text, None)
    return FinishedPhoto(
        id=row["id"],
        roll=row["roll"],
        shot=row["shot"],
        name=row["name"],
        frozen=frozen or Frozen.unreadable(),
        lut_sha256=row["lut_sha256"],
        state=PhotoState(row["state"]),
        fault=_fault(row["fault"]),
        why=row["why"],
        starts=row["starts"],
        tries=row["tries"],
        next_try_at=read("next_try_at", _optional_datetime, None),
        sha1=row["sha1"],
        sha1s=read("sha1s", _checksums, {}),  # They are taken anew.
        asset_id=row["asset_id"],
        approved_at=read("approved_at", datetime.fromisoformat, _NO_TIME),
        changed_at=read("changed_at", datetime.fromisoformat, _NO_TIME),
        damaged=frozen is None,
    )


#: What stands for a time that can't be read.
_NO_TIME = datetime(1970, 1, 1, tzinfo=UTC)


def _fault(value: str | None) -> Fault | None:
    """A fault that a later release named is one that this release does not know."""
    if value is None:
        return None
    return Fault(value) if value in Fault else Fault.UNKNOWN


def _checksums(text: str) -> dict[str, str]:
    found: Any = json.loads(text)
    if not all(isinstance(each, str) for each in found.values()):
        raise ValueError("a checksum is no text")
    return dict(found)


def _moved_on(photo: FinishedPhoto, what: str) -> PhotoMovedOnError:
    return PhotoMovedOnError(
        f"Finished photo {photo.id} ({photo.name}) can't be {what}: it is '{photo.state}'. "
        "Nothing was changed.",
        hint="Another run got there first. See how it stands: image-roll finish",
    )


def _look(row: sqlite3.Row) -> tuple[Look, str | None]:
    """A preset's look, and its curve as text when that is one no request could have saved.

    Such a curve counts as none, so it takes no other preset's look away. A preset's row of
    one table alone leaves the others' columns null.
    """
    straight = Look(
        shadows=row["shadows"] or 0,
        midtone_contrast=row["midtone_contrast"] or 0,
        highlights=row["highlights"] or 0,
        black_point=row["black_point"] or 0,
        white_point=row["white_point"] or 0,
    )
    if row["points"] is None:
        return straight, None
    try:
        curve = {name: row[name] for name in LEVELS} | {POINTS: json.loads(row["points"])}
        return checked_look(look_as_json(straight) | curve), None
    except (InvalidLookError, ValueError):
        said = [f"{name} {row[name]}" for name in (*LEVELS, POINTS)]
        return straight, ", ".join(said)


def _stored_password(row: sqlite3.Row) -> StoredPassword:
    return StoredPassword(
        user=row["username"],
        password_hash=row["password_hash"],
        changed_at=datetime.fromisoformat(row["changed_at"]),
        changed_by=row["changed_by"],
    )


def _event(row: sqlite3.Row) -> Event:
    return Event(
        id=row["id"],
        at=datetime.fromisoformat(row["at"]),
        actor=row["actor"],
        action=row["action"],
        roll_id=row["roll_id"],
        shot_id=row["shot_id"],
        file_id=row["file_id"],
        old=row["old"],
        new=row["new"],
        detail=json.loads(row["detail"]),
    )


# --- analysis ------------------------------------------------------------------------------


def _check_analysis(
    roll: Roll, groups: Sequence[AnalysisGroupDraft], files_by_shot: Mapping[int, set[int]]
) -> None:
    """Refuse analysis results the catalogue could not hold, before anything is written."""
    seen: set[int] = set()
    for group in groups:
        if not group.shots:
            raise _invalid_analysis(roll, "a group has no shots. A group holds at least one shot")
        for draft in group.shots:
            _check_shot_analysis(roll, draft, files_by_shot, seen)
            seen.add(draft.shot_id)


def _check_shot_analysis(
    roll: Roll, draft: ShotAnalysisDraft, files_by_shot: Mapping[int, set[int]], seen: set[int]
) -> None:
    if draft.shot_id not in files_by_shot:
        raise _invalid_analysis(roll, f"shot {draft.shot_id} is not a shot of this roll")
    if draft.shot_id in seen:
        raise _invalid_analysis(
            roll, f"shot {draft.shot_id} appears more than once. A shot is in exactly one group"
        )
    if (
        draft.source_file_id is not None
        and draft.source_file_id not in files_by_shot[draft.shot_id]
    ):
        raise _invalid_analysis(
            roll,
            f"file {draft.source_file_id} is given as the source of shot {draft.shot_id}'s "
            "preview and is not one of that shot's files",
        )
    _check_ranking(roll, draft.shot_id, draft.rank, draft.score)
    names: set[str] = set()
    for signal in draft.signals:
        if signal.name in names:
            raise _invalid_analysis(
                roll, f"shot {draft.shot_id} has two readings of the signal {signal.name!r}"
            )
        names.add(signal.name)
        if not math.isfinite(signal.value) or not 0.0 <= signal.score <= 1.0:
            raise _invalid_analysis(
                roll,
                f"shot {draft.shot_id}'s reading of the signal {signal.name!r} is unusable "
                f"(value {signal.value}, score {signal.score}). A value is a finite number and "
                "a score lies between 0 and 1",
            )


def _check_ranking(roll: Roll, shot_id: int, rank: int | None, score: float | None) -> None:
    if rank is not None and rank < 1:
        raise _invalid_analysis(roll, f"shot {shot_id} has the rank {rank}. Ranks start at 1")
    if score is not None and not 0.0 <= score <= 100.0:
        raise _invalid_analysis(
            roll, f"shot {shot_id} has the score {score}. A score lies between 0 and 100"
        )


def _invalid_analysis(roll: Roll, what: str) -> InvalidAnalysisError:
    return InvalidAnalysisError(
        f"Couldn't store analysis results for roll {roll.name!r}: {what}. Nothing was changed.",
        hint="This is a fault in the code that built the results, and the roll's files are "
        f"untouched. Run the analysis again: image-roll analyse {roll.name}",
    )


def _signal_value(row: sqlite3.Row) -> SignalValue:
    return SignalValue(
        name=row["name"],
        value=row["value"],
        score=row["score"],
        reasons=tuple(json.loads(row["reasons"])),
    )


def _shot_analysis(row: sqlite3.Row, signals: tuple[SignalValue, ...]) -> ShotAnalysis:
    return ShotAnalysis(
        shot_id=row["shot_id"],
        roll_id=row["roll_id"],
        group_id=row["group_id"],
        position=row["position"],
        analysed_at=datetime.fromisoformat(row["analysed_at"]),
        source_file_id=row["source_file_id"],
        source_sha256=row["source_sha256"],
        no_preview_reason=row["no_preview_reason"],
        dhash=row["dhash"],
        proxy_digest=row["proxy_digest"],
        rank=row["rank"],
        score=row["score"],
        suggestion=Suggestion(row["suggestion"]),
        suggestion_reason=row["suggestion_reason"],
        signals=signals,
    )
