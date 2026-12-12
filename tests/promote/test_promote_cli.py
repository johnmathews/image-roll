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
from tests.promote.rolls import ROLL, VIDEO, BuiltRoll, snapshot, stages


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
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalogue.set_decision(built.shots[VIDEO].id, Decision.REJECT, actor="test")

    assert run(["promote", ROLL], settings) == 0

    out = capsys.readouterr().out
    assert ROLL in out
    assert "5 shots (8 files)" in out
    assert "1 rejected" in out
    assert str(settings.outbox / ROLL) in out
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED


def test_keep_all_promotes_rejected_shots_too(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalogue.set_decision(built.shots[VIDEO].id, Decision.REJECT, actor="test")

    assert run(["promote", ROLL, "--keep-all"], settings) == 0

    assert set(stages(catalogue, built).values()) == {Stage.PROMOTED}
    assert "6 shots (9 files)" in capsys.readouterr().out


def test_promote_twice_is_a_no_op_that_says_so_and_exits_0(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["promote", ROLL], settings) == 0
    before = snapshot(settings.outbox)
    events = len(catalogue.events())
    capsys.readouterr()

    assert run(["promote", ROLL], settings) == 0

    out = capsys.readouterr().out
    assert "already" in out
    assert "Nothing was changed" in out
    assert snapshot(settings.outbox) == before
    assert len(catalogue.events()) == events


def reject_every_shot(catalogue: Catalogue, built: BuiltRoll) -> None:
    for shot in built.shots.values():
        catalogue.set_decision(shot.id, Decision.REJECT, actor="test")


def test_promote_of_a_fully_rejected_roll_exits_1_and_names_the_flag_that_confirms(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F2: a roll with no kept shot is not closed without an explicit confirmation."""
    reject_every_shot(catalogue, built)
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.promote.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    events = len(catalogue.events())

    assert image_roll.cli.main(["promote", ROLL]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert "every one of its 6 shots is rejected" in captured.err
    assert "Nothing was changed" in captured.err
    assert f"image-roll promote {ROLL} --reject-all" in captured.err
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}
    assert len(catalogue.events()) == events
    assert not (settings.outbox / ROLL).exists()


def test_reject_all_records_the_rejections_and_closes_the_roll(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reject_every_shot(catalogue, built)
    before = snapshot(settings.inbox)

    assert run(["promote", ROLL, "--reject-all"], settings) == 0

    out = capsys.readouterr().out
    assert "every shot is rejected" in out
    assert "nothing" in out.lower()
    assert not (settings.outbox / ROLL).exists()
    assert "14 days later" in out
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert set(stages(catalogue, built).values()) == {Stage.REJECTED}
    assert snapshot(settings.inbox) == before


def test_reject_all_on_a_roll_with_a_kept_shot_is_refused_and_rejects_nothing(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The flag confirms decisions already made. It never makes one."""
    catalogue.set_decision(built.shots[VIDEO].id, Decision.REJECT, actor="test")
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.promote.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    events = len(catalogue.events())

    assert image_roll.cli.main(["promote", ROLL, "--reject-all"]) == 1

    err = capsys.readouterr().err
    assert "5 of its 6 shots are not rejected" in err
    assert f"image-roll promote {ROLL}" in err
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert len(catalogue.events()) == events
    assert not (settings.outbox / ROLL).exists()


def test_keep_all_and_reject_all_cannot_be_given_together(
    settings: Settings, built: BuiltRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        run(["promote", ROLL, "--keep-all", "--reject-all"], settings)

    assert stopped.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


def test_promote_registers_with_the_image_roll_command_and_reports_errors_without_a_traceback(
    settings: Settings,
    built: BuiltRoll,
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
