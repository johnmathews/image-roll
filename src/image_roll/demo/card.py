"""Progress records of a made-up card, so the app's card copy band can be seen without a card.

Only a real ``image-roll ingest`` or ``image-roll analyse`` writes progress
(``docs/ingest.md`` §9). ``image-roll demo-card`` writes the same records with
the same writer, :func:`image_roll.progress.writer.save_record`, into the
dataset's progress folder: one state of a card copy, or a whole copy played in
about two minutes. ``docs/api.md`` §2.1.

Every record's run id starts with :data:`RUN_PREFIX`, and a new state removes
the demo's earlier records and no other.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from image_roll.progress.record import Phase, ProgressError, ProgressRecord, RunKind
from image_roll.progress.writer import save_record, utc_now

#: The name ``image-roll demo-roll`` gives its roll, so "Open roll" opens it.
DEMO_ROLL = "2026-12-11_demo_01"
#: What every demo run id starts with.
RUN_PREFIX = "demo-"
SOURCE_LABEL = "card-sdb1"
SOURCE_PATH = "/run/image-roll/card-sdb1"

#: A running state, written again each second until stopped.
RUNNING_STATES = ("checking", "copying", "measuring", "metadata", "removable")
#: A state written once.
ENDED_STATES = ("ready", "nothing-new", "stalled", "failed", "analysis-failed")
STATES = ("live", *RUNNING_STATES, *ENDED_STATES, "clear")

# The card of 2026-12-13: 1,844 files, 109 GB, 936 shots, read at about 85 MB/s.
_FILES = 1844
_BYTES = 109_000_000_000
_SHOTS = 936
_RATE = 85_000_000.0

#: The phase of the check for files an earlier roll may hold: ``checksumming`` until the card
#: is read once, ``checking`` after (W30). Whichever the server has.
_CHECK = next(phase for phase in Phase if phase.value in {"checking", "checksumming"})

_FAILURE = ProgressError(
    message=(
        f"Couldn't read {SOURCE_PATH}/DCIM/107_DEMO/DEMO4127.RAF: Input/output error. "
        "No roll was made and the catalogue is unchanged."
    ),
    hint=(
        "Check that the card or folder is still connected and that this user may read it, "
        "then run the ingest again. If the same file fails again, the card or the reader "
        "may be faulty."
    ),
    phase=Phase.COPYING,
)
_ANALYSIS_FAILURE = ProgressError(
    message=f"The previews of {DEMO_ROLL} couldn't be written: No space left on device.",
    hint=f"Free some space on the dataset, then run: image-roll analyse {DEMO_ROLL}",
    phase=Phase.ANALYSING,
)

type Clock = Callable[[], datetime]
type Sleep = Callable[[float], None]


def _record(kind: RunKind, now: datetime, started: timedelta, **fields: object) -> ProgressRecord:
    """A record of a demo run that started ``started`` before ``now`` and was written at ``now``."""
    base = ProgressRecord(
        run_id=f"{RUN_PREFIX}{kind.value}",
        kind=kind,
        source_label=SOURCE_LABEL if kind is RunKind.INGEST else None,
        source_path=SOURCE_PATH if kind is RunKind.INGEST else None,
        roll=None,
        started_at=now - started,
        updated_at=now,
        ended_at=None,
        phase=Phase.SCANNING,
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
    return replace(base, **fields)  # type: ignore[arg-type]


def _ingest_done(now: datetime, *, roll: str | None = DEMO_ROLL) -> ProgressRecord:
    """The ingest of the card, finished 2 minutes ago."""
    ended = now - timedelta(minutes=2)
    files, nbytes = (_FILES, _BYTES) if roll is not None else (0, 0)
    return _record(
        RunKind.INGEST,
        now,
        timedelta(minutes=25),
        roll=roll,
        updated_at=ended,
        ended_at=ended,
        phase=Phase.FINISHED,
        files_done=files,
        files_total=files,
        bytes_done=nbytes,
        bytes_total=nbytes,
    )


def records(state: str, now: datetime) -> list[ProgressRecord]:
    """The records of one state of the demo card, as written at ``now``."""
    ingest = RunKind.INGEST
    analysis = RunKind.ANALYSIS
    copy = {"phase": Phase.COPYING, "files_total": _FILES, "bytes_total": _BYTES}
    copy_later = {"later_files": _FILES}
    match state:
        case "checking":
            return [
                _record(
                    ingest,
                    now,
                    timedelta(seconds=40),
                    phase=_CHECK,
                    files_done=46,
                    files_total=120,
                    bytes_done=2_800_000_000,
                    bytes_total=7_400_000_000,
                    later_files=_FILES,
                    later_bytes=_BYTES,
                    bytes_per_second=_RATE,
                    files_per_second=1.2,
                )
            ]
        case "copying":
            return [
                _record(
                    ingest,
                    now,
                    timedelta(minutes=1),
                    **copy,
                    **copy_later,
                    files_done=81,
                    bytes_done=4_800_000_000,
                    bytes_per_second=_RATE,
                    files_per_second=1.4,
                )
            ]
        case "measuring":
            return [
                _record(
                    ingest,
                    now,
                    timedelta(seconds=2),
                    **copy,
                    **copy_later,
                    files_done=21,
                    bytes_done=1_300_000_000,
                )
            ]
        case "metadata":
            return [
                _record(
                    ingest,
                    now,
                    timedelta(minutes=22),
                    phase=Phase.READING_METADATA,
                    files_done=1120,
                    files_total=_FILES,
                    bytes_per_second=_RATE,
                    files_per_second=20.0,
                )
            ]
        case "removable" | "ready" | "analysis-failed":
            analysed = {
                "removable": {
                    "phase": Phase.ANALYSING,
                    "files_done": 412,
                    "files_per_second": 1.56,
                },
                "ready": {"phase": Phase.FINISHED, "files_done": _SHOTS, "ended_at": now},
                "analysis-failed": {
                    "phase": Phase.FAILED,
                    "files_done": 412,
                    "ended_at": now,
                    "error": _ANALYSIS_FAILURE,
                },
            }[state]
            return [
                _ingest_done(now),
                _record(
                    analysis,
                    now,
                    timedelta(minutes=1, seconds=50),
                    roll=DEMO_ROLL,
                    files_total=_SHOTS,
                    **analysed,
                ),
            ]
        case "nothing-new":
            return [
                _ingest_done(now, roll=None),
                _record(
                    analysis,
                    now,
                    timedelta(minutes=1, seconds=50),
                    phase=Phase.FINISHED,
                    ended_at=now - timedelta(minutes=1, seconds=50),
                ),
            ]
        case "stalled":
            stopped = now - timedelta(minutes=3)
            return [
                _record(
                    ingest,
                    now,
                    timedelta(minutes=18),
                    **copy,
                    **copy_later,
                    updated_at=stopped,
                    files_done=1203,
                    bytes_done=71_100_000_000,
                    bytes_per_second=84_000_000.0,
                    files_per_second=1.4,
                )
            ]
        case "failed":
            return [
                _record(
                    ingest,
                    now,
                    timedelta(minutes=9),
                    phase=Phase.FAILED,
                    ended_at=now,
                    files_done=640,
                    files_total=_FILES,
                    bytes_done=38_000_000_000,
                    bytes_total=_BYTES,
                    error=_FAILURE,
                )
            ]
        case "clear":
            return []
    raise ValueError(f"no demo card state {state!r}; the states are: {', '.join(STATES)}")


def clear(folder: Path) -> None:
    """Remove the records an earlier demo wrote. Nothing else is touched."""
    for path in folder.glob(f"{RUN_PREFIX}*.json"):
        with suppress(FileNotFoundError):
            path.unlink()


def write_state(folder: Path, state: str, now: datetime) -> None:
    """Replace the demo's records with those of ``state``. Raises ``OSError``."""
    found = records(state, now)
    folder.mkdir(parents=True, exist_ok=True)
    clear(folder)
    for record in found:
        save_record(folder, record)


