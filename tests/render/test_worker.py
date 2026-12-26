"""Working off the queue: turns, kills, failures, and shots that go away meanwhile."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from typing import NamedTuple

import numpy as np
import pytest
from PIL import Image

import image_roll.cli
from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_DARKTABLE_CLI,
    ENV_EXIFTOOL,
    ENV_PHOTOS_ROOT,
    Settings,
)
from image_roll.edit.shape import WHOLE, Rect
from image_roll.heavy_work import analysis_turn, render_turn
from image_roll.lut.errors import ExportError
from image_roll.promote.promote import promote_roll
from image_roll.render import worker as worker_module
from image_roll.render.errors import RenderError, Why
from image_roll.render.queue import STARTS_AT_MOST, Entry, Queue, Standing
from image_roll.render.reduced import (
    Unplaced,
    measured_file,
    measured_with,
    reduced,
    reduced_file,
    size_of,
    write_reduced_apart,
)
from image_roll.render.run import render_file, render_roll
from image_roll.render.worker import work_off
from image_roll.retention.remove import remove_roll
from tests.edit.test_place import jpg_of, raw_of
from tests.lut.scenes import scene as made_up
from tests.promote.rolls import ROLL, BuiltRoll
from tests.render.conftest import originals
from tests.render.stub import StubEngine, StubExiftool, picture
from tests.render.test_run import DNG, RAF, sha256_of
from tests.support.decisions import keep_all_but

JPG = "DCIM/100TEST/IMG_0001.JPG"
#: The built roll is not analysed.
NO_PREVIEW = Path("no-preview.jpg")


@pytest.fixture
def queue(settings: Settings) -> Queue:
    return Queue(settings)


@pytest.fixture(autouse=True)
def _short_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker_module, "_AGAIN_SECONDS", 0.02)


def ask(queue: Queue, built: BuiltRoll, *paths: str) -> None:
    for path in paths:
        queue.ask(built.name, sha256_of(built, path))


def standing(queue: Queue, built: BuiltRoll, path: str) -> Entry | None:
    return queue.look(built.name, sha256_of(built, path))


def is_ready(settings: Settings, built: BuiltRoll, path: str) -> bool:
    picture = reduced_file(settings, built.name, sha256_of(built, path))
    return size_of(picture) is not None and measured_with(picture, NO_PREVIEW) is not None


def cached(settings: Settings) -> set[str]:
    return {path.name for path in settings.previews.rglob("*") if path.is_file()}


def rendered(stub: StubEngine) -> list[str]:
    return [call["raw_sha256"] for call in stub.calls]


def until(happened: Callable[[], bool]) -> None:
    deadline = monotonic() + 30
    while not happened():
        assert monotonic() < deadline, "it did not happen within 30 seconds"
        sleep(0.01)


# --- what a run does -----------------------------------------------------------------------


def test_a_request_gives_a_render_and_its_reduced_picture(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    stub.makes(picture(2000, 3000))
    ask(queue, built, RAF)
    before = originals(settings)
    said: list[str] = []

    work_off(settings, said.append)

    sha256 = sha256_of(built, RAF)
    assert render_file(settings, ROLL, sha256).is_file()
    assert size_of(reduced_file(settings, ROLL, sha256)) == (2048, 1365)
    content = reduced_file(settings, ROLL, sha256).read_bytes()[16:]
    shown = np.frombuffer(content, dtype="<u2").reshape(1365, 2048, 3)
    assert np.array_equal(shown, reduced(picture(2000, 3000)))
    assert standing(queue, built, RAF) is None and queue.is_empty()
    assert [line.partition(": ready after")[0] for line in said] == [f"IMG_0001.RAF of roll {ROLL}"]
    assert originals(settings) == before
    assert not settings.render_scratch.exists()


def test_the_photo_asked_for_last_is_prepared_first(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF, DNG)
    work_off(settings)
    assert rendered(stub) == [sha256_of(built, DNG), sha256_of(built, RAF)]


def test_an_empty_queue_is_no_work(settings: Settings, stub: StubEngine) -> None:
    """It touches nothing of the dataset, whose disks may sleep or be away."""
    shutil.rmtree(settings.previews)
    work_off(settings)
    assert stub.calls == []


def test_a_photo_that_is_ready_is_not_rendered_again(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF)
    work_off(settings)
    path = reduced_file(settings, ROLL, sha256_of(built, RAF))
    made = path.stat().st_mtime_ns
    ask(queue, built, RAF)
    work_off(settings)
    assert len(stub.calls) == 1
    assert path.stat().st_mtime_ns == made
    assert queue.is_empty()


def test_a_render_that_is_there_gets_its_picture_without_darktable(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    render_roll(settings, catalogue, ROLL, [RAF])
    ask(queue, built, RAF)
    work_off(replace(settings, darktable_cli="/nowhere/darktable-cli"))
    assert is_ready(settings, built, RAF)
    assert len(stub.calls) == 1


@pytest.mark.parametrize("render", ["there", "gone"])
def test_a_picture_from_before_its_tones_were_kept_gets_them(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue, render: str
) -> None:
    ask(queue, built, RAF)
    work_off(settings)
    sha256 = sha256_of(built, RAF)
    measured = measured_file(reduced_file(settings, ROLL, sha256))
    kept = measured.read_bytes()
    measured.unlink()
    if render == "gone":
        render_file(settings, ROLL, sha256).unlink()

    ask(queue, built, RAF)
    work_off(settings)

    assert measured.read_bytes() == kept
    assert len(stub.calls) == (1 if render == "there" else 2)


def test_the_place_is_measured_against_the_shots_preview(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    """Before the analysis there is no preview. Asked for after it, the RAW gets its place, and
    needs no second render."""
    photo = made_up(1)
    stub.makes(np.repeat(np.repeat(raw_of(photo), 2, axis=0), 2, axis=1))
    picture_file = reduced_file(settings, ROLL, sha256_of(built, RAF))
    preview = cache_path(settings, ROLL, sha256_of(built, JPG), ProxySize.PREVIEW)
    said: list[str] = []
    ask(queue, built, RAF)
    work_off(settings, said.append)
    before = measured_with(picture_file, preview)
    assert before is not None and before.unplaced is Unplaced.NO_PREVIEW
    assert "can't be told" in said[-1] and str(preview) in said[-1]

    preview.parent.mkdir(parents=True)
    zoomed = Rect(0.25, 0.25, 0.5, 0.5)
    Image.fromarray(jpg_of(photo, zoomed, (1200, 800))).save(preview)
    ask(queue, built, RAF)
    work_off(settings, said.append)

    after = measured_with(picture_file, preview)
    assert after is not None and after.place is not None
    assert abs(after.place.width - 2) < 0.002
    assert "can't be told" not in said[-1]
    assert len(stub.calls) == 1


def test_a_disk_that_fails_under_the_preview_fails_the_request_and_the_next_one_measures(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    """A folder in its place, which can't be read as a file."""
    photo = made_up(1)
    stub.makes(np.repeat(np.repeat(raw_of(photo), 2, axis=0), 2, axis=1))
    preview = cache_path(settings, ROLL, sha256_of(built, JPG), ProxySize.PREVIEW)
    preview.mkdir(parents=True)
    ask(queue, built, RAF)
    work_off(settings)
    assert standing(queue, built, RAF) == Entry(Standing.FAILED, Why.DISK)

    preview.rmdir()
    Image.fromarray(jpg_of(photo, WHOLE, (1200, 800))).save(preview)
    ask(queue, built, RAF)
    work_off(settings)

    after = measured_with(reduced_file(settings, ROLL, sha256_of(built, RAF)), preview)
    assert after is not None and after.place is not None
    assert len(stub.calls) == 1


