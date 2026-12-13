"""Helpers for the progress tests: a clock a test moves by hand, and records to start from."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from image_roll.progress.record import Phase, ProgressRecord, RunKind

#: When every test's clock starts.
START = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


class FakeClock:
    """A clock that moves only when the test moves it. Never sleeps."""

    def __init__(self, start: datetime = START) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def at(seconds: float) -> datetime:
    """``START`` plus a number of seconds."""
    return START + timedelta(seconds=seconds)


def a_record(**changes: Any) -> ProgressRecord:
    """An ingest checking 10 files and 100 MB, with as much still to copy, as it is at ``START``."""
    record = ProgressRecord(
        run_id="20261213T100000Z-ingest-000001",
        kind=RunKind.INGEST,
        source_label="card-sdb1",
        source_path="/run/image-roll/card-sdb1",
        roll=None,
        started_at=START,
        updated_at=START,
        ended_at=None,
        phase=Phase.CHECKING,
        files_done=0,
        files_total=10,
        bytes_done=0,
        bytes_total=100_000_000,
        later_files=10,
        later_bytes=100_000_000,
        bytes_per_second=None,
        files_per_second=None,
        error=None,
    )
    return replace(record, **changes)


def only_record(folder: Path) -> dict[str, Any]:
    """The one progress file in ``folder``, parsed. Fails when there is not exactly one."""
    files = sorted(folder.glob("*.json"))
    assert len(files) == 1, f"expected one progress file in {folder}, found {files}"
    data: dict[str, Any] = json.loads(files[0].read_text(encoding="utf-8"))
    return data
