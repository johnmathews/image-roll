"""``progress/reader.py``: the records the app shows, stalled and expired runs, and the card."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from image_roll.progress.reader import read_progress
from image_roll.progress.record import KEPT_FOR, Phase, RunKind
from image_roll.progress.writer import save_record
from tests.progress.support import START, a_record, at

ROLL = "2026-12-11_x100vi_01"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "progress"
    path.mkdir()
    return path


def finished_ingest(**changes: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "run_id": "ingest-1",
        "phase": Phase.FINISHED,
        "roll": ROLL,
        "updated_at": at(100),
        "ended_at": at(100),
        "later_files": 0,
        "later_bytes": 0,
    }
    fields.update(changes)
    return fields


def an_analysis(**changes: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "run_id": "analysis-1",
        "kind": RunKind.ANALYSIS,
        "source_label": None,
        "source_path": None,
        "phase": Phase.ANALYSING,
        "roll": ROLL,
        "started_at": at(102),
        "updated_at": at(102),
        "files_done": 0,
        "files_total": 40,
        "bytes_done": None,
        "bytes_total": None,
        "later_files": 0,
        "later_bytes": 0,
    }
    fields.update(changes)
    return fields


def test_no_folder_means_no_runs(tmp_path: Path) -> None:
    assert read_progress(tmp_path / "missing", START) == []


def test_a_running_ingest_is_read_with_its_eta(folder: Path) -> None:
    save_record(folder, a_record(bytes_done=40_000_000, bytes_per_second=10_000_000.0))

    [run] = read_progress(folder, at(2))

    assert run.record.phase is Phase.CHECKING
    assert run.stalled is False
    assert run.eta_seconds == 15
    assert run.card_removable is False


def test_runs_come_oldest_first(folder: Path) -> None:
    save_record(folder, a_record(run_id="b", started_at=at(5)))
    save_record(folder, a_record(run_id="a", started_at=at(1)))

    assert [run.record.run_id for run in read_progress(folder, at(10))] == ["a", "b"]


def test_a_running_record_unchanged_for_60_seconds_reads_as_stalled(folder: Path) -> None:
    save_record(folder, a_record(bytes_per_second=10_000_000.0))

    [fresh] = read_progress(folder, at(59))
    [stale] = read_progress(folder, at(61))

    assert (fresh.stalled, stale.stalled) == (False, True)
    assert stale.eta_seconds is None


def test_a_stalled_record_is_still_shown_later(folder: Path) -> None:
    save_record(folder, a_record())

    [run] = read_progress(folder, at(3 * 3600))

    assert run.stalled is True


@pytest.mark.parametrize("phase", [Phase.FINISHED, Phase.FAILED])
def test_an_ended_record_disappears_after_10_minutes(folder: Path, phase: Phase) -> None:
    path = save_record(folder, a_record(**finished_ingest(phase=phase)))
    ended = at(100)

    assert len(read_progress(folder, ended + KEPT_FOR)) == 1
    assert read_progress(folder, ended + KEPT_FOR + timedelta(seconds=1)) == []
    assert not path.exists()  # the reader removes it


def test_a_record_that_cannot_be_read_is_left_out(folder: Path) -> None:
    (folder / "broken.json").write_text("{not json", encoding="utf-8")
    (folder / "other.json").write_text('{"format": 1}', encoding="utf-8")
    save_record(folder, a_record())

    assert [run.record.run_id for run in read_progress(folder, at(1))] == [a_record().run_id]


def test_a_temporary_file_is_never_read(folder: Path) -> None:
    (folder / ".ingest-1.json.tmp").write_text("{", encoding="utf-8")

    assert read_progress(folder, START) == []


# --- can the card come out -----------------------------------------------------------------


def test_a_finished_ingest_alone_does_not_free_the_card(folder: Path) -> None:
    save_record(folder, a_record(**finished_ingest()))

    [run] = read_progress(folder, at(101))

    assert run.card_removable is False


def test_the_analysis_of_its_roll_frees_the_card(folder: Path) -> None:
    save_record(folder, a_record(**finished_ingest()))
    save_record(folder, a_record(**an_analysis()))

    ingest, analysis = read_progress(folder, at(103))

    assert ingest.card_removable is True
    assert analysis.card_removable is None


def test_an_analysis_started_after_the_ingest_ended_frees_the_card(folder: Path) -> None:
    # Nothing new on the card: no roll, and analyse --pending found nothing waiting.
    save_record(folder, a_record(**finished_ingest(roll=None)))
    save_record(
        folder,
        a_record(**an_analysis(roll=None, phase=Phase.FINISHED, ended_at=at(102), files_total=0)),
    )

    ingest, _ = read_progress(folder, at(103))

    assert ingest.card_removable is True


def test_an_analysis_that_started_before_the_ingest_ended_does_not(folder: Path) -> None:
    save_record(folder, a_record(**finished_ingest()))
    save_record(folder, a_record(**an_analysis(roll="2026-12-01_x100vi_01", started_at=at(50))))

    ingest, _ = read_progress(folder, at(103))

    assert ingest.record.kind is RunKind.INGEST
    assert ingest.card_removable is False


def test_a_running_ingest_never_frees_the_card(folder: Path) -> None:
    save_record(folder, a_record(roll=ROLL, phase=Phase.SAVING))
    save_record(folder, a_record(**an_analysis()))

    ingest, _ = read_progress(folder, at(103))

    assert ingest.card_removable is False


def test_a_failed_ingest_never_frees_the_card(folder: Path) -> None:
    save_record(folder, a_record(**finished_ingest(phase=Phase.FAILED, roll=None)))
    save_record(folder, a_record(**an_analysis(roll=None)))

    ingest, _ = read_progress(folder, at(103))

    assert ingest.card_removable is False


def test_the_json_the_api_serves(folder: Path) -> None:
    save_record(folder, a_record(bytes_done=40_000_000, bytes_per_second=10_000_000.0))

    [run] = read_progress(folder, START)
    data = run.as_json()

    assert data == {
        **a_record(bytes_done=40_000_000, bytes_per_second=10_000_000.0).as_json(),
        "stalled": False,
        "eta_seconds": 17,
        "card_removable": False,
        "card_unmounts": True,
    }
    assert "format" not in data