def test_a_raw_alone_is_the_whole_frame(settings: Settings, built: BuiltRoll, queue: Queue) -> None:
    ask(queue, built, DNG)
    work_off(settings)
    measured = measured_with(reduced_file(settings, ROLL, sha256_of(built, DNG)), None)
    assert measured is not None and measured.place == WHOLE


def test_a_damaged_render_is_made_again(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    """Its header and its length are right, so only reading it through finds the damage."""
    render_roll(settings, catalogue, ROLL, [RAF])
    path = render_file(settings, ROLL, sha256_of(built, RAF))
    content = bytearray(path.read_bytes())
    middle = len(content) // 2
    content[middle : middle + 2000] = b"\xff" * 2000
    path.write_bytes(content)
    ask(queue, built, RAF)
    work_off(settings)
    assert is_ready(settings, built, RAF)
    assert len(stub.calls) == 2


def test_the_command_works_off_the_queue(
    settings: Settings,
    built: BuiltRoll,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name, value in environment(settings).items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv(ENV_CATALOGUE_DB, raising=False)
    ask(queue, built, RAF)
    assert image_roll.cli.main(["render-queue"]) == 0
    assert "IMG_0001.RAF" in capsys.readouterr().out
    assert is_ready(settings, built, RAF)


# --- an analysis, and a render by hand ------------------------------------------------------


class Run(NamedTuple):
    """A run in a thread of its own."""

    thread: threading.Thread
    said: list[str]

    def ends(self) -> None:
        self.thread.join(60)
        assert not self.thread.is_alive()


def working(settings: Settings) -> Run:
    said: list[str] = []
    thread = threading.Thread(target=work_off, args=(settings, said.append), daemon=True)
    thread.start()
    return Run(thread, said)


@pytest.mark.parametrize("comes_during", [DNG, RAF], ids=["the first photo", "the next one"])
def test_an_analysis_waits_for_one_photo_and_the_queue_goes_on_after_it(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue, comes_during: str
) -> None:
    """The DNG is asked for last, so it is first."""
    stub.goes("waits", sha256_of(built, comes_during))
    ask(queue, built, RAF, DNG)
    waits, runs, ends = threading.Event(), threading.Event(), threading.Event()

    def analyse() -> None:
        with analysis_turn(settings, alive=waits.set):
            runs.set()
            ends.wait(60)

    run = working(settings)
    stub.wait_until_held()
    done_before = len(stub.calls)
    analysis = threading.Thread(target=analyse, daemon=True)
    analysis.start()
    assert waits.wait(30) and not runs.is_set()
    assert standing(queue, built, comes_during) == Entry(Standing.PREPARING)

    stub.let_go()
    assert runs.wait(30)
    # The photo it waited for is ready, and the queue starts no other while it runs.
    assert is_ready(settings, built, comes_during)
    if comes_during == DNG:
        until(lambda: bool(run.said) and run.said[-1].startswith("Waiting"))
        assert standing(queue, built, RAF) == Entry(Standing.WAITING)
    assert len(stub.calls) == done_before
    ends.set()
    analysis.join(30)
    run.ends()
    assert is_ready(settings, built, RAF) and is_ready(settings, built, DNG)
    assert queue.is_empty()


def test_the_queue_waits_for_an_analysis_that_runs_and_then_starts_by_itself(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF)
    with analysis_turn(settings):
        run = working(settings)
        until(lambda: bool(run.said))
        # Asked for during the wait, so it is the one a person looks at now.
        ask(queue, built, DNG)
        assert stub.calls == []
    run.ends()
    assert rendered(stub) == [sha256_of(built, DNG), sha256_of(built, RAF)]
    assert sum(line.startswith("Waiting") for line in run.said) == 1


def test_darktable_holds_the_turn_so_nothing_starts_beside_one_that_is_left(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF)
    work_off(settings)
    lock = settings.heavy_work_lock.stat().st_ino
    assert [lock in call["open"] for call in stub.calls] == [True]


def test_the_queue_waits_for_a_render_started_by_hand(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF)
    with render_turn(settings):
        run = working(settings)
        until(lambda: bool(run.said))
        assert stub.calls == []
    run.ends()
    assert is_ready(settings, built, RAF)


# --- what fails ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("how", "why"),
    [
        ("nothing", Why.NO_PICTURE),
        ("cut short", Why.NO_PICTURE),
        ("killed", Why.MEMORY),
    ],
)
def test_a_photo_darktable_fails_on_says_why_and_the_others_go_on(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue, how: str, why: Why
) -> None:
    stub.goes(how, sha256_of(built, DNG))
    ask(queue, built, RAF, DNG)
    work_off(settings)
    assert standing(queue, built, DNG) == Entry(Standing.FAILED, why)
    assert is_ready(settings, built, RAF)
    # Asked for again, it is tried again.
    stub.goes("well", sha256_of(built, DNG))
    ask(queue, built, DNG)
    work_off(settings)
    assert is_ready(settings, built, DNG) and standing(queue, built, DNG) is None


def test_a_missing_darktable_fails_every_photo_and_leaves_no_request(
    settings: Settings, built: BuiltRoll, queue: Queue
) -> None:
    """A request left there would start the service again at once, and for ever."""
    ask(queue, built, RAF, DNG)
    work_off(replace(settings, darktable_cli="/nowhere/darktable-cli"))
    for path in (RAF, DNG):
        assert standing(queue, built, path) == Entry(Standing.FAILED, Why.PROGRAM)
    assert queue.is_empty()


def test_a_missing_exiftool_says_so(settings: Settings, built: BuiltRoll, queue: Queue) -> None:
    ask(queue, built, RAF)
    work_off(replace(settings, exiftool="/nowhere/exiftool"))
    assert standing(queue, built, RAF) == Entry(Standing.FAILED, Why.PROGRAM)


def test_an_exiftool_that_cannot_write_the_copy_says_so(
    settings: Settings, built: BuiltRoll, queue: Queue, exiftool: StubExiftool
) -> None:
    exiftool.goes("cannot read")
    ask(queue, built, RAF)
    work_off(settings)
    assert standing(queue, built, RAF) == Entry(Standing.FAILED, Why.UNKNOWN)


def test_a_dataset_that_is_not_mounted_fails_the_run_and_the_request_goes_on_after_it(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    """A run that ends well would be started again at once, as the request is still there. One
    that fails is started after a pause, however often, and no try is counted."""
    ask(queue, built, RAF)
    away = settings.previews.rename(settings.photos_root / "away")
    for _ in range(STARTS_AT_MOST + 2):
        with pytest.raises(RenderError, match="The requests are kept") as caught:
            work_off(settings)
        assert "mounted" in (caught.value.hint or "")
    assert standing(queue, built, RAF) == Entry(Standing.WAITING)
    assert not settings.previews.exists() and stub.calls == []

    away.rename(settings.previews)
    work_off(settings)
    assert is_ready(settings, built, RAF)


def test_something_that_only_looks_like_a_request_fails_the_run_once_the_work_is_done(
    settings: Settings, built: BuiltRoll, queue: Queue
) -> None:
    """systemd starts the command for it. The failure keeps that to once in 30 seconds."""
    ask(queue, built, RAF)
    folder = queue.folder / f"{'9' * 64}.{ROLL}.request"
    folder.mkdir()
    with pytest.raises(RenderError, match="looks like a request") as caught:
        work_off(settings)
    assert str(folder) in caught.value.message
    assert is_ready(settings, built, RAF)


def test_a_missing_catalogue_is_not_made(settings: Settings, queue: Queue) -> None:
    queue.ask(ROLL, "1" * 64)
    work_off(settings)
    assert queue.look(ROLL, "1" * 64) == Entry(Standing.FAILED, Why.DISK)
    assert not settings.catalogue_db.exists()


@pytest.mark.parametrize(("change", "why"), [("other", Why.CHANGED), ("gone", Why.DISK)])
def test_an_original_that_changed_or_is_missing_says_so(
    settings: Settings, built: BuiltRoll, queue: Queue, change: str, why: Why
) -> None:
    path = settings.inbox / ROLL / RAF
    path.parent.chmod(0o755)
    path.chmod(0o644)
    if change == "gone":
        path.unlink()
    else:
        path.write_bytes(b"other bytes")
    ask(queue, built, RAF)
    work_off(settings)
    assert standing(queue, built, RAF) == Entry(Standing.FAILED, why)


def test_a_full_disk_before_the_render_says_so(
    settings: Settings, built: BuiltRoll, stub: StubEngine, queue: Queue, full: Callable[[], None]
) -> None:
    ask(queue, built, RAF, DNG)
    full()
    work_off(settings)
    for path in (RAF, DNG):
        assert standing(queue, built, path) == Entry(Standing.FAILED, Why.NO_ROOM)
    assert stub.calls == [] and queue.is_empty()


@pytest.fixture
def full(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    def now() -> None:
        usage = shutil.disk_usage("/")
        monkeypatch.setattr(shutil, "disk_usage", lambda path: usage._replace(free=1000))

    return now


def test_a_disk_that_fills_up_under_the_reduced_picture_keeps_the_render(
    settings: Settings,
    built: BuiltRoll,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = write_reduced_apart

    def refuse(render: Path, target: Path, camera: Path | None) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(worker_module, "write_reduced_apart", refuse)
    ask(queue, built, RAF)
    work_off(settings)
    assert standing(queue, built, RAF) == Entry(Standing.FAILED, Why.NO_ROOM)
    # With room again, no second render is needed.
    monkeypatch.setattr(worker_module, "write_reduced_apart", real)
    ask(queue, built, RAF)
    work_off(settings)
    assert is_ready(settings, built, RAF) and len(stub.calls) == 1


def test_a_render_that_is_never_readable_is_given_up(
    settings: Settings,
    built: BuiltRoll,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def cannot(render: Path, target: Path, camera: Path | None) -> None:
        raise ExportError("part of the picture is missing")

    monkeypatch.setattr(worker_module, "write_reduced_apart", cannot)
    ask(queue, built, RAF)
    work_off(settings)
    assert standing(queue, built, RAF) == Entry(Standing.FAILED, Why.NO_PICTURE)
    assert len(stub.calls) == 2


def test_an_unexpected_error_costs_one_photo_and_is_logged(
    settings: Settings,
    built: BuiltRoll,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    real = write_reduced_apart

    def once(render: Path, target: Path, camera: Path | None) -> None:
        monkeypatch.setattr(worker_module, "write_reduced_apart", real)
        raise ZeroDivisionError("a mistake in the code")

    monkeypatch.setattr(worker_module, "write_reduced_apart", once)
    ask(queue, built, RAF, DNG)
    work_off(settings)
    assert standing(queue, built, DNG) == Entry(Standing.FAILED, Why.UNKNOWN)
    assert is_ready(settings, built, RAF)
    assert "ZeroDivisionError" in caplog.text


# --- shots that go away --------------------------------------------------------------------


def test_a_shot_removed_before_its_turn_leaves_nothing(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF)
    catalogue.remove_roll(built.roll.id, actor="test")  # The request came during the removal.
    said: list[str] = []
    work_off(settings, said.append)
    assert stub.calls == []
    assert standing(queue, built, RAF) is None
    assert "left out" in said[0]


def test_a_roll_approved_before_its_turn_is_left_out(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    ask(queue, built, RAF)
    keep_all_but(catalogue, built.roll.id)
    promote_roll(catalogue, settings, ROLL)
    work_off(settings)
    assert stub.calls == []
    assert standing(queue, built, RAF) is None


def test_a_roll_removed_during_the_render_leaves_nothing_behind(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    stub.goes("waits")
    ask(queue, built, RAF)
    run = working(settings)
    stub.wait_until_held()
    remove_roll(catalogue, settings, ROLL)
    stub.let_go()
    run.ends()
    assert "left out" in run.said[-1]
    assert cached(settings) == set()
    assert {path.name for path in queue.folder.iterdir()} == {".lock", ".worker"}


def test_a_roll_removed_while_the_picture_is_reduced_leaves_nothing_behind(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def removed_meanwhile(render: Path, target: Path, camera: Path | None) -> None:
        remove_roll(catalogue, settings, ROLL)
        target.parent.mkdir(parents=True)
        target.write_bytes(b"made after the clean-up")
        measured_file(target).write_bytes(b"so was this")

    monkeypatch.setattr(worker_module, "write_reduced_apart", removed_meanwhile)
    ask(queue, built, RAF)
    work_off(settings)
    assert cached(settings) == set()
    assert queue.is_empty() and standing(queue, built, RAF) is None


# --- a kill at each step -------------------------------------------------------------------


def environment(settings: Settings) -> dict[str, str]:
    return {
        ENV_PHOTOS_ROOT: str(settings.photos_root),
        ENV_DARKTABLE_CLI: settings.darktable_cli,
        ENV_EXIFTOOL: settings.exiftool,
    }


#: Runs the command, and kills the process without a word before or after one of its steps.
_KILLED = """
import os, signal, sys
from image_roll import cli
from image_roll.render import queue, reduced, run, worker

def dies(*args, **options):
    os.kill(os.getpid(), signal.SIGKILL)

step = sys.argv[1]
if step == "after it is taken":
    worker.render_one = dies
elif step == "after darktable":
    run.tiff_fault = dies
elif step == "before the render has its name":
    run._flush = dies
elif step == "after the render":
    worker.write_reduced_apart = dies
elif step == "before the reduced picture has its name":
    os.fsync, real = (lambda descriptor: real(descriptor)), os.fsync
    def dies_there(render, target, camera, write=reduced.write_reduced):
        os.fsync = dies
        write(render, target, camera)
    worker.write_reduced_apart = dies_there
elif step == "between what was measured and the reduced picture":
    def dies_there(render, target, camera):
        real = reduced._write
        def first(path, *parts):
            real(path, *parts)
            dies()
        reduced._write = first
        reduced.write_reduced(render, target, camera)
    worker.write_reduced_apart = dies_there
elif step == "before the request is taken away":
    queue.Queue.done = dies
elif step == "before the failure is kept":
    queue.Queue.fail = dies
elif step == "after the failure is kept":
    def dies_between(self, request, why):
        self._write(request.name + queue.FAILED, {"why": why.value})
        dies()
    queue.Queue._failed = dies_between
cli.main(["render-queue"])
"""


@pytest.mark.parametrize(
    ("step", "renders"),
    [
        ("after it is taken", 1),
        ("after darktable", 2),
        ("before the render has its name", 2),
        ("after the render", 1),
        ("before the reduced picture has its name", 1),
        ("between what was measured and the reduced picture", 1),
        ("before the request is taken away", 1),
        ("before the failure is kept", 2),
        ("after the failure is kept", 2),
    ],
)
def test_a_kill_at_any_step_loses_no_request(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    stub: StubEngine,
    queue: Queue,
    step: str,
    renders: int,
) -> None:
    before = originals(settings)
    if "failure" in step:
        stub.goes("nothing")
    ask(queue, built, RAF)
    env = {name: value for name, value in os.environ.items() if name != ENV_CATALOGUE_DB}
    killed = subprocess.run(
        [sys.executable, "-c", _KILLED, step],
        env=env | environment(settings),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert killed.returncode == -signal.SIGKILL, killed.stderr

    # The request is there, so systemd starts the command again. Nothing half made has a name.
    assert not queue.is_empty()
    assert standing(queue, built, RAF) == Entry(Standing.WAITING)
    reduced_there = is_ready(settings, built, RAF)
    assert reduced_there == (step == "before the request is taken away")

    stub.goes("well")
    work_off(settings)
    assert is_ready(settings, built, RAF)
    assert queue.is_empty() and standing(queue, built, RAF) is None
    assert len(stub.calls) == renders
    sha256 = sha256_of(built, RAF)
    assert cached(settings) == {
        render_file(settings, ROLL, sha256).name,
        reduced_file(settings, ROLL, sha256).name,
        measured_file(reduced_file(settings, ROLL, sha256)).name,
    }
    assert not settings.render_scratch.exists()
    assert originals(settings) == before
