"""``image-roll demo-roll``."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_CATALOGUE_DB, ENV_EXIFTOOL, ENV_PHOTOS_ROOT, Settings
from image_roll.demo import cli as demo_cli
from image_roll.demo.build import DEFAULT_SEED, DEMO_SHOTS, DEMO_SOURCE, DemoError, DemoResult
from tests.demo import support
from tests.demo.test_demo import real_roll


@pytest.fixture(autouse=True)
def presets(monkeypatch: pytest.MonkeyPatch) -> list[Settings]:
    """The datasets a command would have built a preset check in, which takes 20 seconds."""
    asked: list[Settings] = []

    def build(settings: Settings) -> None:
        asked.append(settings)

    monkeypatch.setattr(demo_cli, "build_demo_presets", build)
    return asked


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    demo_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def test_demo_roll_builds_the_roll_on_a_dataset_that_does_not_exist_yet(
    empty: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert not empty.photos_root.exists()

    assert run(["demo-roll"], empty) == 0

    out = capsys.readouterr().out
    with Catalogue.open(empty.catalogue_db) as catalogue:
        (roll,) = catalogue.list_rolls()
    assert roll.source == DEMO_SOURCE
    assert roll.name in out
    assert f"{len(DEMO_SHOTS)} shots" in out
    assert "groups" in out
    assert "image-roll serve" in out
    assert (empty.inbox / roll.name).is_dir()


def test_the_preset_check_is_built_too_but_not_among_real_rolls(
    demo: Settings, tmp_path: Path, presets: list[Settings]
) -> None:
    settings = support.copy_of(demo, tmp_path / "photos")

    run(["demo-roll", "--force"], settings)
    assert presets == []

    run(["demo-roll"], settings)
    assert presets == [settings]


def test_demo_roll_run_twice_says_the_roll_is_there_and_exits_0(
    demo: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = support.copy_of(demo, tmp_path / "photos")
    name = support.demo_roll(settings).name

    assert run(["demo-roll"], settings) == 0

    out = capsys.readouterr().out
    assert name in out
    assert "already" in out
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert [roll.name for roll in catalogue.list_rolls()] == [name]


def test_demo_roll_refuses_a_real_library(empty: Settings) -> None:
    real_roll(empty)

    with pytest.raises(DemoError) as caught:
        run(["demo-roll"], empty)

    assert "--force" in (caught.value.hint or "")
    with Catalogue.open(empty.catalogue_db) as catalogue:
        assert len(catalogue.list_rolls()) == 1


@pytest.mark.parametrize(
    ("argv", "seed", "force"),
    [
        (["demo-roll"], DEFAULT_SEED, False),
        (["demo-roll", "--force"], DEFAULT_SEED, True),
        (["demo-roll", "--seed", "7"], 7, False),
        (["demo-roll", "--seed", "0", "--force"], 0, True),
    ],
)
def test_demo_roll_passes_the_seed_and_force_on(
    empty: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    seed: int,
    force: bool,
) -> None:
    calls: list[tuple[Settings, int, bool]] = []

    def record(settings: Settings, *, seed: int, force: bool) -> DemoResult:
        calls.append((settings, seed, force))
        return DemoResult(roll_name="2026-12-11_demo_01")

    monkeypatch.setattr(demo_cli, "build_demo_roll", record)

    assert run(argv, empty) == 0

    assert calls == [(empty, seed, force)]
    assert "2026-12-11_demo_01" in capsys.readouterr().out


@pytest.mark.parametrize("seed", ["-1", "many", "1.5", ""])
def test_demo_roll_refuses_a_seed_that_is_no_whole_number(
    empty: Settings, capsys: pytest.CaptureFixture[str], seed: str
) -> None:
    with pytest.raises(SystemExit) as stopped:
        run(["demo-roll", "--seed", seed], empty)

    assert stopped.value.code == 2
    assert "whole number" in capsys.readouterr().err
    assert not empty.photos_root.exists()


def test_demo_roll_registers_with_the_image_roll_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The lead lists the module in ``COMMAND_MODULES``; this is what happens once it is there."""
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.demo.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path / "photos"))
    monkeypatch.setenv(ENV_EXIFTOOL, support.NO_EXIFTOOL)
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    real_roll(Settings(photos_root=tmp_path / "photos"))

    assert image_roll.cli.main(["demo-roll"]) == 1

    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "--force" in err
    assert "Traceback" not in err

    assert image_roll.cli.main([]) == 2
    assert "demo-roll" in capsys.readouterr().err
