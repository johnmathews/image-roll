"""The catalogue store: the only code that reads or writes catalogue rows.

Every stage, decision and roll-state change is a method on :class:`Catalogue`.
Each one checks the move against the legal sets in ``models.py``, makes the
change and writes its row to the ``events`` table in one transaction
(ADR-0003). A refused change writes nothing.

Setting a decision, a stage or a roll state to the value it already has is not
a change: nothing is written and no event is logged.

``docs/catalogue.md`` describes the tables and the event log.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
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
from image_roll.catalogue.models import (
    LEGAL_ROLL_MOVES,
    LEGAL_STAGE_MOVES,
    REVIEWABLE_ROLL_STATES,
    STAGE_MOVES_BY_ROLL_STATE,
    Decision,
    FileKind,
    FileMetadata,
    FileRecord,
    Roll,
    RollState,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
)

ROLL_CREATED = "roll_created"
DECISION_CHANGED = "decision_changed"
STAGE_CHANGED = "stage_changed"
ROLL_STATE_CHANGED = "roll_state_changed"

#: Actions only the store's own methods write. ``record_event`` refuses them, so an
#: event with one of these names always stands for a change that really happened.
STATE_CHANGE_ACTIONS: frozenset[str] = frozenset(
    {ROLL_CREATED, DECISION_CHANGED, STAGE_CHANGED, ROLL_STATE_CHANGED}
)

#: How many values go into one ``IN (...)`` list. SQLite caps bound parameters.
_CHUNK = 500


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
    """One shot's decision before and after a call to :meth:`Catalogue.set_decisions`."""

    shot_id: int
    old: Decision
    new: Decision


