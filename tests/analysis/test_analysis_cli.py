"""``image-roll analyse``: one roll, every pending roll, and re-ranking."""

from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
import shutil
import stat

import pytest

import image_roll.cli
from image_roll.analysis import cli as analysis_cli
from image_roll.analysis import run as analysis_run
from image_roll.analysis.errors import AnalysisError, ModelFileError
from image_roll.analysis.model_passes import DEFAULT_MODEL_SIGNALS
from image_roll.catalogue.analysis_models import Suggestion
from image_roll.catalogue.models import RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_CATALOGUE_DB, ENV_PHOTOS_ROOT, Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import render_turn
from tests.analysis.conftest import (
    MakeRoll,
    at,
    blurred,
    jpeg_shot,
    raw_shot,
    scene,
    tree,
    video_shot,
)

ROLL = "2026-12-01_test_01"


# The command measures every default model signal, as the first model test below shows. The
# rest run it with none: CI has no model file.
pytestmark = pytest.mark.usefixtures("no_model_signals")


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    analysis_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def small_roll(make_roll: MakeRoll, name: str = ROLL, seed: int = 1) -> None:
    picture = scene(seed)
    make_roll(
        name,
        [
            jpeg_shot("sharp", picture, at(0)),
            jpeg_shot("soft", blurred(picture, 1.5), at(1)),
            jpeg_shot("alone", scene(seed + 10), at(600)),
            raw_shot("unreadable", f"junk {name}".encode() * 40, at(900)),
            video_shot(f"clip-{name}", at(1200)),
        ],
    )


def remove_folder(settings: Settings, name: str) -> None:
    folder = settings.inbox / name
    for path in (folder, *folder.rglob("*")):
        path.chmod(path.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(folder)


# --- one roll ------------------------------------------------------------------------------


def test_analyse_a_roll_prints_one_summary_line(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)

    assert run(["analyse", ROLL], settings) == 0

    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        f"{ROLL}: analysed 4 shots in 3 groups. 1 with no preview, 1 video (1 with no "
        "poster), 3 previews made, 0 reused."
    ]
    assert captured.err == ""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.ANALYSED
        # Three groups of photos, and the video's own.
        assert len(catalogue.list_analysis_groups(catalogue.get_roll(ROLL).id)) == 4


def test_analysing_again_reports_the_reused_previews(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)
    run(["analyse", ROLL], settings)
    capsys.readouterr()

    assert run(["analyse", ROLL], settings) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"{ROLL}: analysed 4 shots in 3 groups. 1 with no preview, 1 video (1 with no "
        "poster), 0 previews made, 3 reused."
    ]


def test_the_summary_uses_singular_words_for_one(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    make_roll(ROLL, [jpeg_shot("only", scene(1), at(0))])

    assert run(["analyse", ROLL], settings) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"{ROLL}: analysed 1 shot in 1 group. 0 with no preview, 0 videos, "
        "1 preview made, 0 reused."
    ]


def test_an_unknown_roll_is_an_error_a_person_can_act_on(
    settings: Settings, make_roll: MakeRoll
) -> None:
    small_roll(make_roll)

    with pytest.raises(ImageRollError) as caught:
        run(["analyse", "2026-12-01_test_99"], settings)

    assert "2026-12-01_test_99" in caught.value.message
    assert caught.value.hint is not None
    assert ROLL in caught.value.hint


@pytest.mark.parametrize("argv", [["analyse"], ["analyse", ROLL, "--pending"]])
def test_exactly_one_of_a_roll_and_pending_is_required(
    settings: Settings, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        run(argv, settings)

    assert caught.value.code == 2
    assert "--pending" in capsys.readouterr().err


# --- every pending roll --------------------------------------------------------------------


def test_pending_analyses_every_ingested_roll_oldest_first(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll, "roll-a", seed=1)
    small_roll(make_roll, "roll-b", seed=2)
    small_roll(make_roll, "roll-c", seed=3)
    run(["analyse", "roll-b"], settings)
    capsys.readouterr()

    assert run(["analyse", "--pending"], settings) == 0

    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines] == ["roll-a", "roll-c"]
    assert all("analysed 4 shots in 3 groups" in line for line in lines)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert {roll.state for roll in catalogue.list_rolls()} == {RollState.ANALYSED}


def test_pending_with_nothing_waiting_says_so_and_succeeds(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["analyse", "--pending"], settings) == 0
    assert capsys.readouterr().out.splitlines() == ["No roll is waiting for analysis."]

    small_roll(make_roll)
    run(["analyse", ROLL], settings)
    capsys.readouterr()

    assert run(["analyse", "--pending"], settings) == 0
    assert capsys.readouterr().out.splitlines() == ["No roll is waiting for analysis."]


def test_pending_carries_on_past_a_roll_that_fails_and_exits_non_zero(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll, "roll-a", seed=1)
    small_roll(make_roll, "roll-b", seed=2)
    small_roll(make_roll, "roll-c", seed=3)
    remove_folder(settings, "roll-b")

    assert run(["analyse", "--pending"], settings) == 1

    captured = capsys.readouterr()
    assert [line.split(":")[0] for line in captured.out.splitlines()] == ["roll-a", "roll-c"]
    assert captured.err.startswith("error: ")
    assert str(settings.inbox / "roll-b") in captured.err
    assert "1 of 3 rolls could not be analysed: roll-b." in captured.err
    assert "Traceback" not in captured.err
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert [(roll.name, roll.state) for roll in reversed(catalogue.list_rolls())] == [
            ("roll-a", RollState.ANALYSED),
            ("roll-b", RollState.INGESTED),
            ("roll-c", RollState.ANALYSED),
        ]


