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
from datetime import datetime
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
    REJECTED = "rejected"
    PROMOTED = "promoted"
    UPLOADED = "uploaded"


#: The only stage moves the catalogue accepts. Anything else is a bug or an attempt
#: to lose a file silently, and the store refuses it.
LEGAL_STAGE_MOVES: frozenset[tuple[Stage, Stage]] = frozenset(
    {
        (Stage.INBOX, Stage.REJECTED),
        (Stage.REJECTED, Stage.INBOX),
        (Stage.INBOX, Stage.PROMOTED),
        (Stage.PROMOTED, Stage.UPLOADED),
    }
)


class Decision(StrEnum):
    """The reviewer's call on a shot. Analysis never sets it."""

    UNDECIDED = "undecided"
    KEEP = "keep"
    REJECT = "reject"


class RollState(StrEnum):
    """How far a roll has come."""

    INGESTED = "ingested"
    ANALYSED = "analysed"
    APPROVED = "approved"  # promoted to the outbox, waiting for upload
    UPLOADED = "uploaded"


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
    }
)

#: The stage moves a file may make while its roll is in each state. The store refuses a
#: move in ``LEGAL_STAGE_MOVES`` that the roll's state does not list here. A roll under
#: review has made no promise about any shot yet, and a roll recorded as uploaded has
#: finished, so only an approved roll's files move: promote and upload do their work
#: between the approval and the record of the upload. A new stage adds its moves to the
#: state they belong to. Every roll state has an entry.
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
    RollState.UPLOADED: frozenset(),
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
