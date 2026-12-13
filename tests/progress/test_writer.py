"""``progress/writer.py``: one JSON file per run, atomic, throttled and never in the way."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from image_roll.errors import ImageRollError
from image_roll.progress.record import (
    KEPT_FOR,
    STALLED_AFTER,
    Phase,
    ProgressRecord,
    RunKind,
)
from image_roll.progress.writer import Progress, ProgressWriter, save_record
from tests.progress.support import START, FakeClock, a_record, at, only_record

MB = 1_000_000


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "catalogue" / "progress"


def an_ingest(folder: Path, clock: FakeClock) -> ProgressWriter:
    (folder.parent).mkdir(parents=True, exist_ok=True)
    return ProgressWriter(
        folder,
        RunKind.INGEST,
        source_path=Path("/run/image-roll/card-sdb1"),
        source_label="card-sdb1",
        clock=clock,
    )


def test_start_writes_one_file_named_for_the_run(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)

    writer.start(Phase.SCANNING)

    assert [path.name for path in folder.iterdir()] == [f"{writer.run_id}.json"]
    data = only_record(folder)
    assert data["format"] == 1
    assert data["run_id"] == writer.run_id
    assert data["kind"] == "ingest"
    assert data["source_label"] == "card-sdb1"
    assert data["source_path"] == "/run/image-roll/card-sdb1"
    assert data["phase"] == "scanning"
    assert data["started_at"] == data["updated_at"] == START.isoformat()
    assert data["ended_at"] is None
    assert data["files_total"] is None and data["bytes_total"] is None
    assert (writer.run_id or "").startswith("20261213T100000Z-ingest-")


def test_each_write_replaces_the_file_whole_through_a_rename(
    folder: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    before = only_record(folder)
    assert writer.warning is None

    def refuse(self: Path, target: str | os.PathLike[str]) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", refuse)
    clock.advance(2)
    writer.phase(Phase.CHECKSUMMING, files_total=10, bytes_total=100 * MB)

    # The record on disk is the last whole one, never a half-written new one.
    assert writer.warning is not None
    assert only_record(folder) == before
    assert [path.name for path in folder.iterdir()] == [f"{writer.run_id}.json"]


def test_writes_are_at_most_one_a_second(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.CHECKSUMMING, files_total=10, bytes_total=100 * MB)

    for _ in range(9):
        clock.advance(0.1)
        writer.advance(MB)
    assert only_record(folder)["bytes_done"] == 0

    clock.advance(0.1)
    writer.advance(MB)
    assert only_record(folder)["bytes_done"] == 10 * MB
    assert only_record(folder)["updated_at"] == at(1).isoformat()


def test_a_phase_change_is_written_at_once(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)

    clock.advance(0.01)
    writer.phase(Phase.CHECKSUMMING, files_total=3, bytes_total=30, later_files=3, later_bytes=30)

    data = only_record(folder)
    assert data["phase"] == "checksumming"
    assert (data["files_done"], data["files_total"]) == (0, 3)
    assert (data["bytes_done"], data["bytes_total"]) == (0, 30)
    assert (data["later_files"], data["later_bytes"]) == (3, 30)


def test_the_phases_are_written_in_the_order_they_come(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    seen: list[str] = []
    writer.start(Phase.SCANNING)
    seen.append(only_record(folder)["phase"])
    for phase in (Phase.CHECKSUMMING, Phase.COPYING, Phase.READING_METADATA, Phase.SAVING):
        writer.phase(phase, files_total=1)
        seen.append(only_record(folder)["phase"])
    writer.finish(files=1, nbytes=5)
    seen.append(only_record(folder)["phase"])

    assert seen == [
        "scanning",
        "checksumming",
        "copying",
        "reading_metadata",
        "saving",
        "finished",
    ]


def test_a_phase_that_counts_no_bytes_says_so_with_null(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)

    writer.phase(Phase.READING_METADATA, files_total=7)

    data = only_record(folder)
    assert (data["files_done"], data["files_total"]) == (0, 7)
    assert (data["bytes_done"], data["bytes_total"]) == (None, None)


def test_a_file_done_is_counted(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.CHECKSUMMING, files_total=2, bytes_total=20)

    clock.advance(1)
    writer.advance(10, files=1)

    data = only_record(folder)
    assert (data["files_done"], data["bytes_done"]) == (1, 10)


def test_a_tick_refreshes_the_record_without_counting(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.COPYING, files_total=1, bytes_total=10)

    clock.advance(5)
    writer.tick()

    data = only_record(folder)
    assert data["updated_at"] == at(5).isoformat()
    assert data["bytes_done"] == 0


def test_finish_records_the_end_and_the_final_counts(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.SAVING)
    writer.name_roll("2026-12-11_x100vi_01")

    clock.advance(3)
    writer.finish(files=4, nbytes=400)

    data = only_record(folder)
    assert data["phase"] == "finished"
    assert data["roll"] == "2026-12-11_x100vi_01"
    assert data["ended_at"] == at(3).isoformat()
    assert (data["files_done"], data["files_total"]) == (4, 4)
    assert (data["bytes_done"], data["bytes_total"]) == (400, 400)
    assert (data["later_files"], data["later_bytes"]) == (0, 0)
    assert data["bytes_per_second"] is None
    assert data["error"] is None


def test_nothing_is_written_after_the_end(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.finish(files=0, nbytes=0)
    ended = only_record(folder)

    clock.advance(5)
    writer.advance(10, files=1)
    writer.phase(Phase.COPYING, files_total=1)
    writer.fail(RuntimeError("late"))
    writer.name_roll("late")
    writer.finish(files=9, nbytes=9)
    writer.start(Phase.SCANNING)

    assert only_record(folder) == ended


# --- failures ------------------------------------------------------------------------------


def test_a_failure_records_the_errors_message_hint_and_phase(
    folder: Path, clock: FakeClock
) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.COPYING, files_total=2, bytes_total=20)
    clock.advance(1)
    writer.advance(10, files=1)

    clock.advance(1)
    writer.fail(ImageRollError("Couldn't write x: disk full.", hint="Free some space."))

    data = only_record(folder)
    assert data["phase"] == "failed"
    assert data["ended_at"] == at(2).isoformat()
    assert data["error"] == {
        "message": "Couldn't write x: disk full.",
        "hint": "Free some space.",
        "phase": "copying",
    }
    assert (data["files_done"], data["bytes_done"]) == (1, 10)


def test_an_unexpected_failure_is_named_by_its_type(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)

    writer.fail(ZeroDivisionError("boom"))

    error = only_record(folder)["error"]
    assert error["message"] == "An unexpected error stopped it (ZeroDivisionError)."
    assert error["hint"] == "The command's output has the details."
    assert error["phase"] == "scanning"


def test_an_interrupted_run_says_so(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)

    writer.fail(KeyboardInterrupt())

    error = only_record(folder)["error"]
    assert error["message"] == "The run was interrupted before it finished."
    assert error["hint"] == "Run the command again."


# --- the rate ------------------------------------------------------------------------------


def test_the_rate_is_null_for_the_first_seconds(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.CHECKSUMMING, files_total=1, bytes_total=1000 * MB)

    for _ in range(2):
        clock.advance(1)
        writer.advance(10 * MB)

    assert only_record(folder)["bytes_per_second"] is None
    clock.advance(1)
    writer.advance(10 * MB)
    assert only_record(folder)["bytes_per_second"] == 10 * MB


def test_the_rate_is_measured_over_the_last_30_seconds(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.CHECKSUMMING, files_total=1, bytes_total=10_000 * MB)
    for _ in range(40):
        clock.advance(1)
        writer.advance(10 * MB)
    assert only_record(folder)["bytes_per_second"] == 10 * MB

    # The card speeds up. Half a window later the rate is between the two.
    for _ in range(15):
        clock.advance(1)
        writer.advance(40 * MB)
    assert only_record(folder)["bytes_per_second"] == 25 * MB

    # A whole window later only the new pace counts.
    for _ in range(15):
        clock.advance(1)
        writer.advance(40 * MB)
    assert only_record(folder)["bytes_per_second"] == 40 * MB


def test_the_rate_carries_on_from_the_checksums_into_the_copy(
    folder: Path, clock: FakeClock
) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    writer.phase(Phase.CHECKSUMMING, files_total=1, bytes_total=100 * MB)
    for _ in range(10):
        clock.advance(1)
        writer.advance(10 * MB, files=0)

    writer.phase(Phase.COPYING, files_total=1, bytes_total=100 * MB)
    clock.advance(1)
    writer.advance(10 * MB)

    data = only_record(folder)
    assert data["bytes_done"] == 10 * MB
    assert data["bytes_per_second"] == 10 * MB


def test_the_shot_rate_of_an_analysis(folder: Path, clock: FakeClock) -> None:
    folder.parent.mkdir(parents=True)
    writer = ProgressWriter(folder, RunKind.ANALYSIS, roll="2026-12-11_x100vi_01", clock=clock)
    writer.start(Phase.ANALYSING)
    writer.phase(Phase.ANALYSING, files_total=100)
    for _ in range(10):
        clock.advance(0.5)
        writer.advance(files=1)

    data = only_record(folder)
    assert data["kind"] == "analysis"
    assert data["roll"] == "2026-12-11_x100vi_01"
    assert data["files_done"] == 10
    assert data["files_per_second"] == 2.0


# --- a folder that cannot be written -------------------------------------------------------


def test_a_folder_that_cannot_be_written_gives_one_warning_and_no_error(
    tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "progress"
    folder.write_text("a file where the folder should be")
    writer = ProgressWriter(folder, RunKind.INGEST, clock=clock)
    attempts: list[Path] = []
    real_mkdir = Path.mkdir

    def counting_mkdir(self: Path, *args: object, **kwargs: object) -> None:
        attempts.append(self)
        real_mkdir(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "mkdir", counting_mkdir)

    writer.start(Phase.SCANNING)
    writer.phase(Phase.CHECKSUMMING, files_total=1, bytes_total=10)
    for _ in range(5):
        clock.advance(2)
        writer.advance(1)
    writer.finish(files=1, nbytes=10)

    assert writer.warning is not None
    assert writer.warning.startswith(f"Couldn't write this run's progress to {folder}:")
    assert "The run goes on" in writer.warning
    assert len(attempts) == 1  # it stops trying after the first failure
    assert folder.read_text() == "a file where the folder should be"


def test_any_error_while_writing_becomes_the_warning(
    folder: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(folder: Path, record: ProgressRecord) -> Path:
        raise RuntimeError("the encoder broke")

    monkeypatch.setattr("image_roll.progress.writer.save_record", broken)
    writer = an_ingest(folder, clock)

    writer.start(Phase.SCANNING)

    assert writer.warning is not None
    assert "the encoder broke" in writer.warning


def test_starting_twice_keeps_the_first_run(folder: Path, clock: FakeClock) -> None:
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)
    first = writer.run_id

    clock.advance(5)
    writer.start(Phase.SCANNING)

    assert writer.run_id == first
    assert only_record(folder)["started_at"] == START.isoformat()


def test_the_writer_that_reports_nothing_does_nothing() -> None:
    progress = Progress()

    progress.start(Phase.SCANNING)
    progress.phase(Phase.COPYING, files_total=1, bytes_total=1)
    progress.advance(1, files=1)
    progress.tick()
    progress.name_roll("x")
    progress.finish(files=1, nbytes=1)
    progress.fail(RuntimeError("x"))

    assert progress.warning is None


# --- clean-up ------------------------------------------------------------------------------


def test_a_start_removes_old_ended_and_stalled_records(folder: Path, clock: FakeClock) -> None:
    folder.mkdir(parents=True)
    clock.advance(3600)
    now = clock.now
    old_end = save_record(
        folder,
        a_record(run_id="old-end", phase=Phase.FINISHED, ended_at=now - KEPT_FOR, updated_at=now),
    )
    recent_end = save_record(
        folder,
        a_record(run_id="recent-end", phase=Phase.FAILED, ended_at=now, updated_at=now),
    )
    stalled = save_record(
        folder, a_record(run_id="stalled", updated_at=now - STALLED_AFTER - STALLED_AFTER)
    )
    running = save_record(folder, a_record(run_id="running", updated_at=now))
    (folder / "not-json.json").write_text("{")
    os.utime(folder / "not-json.json", (0, 0))
    (folder / "fresh-not-json.json").write_text("{")
    (folder / ".old.json.tmp").write_text("{")
    os.utime(folder / ".old.json.tmp", (0, 0))
    (folder / ".fresh.json.tmp").write_text("{")

    clock.advance(0.5)
    writer = an_ingest(folder, clock)
    writer.start(Phase.SCANNING)

    names = sorted(path.name for path in folder.iterdir())
    assert names == sorted(
        [
            recent_end.name,
            running.name,
            f"{writer.run_id}.json",
            "fresh-not-json.json",
            ".fresh.json.tmp",
        ]
    )
    assert not old_end.exists() and not stalled.exists()


def test_save_record_writes_what_the_reader_reads(folder: Path) -> None:
    folder.mkdir(parents=True)
    record = a_record(roll="2026-12-11_x100vi_01")

    path = save_record(folder, record)

    assert path == folder / f"{record.run_id}.json"
    data = only_record(folder)
    assert data.pop("format") == 1
    assert ProgressRecord.from_json(data) == record
