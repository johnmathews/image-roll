"""An analysis reports its progress per roll (``docs/analysis.md`` §1, ``docs/ingest.md`` §9)."""

from __future__ import annotations

import argparse
import json
import shutil
import stat
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from image_roll.analysis import cli as analysis_cli
from image_roll.analysis.errors import RollFolderMissingError
from image_roll.analysis.run import analyse_roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.progress.record import RunKind
from image_roll.progress.writer import ProgressWriter
from tests.analysis.conftest import MakeRoll, at, jpeg_shot, scene, video_shot
from tests.analysis.model_fakes import (
    FakeLookAlikes,
    FakeModelSignal,
    FakeOpener,
    fake_file,
    place,
)
from tests.progress.support import START

# The command runs with no model signal here: CI has no model file.
pytestmark = pytest.mark.usefixtures("no_model_signals")

ROLL = "2026-12-01_test_01"
OTHER = "2026-12-02_test_01"


class Watching:
    """A clock that moves 1.5 seconds at every look and reads the progress files each time."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.now = START
        self.seen: list[dict[str, Any]] = []

    def __call__(self) -> datetime:
        self.look()
        self.now += timedelta(seconds=1.5)
        return self.now

    def look(self) -> None:
        for path in self.folder.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if not self.seen or self.seen[-1] != data:
                self.seen.append(data)


def three_stills(make_roll: MakeRoll, name: str = ROLL, seed: int = 1) -> None:
    make_roll(
        name,
        [
            jpeg_shot("a", scene(seed), at(0)),
            jpeg_shot("b", scene(seed + 1), at(600)),
            jpeg_shot("c", scene(seed + 2), at(1200)),
            video_shot(f"clip-{name}", at(1800)),
        ],
    )


def records(settings: Settings) -> list[dict[str, Any]]:
    found = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in settings.progress_dir.glob("*.json")
    ]
    return sorted(found, key=lambda data: (data["started_at"], data["run_id"]))


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    analysis_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def test_an_analysis_counts_its_shots_and_ends_finished(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    three_stills(make_roll)
    clock = Watching(settings.progress_dir)
    writer = ProgressWriter(settings.progress_dir, RunKind.ANALYSIS, roll=ROLL, clock=clock)

    analyse_roll(settings, catalogue, ROLL, progress=writer, model_signals=(), look_alikes=None)
    clock.look()

    assert clock.seen[0]["phase"] == "analysing"
    analysing = [data for data in clock.seen if data["phase"] == "analysing"]
    # Three photos and a video: the video is looked at too.
    assert [data["files_done"] for data in analysing if data["files_total"] is not None] == [
        0,
        1,
        2,
        3,
        4,
    ]
    assert {data["files_total"] for data in analysing} == {None, 4}
    final = clock.seen[-1]
    assert final["phase"] == "finished"
    assert final["kind"] == "analysis"
    assert final["roll"] == ROLL
    assert (final["files_done"], final["files_total"]) == (4, 4)
    assert (final["bytes_done"], final["bytes_total"]) == (None, None)


def test_each_model_pass_counts_the_photo_shots_it_looks_at(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    three_stills(make_roll)
    opener = FakeOpener()
    detector, mask = fake_file("detector.onnx"), fake_file("mask.onnx", 80)
    embedder = fake_file("embedder.onnx", 96)
    place(settings.models_dir, detector, mask, embedder)
    model_signals = (
        FakeModelSignal("faces", (detector,), opener=opener),
        FakeModelSignal("subject", (mask,), opener=opener),
    )
    look_alikes = FakeLookAlikes((embedder,), opener=opener, angles=(0, 90, 180))
    clock = Watching(settings.progress_dir)
    writer = ProgressWriter(settings.progress_dir, RunKind.ANALYSIS, roll=ROLL, clock=clock)

    analyse_roll(
        settings,
        catalogue,
        ROLL,
        progress=writer,
        model_signals=model_signals,
        look_alikes=look_alikes,
        open_model=opener,
    )
    clock.look()

    counted = [
        (data["files_done"], data["files_total"])
        for data in clock.seen
        if data["phase"] == "analysing" and data["files_total"] is not None
    ]
    # Every shot once, then the three photos again for each model pass, the look-alikes' last:
    # never a long silence.
    first = [(done, 4) for done in range(5)]
    again = [(done, 3) for done in range(4)]
    assert counted == [*first, *again, *again, *again]
    final = clock.seen[-1]
    assert (final["phase"], final["files_done"], final["files_total"]) == ("finished", 4, 4)


def test_a_failed_analysis_ends_failed_with_its_message_and_hint(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    three_stills(make_roll)
    folder = settings.inbox / ROLL
    for path in (folder, *folder.rglob("*")):
        path.chmod(path.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(folder)
    writer = ProgressWriter(settings.progress_dir, RunKind.ANALYSIS, roll=ROLL)

    with pytest.raises(RollFolderMissingError) as caught:
        analyse_roll(settings, catalogue, ROLL, progress=writer, model_signals=(), look_alikes=None)

    [data] = records(settings)
    assert data["phase"] == "failed"
    assert data["error"] == {
        "message": caught.value.message,
        "hint": caught.value.hint,
        "phase": "analysing",
    }


def test_without_a_writer_an_analysis_writes_no_progress(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    three_stills(make_roll)

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert not settings.progress_dir.exists()


# --- the command ---------------------------------------------------------------------------


def test_the_command_writes_one_record_per_roll(settings: Settings, make_roll: MakeRoll) -> None:
    three_stills(make_roll)

    assert run(["analyse", ROLL], settings) == 0

    [data] = records(settings)
    assert (data["kind"], data["roll"], data["phase"]) == ("analysis", ROLL, "finished")
    assert (data["source_label"], data["source_path"]) == (None, None)


def test_pending_writes_a_record_for_each_roll(settings: Settings, make_roll: MakeRoll) -> None:
    three_stills(make_roll, ROLL)
    three_stills(make_roll, OTHER, seed=10)

    assert run(["analyse", "--pending"], settings) == 0

    assert sorted(data["roll"] for data in records(settings)) == [ROLL, OTHER]
    assert {data["phase"] for data in records(settings)} == {"finished"}


def test_pending_with_nothing_waiting_still_writes_a_finished_record(
    settings: Settings, catalogue: Catalogue
) -> None:
    assert run(["analyse", "--pending"], settings) == 0

    [data] = records(settings)
    assert (data["kind"], data["roll"], data["phase"]) == ("analysis", None, "finished")
    assert (data["files_done"], data["files_total"]) == (0, 0)


def test_a_roll_that_fails_under_pending_ends_failed(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    three_stills(make_roll, ROLL)
    folder = settings.inbox / ROLL
    for path in (folder, *folder.rglob("*")):
        path.chmod(path.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(folder)

    assert run(["analyse", "--pending"], settings) == 1

    [data] = records(settings)
    assert (data["roll"], data["phase"]) == (ROLL, "failed")
    assert data["error"]["message"].startswith(f"Couldn't analyse roll {ROLL!r}")


def test_rerank_writes_no_record(settings: Settings, make_roll: MakeRoll) -> None:
    three_stills(make_roll)
    run(["analyse", ROLL], settings)
    for path in settings.progress_dir.iterdir():
        path.unlink()

    assert run(["analyse", ROLL, "--rerank"], settings) == 0

    assert records(settings) == []


def test_the_command_prints_the_progress_warning(
    settings: Settings, make_roll: MakeRoll, capsys: pytest.CaptureFixture[str]
) -> None:
    three_stills(make_roll)
    settings.progress_dir.write_text("a file where the folder should be")

    assert run(["analyse", ROLL], settings) == 0

    err = capsys.readouterr().err
    assert err.count("warning: Couldn't write this run's progress") == 1
