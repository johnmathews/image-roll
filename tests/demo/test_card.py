"""``image-roll demo-card``: progress records of a made-up card for the app's band."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.demo import card
from image_roll.demo import cli as demo_cli
from image_roll.progress.reader import RunProgress, read_progress
from image_roll.progress.record import Phase, RunKind
from image_roll.progress.writer import save_record
from tests.demo import support

NOW = datetime(2026, 12, 13, 10, 0, 0, tzinfo=UTC)


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    demo_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def runs(folder: Path, now: datetime = NOW) -> list[RunProgress]:
    return read_progress(folder, now)


def only(found: list[RunProgress], kind: RunKind) -> RunProgress:
    (match,) = [run for run in found if run.record.kind is kind]
    return match


def test_the_demo_roll_name_is_the_name_demo_roll_gives(demo: Settings) -> None:
    assert support.demo_roll(demo).name == card.DEMO_ROLL


def test_copying_is_a_running_ingest_with_a_time_left_that_counts_the_copy(
    tmp_path: Path,
) -> None:
    card.write_state(tmp_path, "copying", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.record.phase is Phase.COPYING
    assert ingest.record.files_done == 81
    assert ingest.record.files_total == 1844
    assert ingest.record.bytes_done == 4_800_000_000
    assert ingest.record.bytes_total == 109_000_000_000
    assert ingest.record.bytes_per_second == 85_000_000
    assert ingest.stalled is False
    assert ingest.card_removable is False
    # 104.2 GB at 85 MB/s, plus 0.05 seconds for each of the 1,844 files: about 22 minutes.
    assert ingest.eta_seconds is not None
    assert 21 * 60 < ingest.eta_seconds < 23 * 60


def test_measuring_is_a_copy_with_no_speed_yet(tmp_path: Path) -> None:
    card.write_state(tmp_path, "measuring", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.record.phase is Phase.COPYING
    assert ingest.record.bytes_per_second is None
    assert ingest.eta_seconds is None


def test_checking_uses_the_phase_the_server_has_for_the_check(tmp_path: Path) -> None:
    card.write_state(tmp_path, "checking", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.record.phase.value in {"checking", "checksumming"}
    assert (ingest.record.files_done, ingest.record.files_total) == (46, 120)


def test_metadata_is_the_grouping_step(tmp_path: Path) -> None:
    card.write_state(tmp_path, "metadata", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.record.phase is Phase.READING_METADATA
    assert (ingest.record.files_done, ingest.record.files_total) == (1120, 1844)


def test_removable_joins_a_finished_ingest_to_its_running_analysis(tmp_path: Path) -> None:
    card.write_state(tmp_path, "removable", NOW)

    found = runs(tmp_path)
    ingest, analysis = only(found, RunKind.INGEST), only(found, RunKind.ANALYSIS)
    assert ingest.record.phase is Phase.FINISHED
    assert ingest.record.roll == analysis.record.roll == card.DEMO_ROLL
    assert ingest.card_removable is True
    assert analysis.record.phase is Phase.ANALYSING
    assert (analysis.record.files_done, analysis.record.files_total) == (412, 936)
    assert analysis.eta_seconds is not None
    assert 5 * 60 < analysis.eta_seconds < 7 * 60


def test_ready_is_a_finished_ingest_and_a_finished_analysis(tmp_path: Path) -> None:
    card.write_state(tmp_path, "ready", NOW)

    found = runs(tmp_path)
    assert only(found, RunKind.INGEST).card_removable is True
    assert only(found, RunKind.ANALYSIS).record.phase is Phase.FINISHED


def test_nothing_new_has_no_roll_and_frees_the_card(tmp_path: Path) -> None:
    card.write_state(tmp_path, "nothing-new", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.record.phase is Phase.FINISHED
    assert ingest.record.roll is None
    assert ingest.card_removable is True


def test_stalled_is_a_copy_unchanged_for_3_minutes(tmp_path: Path) -> None:
    card.write_state(tmp_path, "stalled", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.stalled is True
    assert ingest.eta_seconds is None
    assert NOW - ingest.record.updated_at == timedelta(minutes=3)


def test_failed_carries_the_message_the_hint_and_the_phase(tmp_path: Path) -> None:
    card.write_state(tmp_path, "failed", NOW)

    ingest = only(runs(tmp_path), RunKind.INGEST)
    assert ingest.record.phase is Phase.FAILED
    assert ingest.record.error is not None
    assert "Input/output error" in ingest.record.error.message
    assert ingest.record.error.hint is not None
    assert ingest.record.error.phase is Phase.COPYING
    assert ingest.card_removable is False


def test_analysis_failed_follows_a_finished_ingest(tmp_path: Path) -> None:
    card.write_state(tmp_path, "analysis-failed", NOW)

    found = runs(tmp_path)
    assert only(found, RunKind.INGEST).card_removable is True
    analysis = only(found, RunKind.ANALYSIS)
    assert analysis.record.phase is Phase.FAILED
    assert analysis.record.error is not None


def test_a_state_replaces_the_demos_earlier_records_and_leaves_others_alone(
    tmp_path: Path,
) -> None:
    card.write_state(tmp_path, "ready", NOW)
    other = save_record(tmp_path, replace(card.records("copying", NOW)[0], run_id="real-run"))

    card.write_state(tmp_path, "failed", NOW)

    names = sorted(path.name for path in tmp_path.glob("*.json"))
    assert other.name in names
    phases = {run.record.run_id: run.record.phase for run in runs(tmp_path)}
    assert phases.pop("real-run") is Phase.COPYING
    assert list(phases.values()) == [Phase.FAILED]


def test_clear_removes_the_demos_records(tmp_path: Path) -> None:
    card.write_state(tmp_path, "removable", NOW)

    card.write_state(tmp_path, "clear", NOW)

    assert list(tmp_path.glob("*.json")) == []


def test_live_plays_a_whole_card_copy_in_order(tmp_path: Path) -> None:
    clock = _Clock(NOW)
    seen: dict[str, list[str]] = {"ingest": [], "analysis": []}

    def watch(seconds: float) -> None:
        for run_ in runs(tmp_path, clock.now):
            steps = seen[run_.record.kind.value]
            if not steps or steps[-1] != run_.record.phase.value:
                steps.append(run_.record.phase.value)
        clock.now += timedelta(seconds=seconds)

    card.play_live(tmp_path, clock=lambda: clock.now, sleep=watch)

    assert seen["ingest"] == ["scanning", "copying", "reading_metadata", "saving", "finished"]
    # The last write lands after the last pause, so the analysis's end is read below.
    assert seen["analysis"] == ["analysing"]
    final = runs(tmp_path, clock.now)
    assert only(final, RunKind.INGEST).card_removable is True
    assert only(final, RunKind.ANALYSIS).record.phase is Phase.FINISHED
    # Played in about two minutes.
    assert timedelta(minutes=1) < clock.now - NOW < timedelta(minutes=3)


def test_live_never_reads_as_stalled_and_has_a_speed_while_it_copies(tmp_path: Path) -> None:
    clock = _Clock(NOW)
    speeds: list[float | None] = []

    def watch(seconds: float) -> None:
        for run_ in runs(tmp_path, clock.now):
            assert run_.stalled is False
            if run_.record.phase is Phase.COPYING:
                speeds.append(run_.record.bytes_per_second)
        clock.now += timedelta(seconds=seconds)

    card.play_live(tmp_path, clock=lambda: clock.now, sleep=watch)

    assert speeds[0] is None
    assert speeds[-1] == 85_000_000


def test_the_command_writes_a_state_once_into_the_datasets_progress_folder(
    empty: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["demo-card", "copying", "--once"], empty) == 0

    (path,) = empty.progress_dir.glob("*.json")
    assert json.loads(path.read_text(encoding="utf-8"))["phase"] == "copying"
    assert "copying" in capsys.readouterr().out


def test_the_command_holds_a_running_state_until_stopped(
    empty: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes: list[datetime] = []
    real_write = card.write_state

    def counting(folder: Path, state: str, now: datetime) -> None:
        writes.append(now)
        real_write(folder, state, now)
        if len(writes) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(card, "write_state", counting)
    monkeypatch.setattr("time.sleep", lambda _seconds: None)

    assert run(["demo-card", "copying"], empty) == 0

    assert len(writes) == 3


def test_the_command_refuses_an_unknown_state(empty: Settings) -> None:
    with pytest.raises(SystemExit):
        run(["demo-card", "dancing"], empty)


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now


def test_an_unknown_state_has_no_records() -> None:
    with pytest.raises(ValueError, match="no demo card state 'dancing'"):
        card.records("dancing", NOW)


def test_the_command_plays_the_live_copy_into_the_datasets_progress_folder(
    empty: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    played: list[Path] = []
    monkeypatch.setattr(card, "play_live", lambda folder: played.append(folder))

    assert run(["demo-card", "live"], empty) == 0

    assert played == [empty.progress_dir]
    assert "about two minutes" in capsys.readouterr().out