# --- re-ranking ----------------------------------------------------------------------------


def test_rerank_rewrites_the_ranking_from_the_tuning_file_and_touches_no_file(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)
    run(["analyse", ROLL], settings)
    capsys.readouterr()
    settings.weights_file.write_text('{"blur_floor": 1.0}', encoding="utf-8")
    inbox, cache = tree(settings.inbox), tree(settings.previews)

    assert run(["analyse", ROLL, "--rerank"], settings) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"{ROLL}: re-ranked 4 shots in 3 groups. 0 picks, 3 suggested skips."
    ]
    assert (tree(settings.inbox), tree(settings.previews)) == (inbox, cache)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        groups = catalogue.list_analysis_groups(catalogue.get_roll(ROLL).id)
        suggestions = [shot.suggestion for group in groups for shot in group.shots]
        assert suggestions.count(Suggestion.REJECT) == 3
        # The shot with no preview, and the video, which is never suggested.
        assert suggestions.count(Suggestion.NONE) == 2


def test_rerank_of_a_roll_that_was_never_analysed_says_to_analyse_it(
    settings: Settings, make_roll: MakeRoll
) -> None:
    small_roll(make_roll)

    with pytest.raises(AnalysisError) as caught:
        run(["analyse", ROLL, "--rerank"], settings)

    assert caught.value.hint is not None
    assert f"image-roll analyse {ROLL}" in caught.value.hint


def test_pending_and_rerank_together_are_refused(settings: Settings, make_roll: MakeRoll) -> None:
    small_roll(make_roll)

    with pytest.raises(AnalysisError) as caught:
        run(["analyse", "--pending", "--rerank"], settings)

    assert "--rerank" in caught.value.message
    assert "--pending" in caught.value.message
    assert caught.value.hint is not None
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.INGESTED


def test_the_command_measures_the_model_signals(
    settings: Settings, make_roll: MakeRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_cli, "analyse_roll", analysis_run.analyse_roll)
    small_roll(make_roll)
    assert DEFAULT_MODEL_SIGNALS  # closed eyes, at least

    with pytest.raises(ModelFileError) as caught:
        run(["analyse", ROLL], settings)

    for signal in DEFAULT_MODEL_SIGNALS:
        for file in signal.files:
            assert file.name in caught.value.message
    assert caught.value.hint is not None and "image-roll models fetch" in caught.value.hint
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.INGESTED


# --- through the image-roll command --------------------------------------------------------


@pytest.fixture
def command(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lead lists the module in ``COMMAND_MODULES``; this is what happens once it is there."""
    monkeypatch.setattr(
        image_roll.cli, "COMMAND_MODULES", ("image_roll.catalogue.cli", "image_roll.analysis.cli")
    )
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)


@pytest.mark.usefixtures("command")
def test_analyse_registers_with_the_image_roll_command(
    make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)

    assert image_roll.cli.main(["analyse", "--pending"]) == 0
    assert f"{ROLL}: analysed 4 shots" in capsys.readouterr().out

    assert image_roll.cli.main([]) == 2
    assert "analyse" in capsys.readouterr().err


@pytest.mark.usefixtures("command")
def test_a_refused_roll_is_an_error_message_with_no_traceback(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        catalogue.set_roll_state(catalogue.get_roll(ROLL).id, RollState.APPROVED, actor="web")

    assert image_roll.cli.main(["analyse", ROLL]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert ROLL in err
    assert "'approved'" in err
    assert "Traceback" not in err


@pytest.mark.usefixtures("command")
def test_a_malformed_tuning_file_is_an_error_message_with_no_traceback(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)
    settings.weights_file.write_text("{", encoding="utf-8")

    assert image_roll.cli.main(["analyse", ROLL]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert str(settings.weights_file) in err
    assert "Traceback" not in err


@pytest.mark.usefixtures("command")
def test_no_roll_is_analysed_while_a_render_runs(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    small_roll(make_roll)

    with render_turn(settings):
        assert image_roll.cli.main(["analyse", "--pending"]) == 1
        assert image_roll.cli.main(["analyse", ROLL]) == 1

    assert capsys.readouterr().err.count("a render is running") == 2
    record = min(settings.progress_dir.glob("*.json"))
    assert "a render is running" in json.loads(record.read_text())["error"]["message"]
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    # Once the render has ended, the same command analyses the roll.
    assert image_roll.cli.main(["analyse", "--pending"]) == 0


@pytest.mark.usefixtures("command")
def test_a_lock_that_fails_on_one_roll_does_not_hold_up_the_next(
    make_roll: MakeRoll, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    second = "2026-12-02_test_01"
    small_roll(make_roll)
    small_roll(make_roll, second, seed=5)
    real = fcntl.flock
    asked: list[int] = []

    def fails_once(descriptor: int, operation: int) -> None:
        asked.append(operation)
        if len(asked) == 1:
            raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))
        real(descriptor, operation)

    monkeypatch.setattr(fcntl, "flock", fails_once)

    assert image_roll.cli.main(["analyse", "--pending"]) == 1

    said = capsys.readouterr()
    assert "could not be locked" in said.err
    assert f"{second}: analysed 4 shots" in said.out
