"""The catalogue's vocabulary: kinds, stages, decisions, shots and files.

These types carry no I/O. Every other module imports them, so they change only
with care: see ``docs/architecture.md``.

The unit of work is a **shot**, not a file (README decision 11). A shot is the
group of files from one capture: RAW+JPEG, RAW only, a single rendered file, a
Live Photo (still + short MOV), or a video. Culling decisions apply to the whole
shot. Nothing here assumes a camera, a format, or that a shot has both a RAW and
a rendered file.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any


class FileKind(StrEnum):
    """What role a file plays in a shot."""

    RAW = "raw"
    RENDERED = "rendered"  # JPEG, HEIC/HEIF, or another viewable image
    VIDEO = "video"
    SIDECAR = "sidecar"  # .xmp, .aae
    OTHER = "other"  # unknown type: catalogued and passed through, never dropped


class ShotShape(StrEnum):
    """Which files a shot is made of."""

    RAW_RENDERED = "raw+rendered"
    RAW = "raw"
    RENDERED = "rendered"
    LIVE_PHOTO = "live_photo"
    VIDEO = "video"
    OTHER = "other"


class Stage(StrEnum):
    """Where a file is in the pipeline. It changes only through the catalogue."""

    INBOX = "inbox"
    #: Its shot was not kept when the roll was promoted. The name is from the time a shot
    #: could be rejected, and stays (ADR-0013). The file is still in the inbox roll.
    REJECTED = "rejected"
    PROMOTED = "promoted"
    UPLOADED = "uploaded"
    ARCHIVED = "archived"  # a keeper in ``library/``
    SET_ASIDE = "set_aside"  # not kept: in ``_rejected/``, waiting out the retention
    DELETED = "deleted"  # not kept: gone from disk


#: The only stage moves the catalogue accepts. Anything else is a bug or an attempt
#: to lose a file silently, and the store refuses it. Nothing leaves ``ARCHIVED`` or
#: ``DELETED``. ``Catalogue.bring_back_roll`` is no pair here: it takes set-aside files out
#: of their closed roll and puts them in a new one, at ``INBOX`` (ADR-0051).
LEGAL_STAGE_MOVES: frozenset[tuple[Stage, Stage]] = frozenset(
    {
        (Stage.INBOX, Stage.REJECTED),
        (Stage.REJECTED, Stage.INBOX),
        (Stage.INBOX, Stage.PROMOTED),
        (Stage.PROMOTED, Stage.UPLOADED),
        (Stage.UPLOADED, Stage.ARCHIVED),
        (Stage.REJECTED, Stage.SET_ASIDE),
        (Stage.SET_ASIDE, Stage.DELETED),
    }
)

#: Stages that carry a place or a time with them (ADR-0010). A file reaches each one
#: through its own ``Catalogue`` method, which records that fact in the same change:
#: ``mark_archived``, ``close_roll`` and ``mark_deleted``. ``move_shot_files`` refuses them.
RETENTION_STAGES: frozenset[Stage] = frozenset({Stage.ARCHIVED, Stage.SET_ASIDE, Stage.DELETED})

#: How long a file that was not kept stays in ``_rejected/`` after it is set aside. The
#: one place the 14 days are written: ``Catalogue.deletable_files`` reads it, and so does
#: anything that shows a deletion date.
REJECT_RETENTION: timedelta = timedelta(days=14)


class Decision(StrEnum):
    """The reviewer's call on a shot. Analysis never sets it.

    A shot is undecided or keep, and only a shot marked keep goes on (ADR-0013).
    """

    UNDECIDED = "undecided"
    KEEP = "keep"
    #: Read only. A release before ADR-0013 stored it, and a row that holds it is not
    #: rewritten. It means what undecided means: the shot is not kept. ``Catalogue``
    #: refuses to set it.
    REJECT = "reject"

    @property
    def shown(self) -> Decision:
        """The decision as the review app and its API give it: keep or undecided."""
        return Decision.KEEP if self is Decision.KEEP else Decision.UNDECIDED


#: The fewest and the most stars a kept shot can hold (ADR-0022). ``None`` is none.
MIN_RATING = 1
MAX_RATING = 5


def is_rating(value: object) -> bool:
    """Whether ``value`` is a number of stars a kept shot can hold: a whole number, 1 to 5.

    ``True`` and ``3.0`` are not: a rating is an ``int`` and nothing that stands for one.
    """
    return type(value) is int and MIN_RATING <= value <= MAX_RATING


class RollState(StrEnum):
    """How far a roll has come."""

    INGESTED = "ingested"
    ANALYSED = "analysed"
    APPROVED = "approved"  # promoted to the outbox, waiting for upload
    UPLOADED = "uploaded"  # the upload is recorded: Immich holds every kept file
    NOTHING_KEPT = "nothing_kept"  # no shot kept, and that was confirmed: nothing to upload
    CLOSED = "closed"  # every keeper archived, every other file set aside, the inbox roll gone


#: Roll states in which shot decisions may still change.
REVIEWABLE_ROLL_STATES: frozenset[RollState] = frozenset({RollState.INGESTED, RollState.ANALYSED})

#: The only roll state moves the catalogue accepts. Analysis is optional: if the
#: culler breaks, a roll can be approved straight from ``INGESTED``.
LEGAL_ROLL_MOVES: frozenset[tuple[RollState, RollState]] = frozenset(
    {
        (RollState.INGESTED, RollState.ANALYSED),
        (RollState.ANALYSED, RollState.ANALYSED),
        (RollState.INGESTED, RollState.APPROVED),
        (RollState.ANALYSED, RollState.APPROVED),
        (RollState.APPROVED, RollState.UPLOADED),
        (RollState.APPROVED, RollState.NOTHING_KEPT),
        (RollState.UPLOADED, RollState.CLOSED),
        (RollState.NOTHING_KEPT, RollState.CLOSED),
    }
)

#: Roll states from which a roll can be closed. Each one records that nothing of the
#: roll is still on its way to Immich: the upload is recorded, or no shot was kept and
#: the reviewer confirmed it. ``CLOSED`` is reached only from these, so a closed roll's
#: files that were not kept are safe to count down to deletion.
CLOSABLE_ROLL_STATES: frozenset[RollState] = frozenset({RollState.UPLOADED, RollState.NOTHING_KEPT})

#: The stage moves a file may make while its roll is in each state. The store refuses a
#: move in ``LEGAL_STAGE_MOVES`` that the roll's state does not list here. A roll under
#: review has made no promise about any shot yet. Promote and upload do their work on
#: an approved roll, between the approval and the record of the upload. Once the upload
#: is recorded, keepers are archived and the close sets every other file aside. Only a
#: closed roll's set-aside files are deleted. A new stage adds its moves to the state they
#: belong to. Every roll state has an entry.
STAGE_MOVES_BY_ROLL_STATE: Mapping[RollState, frozenset[tuple[Stage, Stage]]] = {
    RollState.INGESTED: frozenset(),
    RollState.ANALYSED: frozenset(),
    RollState.APPROVED: frozenset(
        {
            (Stage.INBOX, Stage.REJECTED),
            (Stage.REJECTED, Stage.INBOX),
            (Stage.INBOX, Stage.PROMOTED),
            (Stage.PROMOTED, Stage.UPLOADED),
        }
    ),
    RollState.UPLOADED: frozenset(
        {
            (Stage.UPLOADED, Stage.ARCHIVED),
            (Stage.REJECTED, Stage.SET_ASIDE),
        }
    ),
    RollState.NOTHING_KEPT: frozenset({(Stage.REJECTED, Stage.SET_ASIDE)}),
    RollState.CLOSED: frozenset({(Stage.SET_ASIDE, Stage.DELETED)}),
}


@dataclass(frozen=True, slots=True)
class FileMetadata:
    """What the file says about itself (EXIF, QuickTime, maker notes).

    Every field is optional: a file with no readable metadata is still a file.
    """

    #: The camera's local wall-clock time of capture, without a time zone.
    capture_time: datetime | None = None
    #: The camera's UTC offset in minutes, when the file records one.
    utc_offset_minutes: int | None = None
    make: str | None = None
    model: str | None = None
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    codec: str | None = None
    #: Apple's identifier shared by the still and the MOV of a Live Photo.
    content_identifier: str | None = None
    #: Any further tags worth keeping (lens, ISO, burst mode). JSON-serialisable.
    extra: Mapping[str, Any] = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True, slots=True)
class ScannedFile:
    """A file that has been copied, checksummed and read, but not yet catalogued."""

    #: Path relative to the roll folder, which mirrors the path on the source.
    rel_path: PurePosixPath
    size: int
    sha256: str
    kind: FileKind
    #: Canonical lower-case format name, for example ``raf``, ``jpeg``, ``heic``, ``mov``.
    format: str
    metadata: FileMetadata = field(default_factory=FileMetadata)

    @property
    def stem(self) -> str:
        """The file name up to its first dot: ``DSCF0001`` for ``DSCF0001.RAF.xmp``."""
        return self.rel_path.name.split(".", 1)[0]


@dataclass(frozen=True, slots=True)
class ShotDraft:
    """A group of scanned files that came from one capture."""

    #: Stable within a roll, for example ``DCIM/100_FUJI/DSCF0001``.
    key: str
    shape: ShotShape
    #: The shot's files. The primary file (the one metadata is taken from) is first.
    files: tuple[ScannedFile, ...]
    capture_time: datetime | None = None
    make: str | None = None
    model: str | None = None

    def __post_init__(self) -> None:
        if not self.files:
            raise ValueError(f"shot {self.key!r} has no files; a shot is at least one file")


@dataclass(frozen=True, slots=True)
class Roll:
    """One import: a folder under ``00_inbox`` and its rows in the catalogue."""

    id: int
    name: str
    source: str
    state: RollState
    #: Time zone aware, UTC.
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Shot:
    """A catalogued shot."""

    id: int
    roll_id: int
    key: str
    shape: ShotShape
    decision: Decision
    capture_time: datetime | None = None
    make: str | None = None
    model: str | None = None
    #: The shot's stars, 1 to 5, or ``None`` for none. Only a kept shot holds any (ADR-0022).
    rating: int | None = None
    #: Whether the reviewer moved on from the shot or decided on it (ADR-0056). A kept shot always
    #: is. For the review screen alone: what is kept, uploaded or deleted never depends on it.
    viewed: bool = False


@dataclass(frozen=True, slots=True)
class FileRecord:
    """A catalogued file."""

    id: int
    roll_id: int
    shot_id: int
    rel_path: PurePosixPath
    size: int
    sha256: str
    kind: FileKind
    format: str
    stage: Stage
    metadata: FileMetadata = field(default_factory=FileMetadata)
    #: Where the keeper is under ``library/``, relative to it. Set while ``ARCHIVED``.
    library_path: PurePosixPath | None = None
    #: Time zone aware, UTC. Set while ``ARCHIVED``.
    archived_at: datetime | None = None
    #: Time zone aware, UTC. Set while ``SET_ASIDE`` or ``DELETED``. The retention counts from it.
    set_aside_at: datetime | None = None
    #: Time zone aware, UTC. Set while ``DELETED``.
    deleted_at: datetime | None = None
    #: Why Immich does not hold this kept file: what immich-go's log said when it left the
    #: file out of a clean upload (ADR-0014). ``None`` means the file is in Immich, or is
    #: not uploaded yet. Set with the upload, at ``UPLOADED``, and kept from then on.
    not_in_immich: str | None = None


@dataclass(frozen=True, slots=True)
class DeletableFile:
    """A set-aside file that ``Catalogue.deletable_files`` says may be deleted now.

    The file belongs at ``_rejected/<roll>/<rel_path>``.
    """

    file_id: int
    roll_id: int
    #: The name of the file's roll, which is also the roll's folder name.
    roll: str
    rel_path: PurePosixPath
    size: int
    sha256: str
    kind: FileKind
    #: Time zone aware, UTC.
    set_aside_at: datetime


class FileFate(StrEnum):
    """What became of a file of a retired roll."""

    ARCHIVED = "archived"  # kept: a copy is in ``library/``
    DELETED = "deleted"  # not kept, set aside and deleted after the retention
    #: Its roll was removed from the catalogue while under review. The file was left where
    #: it was, nothing was decided about it, and ingest imports its content again.
    REMOVED = "removed"


class RetiredOutcome(StrEnum):
    """Why a roll left the live tables."""

    FINISHED = "finished"  # closed, every file archived or deleted: ``Catalogue.retire_roll``
    REMOVED = "removed"  # backed out while under review: ``Catalogue.remove_roll``


@dataclass(frozen=True, slots=True)
class RetiredRoll:
    """What the catalogue keeps of a roll that has left the live tables: one that finished,
    or one that was removed while under review (``outcome`` says which).

    Every time is time zone aware, UTC.
    """

    #: The id the roll had while it was live. It is never given to another roll.
    id: int
    name: str
    source: str
    created_at: datetime
    #: When the roll became ``approved``, when its upload was recorded (or it was
    #: confirmed as ``nothing_kept``) and when it was closed. ``None`` when the
    #: roll's events did not say.
    approved_at: datetime | None
    upload_recorded_at: datetime | None
    closed_at: datetime | None
    retired_at: datetime
    shots: int
    files_archived: int
    files_deleted: int
    #: How many events of the roll the retirement removed.
    events: int
    #: How many files a removal left where they were. 0 for a finished roll.
    files_removed: int = 0
    outcome: RetiredOutcome = RetiredOutcome.FINISHED


@dataclass(frozen=True, slots=True)
class RetiredFile:
    """What became of one file of a retired roll, and when."""

    sha256: str
    #: The name of the retired roll.
    roll: str
    rel_path: PurePosixPath
    size: int
    kind: FileKind
    format: str
    fate: FileFate
    #: When the file was recorded as archived or as deleted, or when its roll was removed.
    #: Time zone aware, UTC.
    fate_at: datetime
    #: Where the keeper is under ``library/``. Set when the fate is ``ARCHIVED``.
    library_path: PurePosixPath | None = None
    #: When the file was set aside. Set when the fate is ``DELETED``.
    set_aside_at: datetime | None = None
    #: False for a file retired before catalogue schema 14: whether Immich held it was not
    #: kept, and ``not_in_immich`` says nothing (ADR-0049).
    immich_recorded: bool = False
    #: Why Immich does not hold the file, as ``FileRecord.not_in_immich`` had it. Only a
    #: file whose fate is ``ARCHIVED`` has one.
    not_in_immich: str | None = None


@dataclass(frozen=True, slots=True)
class StoredPassword:
    """The login's password as the catalogue holds it once it was changed (ADR-0016)."""

    #: The user name it was set for: ``IMAGE_ROLL_LOGIN_USER`` at the time.
    user: str
    #: The scrypt hash in the string form ``image-roll hash-password`` prints. Never shown.
    password_hash: str = field(repr=False)
    #: Time zone aware, UTC.
    changed_at: datetime
    #: What set it: ``web`` (the Profile page) or ``reset-password`` (the command).
    changed_by: str
