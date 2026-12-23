"""Write a run's progress to its own JSON file, without ever getting in the run's way.

:class:`ProgressWriter` is what ``image-roll ingest``, ``analyse`` and ``render``
hand to the pipeline. :class:`Progress` has the same methods and does nothing:
it is what the pipeline uses when it is called without a writer, as the demo
and the tests call it.

Each write goes to a temporary file in the same folder, which is then renamed
over the record, so a reader never sees half a record. A run writes at most
once a second (``WRITE_INTERVAL``), and at once at every phase change and at
its end. A write that fails becomes one warning, and the writer then stops
writing: progress must never fail or slow down the run. ``docs/ingest.md`` §9.
"""

from __future__ import annotations

import json
import secrets
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from image_roll.errors import ImageRollError
from image_roll.progress.record import (
    ETA_WINDOW,
    FORMAT,
    KEPT_FOR,
    RATE_MIN_SPAN,
    WRITE_INTERVAL,
    Phase,
    ProgressError,
    ProgressRecord,
    RunKind,
    is_expired,
    is_stalled,
)

type Clock = Callable[[], datetime]

#: What a temporary file's name ends in. A reader never opens one.
TEMPORARY_SUFFIX = ".tmp"


def utc_now() -> datetime:
    return datetime.now(UTC)


def save_record(folder: Path, record: ProgressRecord) -> Path:
    """Write ``record`` to ``<folder>/<run id>.json`` in one rename. Raises ``OSError``."""
    path = folder / f"{record.run_id}.json"
    temporary = folder / f".{record.run_id}.json{TEMPORARY_SUFFIX}"
    text = json.dumps({"format": FORMAT, **record.as_json()}, ensure_ascii=False)
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)
    except BaseException:
        with suppress(OSError):
            temporary.unlink()
        raise
    return path


def prune(folder: Path, now: datetime) -> None:
    """Remove the records no one needs: ended over ``KEPT_FOR`` ago, or stalled.

    A file that cannot be read, and a temporary file, go once they are older
    than ``KEPT_FOR``. A stalled run that is still alive writes its record
    again at its next update. Nothing here raises.
    """
    with suppress(OSError):
        for path in folder.iterdir():
            with suppress(OSError):
                if path.name.endswith(".json") and not path.name.startswith("."):
                    try:
                        record = ProgressRecord.from_json(
                            json.loads(path.read_text(encoding="utf-8"))
                        )
                    except (ValueError, KeyError, TypeError):
                        if _older_than_kept(path, now):
                            path.unlink()
                        continue
                    if is_expired(record, now) or is_stalled(record, now):
                        path.unlink()
                elif path.name.endswith(TEMPORARY_SUFFIX) and _older_than_kept(path, now):
                    path.unlink()


def _older_than_kept(path: Path, now: datetime) -> bool:
    """Whether a file last changed more than ``KEPT_FOR`` before ``now``."""
    changed = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    return now - changed > KEPT_FOR


class Progress:
    """Reports nothing. The pipeline's default when it is given no writer."""

    @property
    def warning(self) -> str | None:
        """Why progress could not be written, once. ``None`` when it could."""
        return None

    def start(self, phase: Phase) -> None:
        """Begin the run in its first phase."""

    def phase(
        self,
        phase: Phase,
        *,
        files_total: int | None = None,
        bytes_total: int | None = None,
        later_files: int = 0,
        later_bytes: int = 0,
    ) -> None:
        """Enter a phase. A total left ``None`` is a figure the phase does not count."""

    def advance(self, nbytes: int = 0, *, files: int = 0) -> None:
        """Count bytes and files done in the current phase.

        It takes a chunk's size as its first argument, so it serves as the
        callback of :func:`image_roll.ingest.copy.hash_file` and of a copy.
        Called with nothing, it only shows that the run is alive.
        """

    def tick(self) -> None:
        """Show that the run is alive without counting anything."""

    def name_roll(self, name: str) -> None:
        """Record the roll's name once it is known."""

    def finish(self, *, files: int | None = None, nbytes: int | None = None) -> None:
        """End the run well, with the files and bytes it handled."""

    def fail(self, error: BaseException) -> None:
        """End the run with the error that stopped it."""


@dataclass(frozen=True, slots=True)
class _Sample:
    at: datetime
    #: Bytes and files done in every phase so far, so a rate carries on across phases.
    nbytes: int
    files: int


