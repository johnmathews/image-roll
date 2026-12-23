"""What a progress record holds, and what a reader works out from one.

A record is one run of ``image-roll ingest``, ``analyse`` or ``render`` as it
was at its last write. :mod:`image_roll.progress.writer` writes it and
:mod:`image_roll.progress.reader` reads it. ``docs/ingest.md`` §9 describes
the phases and the figures.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

#: The version of the file's layout, written into every file.
FORMAT = 1
#: The longest a run waits between two writes while it makes progress.
WRITE_INTERVAL = timedelta(seconds=1)
#: How far back the rate looks.
ETA_WINDOW = timedelta(seconds=30)
#: The shortest stretch a rate is measured over. Before it the rate is unknown.
RATE_MIN_SPAN = timedelta(seconds=3)
#: The time allowed per file for reading its metadata and saving the roll. An estimate.
METADATA_SECONDS_PER_FILE = 0.05
#: A running record unchanged for longer than this reads as stalled.
STALLED_AFTER = timedelta(seconds=60)
#: How long an ended record stays, so the app can show how the run ended.
KEPT_FOR = timedelta(minutes=10)


class RunKind(StrEnum):
    """Which command a record is from. Each has its entry in :data:`KIND_RULES`."""

    INGEST = "ingest"
    ANALYSIS = "analysis"
    RENDER = "render"


class Phase(StrEnum):
    """Where a run is. An ingest goes through the first five in order, the others have one each.

    An ingest checks only when the card holds files the catalogue may know
    (``docs/ingest.md`` §3.3). ``CHECKSUMMING`` is no ingest's phase since
    ADR-0015: a record written before it still reads.
    """

    SCANNING = "scanning"
    CHECKING = "checking"
    COPYING = "copying"
    READING_METADATA = "reading_metadata"
    SAVING = "saving"
    ANALYSING = "analysing"
    RENDERING = "rendering"
    FINISHED = "finished"
    FAILED = "failed"
    #: Every file read before the copy, by an ingest from before ADR-0015.
    CHECKSUMMING = "checksumming"


#: The phases a run ends in.
ENDED_PHASES = frozenset({Phase.FINISHED, Phase.FAILED})


@dataclass(frozen=True, slots=True)
class ProgressError:
    """Why a run failed: what its command printed, and the phase it stopped in."""

    message: str
    hint: str | None
    phase: Phase

    def as_json(self) -> dict[str, Any]:
        return {"message": self.message, "hint": self.hint, "phase": self.phase.value}


@dataclass(frozen=True, slots=True)
class ProgressRecord:
    """One run as its last write left it.

    The counts are for the current phase and are ``None`` where it counts
    nothing. An analysis counts shots in ``files_*``, a render RAW files. ``later_files`` and
    ``later_bytes`` are the work of the ingest phases still to come.
    """

    run_id: str
    kind: RunKind
    source_label: str | None
    source_path: str | None
    #: The roll's name once it is known.
    roll: str | None
    started_at: datetime
    updated_at: datetime
    ended_at: datetime | None
    phase: Phase
    files_done: int | None
    files_total: int | None
    bytes_done: int | None
    bytes_total: int | None
    later_files: int
    later_bytes: int
    #: Measured over the last ``ETA_WINDOW``. ``None`` before ``RATE_MIN_SPAN`` and once ended.
    bytes_per_second: float | None
    files_per_second: float | None
    error: ProgressError | None

    @property
    def ended(self) -> bool:
        return self.phase in ENDED_PHASES

    def as_json(self) -> dict[str, Any]:
        """The record as JSON values. The file adds ``format`` to it."""
        return {
            "run_id": self.run_id,
            "kind": self.kind.value,
            "source_label": self.source_label,
            "source_path": self.source_path,
            "roll": self.roll,
            "started_at": self.started_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "ended_at": None if self.ended_at is None else self.ended_at.isoformat(),
            "phase": self.phase.value,
            "files_done": self.files_done,
            "files_total": self.files_total,
            "bytes_done": self.bytes_done,
            "bytes_total": self.bytes_total,
            "later_files": self.later_files,
            "later_bytes": self.later_bytes,
            "bytes_per_second": self.bytes_per_second,
            "files_per_second": self.files_per_second,
            "error": None if self.error is None else self.error.as_json(),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ProgressRecord:
        """A record from its JSON values. Raises ``KeyError``, ``TypeError`` or ``ValueError``."""
        error = data["error"]
        return cls(
            run_id=_text(data["run_id"]),
            kind=RunKind(data["kind"]),
            source_label=_optional_text(data["source_label"]),
            source_path=_optional_text(data["source_path"]),
            roll=_optional_text(data["roll"]),
            started_at=_time(data["started_at"]),
            updated_at=_time(data["updated_at"]),
            ended_at=None if data["ended_at"] is None else _time(data["ended_at"]),
            phase=Phase(data["phase"]),
            files_done=_count(data["files_done"]),
            files_total=_count(data["files_total"]),
            bytes_done=_count(data["bytes_done"]),
            bytes_total=_count(data["bytes_total"]),
            later_files=_whole(data["later_files"]),
            later_bytes=_whole(data["later_bytes"]),
            bytes_per_second=_rate(data["bytes_per_second"]),
            files_per_second=_rate(data["files_per_second"]),
            error=None
            if error is None
            else ProgressError(
                message=_text(error["message"]),
                hint=_optional_text(error["hint"]),
                phase=Phase(error["phase"]),
            ),
        )


def is_expired(record: ProgressRecord, now: datetime) -> bool:
    """Whether an ended record has been kept long enough to go."""
    return record.ended_at is not None and now - record.ended_at > KEPT_FOR


def is_stalled(record: ProgressRecord, now: datetime) -> bool:
    """Whether a run that has not ended has left its record unchanged too long."""
    return not record.ended and now - record.updated_at > STALLED_AFTER


def eta_seconds(record: ProgressRecord, now: datetime) -> int | None:
    """The whole seconds the run still needs, rounded up, or ``None`` when that is unknown.

    The run's kind says how the work left is timed (:data:`KIND_RULES`). It is
    counted down from the record's last write to ``now``.
    """
    if record.ended or is_stalled(record, now) or record.phase is Phase.SCANNING:
        return None
    seconds = KIND_RULES[record.kind].seconds_left(record)
    if seconds is None:
        return None
    seconds -= (now - record.updated_at).total_seconds()
    # Rounded first, so that 60 files at 0.05 seconds are 3 seconds and not 4.
    return max(0, math.ceil(round(seconds, 6)))


def ingest_seconds(record: ProgressRecord) -> float | None:
    """The seconds an ingest had left at its last write, over every phase still to come.

    The bytes still to check and every byte still to copy, at the measured
    rate, plus ``METADATA_SECONDS_PER_FILE`` for each file whose metadata is
    still to be read.
    """
    bytes_left = record.later_bytes
    if record.bytes_total is not None and record.bytes_done is not None:
        bytes_left += record.bytes_total - record.bytes_done
    files_left = record.later_files
    if record.phase is Phase.READING_METADATA and record.files_total is not None:
        files_left += record.files_total - (record.files_done or 0)
    reading = _time_for(bytes_left, record.bytes_per_second)
    return None if reading is None else reading + files_left * METADATA_SECONDS_PER_FILE


def counted_seconds(record: ProgressRecord) -> float | None:
    """The seconds left for a run that counts one thing in ``files_*``, at its measured rate."""
    if record.files_total is None or record.files_done is None:
        return None
    return _time_for(record.files_total - record.files_done, record.files_per_second)


def averaged_seconds(record: ProgressRecord) -> float | None:
    """The seconds left for a run whose files each take longer than the rate looks back.

    The rate over ``ETA_WINDOW`` holds one render, or two, or none, and would halve and
    double. The average since the start does not. Unknown until the first file is done.
    """
    if record.files_total is None or not record.files_done:
        return None
    took = (record.updated_at - record.started_at).total_seconds()
    return (record.files_total - record.files_done) * took / record.files_done


@dataclass(frozen=True, slots=True)
class KindRules:
    """What differs between run kinds. No field has a default: a new kind decides each."""

    #: The seconds the run had left at its last write, or ``None`` while that is unknown.
    seconds_left: Callable[[ProgressRecord], float | None]
    #: Whether the run reads a camera card, so whether "can the card come out" is about it.
    reads_card: bool


#: Every run kind's rules. A kind missing here has none to fall back on, and a test says so.
KIND_RULES: Mapping[RunKind, KindRules] = {
    RunKind.INGEST: KindRules(seconds_left=ingest_seconds, reads_card=True),
    RunKind.ANALYSIS: KindRules(seconds_left=counted_seconds, reads_card=False),
    RunKind.RENDER: KindRules(seconds_left=averaged_seconds, reads_card=False),
}


def _time_for(work: int, rate: float | None) -> float | None:
    """Seconds for ``work`` at ``rate``: none when there is no work, unknown without a rate."""
    if work <= 0:
        return 0.0
    if not rate or rate <= 0:
        return None
    return work / rate


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError(f"expected text, got {value!r}")
    return value


def _optional_text(value: Any) -> str | None:
    return None if value is None else _text(value)


def _time(value: Any) -> datetime:
    moment = datetime.fromisoformat(_text(value))
    if moment.tzinfo is None:
        raise ValueError(f"a time without a zone: {value!r}")
    return moment


def _whole(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise TypeError(f"expected a count, got {value!r}")
    return value


def _count(value: Any) -> int | None:
    return None if value is None else _whole(value)


def _rate(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"expected a rate, got {value!r}")
    return float(value)
