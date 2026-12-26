"""``GET /api/progress``: the ingests and analyses running now (``docs/api.md`` §4.11)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from image_roll.config import Settings
from image_roll.progress.record import Phase, ProgressError, RunKind
from image_roll.progress.writer import save_record
from image_roll.web.app import create_app
from tests.progress.support import a_record
from tests.web.support import BASE_URL, error_of

ROLL = "2026-12-11_x100vi_01"
MB = 1_000_000

#: Every key of one run in the answer.
RUN_KEYS = {
    "run_id",
    "kind",
    "source_label",
    "source_path",
    "roll",
    "started_at",
    "updated_at",
    "ended_at",
    "phase",
    "files_done",
    "files_total",
    "bytes_done",
    "bytes_total",
    "later_files",
    "later_bytes",
    "bytes_per_second",
    "files_per_second",
    "error",
    "stalled",
    "eta_seconds",
    "card_removable",
    "card_unmounts",
}


def checking(now: datetime) -> dict[str, object]:
    """100 MB to check, a third done at 10 MB/s, last written a moment ago."""
    return {
        "run_id": "ingest-1",
        "started_at": now - timedelta(seconds=4),
        "updated_at": now,
        "files_done": 3,
        "bytes_done": 30 * MB,
        "bytes_per_second": 10.0 * MB,
        "files_per_second": 1.0,
    }


def test_no_run_answers_an_empty_list(client: TestClient) -> None:
    response = client.get("/api/progress")

    assert response.status_code == 200
    assert response.json() == {"runs": []}


def test_a_running_ingest_with_an_eta_that_counts_the_check_and_the_copy(
    client: TestClient, dataset: Settings
) -> None:
    dataset.progress_dir.mkdir()
    now = datetime.now(UTC)
    save_record(dataset.progress_dir, a_record(**checking(now)))

    response = client.get("/api/progress")

    assert response.status_code == 200
    [run] = response.json()["runs"]
    assert set(run) == RUN_KEYS
    assert run["kind"] == "ingest"
    assert run["phase"] == "checking"
    assert run["stalled"] is False
    assert run["card_removable"] is False
    assert run["card_unmounts"] is True
    assert (run["files_done"], run["files_total"]) == (3, 10)
    assert (run["bytes_done"], run["bytes_total"]) == (30 * MB, 100 * MB)
    assert run["bytes_per_second"] == 10 * MB
    # 70 MB still to check and 100 MB to copy at 10 MB/s, and 10 files of metadata:
    # 17.5 seconds. The check alone would be 7.
    assert 15 <= run["eta_seconds"] <= 18
    assert run["source_path"] == "/run/image-roll/card-sdb1"


def test_the_card_is_removable_once_the_analysis_of_its_roll_appears(
    client: TestClient, dataset: Settings
) -> None:
    dataset.progress_dir.mkdir()
    now = datetime.now(UTC)
    ended = now - timedelta(seconds=2)
    ingest = a_record(
        run_id="ingest-1",
        started_at=now - timedelta(minutes=5),
        updated_at=ended,
        ended_at=ended,
        phase=Phase.FINISHED,
        roll=ROLL,
        later_files=0,
        later_bytes=0,
    )
    save_record(dataset.progress_dir, ingest)

    [before] = client.get("/api/progress").json()["runs"]
    assert (before["phase"], before["card_removable"], before["eta_seconds"]) == (
        "finished",
        False,
        None,
    )

    analysis = replace(
        ingest,
        run_id="analysis-1",
        kind=RunKind.ANALYSIS,
        source_label=None,
        source_path=None,
        started_at=now,
        updated_at=now,
        ended_at=None,
        phase=Phase.ANALYSING,
        files_done=0,
        files_total=40,
        bytes_done=None,
        bytes_total=None,
    )
    save_record(dataset.progress_dir, analysis)

    after, analysing = client.get("/api/progress").json()["runs"]
    assert after["run_id"] == "ingest-1"
    assert after["card_removable"] is True
    assert analysing["kind"] == "analysis"
    assert analysing["roll"] == ROLL
    assert analysing["card_removable"] is None


def test_a_failed_run_carries_its_message_hint_and_phase(
    client: TestClient, dataset: Settings
) -> None:
    dataset.progress_dir.mkdir()
    now = datetime.now(UTC)
    error = {"message": "Couldn't read DCIM/IMG_0001.RAF: I/O error.", "hint": "Reinsert it."}
    save_record(
        dataset.progress_dir,
        a_record(
            phase=Phase.FAILED,
            started_at=now,
            updated_at=now,
            ended_at=now,
            error=ProgressError(error["message"], hint=error["hint"], phase=Phase.COPYING),
        ),
    )

    [run] = client.get("/api/progress").json()["runs"]

    assert run["phase"] == "failed"
    assert run["error"] == {**error, "phase": "copying"}
    assert run["card_removable"] is False


def test_a_path_under_the_photos_root_is_made_relative(
    client: TestClient, dataset: Settings
) -> None:
    dataset.progress_dir.mkdir()
    now = datetime.now(UTC)
    leftover = dataset.incoming / "ingest-abc"
    save_record(
        dataset.progress_dir,
        a_record(source_path=str(leftover), started_at=now, updated_at=now),
    )

    [run] = client.get("/api/progress").json()["runs"]

    assert run["source_path"] == "00_inbox/.incoming/ingest-abc"


def test_progress_needs_a_login(dataset: Settings) -> None:
    with TestClient(create_app(dataset, static_dir=None), base_url=BASE_URL) as stranger:
        error = error_of(stranger.get("/api/progress"), 401, "login_required")

    assert "GET /api/progress" in error["message"]


def test_progress_needs_no_catalogue(client: TestClient, dataset: Settings) -> None:
    dataset.catalogue_db.unlink()

    response = client.get("/api/progress")

    assert response.status_code == 200
    assert response.json() == {"runs": []}
