"""``image-roll upload``: one roll or every ready roll, what it prints and how it exits."""

from __future__ import annotations

import argparse
import builtins
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.catalogue.db import busy_error
from image_roll.catalogue.models import REJECT_RETENTION, Decision, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_IMMICH_API_KEY,
    ENV_IMMICH_GO,
    ENV_IMMICH_SERVER,
    ENV_PHOTOS_ROOT,
    Settings,
)
from image_roll.errors import ImageRollError
from image_roll.promote.promote import promote_roll
from image_roll.upload import cli as upload_cli
from image_roll.upload import close as close_module
from image_roll.upload import immich_go
from image_roll.upload.archive import ArchiveError, ArchiveResult
from image_roll.upload.close import CloseError, CloseResult
from image_roll.upload.immich_go import (
    FAILED_MARKER,
    MARKERS,
    READY_MARKER,
    UPLOADED_MARKER,
    UPLOADING_MARKER,
)
from tests.promote.rolls import BuiltRoll, build_roll, snapshot, stages, tree
from tests.upload.conftest import API_KEY, SERVER, FakeImmichGo, promoted_roll

ROLL = "2026-12-01_test_01"
A, B, C, D, E = (f"2026-12-0{day}_{letter}_01" for day, letter in enumerate("abcde", start=1))


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    upload_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def through_main(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``image_roll.cli.main`` see the upload command and this test's settings.

    The lead lists the module in ``COMMAND_MODULES``; this is what happens once it is there.
    """
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.upload.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    monkeypatch.setenv(ENV_IMMICH_GO, settings.immich_go)
    monkeypatch.setenv(ENV_IMMICH_SERVER, SERVER)
    monkeypatch.setenv(ENV_IMMICH_API_KEY, API_KEY)


# --- one roll ------------------------------------------------------------------------------


def test_upload_of_one_roll_says_where_it_went(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["upload", ROLL], settings) == 0

    captured = capsys.readouterr()
    assert ROLL in captured.out
    assert str(settings.library) in captured.out
    assert captured.err == ""
    assert "Immich read 100%" not in captured.out  # immich-go's progress lines are not echoed
    assert API_KEY not in captured.out
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_upload_twice_is_a_no_op_that_says_so_and_exits_0(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["upload", ROLL], settings) == 0
    done = snapshot(settings.done)
    events = len(catalogue.events())
    capsys.readouterr()

    assert run(["upload", ROLL], settings) == 0

    out = capsys.readouterr().out
    assert "already uploaded" in out
    assert "Nothing was changed" in out
    assert len(fake.calls) == 1
    assert snapshot(settings.done) == done
    assert len(catalogue.events()) == events


@pytest.mark.usefixtures("through_main")
def test_a_failed_upload_exits_non_zero_and_shows_immich_gos_stderr(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake.behave(exit_code=3, stderr="can't reach the server {key}: connection refused\n")

    assert image_roll.cli.main(["upload", ROLL]) == 1

    captured = capsys.readouterr()
    assert captured.err.startswith("error: ")
    assert "exited with code 3" in captured.err
    assert "can't reach the server ***: connection refused" in captured.err
    assert f"image-roll upload {ROLL} --retry" in captured.err
    assert str(settings.outbox / ROLL / FAILED_MARKER) in captured.err
    assert "Traceback" not in captured.err
    assert API_KEY not in captured.err + captured.out
    assert (settings.outbox / ROLL / FAILED_MARKER).is_file()
    assert not (settings.outbox / ROLL / READY_MARKER).exists()
    assert Stage.UPLOADED not in stages(catalogue, ready).values()


@pytest.mark.usefixtures("through_main")
def test_an_error_entry_in_the_log_exits_non_zero_too(
    settings: Settings,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake.behave(exit_code=0, log="error", stderr="a note on stderr\n")

    assert image_roll.cli.main(["upload", ROLL]) == 1

    err = capsys.readouterr().err
    assert "Can't create stack" in err
    assert "a note on stderr" in err
    assert (settings.outbox / ROLL / FAILED_MARKER).is_file()


@pytest.mark.usefixtures("through_main")
def test_a_failed_roll_is_skipped_with_a_message_and_retry_uploads_it(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake.behave(exit_code=3, stderr="connection refused\n")
    assert image_roll.cli.main(["upload", ROLL]) == 1
    fake.behave()
    capsys.readouterr()

    assert image_roll.cli.main(["upload", ROLL]) == 1

    err = capsys.readouterr().err
    assert "Skipped" in err
    assert "exited with code 3" in err
    assert f"image-roll upload {ROLL} --retry" in err
    assert len(fake.calls) == 1

    assert image_roll.cli.main(["upload", ROLL, "--retry"]) == 0

    assert len(fake.calls) == 2
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert ROLL in capsys.readouterr().out


@pytest.mark.usefixtures("through_main")
def test_a_missing_immich_go_is_an_error_message_without_a_traceback(
    settings: Settings,
    ready: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(ENV_IMMICH_GO, str(settings.photos_root / "no-such-immich-go"))

    assert image_roll.cli.main(["upload", ROLL]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "no-such-immich-go" in err
    assert ENV_IMMICH_GO in err
    assert "Traceback" not in err


@pytest.mark.usefixtures("through_main")
def test_missing_immich_settings_are_an_error_that_names_the_variables(
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(ENV_IMMICH_SERVER)
    monkeypatch.delenv(ENV_IMMICH_API_KEY)

    assert image_roll.cli.main(["upload", ROLL]) == 1

    err = capsys.readouterr().err
    assert ENV_IMMICH_SERVER in err
    assert ENV_IMMICH_API_KEY in err
    assert fake.calls == []


def test_a_dry_run_says_nothing_was_changed(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["upload", ROLL, "--dry-run"], settings) == 0

    assert "Nothing was changed" in capsys.readouterr().out
    assert "--dry-run" in fake.calls[0]["argv"]
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED


# --- which rolls ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "problem"),
    [
        (["upload"], "roll name or --all-ready"),
        (["upload", ROLL, "--all-ready"], "not both"),
        (["upload", "--all-ready", "--retry"], "--retry"),
    ],
)
def test_upload_needs_one_roll_or_all_ready(
    settings: Settings, ready: BuiltRoll, fake: FakeImmichGo, argv: list[str], problem: str
) -> None:
    with pytest.raises(ImageRollError) as caught:
        run(argv, settings)

    assert problem in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll upload" in caught.value.hint
    assert fake.calls == []
    assert (settings.outbox / ROLL / READY_MARKER).is_file()


# --- every ready roll ----------------------------------------------------------------------


def test_all_ready_uploads_every_ready_roll_in_name_order_and_one_failure_does_not_stop_it(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in (C, A, E, B, D):
        promoted_roll(settings, catalogue, name)
    fake.behave(roll=B, exit_code=5, stderr="B could not be uploaded\n")
    (settings.outbox / D / READY_MARKER).unlink()
    (settings.outbox / D / FAILED_MARKER).write_text("Reason: the server was down.\n")
    (settings.outbox / E / READY_MARKER).rename(settings.outbox / E / UPLOADING_MARKER)
    (settings.outbox / ".hidden").mkdir()
    (settings.outbox / ".hidden" / READY_MARKER).write_text("")

    assert run(["upload", "--all-ready"], settings) == 1

    assert [call["argv"][-1] for call in fake.calls] == [
        str(settings.outbox / name) for name in (A, B, C)
    ]
    for name in (A, C):
        assert catalogue.get_roll(name).state is RollState.CLOSED
        assert not (settings.outbox / name).exists()
        assert not (settings.done / name).exists()  # archived, so 30_done let it go
        assert len(tree(settings.library / name[:10].replace("-", "/"))) == 8
    assert catalogue.get_roll(B).state is RollState.APPROVED
    assert (settings.outbox / B / FAILED_MARKER).is_file()
    assert not (settings.outbox / B / READY_MARKER).exists()
    assert (settings.outbox / D / FAILED_MARKER).read_text() == "Reason: the server was down.\n"
    assert (settings.outbox / E / UPLOADING_MARKER).is_file()
    assert (settings.outbox / ".hidden" / READY_MARKER).is_file()
    captured = capsys.readouterr()
    out = captured.out.splitlines()
    assert len([line for line in out if line.startswith(f"Skipped {D}")]) == 1
    assert len([line for line in out if line.startswith(f"Skipped {E}")]) == 1
    assert "the server was down" in captured.out
    assert f"Uploaded roll '{A}'" in captured.out
    assert f"Uploaded roll '{C}'" in captured.out
    assert "B could not be uploaded" in captured.err
    assert f"image-roll upload {B} --retry" in captured.err
    assert "1 of 3" in captured.err
    assert API_KEY not in captured.out + captured.err


def test_all_ready_with_nothing_ready_says_so_and_exits_0(
    settings: Settings, fake: FakeImmichGo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["upload", "--all-ready"], settings) == 0

    assert "No roll is ready for upload" in capsys.readouterr().out
    assert fake.calls == []


def test_all_ready_twice_uploads_nothing_the_second_time(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["upload", "--all-ready"], settings) == 0
    capsys.readouterr()

    assert run(["upload", "--all-ready"], settings) == 0

    assert "No roll is ready for upload" in capsys.readouterr().out
    assert len(fake.calls) == 1


def test_all_ready_dry_run_leaves_every_roll_ready(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in (A, B):
        promoted_roll(settings, catalogue, name)
    before = snapshot(settings.outbox / A)

    assert run(["upload", "--all-ready", "--dry-run"], settings) == 0

    assert all("--dry-run" in call["argv"] for call in fake.calls)
    assert len(fake.calls) == 2
    assert snapshot(settings.outbox / A) == before
    assert (settings.outbox / B / READY_MARKER).is_file()
    assert capsys.readouterr().out.count("Nothing was changed") == 2


def test_all_ready_never_leaves_ready_behind_on_a_roll_it_could_not_upload(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A folder with READY that the catalogue does not know would restart the path unit for ever."""
    stray = settings.outbox / "2026-11-30_stray_01"
    stray.mkdir()
    (stray / READY_MARKER).write_text("")
    (stray / "photo.jpg").write_bytes(b"dropped here by hand")

    assert run(["upload", "--all-ready"], settings) == 1

    assert not (stray / READY_MARKER).exists()
    failed = (stray / FAILED_MARKER).read_text()
    assert "2026-11-30_stray_01" in failed
    assert "catalogue" in failed
    assert (stray / "photo.jpg").read_bytes() == b"dropped here by hand"
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED  # the real roll still went
    assert "2026-11-30_stray_01" in capsys.readouterr().err


# --- READY beside another marker, and uploads that finished without their record -------------


@pytest.mark.parametrize("stale", [FAILED_MARKER, UPLOADING_MARKER])
def test_all_ready_takes_ready_beside_a_stale_marker_as_due_and_never_exits_with_it_there(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
    stale: str,
) -> None:
    """The path unit starts a run for as long as a READY exists: one left behind is a loop."""
    folder = settings.outbox / ROLL
    fake.behave(exit_code=3, stderr="boom\n")
    assert run(["upload", "--all-ready"], settings) == 1
    assert sorted(name for name in MARKERS if (folder / name).exists()) == [FAILED_MARKER]
    if stale == UPLOADING_MARKER:
        (folder / FAILED_MARKER).rename(folder / UPLOADING_MARKER)
    (folder / READY_MARKER).write_text("retry please\n")  # a person asks for another try

    assert run(["upload", "--all-ready"], settings) == 1  # the server is still down

    assert len(fake.calls) == 2  # the roll was due, so immich-go ran again
    assert sorted(name for name in MARKERS if (folder / name).exists()) == [FAILED_MARKER]
    capsys.readouterr()

    assert run(["upload", "--all-ready"], settings) == 0  # nothing is due any more

    assert len(fake.calls) == 2
    assert "No roll is ready for upload" in capsys.readouterr().out
    (folder / READY_MARKER).write_text("retry please\n")
    fake.behave()

    assert run(["upload", "--all-ready"], settings) == 0  # and with the server back it uploads

    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert not folder.exists()
    assert [name for name in MARKERS if (settings.done / ROLL / name).exists()] == []


@pytest.mark.parametrize("others", [(), (FAILED_MARKER,), (UPLOADING_MARKER,), (UPLOADED_MARKER,)])
@pytest.mark.parametrize("exit_code", [0, 4])
def test_no_all_ready_run_exits_with_a_ready_it_saw_unless_it_uploaded_the_roll(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    others: tuple[str, ...],
    exit_code: int,
) -> None:
    folder = settings.outbox / ROLL
    for name in others:
        (folder / name).write_text("left by an earlier run\n")
    fake.behave(exit_code=exit_code)

    run(["upload", "--all-ready"], settings)

    uploaded = catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert uploaded == (exit_code == 0 or UPLOADED_MARKER in others)
    assert uploaded != folder.exists()
    assert not (folder / READY_MARKER).exists()
    assert not (settings.done / ROLL / READY_MARKER).exists()


def test_all_ready_finishes_a_clean_upload_a_busy_catalogue_left_unrecorded(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def busy(self: Catalogue, shot_id: int, to: Stage, *, actor: str) -> None:
        raise busy_error(settings.catalogue_db)

    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "move_shot_files", busy)
        assert run(["upload", "--all-ready"], settings) == 1
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert (settings.done / ROLL / UPLOADED_MARKER).is_file()  # moved, and out of the outbox
    assert not (settings.outbox / ROLL).exists()
    assert "catalogue" in capsys.readouterr().err

    assert run(["upload", "--all-ready"], settings) == 0

    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}
    assert not (settings.done / ROLL).exists()
    assert not (settings.done / ROLL / UPLOADED_MARKER).exists()
    assert len(fake.calls) == 1  # immich-go did not run again
    out = capsys.readouterr().out
    assert f"Uploaded roll '{ROLL}'" in out
    assert "No roll is ready for upload" in out

    assert run(["upload", "--all-ready"], settings) == 0  # and nothing is left to finish
    assert f"Uploaded roll '{ROLL}'" not in capsys.readouterr().out