def hold(folder: Path, state: str, *, clock: Clock = utc_now, sleep: Sleep | None = None) -> None:
    """Write a running state again every second, so it never reads as stalled. Until stopped."""
    pause = time.sleep if sleep is None else sleep
    while True:
        write_state(folder, state, clock())
        pause(1.0)


@dataclass(frozen=True, slots=True)
class _Step:
    phase: Phase
    seconds: int
    files: int | None = None
    nbytes: int | None = None


#: The live card: smaller than the real one, so the whole copy plays in about two minutes at
#: the real card's speed. Then the analysis of the real card's 936 shots.
_LIVE_BYTES = 5_100_000_000
_LIVE_INGEST = (
    _Step(Phase.SCANNING, 2),
    _Step(Phase.COPYING, 60, files=_FILES, nbytes=_LIVE_BYTES),
    _Step(Phase.READING_METADATA, 8, files=_FILES),
    _Step(Phase.SAVING, 2),
)
_LIVE_ANALYSIS_SECONDS = 30


def play_live(folder: Path, *, clock: Clock = utc_now, sleep: Sleep | None = None) -> None:
    """Play a whole card copy: the ingest's steps, then the analysis of its roll, then the end.

    One write a second, as the commands write. The speed appears after 3
    seconds of a step, as the real writer measures it.
    """
    pause = time.sleep if sleep is None else sleep
    folder.mkdir(parents=True, exist_ok=True)
    clear(folder)
    started = clock()
    ingest = _record(RunKind.INGEST, started, timedelta(0))
    save_record(folder, ingest)
    for index, step in enumerate(_LIVE_INGEST):
        later = _LIVE_INGEST[index + 1 :]
        for second in range(step.seconds):
            pause(1.0)
            now = clock()
            share = (second + 1) / step.seconds
            measured = second + 1 >= 3
            ingest = replace(
                ingest,
                updated_at=now,
                phase=step.phase,
                roll=DEMO_ROLL if step.phase is Phase.SAVING else None,
                files_total=step.files,
                files_done=None if step.files is None else round(step.files * share),
                bytes_total=step.nbytes,
                bytes_done=None if step.nbytes is None else round(step.nbytes * share),
                later_files=sum(s.files or 0 for s in later if s.phase is Phase.READING_METADATA),
                later_bytes=sum(s.nbytes or 0 for s in later),
                bytes_per_second=_RATE if measured and step.nbytes else None,
                files_per_second=(step.files / step.seconds) if measured and step.files else None,
            )
            save_record(folder, ingest)
    pause(1.0)
    now = clock()
    ingest = replace(
        ingest,
        updated_at=now,
        ended_at=now,
        phase=Phase.FINISHED,
        roll=DEMO_ROLL,
        files_done=_FILES,
        files_total=_FILES,
        bytes_done=_LIVE_BYTES,
        bytes_total=_LIVE_BYTES,
        later_files=0,
        later_bytes=0,
        bytes_per_second=None,
        files_per_second=None,
    )
    save_record(folder, ingest)
    # The card script unmounts the card here, then starts the analysis.
    pause(1.0)
    analysis = _record(
        RunKind.ANALYSIS, clock(), timedelta(0), roll=DEMO_ROLL, phase=Phase.ANALYSING
    )
    for second in range(_LIVE_ANALYSIS_SECONDS):
        pause(1.0)
        now = clock()
        analysis = replace(
            analysis,
            updated_at=now,
            files_total=_SHOTS,
            files_done=round(_SHOTS * (second + 1) / _LIVE_ANALYSIS_SECONDS),
            files_per_second=_SHOTS / _LIVE_ANALYSIS_SECONDS if second + 1 >= 3 else None,
        )
        save_record(folder, analysis)
    pause(1.0)
    now = clock()
    save_record(
        folder,
        replace(
            analysis,
            updated_at=now,
            ended_at=now,
            phase=Phase.FINISHED,
            files_done=_SHOTS,
            files_per_second=None,
        ),
    )