@dataclass(frozen=True, slots=True)
class CataloguedCopy:
    """Where the catalogue says a file with some content is.

    The file itself is at ``00_inbox/<roll>/<rel_path>`` at every stage.
    """

    sha256: str
    #: The name of the file's roll, which is also the roll's folder name.
    roll: str
    rel_path: PurePosixPath
    size: int
    kind: FileKind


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
            if self._select("SELECT 1 FROM rolls WHERE name = ?", (name,)):
                raise DuplicateRollError(
                    f"Couldn't create roll {name!r}: a roll with that name is already in the "
                    f"catalogue at {self._path}.",
                    hint="Choose a name no roll has yet. Roll names end in a counter for "
                    "this reason: use the next number.",
                )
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

    def known_checksums(self, checksums: Iterable[str]) -> set[str]:
        """Which of these ``sha256`` values belong to a file already in the catalogue.

        A file of any kind counts. :meth:`catalogued_copies` also says where each
        file is, which a caller needs before it relies on the copy.
        """
        return set(self.catalogued_copies(checksums))

    def catalogued_copies(self, checksums: Iterable[str]) -> dict[str, tuple[CataloguedCopy, ...]]:
        """Every catalogued file with one of these ``sha256`` values, by checksum.

        A checksum the catalogue does not hold has no entry. One that it holds
        has one file, or several when sidecars share their bytes, in the order
        catalogued. The catalogue only says where a file should be: whether it
        is there is for the caller to check on disk.
        """
        wanted = sorted(set(checksums))
        found: dict[str, list[CataloguedCopy]] = {}
        for start in range(0, len(wanted), _CHUNK):
            chunk = wanted[start : start + _CHUNK]
            rows = self._select(
                "SELECT files.sha256, files.rel_path, files.size, files.kind, rolls.name "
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
        """
        _require_actor(actor)
        with self._transaction():
            roll = self.get_roll_by_id(roll_id)
            if roll.state is state:
                return roll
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
            self._connection.execute(
                "UPDATE rolls SET state = ? WHERE id = ?", (state.value, roll.id)
            )
            self._log(
                ROLL_STATE_CHANGED, actor, roll_id=roll.id, old=roll.state.value, new=state.value
            )
        return replace(roll, state=state)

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
        ``decision`` is returned unchanged and nothing is logged.
        """
        _require_actor(actor)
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
            self._connection.execute(
                "UPDATE shots SET decision = ? WHERE id = ?", (decision.value, shot.id)
            )
            self._log(
                DECISION_CHANGED,
                actor,
                roll_id=shot.roll_id,
                shot_id=shot.id,
                old=shot.decision.value,
                new=decision.value,
            )
        return replace(shot, decision=decision)

    def set_decisions(
        self,
        roll_id: int,
        decisions: Sequence[tuple[int, Decision]],
        *,
        actor: str,
        action: str,
        detail: Mapping[str, Any] | None = None,
        always_record: bool = False,
    ) -> tuple[DecisionChange, ...]:
        """Set the decisions of several shots of one roll and log them as one action.

        One transaction makes every change, writes a ``decision_changed`` event
        for each and then one event named ``action`` for the roll. That event's
        detail is ``detail`` plus ``changes``: each real change as ``shot_id``,
        ``old`` and ``new``, in the order given. So a decision and the record of
        the action it belongs to exist together or not at all: any failure
        leaves no decision changed and no event written.

        Returns the real changes. A shot that already has its decision is not
        one. When nothing changes, nothing is logged, unless ``always_record``
        asks for the ``action`` event anyway.

        Raises :class:`RollNotReviewableError` when the roll is not in
        ``REVIEWABLE_ROLL_STATES`` and :class:`UnknownShotError` for an unknown
        shot. A shot of another roll, and an ``action`` that is empty or in
        ``STATE_CHANGE_ACTIONS``, are faults in the caller: ``ValueError``.
        """
        _require_actor(actor)
        _require_recordable(action)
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
                if shot.roll_id != roll.id:
                    raise ValueError(
                        f"shot {shot.id} ({shot.key}) belongs to another roll than "
                        f"{roll.name!r}: one call changes shots of one roll"
                    )
                if shot.decision is decision:
                    continue
                self._connection.execute(
                    "UPDATE shots SET decision = ? WHERE id = ?", (decision.value, shot.id)
                )
                self._log(
                    DECISION_CHANGED,
                    actor,
                    roll_id=roll.id,
                    shot_id=shot.id,
                    old=shot.decision.value,
                    new=decision.value,
                )
                changes.append(DecisionChange(shot.id, shot.decision, decision))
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
                            }
                            for change in changes
                        ],
                    },
                )
        return tuple(changes)

    def move_shot_files(self, shot_id: int, to: Stage, *, actor: str) -> None:
        """Move every file of a shot to stage ``to``, logging one event per file.

        All or nothing: when any file's move is outside ``LEGAL_STAGE_MOVES``, or
        is not among the moves ``STAGE_MOVES_BY_ROLL_STATE`` allows for the state
        of the shot's roll, it raises :class:`IllegalStageMoveError` and no file
        moves. A shot whose files are all at ``to`` already is left alone and
        nothing is logged.
        """
        _require_actor(actor)
        with self._transaction():
            shot = self.get_shot(shot_id)
            files = self.list_files(shot_id=shot.id)
            if all(record.stage is to for record in files):
                return
            roll = self.get_roll_by_id(shot.roll_id)
            allowed = STAGE_MOVES_BY_ROLL_STATE[roll.state]
            for record in files:
                if (record.stage, to) not in LEGAL_STAGE_MOVES:
                    onward = [new for new in Stage if (record.stage, new) in LEGAL_STAGE_MOVES]
                    raise IllegalStageMoveError(
                        f"Couldn't move shot {shot.id} ({shot.key}) to stage '{to}': its file "
                        f"{record.rel_path} is at stage '{record.stage}', and the catalogue "
                        f"does not allow a move from '{record.stage}' to '{to}'. No file of "
                        "the shot was moved.",
                        hint=f"From '{record.stage}' a file can move to: {', '.join(onward)}."
                        if onward
                        else f"Nothing leaves '{record.stage}'. A file at this stage has "
                        "finished the pipeline.",
                    )
                if (record.stage, to) not in allowed:
                    raise IllegalStageMoveError(
                        f"Couldn't move shot {shot.id} ({shot.key}) to stage '{to}': its file "
                        f"{record.rel_path} is at stage '{record.stage}' and its roll "
                        f"{roll.name!r} is {roll.state}, and a file does not move from "
                        f"'{record.stage}' to '{to}' while its roll is {roll.state}. No file "
                        "of the shot was moved.",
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
    ) -> None:
        self._connection.execute(
            "INSERT INTO events (at, actor, action, roll_id, shot_id, file_id, old, new, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_timestamp(_now()), actor, action, roll_id, shot_id, file_id, old, new, _json(detail)),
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


def _require_actor(actor: str) -> None:
    if not actor.strip():
        raise ValueError("actor is empty: every catalogue change records who or what made it")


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