def test_all_ready_reports_an_upload_it_cannot_record_and_exits_non_zero(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stray = settings.done / "2026-11-30_stray_01"
    stray.mkdir()
    (stray / UPLOADED_MARKER).write_text("a folder the catalogue does not know\n")

    assert run(["upload", "--all-ready"], settings) == 1

    captured = capsys.readouterr()
    assert "2026-11-30_stray_01" in captured.err
    assert "1 of 1 uploads that finished earlier could not be recorded" in captured.err
    assert (stray / UPLOADED_MARKER).is_file()
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED  # the ready roll still went


def test_all_ready_dry_run_leaves_an_unrecorded_upload_alone_and_says_so(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / UPLOADED_MARKER)
    before = snapshot(settings.outbox)

    assert run(["upload", "--all-ready", "--dry-run"], settings) == 0

    assert f"Skipped {ROLL}" in capsys.readouterr().out
    assert snapshot(settings.outbox) == before
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert fake.calls == []


# --- a run that dies before or between rolls -----------------------------------------------
#
# The systemd path unit starts the upload service for as long as any READY exists. A run that
# dies without reaching a roll must take READY away from the rolls it was due to upload.


@pytest.fixture
def no_catalogue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, through_main: None) -> Path:
    """Point the command at a catalogue that cannot be opened: a folder where the file belongs."""
    blocked = tmp_path / "a-folder-where-the-catalogue-belongs"
    blocked.mkdir()
    monkeypatch.setenv(ENV_CATALOGUE_DB, str(blocked))
    return blocked


