"""``image-roll render``: what it prints, and its exit code."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_DARKTABLE_CLI,
    ENV_EXIFTOOL,
    ENV_PHOTOS_ROOT,
    Settings,
)
from image_roll.heavy_work import analysis_turn
from image_roll.preview_cache import drop_roll
from image_roll.progress import writer as writer_module
from tests.ingest.support import finish_roll
from tests.progress.support import only_record
from tests.promote.rolls import RAW_ONLY, ROLL, BuiltRoll
from tests.render.stub import StubEngine


@pytest.fixture(autouse=True)
def environment(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.setenv(ENV_DARKTABLE_CLI, settings.darktable_cli)
    monkeypatch.setenv(ENV_EXIFTOOL, settings.exiftool)


def test_a_roll_is_rendered_and_each_file_named_as_it_is_done(
    settings: Settings, built: BuiltRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_roll.cli.main(["render", ROLL]) == 0

    first, second, last = capsys.readouterr().out.splitlines()
    assert first.startswith("DCIM/100TEST/IMG_0001.RAF: rendered in ")
    assert first.endswith(".tif") and Path(first.rpartition(": ")[2]).is_file()
    assert second.startswith("DCIM/100TEST/IMG_0002.DNG: rendered in ")
    assert last == (
        "2 files rendered, 0 already rendered, 0 failed. The renders are in "
        f"{settings.previews / 'renders-v1' / ROLL}."
    )
    record = only_record(settings.progress_dir)
    assert (record["kind"], record["phase"], record["roll"]) == ("render", "finished", ROLL)

    assert image_roll.cli.main(["render", ROLL, "IMG_0001"]) == 0
    first, last = capsys.readouterr().out.splitlines()
    assert "IMG_0001.RAF: already rendered: " in first
    assert last.startswith("0 files rendered, 1 already rendered, 0 failed.")


def test_a_file_that_fails_is_an_error_and_the_exit_code_is_1(
    built: BuiltRoll, stub: StubEngine, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = built.contents["DCIM/100TEST/IMG_0001.RAF"]
    stub.goes("nothing", hashlib.sha256(raw).hexdigest())

    assert image_roll.cli.main(["render", ROLL]) == 1

    said = capsys.readouterr()
    assert said.err.startswith("error: DCIM/100TEST/IMG_0001.RAF: darktable wrote no picture")
    assert "1 file rendered, 0 already rendered, 1 failed." in said.out


def test_a_folder_is_rendered(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "exported"
    folder.mkdir()
    (folder / "a.raf").write_bytes(b"a photo")

    assert image_roll.cli.main(["render", "--from", str(folder)]) == 0
    assert "a.raf: rendered in " in capsys.readouterr().out
    record = only_record(settings.progress_dir)
    assert (record["source_path"], record["roll"]) == (str(folder), None)

    assert image_roll.cli.main(["render", "--from", str(folder), "a"]) == 0
    assert "a.raf: already rendered" in capsys.readouterr().out


def test_nothing_to_render_is_no_failure(
    settings: Settings, built: BuiltRoll, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_roll.cli.main(["render", "--from", str(tmp_path / "stub")]) == 0
    assert capsys.readouterr().out == "No RAW file to render.\n"

    finish_roll(settings, ROLL, not_kept=(RAW_ONLY,))
    drop_roll(settings, ROLL)
    assert image_roll.cli.main(["render", ROLL]) == 0
    assert "Left out 1 RAW file of shots that were not kept." in capsys.readouterr().out


def test_neither_a_roll_nor_a_folder_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert image_roll.cli.main(["render"]) != 0
    assert "neither a roll nor a folder" in capsys.readouterr().err


def test_it_says_that_an_analysis_is_running(
    settings: Settings, built: BuiltRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    with analysis_turn(settings):
        assert image_roll.cli.main(["render", ROLL]) != 0
    assert "an analysis is running" in capsys.readouterr().err
    assert only_record(settings.progress_dir)["phase"] == "failed"


def test_progress_that_cannot_be_written_is_a_warning_and_no_more(
    built: BuiltRoll, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def full(*args: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(writer_module, "save_record", full)
    assert image_roll.cli.main(["render", ROLL]) == 0
    assert "warning: " in capsys.readouterr().err


@pytest.mark.parametrize("both", [False, True], ids=["output", "output and errors"])
def test_a_render_nobody_can_read_any_more_stops_after_that_file(
    settings: Settings, built: BuiltRoll, stub: StubEngine, both: bool
) -> None:
    """As when an SSH session ends without a signal: the next line has nowhere to go."""
    reading, writing = os.pipe()
    os.close(reading)
    try:
        done = subprocess.run(
            [sys.executable, "-m", "image_roll.cli", "render", ROLL],
            stdout=writing,
            stderr=writing if both else subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        os.close(writing)

    assert done.returncode == 1
    if not both:
        assert "error: Stopped the render" in done.stderr
        assert "Traceback" not in done.stderr and "Exception ignored" not in done.stderr
    assert len(stub.calls) == 1
    record = only_record(settings.progress_dir)
    assert record["phase"] == "failed"
    assert "nobody can read" in record["error"]["message"]
    # The file that was done stays done.
    assert image_roll.cli.main(["render", ROLL]) == 0
    assert len(stub.calls) == 2
