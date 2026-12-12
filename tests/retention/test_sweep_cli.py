"""``image-roll sweep``: what it prints, how it exits and when it notifies."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import PurePosixPath

import pytest

import image_roll.cli
from image_roll.catalogue.models import REJECT_RETENTION, Stage
from image_roll.catalogue.store import Catalogue, ClockBehindError
from image_roll.config import ENV_CATALOGUE_DB, ENV_NTFY_URL, ENV_PHOTOS_ROOT, Settings
from image_roll.retention import cli as retention_cli
from image_roll.retention import sweep as sweep_module
from image_roll.upload.close import set_aside_file, set_aside_folder
from tests.ingest.support import FakeNtfy, closed_port_url
from tests.retention.conftest import (
    NOT_KEPT_PATHS,
    Clock,
    Guard,
    MakeRoll,
    set_aside_at,
    stages,
    whole_tree,
)

ROLL = "2026-12-01_test_01"


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    import argparse

    parser = argparse.ArgumentParser(prog="image-roll")
    retention_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def due_roll(catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock) -> object:
    """A closed roll whose two set-aside files may be deleted now."""
    built = closed_roll()
    clock.set(set_aside_at(catalogue, built) + REJECT_RETENTION)
    return built


def test_the_command_is_registered_with_image_roll() -> None:
    assert "image_roll.retention.cli" in image_roll.cli.COMMAND_MODULES
    parser = image_roll.cli.build_parser()

    assert parser.parse_args(["sweep", "--dry-run"]).dry_run is True
    assert parser.parse_args(["sweep"]).handler is retention_cli.run_sweep
    assert parser.parse_args(["remove-roll", "x", "--yes"]).yes is True


def test_sweep_says_what_it_deleted_kept_and_retired_and_exits_zero(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    due_roll: object,
    capsys: pytest.CaptureFixture[str],
    guard: Guard,
) -> None:
    later = closed_roll("2026-12-02_test_01")

    assert run(["sweep"], settings) == 0

    out = capsys.readouterr().out
    assert "Retention sweep at 2026-12-15" in out
    assert "Deleted from _rejected/" in out
    for path in NOT_KEPT_PATHS:
        assert f"  {ROLL}/{path}  (" in out
    assert f"Roll {ROLL}: 2 files (" in out
    assert f"Kept: 2 set-aside files of roll {later.name}, not due until 2026-12-29" in out
    assert f"Removed the empty folder {set_aside_folder(settings, ROLL)}." in out
    assert f"Retired roll {ROLL}" in out
    last = out.strip().splitlines()[-1]
    assert last.startswith("image-roll sweep: deleted 2 files (")
    assert last.endswith("from 1 roll, retired 1 roll.")
    assert guard.runs == 1


def test_a_dry_run_prints_the_same_list_and_changes_nothing(
    settings: Settings, due_roll: object, capsys: pytest.CaptureFixture[str], guard: Guard
) -> None:
    before = whole_tree(settings.photos_root)

    assert run(["sweep", "--dry-run"], settings) == 0

    dry = capsys.readouterr().out
    assert whole_tree(settings.photos_root) == before
    assert "Dry run of the retention sweep" in dry and "nothing is changed" in dry
    assert "Would delete from _rejected/" in dry and f"Would retire roll {ROLL}" in dry
    assert "image-roll sweep (dry run): would have deleted 2 files" in dry

    assert run(["sweep"], settings) == 0

    real = capsys.readouterr().out
    listed = [[line for line in out.splitlines() if line.startswith("  ")] for out in (dry, real)]
    assert listed[0] == listed[1]
    assert len(listed[0]) == 2
    assert guard.runs == 2 and guard.results[0].dry_run


def test_a_file_left_in_place_makes_the_exit_code_non_zero_and_says_why(
    settings: Settings,
    catalogue: Catalogue,
    due_roll: object,
    capsys: pytest.CaptureFixture[str],
) -> None:
    video = set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[0]))
    video.chmod(0o644)
    video.write_bytes(bytes(reversed(video.read_bytes())))

    assert run(["sweep"], settings) == 1

    out = capsys.readouterr().out
    assert "Left in place, although the 14 days are up:" in out
    assert f"  {ROLL}/{NOT_KEPT_PATHS[0]}: Its checksum" in out
    assert "Needs a look: 1 file that was due was left in place" in out
    assert video.exists()


def test_a_run_with_nothing_to_do_says_so_and_exits_zero(
    settings: Settings, catalogue: Catalogue, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["sweep"], settings) == 0

    out = capsys.readouterr().out
    assert "No file was due for deletion." in out
    assert out.strip().endswith("image-roll sweep: deleted nothing.")


@pytest.fixture
def through_main(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    for name in (ENV_CATALOGUE_DB, ENV_NTFY_URL):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("argv", [["sweep"], ["sweep", "--dry-run"]])
def test_a_clock_behind_the_catalogue_exits_non_zero_with_the_message_and_a_hint(
    settings: Settings,
    catalogue: Catalogue,
    due_roll: object,
    clock: Clock,
    through_main: None,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    """Acceptance criterion 5."""
    clock.set(clock.now - timedelta(days=60))
    before = whole_tree(settings.photos_root)

    assert image_roll.cli.main(argv) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error: Couldn't run the retention sweep: the clock reads 2026-10-" in captured.err
    assert "earlier than the newest time in the catalogue's event log" in captured.err
    assert "timedatectl" in captured.err
    assert whole_tree(settings.photos_root) == before


def test_a_dataset_with_no_catalogue_is_refused_and_none_is_made(
    settings: Settings, through_main: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """A dataset that is not mounted: opening the catalogue would make an empty one."""
    assert not settings.catalogue_db.exists()

    for argv in (["sweep"], ["sweep", "--dry-run"], ["remove-roll", ROLL, "--yes"]):
        assert image_roll.cli.main(argv) == 1
        err = capsys.readouterr().err
        assert f"there is no catalogue at {settings.catalogue_db}" in err
        assert "mounted" in err
    assert not settings.catalogue_db.exists()


# --- the notification ----------------------------------------------------------------------


def test_a_run_that_deleted_something_sends_its_summary(
    settings: Settings, due_roll: object, ntfy: FakeNtfy, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["sweep"], replace(settings, ntfy_url=ntfy.url)) == 0

    [request] = ntfy.requests
    body = request.body.decode("utf-8")
    assert request.path == "/secret-topic"
    assert body == capsys.readouterr().out.strip().splitlines()[-1]
    assert body.startswith("image-roll sweep: deleted 2 files (")


def test_a_run_that_did_nothing_sends_nothing(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, ntfy: FakeNtfy
) -> None:
    closed_roll()  # closed a moment ago: kept, not due

    assert run(["sweep"], replace(settings, ntfy_url=ntfy.url)) == 0

    assert ntfy.requests == []


def test_a_dry_run_sends_nothing(settings: Settings, due_roll: object, ntfy: FakeNtfy) -> None:
    assert run(["sweep", "--dry-run"], replace(settings, ntfy_url=ntfy.url)) == 0

    assert ntfy.requests == []


def test_a_run_that_left_a_file_sends_what_needs_a_look(
    settings: Settings, catalogue: Catalogue, due_roll: object, ntfy: FakeNtfy
) -> None:
    for path in NOT_KEPT_PATHS:
        target = set_aside_file(settings, ROLL, PurePosixPath(path))
        target.chmod(0o644)
        target.write_bytes(b"changed")

    assert run(["sweep"], replace(settings, ntfy_url=ntfy.url)) == 1

    [request] = ntfy.requests
    body = request.body.decode("utf-8")
    assert "deleted nothing" in body
    assert "Needs a look: 2 files that were due were left in place" in body
    assert f"{ROLL}/{NOT_KEPT_PATHS[0]}" in body
    assert set(stages(catalogue, due_roll).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}  # type: ignore[arg-type]


def test_a_sweep_that_cannot_start_sends_the_reason(
    settings: Settings, due_roll: object, clock: Clock, ntfy: FakeNtfy
) -> None:
    clock.set(clock.now - timedelta(days=60))

    with pytest.raises(ClockBehindError):
        run(["sweep"], replace(settings, ntfy_url=ntfy.url))

    [request] = ntfy.requests
    body = request.body.decode("utf-8")
    assert body.startswith("image-roll sweep failed. Couldn't run the retention sweep: the clock")


def test_a_notification_that_cannot_be_sent_is_a_warning_and_changes_nothing_else(
    settings: Settings,
    due_roll: object,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import urllib.request

    monkeypatch.setattr(urllib.request, "getproxies", dict)

    assert run(["sweep"], replace(settings, ntfy_url=closed_port_url())) == 0

    captured = capsys.readouterr()
    assert "warning: Couldn't send the notification to 127.0.0.1" in captured.err
    assert "secret-topic" not in captured.err + captured.out
    assert "Retired roll" in captured.out


def test_an_unexpected_error_is_notified_without_its_details_and_still_raised(
    settings: Settings,
    due_roll: object,
    ntfy: FakeNtfy,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(sweep_module, "sweep", broken)

    with pytest.raises(RuntimeError):
        run(["sweep"], replace(settings, ntfy_url=ntfy.url))

    [request] = ntfy.requests
    body = request.body.decode("utf-8")
    assert body.startswith("image-roll sweep failed. An unexpected error stopped it (RuntimeError)")
    assert "secret detail" not in body and "journalctl -u image-roll-sweep" in body


def test_a_notification_names_five_left_files_and_counts_the_rest(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, ntfy: FakeNtfy
) -> None:
    from tests.promote.rolls import LIVE_PHOTO, OTHER, RAW_ONLY, RAW_RENDERED, VIDEO

    built = closed_roll(not_kept=(RAW_RENDERED, RAW_ONLY, LIVE_PHOTO, VIDEO, OTHER))
    clock.set(set_aside_at(catalogue, built) + REJECT_RETENTION)
    aside = [
        set_aside_file(settings, ROLL, record.rel_path)
        for record in catalogue.list_files(roll_id=built.roll.id)
        if record.stage is Stage.SET_ASIDE
    ]
    assert len(aside) > 5
    for path in aside:
        path.chmod(0o644)
        path.write_bytes(b"changed")

    assert run(["sweep"], replace(settings, ntfy_url=ntfy.url)) == 1

    body = ntfy.requests[0].body.decode("utf-8")
    assert body.count("\nLeft: ") == 5
    assert body.endswith(f"and {len(aside) - 5} more")