def test_a_catalogue_that_cannot_be_opened_marks_every_ready_roll_failed(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    no_catalogue: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in (A, B, C):
        promoted_roll(settings, catalogue, name)
    (settings.outbox / C / READY_MARKER).unlink()
    (settings.outbox / C / FAILED_MARKER).write_text("Reason: the server was down.\n")
    files_before = {name: sorted((settings.outbox / name / "DCIM").rglob("*")) for name in (A, B)}

    code = image_roll.cli.main(["upload", "--all-ready"])

    assert code == 1
    assert fake.calls == []
    for name in (A, B):
        folder = settings.outbox / name
        assert not (folder / READY_MARKER).exists()
        assert not (folder / UPLOADING_MARKER).exists()
        failed = (folder / FAILED_MARKER).read_text()
        assert "was not attempted" in failed
        assert str(no_catalogue) in failed  # what failed
        assert f"image-roll upload {name} --retry" in failed
        assert sorted((folder / "DCIM").rglob("*")) == files_before[name]
        assert catalogue.get_roll(name).state is RollState.APPROVED
    assert (settings.outbox / C / FAILED_MARKER).read_text() == "Reason: the server was down.\n"
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert captured.err.count("error: ") == 1
    assert str(no_catalogue) in captured.err
    assert f"Marked {FAILED_MARKER} without an upload attempt: {A}, {B}." in captured.err
    assert "--retry" in captured.err
    assert API_KEY not in captured.out + captured.err


def test_a_single_roll_whose_catalogue_cannot_be_opened_loses_ready_and_no_other_roll_does(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    no_catalogue: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in (A, B):
        promoted_roll(settings, catalogue, name)

    assert image_roll.cli.main(["upload", A]) == 1

    assert fake.calls == []
    assert not (settings.outbox / A / READY_MARKER).exists()
    assert f"image-roll upload {A} --retry" in (settings.outbox / A / FAILED_MARKER).read_text()
    assert (settings.outbox / B / READY_MARKER).is_file()  # not due in this run
    assert not (settings.outbox / B / FAILED_MARKER).exists()
    assert f"Marked {FAILED_MARKER} without an upload attempt: {A}." in capsys.readouterr().err


def test_a_failed_roll_keeps_its_own_reason_when_a_retry_cannot_open_the_catalogue(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo, no_catalogue: Path
) -> None:
    promoted_roll(settings, catalogue, A)
    (settings.outbox / A / READY_MARKER).unlink()
    (settings.outbox / A / FAILED_MARKER).write_text("Reason: the server was down.\n")

    assert image_roll.cli.main(["upload", A, "--retry"]) == 1

    assert (settings.outbox / A / FAILED_MARKER).read_text() == "Reason: the server was down.\n"
    assert fake.calls == []


@pytest.mark.parametrize(
    "argv", [["upload", "--all-ready", "--dry-run"], ["upload", A, "--dry-run"]]
)
def test_a_dry_run_that_cannot_open_the_catalogue_renames_nothing(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    no_catalogue: Path,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    for name in (A, B):
        promoted_roll(settings, catalogue, name)
    before = snapshot(settings.outbox)

    assert image_roll.cli.main(argv) == 1

    assert snapshot(settings.outbox) == before
    assert (settings.outbox / A / READY_MARKER).is_file()
    assert (settings.outbox / B / READY_MARKER).is_file()
    assert fake.calls == []
    captured = capsys.readouterr()
    assert str(no_catalogue) in captured.err
    assert "Marked" not in captured.err


def test_a_run_that_dies_between_rolls_marks_the_rolls_it_did_not_reach(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    through_main: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Its output closes after the first roll: an ``OSError`` outside any one roll's upload."""
    for name in (A, B, C):
        promoted_roll(settings, catalogue, name)
    told: list[tuple[object, ...]] = []

    def closed_after_one_line(*values: object, **options: object) -> None:
        if "file" not in options and not told:
            told.append(values)
            raise BrokenPipeError(32, "Broken pipe")
        builtins.print(*values, **options)  # type: ignore[call-overload]

    monkeypatch.setattr(upload_cli, "print", closed_after_one_line, raising=False)

    assert image_roll.cli.main(["upload", "--all-ready"]) == 1

    assert [Path(call["argv"][-1]).name for call in fake.calls] == [A]
    assert catalogue.get_roll(A).state is RollState.CLOSED  # the roll it reached is done
    assert len(tree(settings.library)) == 8  # and archived
    for name in (B, C):
        folder = settings.outbox / name
        assert sorted(p.name for p in folder.iterdir() if p.is_file()) == [FAILED_MARKER]
        failed = (folder / FAILED_MARKER).read_text()
        assert "Broken pipe" in failed
        assert f"image-roll upload {name} --retry" in failed
        assert catalogue.get_roll(name).state is RollState.APPROVED
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "Broken pipe" in captured.err
    assert f"Marked {FAILED_MARKER} without an upload attempt: {B}, {C}." in captured.err


def test_an_outbox_that_cannot_be_listed_is_an_error_message(
    settings: Settings,
    fake: FakeImmichGo,
    through_main: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(settings: Settings) -> None:
        raise PermissionError(13, "Permission denied", str(settings.outbox))

    monkeypatch.setattr(upload_cli, "scan_outbox", refuse)

    assert image_roll.cli.main(["upload", "--all-ready"]) == 1

    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "Permission denied" in captured.err
    assert str(settings.outbox) in captured.err
    assert "Marked" not in captured.err
    assert fake.calls == []


def test_a_fault_in_the_run_still_clears_ready_and_keeps_its_traceback(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    through_main: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bug must not leave ``READY`` behind for the path unit to restart on."""
    for name in (A, B):
        promoted_roll(settings, catalogue, name)

    def broken(*args: object, **options: object) -> None:
        raise RuntimeError("a bug")

    monkeypatch.setattr(upload_cli, "upload_roll", broken)

    with pytest.raises(RuntimeError, match="a bug"):
        image_roll.cli.main(["upload", "--all-ready"])

    assert fake.calls == []
    for name in (A, B):
        folder = settings.outbox / name
        assert sorted(p.name for p in folder.iterdir() if p.is_file()) == [FAILED_MARKER]
        failed = (folder / FAILED_MARKER).read_text()
        assert "RuntimeError: a bug" in failed
        assert f"image-roll upload {name} --retry" in failed


# --- the archive ---------------------------------------------------------------------------


def stop_before_the_archive(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the upload record a roll and stop: what a kill between the two steps leaves."""

    def stopped(catalogue: Catalogue, settings: Settings, roll_name: str) -> ArchiveResult:
        raise ArchiveError(f"Couldn't archive roll {roll_name!r}: the test stopped it.")

    monkeypatch.setattr(immich_go, "archive_roll", stopped)


def test_upload_says_how_many_files_were_archived_and_where(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["upload", ROLL], settings) == 0

    out = capsys.readouterr().out
    assert f"Archived 8 files of roll '{ROLL}' into {settings.library}, in 2026/12/01." in out
    assert len(tree(settings.library)) == 8
    assert not (settings.done / ROLL).exists()


@pytest.mark.usefixtures("through_main")
def test_archive_finishes_an_uploaded_roll_without_immich_go(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with monkeypatch.context() as patch:
        stop_before_the_archive(patch)
        assert image_roll.cli.main(["upload", ROLL]) == 1
    assert "is uploaded and the catalogue records it" in capsys.readouterr().err
    assert tree(settings.library) == {}
    inbox_before = snapshot(settings.inbox)

    assert image_roll.cli.main(["archive", ROLL]) == 0

    captured = capsys.readouterr()
    assert f"Archived 8 files of roll '{ROLL}' into {settings.library}" in captured.out
    assert captured.err == ""
    assert len(fake.calls) == 1
    assert len(tree(settings.library)) == 8
    assert not (settings.done / ROLL).exists()
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.REJECTED}
    assert snapshot(settings.inbox) == inbox_before

    assert image_roll.cli.main(["archive", ROLL]) == 0  # and again: nothing to do

    assert "Nothing was changed" in capsys.readouterr().out


@pytest.mark.usefixtures("through_main")
def test_archive_of_a_roll_that_is_not_uploaded_is_an_error_message_and_exit_1(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = snapshot(settings.outbox)

    assert image_roll.cli.main(["archive", ROLL]) == 1

    captured = capsys.readouterr()
    assert captured.err.startswith("error: Couldn't archive roll")
    assert "its upload is not recorded" in captured.err
    assert f"image-roll upload {ROLL}" in captured.err
    assert "Traceback" not in captured.err
    assert snapshot(settings.outbox) == before
    assert tree(settings.library) == {}
    assert fake.calls == []


def test_all_ready_finishes_the_archive_of_an_uploaded_roll_left_in_done(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    promoted_roll(settings, catalogue, A)
    with monkeypatch.context() as patch:
        stop_before_the_archive(patch)
        assert run(["upload", "--all-ready"], settings) == 1
    assert catalogue.get_roll(A).state is RollState.UPLOADED
    assert (settings.done / A).is_dir()
    promoted_roll(settings, catalogue, B)  # the READY that starts the next run
    capsys.readouterr()

    assert run(["upload", "--all-ready"], settings) == 0

    out = capsys.readouterr().out
    assert f"Archived 8 files of roll '{A}'" in out
    assert f"Uploaded roll '{B}'" in out
    assert out.index(f"Archived 8 files of roll '{A}'") < out.index(f"Uploaded roll '{B}'")
    assert len(tree(settings.library)) == 16
    assert not (settings.done / A).exists()
    assert not (settings.done / B).exists()
    assert len(fake.calls) == 2  # one upload each: A was not uploaded again


def test_all_ready_reports_an_archive_it_cannot_finish_and_exits_non_zero(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    promoted_roll(settings, catalogue, A)
    with monkeypatch.context() as patch:
        stop_before_the_archive(patch)
        assert run(["upload", "--all-ready"], settings) == 1
    (settings.done / A / "DCIM" / "100TEST" / "IMG_0002.DNG").write_bytes(b"damaged")
    capsys.readouterr()

    assert run(["upload", "--all-ready"], settings) == 1

    captured = capsys.readouterr()
    assert "does not match its checksum" in captured.err
    assert "1 archive could not be finished" in captured.err
    assert "No roll is ready for upload" in captured.out
    assert catalogue.get_roll(A).state is RollState.UPLOADED


def test_all_ready_dry_run_leaves_an_unfinished_archive_alone(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    promoted_roll(settings, catalogue, A)
    with monkeypatch.context() as patch:
        stop_before_the_archive(patch)
        assert run(["upload", "--all-ready"], settings) == 1
    done_before = snapshot(settings.done)

    assert run(["upload", "--all-ready", "--dry-run"], settings) == 0

    assert snapshot(settings.done) == done_before
    assert tree(settings.library) == {}


def test_all_ready_leaves_a_folder_in_done_alone_when_its_roll_is_not_uploaded(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # An approved roll's folder moved to 30_done by hand, and a folder of no roll at all.
    (settings.outbox / ROLL / READY_MARKER).unlink()
    (settings.outbox / ROLL).rename(settings.done / ROLL)
    (settings.done / "not-a-roll").mkdir()
    (settings.done / "not-a-roll" / "keep.txt").write_text("someone's file\n")
    done_before = snapshot(settings.done)

    assert run(["upload", "--all-ready"], settings) == 0

    assert snapshot(settings.done) == done_before
    assert tree(settings.library) == {}
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert capsys.readouterr().err == ""


# --- the close -----------------------------------------------------------------------------


def stop_before_the_close(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the upload archive a roll and stop: what a kill before the close leaves."""

    def stopped(catalogue: Catalogue, settings: Settings, roll_name: str) -> CloseResult:
        raise CloseError(
            f"Couldn't close roll {roll_name!r}: the test stopped it.",
            hint=f"Then run: image-roll close {roll_name}",
        )

    monkeypatch.setattr(immich_go, "close_roll", stopped)


def nothing_kept(settings: Settings, catalogue: Catalogue, name: str) -> BuiltRoll:
    built = build_roll(settings, catalogue, name)
    for shot in built.shots.values():
        catalogue.set_decision(shot.id, Decision.REJECT, actor="test")
    promote_roll(catalogue, settings, name, reject_all=True)
    return built


def test_upload_says_what_was_set_aside_and_where(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["upload", ROLL], settings) == 0

    captured = capsys.readouterr()
    assert f"Closed roll '{ROLL}'" in captured.out
    assert f"1 rejected file was set aside in {settings.rejected / ROLL}" in captured.out
    assert f"deleted {REJECT_RETENTION.days} days from now" in captured.out
    assert captured.err == ""
    assert not (settings.inbox / ROLL).exists()


@pytest.mark.usefixtures("through_main")
def test_close_finishes_a_roll_whose_upload_stopped_before_the_close(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        stop_before_the_close(patch)
        assert image_roll.cli.main(["upload", ROLL]) == 1
    err = capsys.readouterr().err
    assert "is uploaded and its kept files are in the library" in err
    assert f"image-roll close {ROLL}" in err
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert (settings.inbox / ROLL).is_dir()

    assert image_roll.cli.main(["close", ROLL]) == 0

    captured = capsys.readouterr()
    assert f"Closed roll '{ROLL}'" in captured.out
    assert captured.err == ""
    assert len(fake.calls) == 1
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert not (settings.inbox / ROLL).exists()
    assert len(tree(settings.rejected / ROLL)) == 1
    assert len(tree(settings.library)) == 8

    assert image_roll.cli.main(["close", ROLL]) == 0  # and again: nothing to do

    assert "already closed. Nothing was changed" in capsys.readouterr().out


@pytest.mark.usefixtures("through_main")
def test_close_of_a_roll_that_is_not_uploaded_is_an_error_message_and_exit_1(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    inbox_before = snapshot(settings.inbox)

    assert image_roll.cli.main(["close", ROLL]) == 1

    err = capsys.readouterr().err
    assert f"Couldn't close roll '{ROLL}'" in err
    assert "its state is 'approved'" in err
    assert f"image-roll upload {ROLL}" in err
    assert snapshot(settings.inbox) == inbox_before

    assert image_roll.cli.main(["close", "2026-01-01_none_01"]) == 1
    assert "2026-01-01_none_01" in capsys.readouterr().err


def test_close_prints_a_library_that_stays_writable_as_a_warning(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(close_module, "_protect_library", lambda paths: False)

    assert run(["upload", ROLL], settings) == 0

    captured = capsys.readouterr()
    assert captured.err.startswith("warning: ")
    assert "could not be made read-only" in captured.err
    assert f"Closed roll '{ROLL}'" in captured.out


def test_all_ready_closes_the_rolls_it_finds_by_their_state(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An archived roll whose close stopped and a roll with nothing kept: neither has a
    folder in the outbox or in 30_done, so only the catalogue names them."""
    promoted_roll(settings, catalogue, A)
    with monkeypatch.context() as patch:
        stop_before_the_close(patch)
        with pytest.raises(CloseError):
            run(["upload", A], settings)
    nothing_kept(settings, catalogue, B)
    review = build_roll(settings, catalogue, C)  # still under review: not touched
    under_review = snapshot(settings.inbox / C)
    assert catalogue.get_roll(A).state is RollState.UPLOADED
    capsys.readouterr()

    dry = run(["upload", "--all-ready", "--dry-run"], settings)

    assert dry == 0
    assert catalogue.get_roll(A).state is RollState.UPLOADED
    assert catalogue.get_roll(B).state is RollState.NOTHING_KEPT
    assert "Closed roll" not in capsys.readouterr().out

    assert run(["upload", "--all-ready"], settings) == 0

    captured = capsys.readouterr()
    assert f"Closed roll '{A}'" in captured.out
    assert f"Closed roll '{B}'" in captured.out
    assert "No roll is ready for upload" in captured.out
    assert captured.err == ""
    assert catalogue.get_roll(A).state is RollState.CLOSED
    assert catalogue.get_roll(B).state is RollState.CLOSED
    assert catalogue.get_roll(C).state is RollState.INGESTED
    assert snapshot(settings.inbox / C) == under_review
    assert not (settings.inbox / A).exists()
    assert not (settings.inbox / B).exists()
    assert len(tree(settings.rejected / B)) == len(review.contents)
    assert len(fake.calls) == 1

    assert run(["upload", "--all-ready"], settings) == 0  # and again: nothing left to close
    assert "Closed roll" not in capsys.readouterr().out


def test_all_ready_reports_a_close_that_stops_and_exits_non_zero_and_closes_the_others(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nothing_kept(settings, catalogue, A)
    nothing_kept(settings, catalogue, B)
    (settings.rejected / A).mkdir(parents=True)  # something else has the name
    inbox_a = snapshot(settings.inbox / A)

    assert run(["upload", "--all-ready"], settings) == 1

    captured = capsys.readouterr()
    assert f"Couldn't close roll '{A}'" in captured.err
    assert "1 roll could not be closed" in captured.err
    assert "image-roll close <roll>" in captured.err
    assert f"Closed roll '{B}'" in captured.out
    assert catalogue.get_roll(A).state is RollState.NOTHING_KEPT
    assert snapshot(settings.inbox / A) == inbox_a
    assert catalogue.get_roll(B).state is RollState.CLOSED


def test_all_ready_leaves_a_roll_whose_archive_has_not_finished_to_the_archive(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The archive stops again: the close is not tried on files that are not archived."""

    def stopped(catalogue: Catalogue, settings: Settings, roll_name: str) -> ArchiveResult:
        raise ArchiveError(f"Couldn't archive roll {roll_name!r}: the test stopped it.")

    monkeypatch.setattr(immich_go, "archive_roll", stopped)
    monkeypatch.setattr(upload_cli, "archive_roll", stopped)
    with pytest.raises(ArchiveError):
        run(["upload", ROLL], settings)
    inbox_before = snapshot(settings.inbox)
    capsys.readouterr()

    assert run(["upload", "--all-ready"], settings) == 1

    err = capsys.readouterr().err
    assert "1 archive could not be finished" in err
    assert "could not be closed" not in err
    assert snapshot(settings.inbox) == inbox_before
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
