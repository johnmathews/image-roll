"""``progress/record.py``: what a record holds, and the ETA worked out from it."""

from __future__ import annotations

from dataclasses import replace

import pytest

from image_roll.progress.record import (
    ETA_WINDOW,
    METADATA_SECONDS_PER_FILE,
    STALLED_AFTER,
    Phase,
    ProgressError,
    ProgressRecord,
    RunKind,
    eta_seconds,
    is_stalled,
)
from tests.progress.support import START, a_record, at


def test_a_record_survives_its_json_form() -> None:
    record = a_record(
        roll="2026-12-11_x100vi_01",
        bytes_per_second=85_000_000.0,
        files_per_second=1.5,
        error=ProgressError("Couldn't read x.", hint="Reinsert the card.", phase=Phase.COPYING),
        phase=Phase.FAILED,
        ended_at=at(30),
    )

    assert ProgressRecord.from_json(record.as_json()) == record


def test_a_record_with_a_field_missing_is_refused() -> None:
    data = a_record().as_json()
    del data["phase"]

    with pytest.raises(KeyError):
        ProgressRecord.from_json(data)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("run_id", 7),
        ("started_at", "2026-12-13T10:00:00"),
        ("files_done", -1),
        ("later_bytes", True),
        ("bytes_per_second", "fast"),
        ("phase", "resting"),
    ],
)
def test_a_record_with_a_wrong_value_is_refused(key: str, value: object) -> None:
    data = {**a_record().as_json(), key: value}

    with pytest.raises((TypeError, ValueError)):
        ProgressRecord.from_json(data)


def test_the_constants_are_the_plans_figures() -> None:
    assert ETA_WINDOW.total_seconds() == 30
    assert STALLED_AFTER.total_seconds() == 60
    assert METADATA_SECONDS_PER_FILE == 0.05


# --- the ETA -------------------------------------------------------------------------------


def test_the_eta_while_checking_counts_the_check_left_and_the_copy_to_come() -> None:
    # 60 MB still to check and 100 MB to copy at 10 MB/s, and 10 files of metadata.
    record = a_record(bytes_done=40_000_000, bytes_per_second=10_000_000.0)

    assert record.phase is Phase.CHECKING
    assert eta_seconds(record, START) == 17  # 16 s of reading, 0.5 s of metadata, rounded up


def test_a_record_from_before_the_single_read_still_reads() -> None:
    """An ingest from before ADR-0015 wrote ``checksumming`` for the read of the whole card."""
    data = {**a_record(bytes_done=40_000_000, bytes_per_second=10_000_000.0).as_json()}
    data["phase"] = "checksumming"

    record = ProgressRecord.from_json(data)

    assert record.phase is Phase.CHECKSUMMING
    assert eta_seconds(record, START) == 17


def test_the_eta_while_copying_counts_the_copy_left_and_the_metadata() -> None:
    record = a_record(
        phase=Phase.COPYING,
        files_total=4,
        bytes_done=25_000_000,
        bytes_total=50_000_000,
        later_files=4,
        later_bytes=0,
        bytes_per_second=5_000_000.0,
    )

    assert eta_seconds(record, START) == 6  # 5 s of copying and 0.2 s of metadata


def test_the_eta_counts_down_from_the_last_update() -> None:
    record = a_record(bytes_done=40_000_000, bytes_per_second=10_000_000.0)

    assert eta_seconds(record, at(10)) == 7


def test_the_eta_never_goes_below_zero() -> None:
    record = a_record(bytes_done=99_000_000, later_bytes=0, later_files=0, bytes_per_second=1e9)

    assert eta_seconds(record, at(50)) == 0


def test_the_eta_is_null_until_there_is_a_rate() -> None:
    assert eta_seconds(a_record(bytes_per_second=None), START) is None


def test_the_eta_is_null_while_nothing_moves() -> None:
    assert eta_seconds(a_record(bytes_per_second=0.0), START) is None


def test_the_eta_is_null_while_scanning() -> None:
    record = a_record(
        phase=Phase.SCANNING,
        files_done=None,
        files_total=None,
        bytes_done=None,
        bytes_total=None,
        later_files=0,
        later_bytes=0,
    )

    assert eta_seconds(record, START) is None


def test_the_eta_while_reading_metadata_needs_no_rate() -> None:
    record = a_record(
        phase=Phase.READING_METADATA,
        files_done=40,
        files_total=100,
        bytes_done=None,
        bytes_total=None,
        later_files=0,
        later_bytes=0,
    )

    assert eta_seconds(record, START) == 3  # 60 files at 0.05 s


def test_the_eta_while_saving_is_zero() -> None:
    record = a_record(
        phase=Phase.SAVING,
        files_done=None,
        files_total=None,
        bytes_done=None,
        bytes_total=None,
        later_files=0,
        later_bytes=0,
    )

    assert eta_seconds(record, START) == 0


def test_the_eta_of_an_analysis_counts_the_shots_left_at_their_rate() -> None:
    record = a_record(
        kind=RunKind.ANALYSIS,
        phase=Phase.ANALYSING,
        files_done=20,
        files_total=100,
        bytes_done=None,
        bytes_total=None,
        later_files=0,
        later_bytes=0,
        files_per_second=4.0,
    )

    assert eta_seconds(record, START) == 20


def test_an_analysis_has_no_eta_before_it_has_counted_its_shots() -> None:
    record = a_record(
        kind=RunKind.ANALYSIS,
        phase=Phase.ANALYSING,
        files_done=None,
        files_total=None,
        bytes_done=None,
        bytes_total=None,
        files_per_second=4.0,
    )

    assert eta_seconds(record, START) is None


@pytest.mark.parametrize("phase", [Phase.FINISHED, Phase.FAILED])
def test_an_ended_run_has_no_eta(phase: Phase) -> None:
    record = a_record(phase=phase, ended_at=START, bytes_per_second=10_000_000.0)

    assert eta_seconds(record, START) is None


def test_a_stalled_run_has_no_eta() -> None:
    record = a_record(bytes_per_second=10_000_000.0)

    assert eta_seconds(record, START + STALLED_AFTER + STALLED_AFTER) is None


# --- stalled -------------------------------------------------------------------------------


def test_a_running_record_is_stalled_once_it_has_not_changed_for_60_seconds() -> None:
    record = a_record()

    assert not is_stalled(record, at(60))
    assert is_stalled(record, at(60.5))


def test_an_ended_record_is_never_stalled() -> None:
    record = replace(a_record(), phase=Phase.FINISHED, ended_at=START)

    assert not is_stalled(record, at(3600))