class ProgressWriter(Progress):
    """Writes one run's progress to ``<folder>/<run id>.json``.

    ``folder`` is ``Settings.progress_dir``, made at the first write. ``clock``
    gives the time: tests pass one they move by hand.
    """

    def __init__(
        self,
        folder: Path,
        kind: RunKind,
        *,
        source_path: Path | None = None,
        source_label: str | None = None,
        roll: str | None = None,
        clock: Clock = utc_now,
    ) -> None:
        self._folder = folder
        self._kind = kind
        self._source_path = None if source_path is None else str(source_path)
        self._source_label = source_label
        self._roll = roll
        self._clock = clock
        self._record: ProgressRecord | None = None
        self._warning: str | None = None
        self._last_write: datetime | None = None
        self._samples: deque[_Sample] = deque()
        #: Bytes and files of the phases already left behind.
        self._earlier_bytes = 0
        self._earlier_files = 0
        self._folder_made = False

    @property
    def warning(self) -> str | None:
        return self._warning

    @property
    def run_id(self) -> str | None:
        """The run's id, from :meth:`start` on."""
        return None if self._record is None else self._record.run_id

    def start(self, phase: Phase) -> None:
        if self._record is not None:
            return
        now = self._clock()
        prune(self._folder, now)
        run_id = f"{now:%Y%m%dT%H%M%SZ}-{self._kind.value}-{secrets.token_hex(3)}"
        self._record = ProgressRecord(
            run_id=run_id,
            kind=self._kind,
            source_label=self._source_label,
            source_path=self._source_path,
            roll=self._roll,
            started_at=now,
            updated_at=now,
            ended_at=None,
            phase=phase,
            files_done=None,
            files_total=None,
            bytes_done=None,
            bytes_total=None,
            later_files=0,
            later_bytes=0,
            bytes_per_second=None,
            files_per_second=None,
            error=None,
        )
        self._write(now)

    def phase(
        self,
        phase: Phase,
        *,
        files_total: int | None = None,
        bytes_total: int | None = None,
        later_files: int = 0,
        later_bytes: int = 0,
    ) -> None:
        record = self._running()
        if record is None:
            return
        self._earlier_bytes += record.bytes_done or 0
        self._earlier_files += record.files_done or 0
        self._record = replace(
            record,
            phase=phase,
            files_done=None if files_total is None else 0,
            files_total=files_total,
            bytes_done=None if bytes_total is None else 0,
            bytes_total=bytes_total,
            later_files=later_files,
            later_bytes=later_bytes,
        )
        self._write(self._clock())

    def advance(self, nbytes: int = 0, *, files: int = 0) -> None:
        record = self._running()
        if record is None:
            return
        if nbytes or files:
            self._record = replace(
                record,
                bytes_done=None if record.bytes_done is None else record.bytes_done + nbytes,
                files_done=None if record.files_done is None else record.files_done + files,
            )
        now = self._clock()
        if self._last_write is None or now - self._last_write >= WRITE_INTERVAL:
            self._write(now)

    def tick(self) -> None:
        self.advance()

    def name_roll(self, name: str) -> None:
        record = self._running()
        if record is not None:
            self._record = replace(record, roll=name)

    def finish(self, *, files: int | None = None, nbytes: int | None = None) -> None:
        record = self._running()
        if record is None:
            return
        now = self._clock()
        self._record = replace(
            record,
            phase=Phase.FINISHED,
            ended_at=now,
            files_done=files,
            files_total=files,
            bytes_done=nbytes,
            bytes_total=nbytes,
            later_files=0,
            later_bytes=0,
        )
        self._write(now)

    def fail(self, error: BaseException) -> None:
        record = self._running()
        if record is None:
            return
        now = self._clock()
        message, hint = _described(error)
        self._record = replace(
            record,
            phase=Phase.FAILED,
            ended_at=now,
            later_files=0,
            later_bytes=0,
            error=ProgressError(message, hint, record.phase),
        )
        self._write(now)

    def _running(self) -> ProgressRecord | None:
        """The record while the run has started and not ended."""
        if self._record is None or self._record.ended:
            return None
        return self._record

    def _write(self, now: datetime) -> None:
        if self._record is None or self._warning is not None:
            return
        self._last_write = now
        record = replace(self._record, updated_at=now)
        if record.ended:
            record = replace(record, bytes_per_second=None, files_per_second=None)
        else:
            record = self._with_rates(record, now)
        self._record = record
        try:
            if not self._folder_made:
                self._folder.mkdir(exist_ok=True)
                self._folder_made = True
            save_record(self._folder, record)
        except Exception as error:  # Progress must never stop the run it reports on.
            self._warning = (
                f"Couldn't write this run's progress to {self._folder}: "
                f"{_reason(error)}. The run goes on, and the app does not show its progress. "
                f"Check that this user may write to {self._folder}."
            )

    def _with_rates(self, record: ProgressRecord, now: datetime) -> ProgressRecord:
        """The record with its rates over the last ``ETA_WINDOW``, from a sample taken now."""
        sample = _Sample(
            now,
            self._earlier_bytes + (record.bytes_done or 0),
            self._earlier_files + (record.files_done or 0),
        )
        self._samples.append(sample)
        # Keep one sample at or before the window's start, so the rate spans the whole window.
        while len(self._samples) > 1 and self._samples[1].at <= now - ETA_WINDOW:
            self._samples.popleft()
        first = self._samples[0]
        span = (now - first.at).total_seconds()
        if now - first.at < RATE_MIN_SPAN:
            return replace(record, bytes_per_second=None, files_per_second=None)
        return replace(
            record,
            bytes_per_second=(sample.nbytes - first.nbytes) / span,
            files_per_second=(sample.files - first.files) / span,
        )


def _described(error: BaseException) -> tuple[str, str | None]:
    """What a person reads about the error that stopped a run."""
    if isinstance(error, ImageRollError):
        return error.message, error.hint
    if isinstance(error, KeyboardInterrupt):
        return "The run was interrupted before it finished.", "Run the command again."
    return (
        f"An unexpected error stopped it ({type(error).__name__}).",
        "The command's output has the details.",
    )


def _reason(error: Exception) -> str:
    if isinstance(error, OSError):
        return error.strerror or str(error)
    return str(error) or type(error).__name__
