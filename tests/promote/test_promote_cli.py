"""``image-roll promote``: what the command prints and how it exits."""

from __future__ import annotations

import argparse

import pytest

import image_roll.cli
from image_roll.catalogue.models import Decision, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_CATALOGUE_DB, ENV_PHOTOS_ROOT, Settings
from image_roll.promote import cli as promote_cli
from image_roll.promote.promote import READY_MARKER
from tests.promote.rolls import ROLL, VIDEO, BuiltRoll, outbox_snapshot, snapshot, stages


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    promote_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def test_promote_says_what_it_did_and_where_the_roll_is(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalogue.set_decision(kept_roll.shots[VIDEO].id, Decision.UNDECIDED, actor="test")

    assert run(["promote", ROLL], settings) == 0

    out = capsys.readouterr().out
    assert ROLL in out
    assert "5 shots (8 files)" in out
    # The count that will be deleted is always stated, with where the files go and when.
    assert "1 shot is not kept" in out
    assert str(settings.rejected / ROLL) in out
    assert "deleted 14 days later" in out
    assert str(settings.outbox / ROLL) in out
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED


def test_keep_all_promotes_the_shots_not_marked_keep_too(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalogue.set_decision(kept_roll.shots[VIDEO].id, Decision.UNDECIDED, actor="test")

    assert run(["promote", ROLL, "--keep-all"], settings) == 0

    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}
    out = capsys.readouterr().out
    assert "6 shots (9 files)" in out
    assert "Every shot is kept." in out


def test_promote_twice_is_a_no_op_that_says_so_and_exits_0(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["promote", ROLL], settings) == 0
    before = outbox_snapshot(settings)
    events = len(catalogue.events())
    capsys.readouterr()

    assert run(["promote", ROLL], settings) == 0

    out = capsys.readouterr().out
    assert "already" in out
    assert "Nothing was changed" in out
    assert outbox_snapshot(settings) == before
    assert len(catalogue.events()) == events


def test_promote_of_a_roll_with_nothing_marked_keep_exits_1_and_names_the_flag_that_confirms(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W22 criterion 2 in the command line: an untouched roll is refused until it is
    confirmed, and nothing is changed."""
    before = snapshot(settings.inbox)
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.promote.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    events = len(catalogue.events())

    assert image_roll.cli.main(["promote", ROLL]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert "no shot of its 6 shots is marked keep" in captured.err
    assert "set aside and deleted 14 days later" in captured.err
    assert "Nothing was changed" in captured.err
    assert f"image-roll promote {ROLL} --keep-nothing" in captured.err
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}
    assert len(catalogue.events()) == events
    assert not (settings.outbox / ROLL).exists()
    assert snapshot(settings.inbox) == before


def test_keep_nothing_confirms_a_roll_with_nothing_marked_keep(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = snapshot(settings.inbox)

    assert run(["promote", ROLL, "--keep-nothing"], settings) == 0

    out = capsys.readouterr().out
    assert "no shot is marked keep (6 shots not kept)" in out
    assert "nothing" in out.lower()
    assert not (settings.outbox / ROLL).exists()
    assert "14 days later" in out
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert set(stages(catalogue, built).values()) == {Stage.REJECTED}
    assert snapshot(settings.inbox) == before


def test_keep_nothing_on_a_roll_with_a_kept_shot_is_refused_and_clears_no_keep(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The flag confirms decisions already made. It never makes one."""
    catalogue.set_decision(kept_roll.shots[VIDEO].id, Decision.UNDECIDED, actor="test")
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.promote.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    events = len(catalogue.events())

    assert image_roll.cli.main(["promote", ROLL, "--keep-nothing"]) == 1

    err = capsys.readouterr().err
    assert "5 of its 6 shots are marked keep" in err
    assert f"image-roll promote {ROLL}" in err
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert len(catalogue.events()) == events
    assert not (settings.outbox / ROLL).exists()


def test_keep_all_and_keep_nothing_cannot_be_given_together(
    settings: Settings, kept_roll: BuiltRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        run(["promote", ROLL, "--keep-all", "--keep-nothing"], settings)

    assert stopped.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


def test_promote_registers_with_the_image_roll_command_and_reports_errors_without_a_traceback(
    settings: Settings,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The lead lists the module in ``COMMAND_MODULES``; this is what happens once it is there."""
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.promote.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)

    assert image_roll.cli.main(["promote", "2026-01-01_nothing_01"]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "2026-01-01_nothing_01" in err
    assert ROLL in err  # the hint lists the rolls that exist
    assert "Traceback" not in err

    assert image_roll.cli.main(["promote", ROLL]) == 0
    assert (settings.outbox / ROLL / READY_MARKER).is_file()


def test_the_help_says_what_happens_to_the_shots_not_marked_keep(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        run(["promote", "--help"], settings)

    text = " ".join(capsys.readouterr().out.split())
    assert "--keep-nothing" in text
    assert "--keep-all" in text
    assert "--reject-all" not in text
    assert "confirm that no shot of the roll is marked keep" in text
