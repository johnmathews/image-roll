"""The kept photos that are prepared before anyone opens them (``docs/render.md`` §10.6)."""

from __future__ import annotations

import errno
import hashlib
import io
import os
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from time import monotonic, sleep, time
from typing import Any

import pytest

from image_roll.catalogue.analysis_models import AnalysisGroupDraft, GroupKind, ShotAnalysisDraft
from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.edit import Edit, version_of
from image_roll.catalogue.models import (
    Decision,
    FileKind,
    Roll,
    ScannedFile,
    ShotDraft,
    ShotShape,
)
from image_roll.catalogue.store import Catalogue
from image_roll.cli import build_parser
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import analysis_turn, render_turn
from image_roll.originals import locate_original
from image_roll.progress.record import Phase, RunKind
from image_roll.progress.writer import ProgressWriter
from image_roll.promote.promote import promote_roll
from image_roll.quiet_hours import QuietHours
from image_roll.render import ahead as ahead_module
from image_roll.render import reduced as reduced_module
from image_roll.render import run as run_module
from image_roll.render import worker as worker_module
from image_roll.render.ahead import Ahead, Count, wake_for, wake_for_edit, wake_if_due
from image_roll.render.errors import FileNotRenderedError, RenderError, Why
from image_roll.render.queue import (
    NOBODY_AT_WORK_SECONDS,
    STARTS_AT_MOST,
    WAKE,
    WAKE_AHEAD,
    Entry,
    Queue,
    Standing,
)
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import measured_file, reduced_file, size_of
from image_roll.render.run import render_file, render_roll
from image_roll.render.worker import work_off
from image_roll.retention.remove import remove_roll
from tests.finished.killed import kill_at
from tests.promote.rolls import BuiltRoll, make_read_only
from tests.render.conftest import originals
from tests.render.stub import StubEngine

ROLL = "2026-12-01_test_01"
#: Read before a fixture sets it to 0 for the tests.
MARGIN = ahead_module.ROOM_FOR_A_CARD
MARGIN_BESIDE = ahead_module.ROOM_BESIDE_THE_CATALOGUE


@pytest.fixture(autouse=True)
def _short_waits_and_any_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker_module, "_AGAIN_SECONDS", 0.02)
    # The disk of a test server may be smaller than the margin.
    monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", 0)
    monkeypatch.setattr(ahead_module, "ROOM_BESIDE_THE_CATALOGUE", 0)


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """At any hour of the day that the tests run."""
    return replace(settings, quiet_hours=QuietHours.read("none"))


@pytest.fixture
def queue(settings: Settings) -> Queue:
    return Queue(settings)


@dataclass(frozen=True, slots=True)
class Raws:
    """A roll of RAW files alone, IMG_0000 and on, in the order of their capture."""

    roll: Roll
    shots: tuple[int, ...]
    sha256s: tuple[str, ...]

    def path(self, settings: Settings, number: int) -> Path:
        return settings.inbox / self.roll.name / f"IMG_{number:04}.RAF"

    def ready(self, settings: Settings) -> list[int]:
        """The numbers of those whose reduced picture is there with its file."""
        found = [reduced_file(settings, self.roll.name, sha256) for sha256 in self.sha256s]
        return [n for n, each in enumerate(found) if size_of(each) and measured_file(each).exists()]


def raws(settings: Settings, catalogue: Catalogue, count: int = 3, name: str = ROLL) -> Raws:
    drafts = []
    for number in range(count):
        content = f"{name}:{number}".encode() * 40
        path = settings.inbox / name / f"IMG_{number:04}.RAF"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        file = ScannedFile(
            PurePosixPath(path.name),
            len(content),
            hashlib.sha256(content).hexdigest(),
            FileKind.RAW,
            "raf",
        )
        drafts.append(ShotDraft(path.stem, ShotShape.RAW, (file,)))
    make_read_only(settings.inbox / name)
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    shots = tuple(shot.id for shot in catalogue.list_shots(roll.id))
    return Raws(roll, shots, tuple(draft.files[0].sha256 for draft in drafts))


def keep(settings: Settings, catalogue: Catalogue, roll: Raws, *numbers: int) -> None:
    """As the app does it."""
    shots = [roll.shots[number] for number in numbers or range(len(roll.shots))]
    for shot in shots:
        catalogue.set_decision(shot, Decision.KEEP, actor="test")
    wake_for(settings, catalogue, shots)


def rendered(stub: StubEngine, roll: Raws) -> list[int]:
    return [roll.sha256s.index(call["raw_sha256"]) for call in stub.calls]


def run(settings: Settings) -> list[str]:
    said: list[str] = []
    work_off(settings, said.append)
    return said


def notes(queue: Queue) -> list[str]:
    return sorted(path.name for path in queue.folder.glob("*.ahead"))


def left(queue: Queue) -> set[str]:
    return {path.name for path in queue.folder.iterdir()} - {".lock", ".worker"}


def renders(settings: Settings) -> list[str]:
    """Those that are half made too."""
    return [path.name for path in settings.previews.rglob("*.tif")]


def command(settings: Settings, *arguments: str) -> int:
    """What a person types."""
    args = build_parser().parse_args(list(arguments))
    code: int = args.handler(args, settings)
    return code


class Working:
    """A run in a thread of its own."""

    def __init__(self, settings: Settings) -> None:
        self.said: list[str] = []
        self._thread = threading.Thread(
            target=work_off, args=(settings, self.said.append), daemon=True
        )
        self._thread.start()

    def ends(self) -> list[str]:
        self._thread.join(60)
        assert not self._thread.is_alive()
        return self.said


def until(happened: Callable[[], bool]) -> None:
    deadline = monotonic() + 30
    while not happened():
        assert monotonic() < deadline, "it did not happen within 30 seconds"
        sleep(0.01)


# --- what is prepared, and in which order -------------------------------------------------------


def test_the_kept_photos_are_prepared_and_nothing_else_is_left(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 4)
    before = originals(settings)
    keep(settings, catalogue, roll, 0, 1, 3)

    said = run(settings)

    assert roll.ready(settings) == [0, 1, 3] and rendered(stub, roll) == [0, 1, 3]
    assert [line.partition(" after")[0] for line in said] == [
        f"IMG_000{n}.RAF of roll {ROLL}: ready ahead of time" for n in (0, 1, 3)
    ]
    # Not the renders of 200 MB. And no wake, or systemd would start the command for ever.
    assert renders(settings) == [] and left(queue) == set()
    assert originals(settings) == before
    keep(settings, catalogue, roll, 0)
    assert run(settings) == [] and left(queue) == set()


def groups(shots: Sequence[Sequence[tuple[int, int | None]]]) -> list[AnalysisGroupDraft]:
    return [
        AnalysisGroupDraft(
            GroupKind.BURST, tuple(ShotAnalysisDraft(shot, rank=rank) for shot, rank in group)
        )
        for group in shots
    ]


def test_they_come_in_the_order_of_the_sheet(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    """The groups in their order, the best of each first, then those without a rank, and at the
    end what the analysis left out."""
    roll = raws(settings, catalogue, 5)
    a, b, c, d, e = roll.shots
    catalogue.replace_roll_analysis(roll.roll.id, groups([[(d, None), (e, 1)], [(a, 2), (b, 1)]]))
    keep(settings, catalogue, roll)
    run(settings)
    assert rendered(stub, roll) == [4, 3, 1, 0, 2]
    assert c == roll.shots[2]


def test_the_newest_roll_comes_first(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    old = raws(settings, catalogue, 1)
    new = raws(settings, catalogue, 1, "2026-12-02_test_01")
    keep(settings, catalogue, old)
    keep(settings, catalogue, new)
    run(settings)
    assert [call["raw_sha256"] for call in stub.calls] == [*new.sha256s, *old.sha256s]


def test_a_keep_that_is_taken_back_before_its_turn_is_skipped(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    roll = raws(settings, catalogue, 3)
    keep(settings, catalogue, roll)
    stub.goes("waits", roll.sha256s[0])
    working = Working(settings)
    stub.wait_until_held()
    catalogue.set_decision(roll.shots[1], Decision.UNDECIDED, actor="test")
    stub.let_go()
    working.ends()
    assert rendered(stub, roll) == [0, 2]


def test_a_photo_that_is_kept_as_the_run_ends_is_prepared_too(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app sees the wake and writes none, just before the command takes it away."""
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    real = Queue.rest
    rested: list[str] = []

    def rest(queue: Queue, which: str) -> None:
        if not rested:
            keep(settings, catalogue, roll, 1)
        rested.append(which)
        real(queue, which)

    monkeypatch.setattr(Queue, "rest", rest)
    run(settings)
    assert rested == [WAKE_AHEAD, WAKE_AHEAD]
    assert roll.ready(settings) == [0, 1] and left(queue) == set()


def test_a_render_that_was_there_stays(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    """A person made it. It also saves darktable its work."""
    roll = raws(settings, catalogue, 1)
    render_roll(settings, catalogue, ROLL)
    keep(settings, catalogue, roll)
    run(settings)
    assert roll.ready(settings) == [0] and len(stub.calls) == 1
    assert renders(settings) == [render_file(settings, ROLL, roll.sha256s[0]).name]


def test_renders_of_another_recipe_stay(settings: Settings, catalogue: Catalogue) -> None:
    roll = raws(settings, catalogue, 1)
    other = render_file(settings, ROLL, roll.sha256s[0], replace(RECIPE, options=("--other",)))
    other.parent.mkdir(parents=True)
    other.write_bytes(b"a person's")
    keep(settings, catalogue, roll)
    run(settings)
    assert roll.ready(settings) == [0] and renders(settings) == [other.name]


# --- what goes first ------------------------------------------------------------------------------


def test_a_photo_that_someone_opens_stops_the_one_under_way(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 4)
    keep(settings, catalogue, roll, 0, 1)
    stub.goes("held", roll.sha256s[0])  # For ever: only a stop ends it.
    working = Working(settings)
    stub.wait_until_held()
    stub.goes("well", roll.sha256s[0])
    queue.ask(ROLL, roll.sha256s[3])
    said = working.ends()
    assert rendered(stub, roll) == [0, 3, 0, 1]
    assert "stopped" in said[0] and "someone opened another photo" in said[0]
    assert roll.ready(settings) == [0, 1, 3] and left(queue) == set()
    assert not settings.render_scratch.exists()


def test_the_photo_under_way_goes_on_when_it_is_the_one_that_is_opened(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    stub.goes("waits")
    working = Working(settings)
    stub.wait_until_held()
    queue.ask(ROLL, roll.sha256s[0])
    assert queue.look(ROLL, roll.sha256s[0]) == Entry(Standing.PREPARING)
    sleep(2.5)  # It asks about once a second whether to stop.
    stub.let_go()
    working.ends()
    assert len(stub.calls) == 1 and roll.ready(settings) == [0]
    assert left(queue) == set()


def test_an_analysis_stops_the_photo_under_way_and_the_rest_waits_for_it(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    stub.goes("held", roll.sha256s[0])
    working = Working(settings)
    stub.wait_until_held()
    stub.goes("well", roll.sha256s[0])
    with analysis_turn(settings, longest_wait=20):
        until(lambda: len(working.said) == 2)
        assert "an analysis is waiting" in working.said[0]
        assert working.said[1].startswith("Waiting")
        assert len(stub.calls) == 1 and roll.ready(settings) == [] and notes(queue) == []
    working.ends()
    assert rendered(stub, roll) == [0, 0, 1] and roll.ready(settings) == [0, 1]


def test_however_often_a_photo_gives_way_it_is_not_given_up(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    ahead = Ahead(settings, queue)
    queue.wake(WAKE_AHEAD)
    for _ in range(STARTS_AT_MOST + 1):
        kept = ahead.next()
        assert kept is not None
        ahead.start(kept)
        ahead.gave_way()
    run(settings)
    assert roll.ready(settings) == [0]


# --- the quiet hours and the switch ---------------------------------------------------------------


def quiet_now(settings: Settings) -> Settings:
    now = datetime.now(UTC)
    hours = f"{now - timedelta(hours=1):%H:%M}-{now + timedelta(hours=1):%H:%M}"
    return replace(settings, quiet_hours=QuietHours.read(hours, "UTC"))


def test_nothing_is_prepared_in_the_quiet_hours_but_what_someone_opens(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    quiet = quiet_now(settings)
    keep(quiet, catalogue, roll)
    assert not wake_if_due(quiet) and not queue.is_woken(WAKE_AHEAD)

    queue.wake(WAKE_AHEAD)
    away = settings.previews.rename(settings.photos_root / "away")  # Not looked at.
    run(quiet)
    away.rename(settings.previews)
    assert left(queue) == set() and stub.calls == []

    queue.wake(WAKE_AHEAD)
    queue.ask(ROLL, roll.sha256s[1])
    run(quiet)
    assert roll.ready(settings) == [1] and left(queue) == set()

    # The upload's timer runs when they end.
    assert wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0, 1]
    assert not wake_if_due(settings)


def test_the_render_of_a_killed_run_goes_after_the_quiet_hours_and_not_in_them(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    """A restart at night starts the command, and a clean-up would wake the dataset's disks."""
    raws(settings, catalogue, 1)
    render = settings.previews / "renders-v1" / "ahead" / f"{'a' * 64}.recipe.tif"
    render.parent.mkdir(parents=True)
    render.write_bytes(b"a render")
    queue.wake(WAKE_AHEAD)
    run(quiet_now(settings))
    assert render.exists() and left(queue) == set()
    queue.wake(WAKE_AHEAD)
    run(settings)
    assert not render.exists()


def test_the_photo_under_way_stops_when_the_quiet_hours_begin(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    clock = [datetime(2026, 12, 26, 22, 59, 50, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return clock[0]

    monkeypatch.setattr(ahead_module, "datetime", Clock)
    stub.goes("held")
    hours = QuietHours.read("00:00-09:00", "Europe/Amsterdam")
    working = Working(replace(settings, quiet_hours=hours))
    stub.wait_until_held()
    clock[0] += timedelta(seconds=10)
    assert "the quiet hours have begun" in working.ends()[0]
    assert len(stub.calls) == 1 and left(queue) == set() and roll.ready(settings) == []


def test_the_switch_turns_it_off(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    off = replace(settings, prepare_ahead=False)
    keep(off, catalogue, roll)
    assert not wake_if_due(off) and not queue.folder.exists()
    queue.wake(WAKE_AHEAD)
    queue.ask(ROLL, roll.sha256s[0])
    run(off)
    assert roll.ready(settings) == [0] and left(queue) == set()


# --- what fails -----------------------------------------------------------------------------------


def test_a_photo_that_fails_is_not_tried_again_but_for_a_person(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 3)
    keep(settings, catalogue, roll)
    stub.goes("nothing", roll.sha256s[1])
    said = run(settings)
    assert rendered(stub, roll) == [0, 1, 2] and roll.ready(settings) == [0, 2]
    assert "not tried again" in said[1]
    # The app says nothing of it: nobody asked.
    assert queue.look(ROLL, roll.sha256s[1]) is None
    assert not wake_if_due(settings)
    keep(settings, catalogue, roll)
    assert run(settings) == [] and len(stub.calls) == 3

    stub.goes("well", roll.sha256s[1])
    queue.ask(ROLL, roll.sha256s[1])
    run(settings)
    assert roll.ready(settings) == [0, 1, 2] and left(queue) == set()


@pytest.mark.parametrize("what", ["its file", "the recipe"])
def test_a_failed_photo_is_tried_again_when_its_file_or_the_recipe_is_another_one(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    path = roll.path(settings, 0)
    content = path.read_bytes()
    path.parent.chmod(0o755)
    path.chmod(0o644)
    if what == "its file":
        path.write_bytes(b"damaged")
    else:
        stub.goes("nothing")
    run(settings)
    assert roll.ready(settings) == [] and not wake_if_due(settings)

    if what == "its file":
        path.unlink()
        path.write_bytes(content)
    else:
        (note,) = queue.folder.glob("*.ahead")
        note.write_text(note.read_text().replace(RECIPE.identity, "darktable-5.7.0-0123456789"))
        stub.goes("well")
    assert wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0] and left(queue) == set()


def test_an_original_that_is_missing_holds_up_no_other_and_is_tried_once_it_is_back(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    path = roll.path(settings, 0)
    path.parent.chmod(0o755)
    path.rename(settings.photos_root / "elsewhere")
    run(settings)
    assert roll.ready(settings) == [1] and not wake_if_due(settings)
    (settings.photos_root / "elsewhere").rename(path)
    assert wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0, 1]


@pytest.mark.parametrize("what", ["darktable", "room", "room beside the catalogue"])
def test_what_would_stop_any_photo_gives_up_none_and_is_said_once(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    roll = raws(settings, catalogue, 2)
    broken = settings
    with monkeypatch.context() as patched:
        if what == "darktable":
            broken = replace(settings, darktable_cli="/nowhere/darktable-cli")
        else:
            usage = shutil.disk_usage("/")._replace(free=50 * 1000**3)
            patched.setattr(shutil, "disk_usage", lambda path, usage=usage: usage)
            margin = "ROOM_FOR_A_CARD" if what == "room" else "ROOM_BESIDE_THE_CATALOGUE"
            patched.setattr(ahead_module, margin, 60 * 1000**3)
        keep(broken, catalogue, roll)
        said = run(broken)
        # One look and one line, not one for each photo.
        assert len(said) == 1 and "goes on later" in said[0]
        for _ in range(STARTS_AT_MOST + 1):
            keep(broken, catalogue, roll)
            assert not queue.is_woken(WAKE_AHEAD)  # The next keep starts no service.
            # The upload's timer looks again, and starts it when there is room.
            assert wake_if_due(broken) is (what == "darktable")
            assert run(broken) == []
        assert notes(queue) == [] and stub.calls == []
    assert wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0, 1] and left(queue) == set()
    keep(settings, catalogue, raws(settings, catalogue, 1, "2026-12-02_test_01"))
    assert queue.is_woken(WAKE_AHEAD)


def test_too_little_room_is_said_again_after_a_photo_that_had_it_failed(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)

    def without_room() -> list[str]:
        with monkeypatch.context() as patched:
            patched.setattr(ahead_module, "ROOM_FOR_A_CARD", 10**18)
            queue.wake(WAKE_AHEAD)
            return run(settings)

    assert "goes on later" in without_room()[0]
    assert without_room() == []
    stub.goes("nothing", roll.sha256s[0])
    stub.goes("nothing", roll.sha256s[1])
    queue.wake(WAKE_AHEAD)
    assert all("not tried again" in line for line in run(settings))
    keep(settings, catalogue, raws(settings, catalogue, 1, "2026-12-02_test_01"))
    assert "goes on later" in without_room()[0]


def test_the_room_for_a_card_keeps_no_person_waiting(
    settings: Settings,
    catalogue: Catalogue,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", 10**18)
    queue.ask(ROLL, roll.sha256s[1])
    said = run(settings)
    assert roll.ready(settings) == [1] and "for the next card" in said[1]


@pytest.mark.parametrize(
    ("dataset", "catalogues", "prepared"),
    [(99, 500, False), (101, 3, True), (500, 1, False)],
)
def test_100_gb_stay_free_where_the_rolls_are_and_2_beside_the_catalogue(
    settings: Settings,
    catalogue: Catalogue,
    monkeypatch: pytest.MonkeyPatch,
    dataset: int,
    catalogues: int,
    prepared: bool,
) -> None:
    """Two disks. The message has the same figures."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", MARGIN)
    monkeypatch.setattr(ahead_module, "ROOM_BESIDE_THE_CATALOGUE", MARGIN_BESIDE)
    usage = shutil.disk_usage("/")

    def disk_usage(path: Path) -> Any:
        free = dataset if Path(path).is_relative_to(settings.previews) else catalogues
        return usage._replace(free=free * 1000**3)

    monkeypatch.setattr(shutil, "disk_usage", disk_usage)
    said = run(settings)
    assert (roll.ready(settings) == [0]) is prepared
    if dataset < 100:
        assert "99 GB free" in said[0] and "leaves 100 GB for the next card" in said[0]
    if catalogues < 2:
        assert "1 GB free" in said[0] and "leaves 2 GB for the catalogue" in said[0]
        assert "card" not in said[0]


@pytest.mark.parametrize(
    "error",
    [
        FileNotRenderedError("Input/output error", why=Why.DISK),
        CatalogueBusyError("another process kept it locked"),
    ],
    ids=["the disk", "the catalogue"],
)
def test_a_passing_fault_ends_the_run_and_the_next_one_starts_with_another_photo(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    """A bad sector under one RAW file must hold up no other, and an outage gives up no photo."""
    roll = raws(settings, catalogue, 3)
    keep(settings, catalogue, roll)
    real = run_module.render_one

    def ill(
        settings: Settings, catalogue: Catalogue, roll_name: str, record: Any, **more: Any
    ) -> Any:
        if record.sha256 == roll.sha256s[0]:
            raise error
        return real(settings, catalogue, roll_name, record, **more)

    monkeypatch.setattr(worker_module, "render_one", ill)
    said = run(settings)
    assert len(said) == 1 and "goes on later" in said[0]
    assert stub.calls == [] and not queue.is_woken(WAKE_AHEAD)

    for _ in range(STARTS_AT_MOST - 1):
        assert wake_if_due(settings)
        run(settings)
        assert roll.ready(settings) == [1, 2]
    # Three times is enough.
    assert not wake_if_due(settings)


def test_a_picture_that_never_reads_back_is_not_made_for_ever(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    monkeypatch.setattr(ahead_module, "ready_picture", lambda *args: None)
    run(settings)
    assert len(stub.calls) == 1 and left(queue) == {notes(queue)[0]}
    assert not wake_if_due(settings)


def test_an_unexpected_error_costs_one_photo_and_is_logged(
    settings: Settings,
    catalogue: Catalogue,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    real = reduced_module.write_reduced_apart

    def once(*args: Any) -> None:
        monkeypatch.setattr(worker_module, "write_reduced_apart", real)
        raise ZeroDivisionError("a mistake in the code")

    monkeypatch.setattr(worker_module, "write_reduced_apart", once)
    run(settings)
    assert roll.ready(settings) == [1] and "ZeroDivisionError" in caplog.text
    assert renders(settings) == []


def test_without_a_note_no_photo_is_started(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A photo that takes the command down would be started for ever."""
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    real = Queue._write

    def full(queue: Queue, name: str, content: dict[str, object]) -> None:
        if name.endswith(".ahead"):
            raise OSError(28, "No space left on device")
        real(queue, name, content)

    monkeypatch.setattr(Queue, "_write", full)
    assert len(run(settings)) == 1
    # It says once that the disk is full.
    assert stub.calls == [] and left(queue) == {"ahead.paused"}


# --- a kill, a restart, a mount that is away ------------------------------------------------------


WORKER = "image_roll.render.worker"
AHEAD = "image_roll.render.ahead"


@pytest.mark.parametrize(
    "step",
    [
        f"before {AHEAD}:Ahead.start",
        f"after {AHEAD}:Ahead.start",
        "before image_roll.render.run:tiff_fault",
        f"after {WORKER}:render_one",
        f"after {WORKER}:write_reduced_apart",
        f"after {AHEAD}:Ahead.clean_up",
        "before image_roll.render.queue:Queue.done",
        "after image_roll.render.queue:Queue.done",
        "before image_roll.render.queue:Queue.rest",
    ],
)
def test_a_kill_at_any_step_is_mended_by_the_next_run(
    settings: Settings, catalogue: Catalogue, queue: Queue, step: str
) -> None:
    roll = raws(settings, catalogue, 2)
    before = originals(settings)
    keep(settings, catalogue, roll)

    kill_at(settings, "ahead", step)

    # The wake is there still, so systemd starts the command again.
    assert queue.is_woken(WAKE_AHEAD)
    run(settings)
    assert roll.ready(settings) == [0, 1]
    assert left(queue) == set() and renders(settings) == []
    assert not settings.render_scratch.exists()
    assert originals(settings) == before


def test_a_photo_that_takes_the_run_down_each_time_is_given_up_after_the_others(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    for _ in range(STARTS_AT_MOST - 1):
        kill_at(settings, "ahead", f"after {WORKER}:render_one")
    keep(settings, catalogue, roll, 1)
    stub.goes("waits", roll.sha256s[1])
    working = Working(settings)
    stub.wait_until_held()  # The other one goes first.
    stub.let_go()
    working.ends()
    assert roll.ready(settings) == [0, 1]


def test_three_kills_are_enough(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    for _ in range(STARTS_AT_MOST):
        kill_at(settings, "ahead", f"after {AHEAD}:Ahead.start")
    assert run(settings) == [] and stub.calls == []
    assert not queue.is_woken(WAKE_AHEAD) and not wake_if_due(settings)
    queue.ask(ROLL, roll.sha256s[0])
    run(settings)
    assert roll.ready(settings) == [0] and left(queue) == set()


def test_a_dataset_that_is_away_fails_the_run_and_the_work_goes_on_after_it(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    """A run that ends well with the wake there would be started again at once. One that fails is
    started after a pause, and no try is counted."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    away = settings.previews.rename(settings.photos_root / "away")
    for _ in range(STARTS_AT_MOST + 1):
        with pytest.raises(RenderError, match="is missing"):
            run(settings)
        assert queue.is_woken(WAKE_AHEAD) and notes(queue) == []
    assert not settings.previews.exists()
    away.rename(settings.previews)
    run(settings)
    assert roll.ready(settings) == [0]


def test_a_damaged_note_counts_for_nothing(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    (queue.folder / f"{roll.sha256s[0]}.{ROLL}.ahead").write_bytes(b"\x00\x00")
    run(settings)
    assert roll.ready(settings) == [0] and left(queue) == set()


# --- a roll that goes -----------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["approved", "removed"])
def test_nothing_is_left_of_a_roll_that_goes_during_a_render(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue, how: str
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    stub.goes("waits")
    working = Working(settings)
    stub.wait_until_held()
    if how == "approved":
        promote_roll(catalogue, settings, ROLL)
    else:
        remove_roll(catalogue, settings, ROLL)
    stub.let_go()
    working.ends()
    assert len(stub.calls) == 1 and left(queue) == set()
    assert roll.ready(settings) == [] and renders(settings) == []


@pytest.mark.parametrize("how", ["approved", "removed"])
def test_the_note_of_a_failed_photo_goes_with_its_roll(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue, how: str
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    stub.goes("nothing")
    run(settings)
    assert len(notes(queue)) == 1
    if how == "approved":
        promote_roll(catalogue, settings, ROLL)
    else:
        remove_roll(catalogue, settings, ROLL)
    assert left(queue) == set() and not wake_if_due(settings)


# --- the photos with a saved edit -----------------------------------------------------------------


def edit(
    settings: Settings, catalogue: Catalogue, roll: Raws, number: int, document: Edit | None
) -> None:
    """As the app does it."""
    shot = roll.shots[number]
    before = version_of(catalogue.edit_of(shot))
    catalogue.set_edit(shot, document, made_on=before, actor="test", action="test")
    wake_for_edit(settings, catalogue, shot)


BRIGHT = Edit(exposure=10)


def test_the_edited_photos_come_before_the_kept_ones_the_newest_edit_first(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    older = raws(settings, catalogue, 1, "2026-11-30_test_01")
    roll = raws(settings, catalogue, 5)
    keep(settings, catalogue, roll, 0, 1, 2)
    edit(settings, catalogue, roll, 3, BRIGHT)
    edit(settings, catalogue, roll, 2, BRIGHT)
    edit(settings, catalogue, older, 0, BRIGHT)
    run(settings)
    made = [call["raw_sha256"] for call in stub.calls]
    assert made == [older.sha256s[0], *(roll.sha256s[number] for number in (2, 3, 0, 1))]
    assert left(queue) == set() and renders(settings) == []


def test_an_edit_of_the_shape_reads_the_jpg_and_has_nothing_prepared(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, queue: Queue
) -> None:
    pair = next(
        shot for shot in catalogue.list_shots(built.roll.id) if shot.shape is ShotShape.RAW_RENDERED
    )
    for document, prepared in ((Edit(straighten=20), 0), (Edit(straighten=20, exposure=1), 1)):
        before = version_of(catalogue.edit_of(pair.id))
        catalogue.set_edit(pair.id, document, made_on=before, actor="test", action="test")
        wake_for_edit(settings, catalogue, pair.id)
        assert queue.is_woken(WAKE_AHEAD) == bool(prepared)
        queue.wake(WAKE_AHEAD)
        run(settings)
        assert len(stub.calls) == prepared


def test_a_saved_edit_wakes_the_command_only_while_its_raw_is_to_be_prepared(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    edit(settings, catalogue, roll, 0, BRIGHT)
    assert queue.is_woken(WAKE_AHEAD)
    run(settings)
    # Every save in the Edit view is one of a photo that is ready.
    edit(settings, catalogue, roll, 0, Edit(exposure=11))
    assert not queue.is_woken(WAKE_AHEAD)

    stub.goes("nothing", roll.sha256s[1])
    edit(settings, catalogue, roll, 1, BRIGHT)
    run(settings)
    edit(settings, catalogue, roll, 1, Edit(exposure=11))
    assert not queue.is_woken(WAKE_AHEAD)  # Given up.
    for each in (quiet_now(settings), replace(settings, prepare_ahead=False)):
        edit(each, catalogue, raws(settings, catalogue, 1, f"r{id(each)}"), 0, BRIGHT)
        assert not queue.is_woken(WAKE_AHEAD)


def test_an_edited_photo_waits_for_the_end_of_the_quiet_hours(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    quiet = quiet_now(settings)
    edit(quiet, catalogue, roll, 0, BRIGHT)
    queue.wake(WAKE_AHEAD)
    run(quiet)
    assert stub.calls == [] and left(queue) == set()
    assert not wake_if_due(quiet) and wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0]


def test_an_edit_that_is_taken_back_before_its_turn_is_skipped(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    for number in (0, 1):
        edit(settings, catalogue, roll, number, BRIGHT)
    stub.goes("waits", roll.sha256s[1])
    working = Working(settings)
    stub.wait_until_held()
    edit(settings, catalogue, roll, 0, None)
    stub.let_go()
    working.ends()
    assert rendered(stub, roll) == [1] and left(queue) == set()


@pytest.mark.parametrize("how", ["edit", "approved", "removed"])
def test_nothing_is_left_of_an_edited_photo_that_failed_once_its_roll_goes(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue, how: str
) -> None:
    roll = raws(settings, catalogue, 1)
    edit(settings, catalogue, roll, 0, BRIGHT)
    stub.goes("nothing")
    run(settings)
    assert len(notes(queue)) == 1
    if how == "approved":
        promote_roll(catalogue, settings, ROLL, keep_nothing=True)
    elif how == "removed":
        remove_roll(catalogue, settings, ROLL)
    else:
        # The note stays with the photo: it can't be prepared for a keep either.
        edit(settings, catalogue, roll, 0, None)
        keep(settings, catalogue, roll)
        run(settings)
        assert len(stub.calls) == 1 and len(notes(queue)) == 1
        return
    assert left(queue) == set() and not wake_if_due(settings)


def test_the_count_stays_one_of_the_kept_photos(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    roll = raws(settings, catalogue, 3)
    edit(settings, catalogue, roll, 2, BRIGHT)
    assert counted(settings, catalogue) is None
    keep(settings, catalogue, roll, 0)
    assert counted(settings, catalogue) == Count(0, 1, 0, None, None)
    keep(settings, catalogue, roll, 2)
    assert counted(settings, catalogue) == Count(0, 2, 0, None, None)
    run(settings)
    assert counted(settings, catalogue) == Count(2, 2, 0, None, None)
    # All are ready, whatever becomes of an edited one that is not kept.
    edit(settings, catalogue, roll, 1, BRIGHT)
    assert counted(settings, catalogue) == Count(2, 2, 0, None, None)


# --- waking the command ---------------------------------------------------------------------------


def test_a_keep_costs_one_look_while_the_command_is_woken(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    monkeypatch.setattr(Queue, "wake", lambda *args: pytest.fail("it is woken already"))
    keep(settings, catalogue, roll, 1)


def test_a_queue_that_cannot_be_written_fails_no_keep(
    settings: Settings, catalogue: Catalogue, queue: Queue, caplog: pytest.LogCaptureFixture
) -> None:
    roll = raws(settings, catalogue, 1)
    queue.folder.write_bytes(b"a file in its place")
    keep(settings, catalogue, roll)
    assert "not prepared yet" in caplog.text and "kept photos to be prepared" in caplog.text


def test_without_a_catalogue_there_is_nothing_to_do(settings: Settings) -> None:
    assert not wake_if_due(settings)
    assert not settings.catalogue_db.exists()


def test_a_look_wakes_only_for_what_can_be_prepared(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    assert not wake_if_due(settings)
    catalogue.set_decision(roll.shots[0], Decision.KEEP, actor="test")
    assert wake_if_due(settings) and queue.is_woken(WAKE_AHEAD)
    assert not wake_if_due(settings)  # It is woken already.
    (queue.folder / WAKE_AHEAD).unlink()
    assert wake_if_due(settings)


def test_of_two_photos_that_were_cut_short_the_one_that_waited_longest_goes_first(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 3)
    keep(settings, catalogue, roll)
    for number in (1, 0):  # Two runs that a kill ended.
        at_work = Ahead(settings, queue)
        kept = next(k for k in catalogue.kept_raws() if k.sha256 == roll.sha256s[number])
        at_work.start(kept)
        sleep(0.01)
    run(settings)
    assert rendered(stub, roll) == [2, 1, 0]


@pytest.mark.parametrize("its_picture_is_there_still", [True, False])
def test_a_roll_that_is_removed_during_the_look_is_passed_over(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    its_picture_is_there_still: bool,
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    run(settings)
    picture = reduced_file(settings, ROLL, roll.sha256s[0])
    content, calls = picture.read_bytes(), len(stub.calls)
    read = [catalogue.kept_raws()]
    remove_roll(catalogue, settings, ROLL)
    assert not picture.exists()
    queue.wake(WAKE_AHEAD)
    if its_picture_is_there_still:
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_bytes(content)
    # The list was read just before the roll went.
    real = Catalogue.kept_raws
    monkeypatch.setattr(Catalogue, "kept_raws", lambda self: read.pop() if read else real(self))
    assert run(settings) == []
    assert not read and len(stub.calls) == calls and left(queue) == set()


def test_a_photo_that_cannot_be_given_up_ends_the_run(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without its note the next photo could fail in the same way, and none would be counted."""
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    stub.goes("nothing")
    real = Queue.note

    def note(queue: Queue, name: str, content: dict[str, object] | None, **more: Any) -> None:
        if content is not None and content.get("given_up"):
            raise OSError(28, "No space left on device")
        real(queue, name, content, **more)

    monkeypatch.setattr(Queue, "note", note)
    run(settings)
    assert rendered(stub, roll) == [0]


# --- the review's findings ------------------------------------------------------------------------


def test_a_render_that_a_person_made_after_a_kill_stays(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    """The note of the killed run is older than the render."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    kill_at(settings, "ahead", f"after {AHEAD}:Ahead.start")
    render_roll(settings, catalogue, ROLL)
    run(settings)
    assert roll.ready(settings) == [0] and len(stub.calls) == 1
    assert renders(settings) == [render_file(settings, ROLL, roll.sha256s[0]).name]
    assert left(queue) == set()


def test_a_render_that_a_person_made_stays_when_it_is_damaged(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """This work makes one of its own, and leaves the other to them."""
    roll = raws(settings, catalogue, 1)
    render_roll(settings, catalogue, ROLL)
    theirs = render_file(settings, ROLL, roll.sha256s[0])
    content = bytearray(theirs.read_bytes())
    middle = len(content) // 2  # Its header and its length are right.
    content[middle : middle + 2000] = b"\xff" * 2000
    theirs.write_bytes(content)
    keep(settings, catalogue, roll)
    run(settings)
    assert roll.ready(settings) == [0] and len(stub.calls) == 2
    assert theirs.read_bytes() == content and renders(settings) == [theirs.name]


@pytest.mark.parametrize("how", ["approved", "removed"])
def test_no_note_outlives_a_roll_that_goes_before_its_photo_gives_way(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue, how: str
) -> None:
    """The photo had a note already, of a run that was killed."""
    roll = raws(settings, catalogue, 1)
    other = raws(settings, catalogue, 1, "2026-11-02_test_01")
    keep(settings, catalogue, roll)
    kill_at(settings, "ahead", f"after {AHEAD}:Ahead.start")
    stub.goes("held", roll.sha256s[0])
    working = Working(settings)
    stub.wait_until_held()
    if how == "approved":
        promote_roll(catalogue, settings, ROLL)
    else:
        remove_roll(catalogue, settings, ROLL)
    queue.ask(other.roll.name, other.sha256s[0])
    assert "stopped" in working.ends()[0]
    assert left(queue) == set() and other.ready(settings) == [0]


def test_no_note_outlives_a_roll_that_goes_as_its_photo_fails(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    stub.goes("nothing")
    real = Ahead.failed

    def failed(ahead: Ahead, *args: Any) -> Any:
        remove_roll(catalogue, settings, ROLL)
        return real(ahead, *args)

    monkeypatch.setattr(Ahead, "failed", failed)
    run(settings)
    assert left(queue) == set()


def test_a_render_that_a_person_starts_stops_the_kept_photo_and_runs(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    capsys: pytest.CaptureFixture[str],
) -> None:
    roll = raws(settings, catalogue, 2)
    by_hand = raws(settings, catalogue, 1, "2026-11-02_test_01")
    keep(settings, catalogue, roll)
    stub.goes("held", roll.sha256s[0])  # For ever: only a stop ends it.
    working = Working(settings)
    stub.wait_until_held()
    stub.goes("well", roll.sha256s[0])
    began = monotonic()
    assert command(settings, "render", by_hand.roll.name) == 0
    assert monotonic() - began < 10
    assert stub.calls[1]["raw_sha256"] == by_hand.sha256s[0]
    said = working.ends()
    assert "a person started a render" in said[0]
    assert roll.ready(settings) == [0, 1] and left(queue) == set()


def test_a_render_that_a_person_starts_waits_for_a_kept_photo_that_is_opened(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    by_hand = raws(settings, catalogue, 1, "2026-11-02_test_01")
    keep(settings, catalogue, roll)
    stub.goes("waits", roll.sha256s[0])
    working = Working(settings)
    stub.wait_until_held()
    queue.ask(ROLL, roll.sha256s[0])
    later = threading.Timer(4, stub.let_go)  # Longer than it takes to stop a photo.
    later.start()
    assert command(settings, "render", by_hand.roll.name) == 0
    working.ends()
    calls = [call["raw_sha256"] for call in stub.calls]
    assert calls == [*roll.sha256s, *by_hand.sha256s]


def test_the_preset_check_stops_the_kept_photo_too(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    stub.goes("held")
    working = Working(settings)
    stub.wait_until_held()
    stub.goes("well")
    with pytest.raises(ImageRollError) as caught:
        command(settings, "presets", "check")
    # It had its turn: what it misses is a folder of presets.
    assert "Couldn't start" not in caught.value.message and "presets" in caught.value.message
    assert "a person started a render" in working.ends()[0]


def ingest_of(settings: Settings) -> ProgressWriter:
    return ProgressWriter(settings.progress_dir, RunKind.INGEST, source_path=Path("/card"))


def test_an_ingest_stops_the_photo_under_way_and_the_rest_waits_for_it(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 3)
    keep(settings, catalogue, roll, 0, 1)
    stub.goes("held", roll.sha256s[0])
    working = Working(settings)
    stub.wait_until_held()
    stub.goes("well", roll.sha256s[0])
    ingest = ingest_of(settings)
    ingest.start(Phase.COPYING)
    until(lambda: len(working.said) == 2)
    assert "a card is copied" in working.said[0]
    assert working.said[1] == "Waiting: an ingest is running."
    assert notes(queue) == []
    # Whoever opens a photo waits for no card.
    queue.ask(ROLL, roll.sha256s[2])
    until(lambda: roll.ready(settings) == [2])
    ingest.finish()
    working.ends()
    assert rendered(stub, roll) == [0, 2, 0, 1] and left(queue) == set()


def test_an_ingest_that_was_killed_holds_nothing_up(
    settings: Settings, catalogue: Catalogue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    then = datetime.now(UTC) - timedelta(minutes=2)
    ProgressWriter(settings.progress_dir, RunKind.RENDER).start(Phase.RENDERING)
    ProgressWriter(settings.progress_dir, RunKind.INGEST, clock=lambda: then).start(Phase.COPYING)
    assert len(list(settings.progress_dir.iterdir())) == 2
    (settings.progress_dir / "damaged.json").write_bytes(b"{")
    run(settings)
    assert roll.ready(settings) == [0]


def test_a_changed_file_of_the_same_size_is_tried_again(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    path = roll.path(settings, 0)
    good = path.read_bytes()
    path.chmod(0o644)
    path.write_bytes(bytes(len(good)))
    run(settings)
    assert len(notes(queue)) == 1 and stub.calls == [] and not wake_if_due(settings)
    path.write_bytes(good)
    assert wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0]


@pytest.mark.parametrize("odd", ["old.wake", "ahead.wake", "finished.wake", "dangling", "unknown"])
def test_no_wake_that_is_none_starts_the_service_for_ever(
    settings: Settings, catalogue: Catalogue, queue: Queue, odd: str
) -> None:
    """The path unit starts the service while there is a ``*.wake`` of any kind."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    said = run(settings)
    if odd == "dangling":
        (queue.folder / WAKE_AHEAD).symlink_to("/nowhere/at-all")
    elif odd == "unknown":
        (queue.folder / "gone.wake").symlink_to("/nowhere/at-all")
    elif odd == "old.wake":
        (queue.folder / odd).write_text("of a release")
        (queue.folder / "old.wake.set-aside").write_text("of another day")
    else:
        (queue.folder / odd).mkdir()
        (queue.folder / odd / "inside").touch()
    said = run(settings)
    assert not [name for name in left(queue) if name.endswith(".wake")]
    if odd != "dangling":  # That one is a wake for all it says, and it is taken away.
        assert len(said) == 1 and "set aside" in said[0]
        assert [name for name in left(queue) if ".wake.set-aside" in name]
    assert run(settings) == []


def test_a_wake_that_cannot_be_set_aside_fails_the_run(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    """systemd starts it again after a pause then, and not at once."""
    queue.wake(WAKE_AHEAD)
    (queue.folder / "old.wake").touch()

    def refused(path: Path, target: Path) -> None:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(Path, "rename", refused)
    with pytest.raises(RenderError, match=r"old\.wake"):
        run(settings)


def test_one_look_that_fails_stops_no_photo_and_gives_none_up(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    real, looks = Queue.someone_waits_for_another, []

    def look(queue: Queue, name: str) -> bool:
        looks.append(name)
        if len(looks) == 1:
            raise ImageRollError("Couldn't use the queue: too many open files")
        return real(queue, name)

    monkeypatch.setattr(Queue, "someone_waits_for_another", look)
    run(settings)
    assert looks and roll.ready(settings) == [0] and len(stub.calls) == 1
    assert left(queue) == set()


def test_a_note_that_cannot_be_locked_gives_no_photo_up(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)

    def cannot(queue: Queue, *args: Any, **more: Any) -> None:
        raise ImageRollError("Couldn't use the queue: too many open files")

    with monkeypatch.context() as patched:
        patched.setattr(Queue, "note", cannot)
        assert "goes on later" in run(settings)[0]
    assert wake_if_due(settings)
    run(settings)
    assert roll.ready(settings) == [0]


@pytest.mark.parametrize("what", ["the quiet hours", "an analysis", "another photo"])
def test_once_a_person_waits_for_it_nothing_stops_the_photo_under_way(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    """It would start over, and they would wait twice as long."""
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    clock = [datetime(2026, 12, 26, 22, 59, 50, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return clock[0]

    monkeypatch.setattr(ahead_module, "datetime", Clock)
    stub.goes("waits", roll.sha256s[0])
    hours = QuietHours.read("00:00-09:00", "Europe/Amsterdam")
    working = Working(replace(settings, quiet_hours=hours))
    stub.wait_until_held()
    queue.ask(ROLL, roll.sha256s[0])
    analysis = threading.Thread(target=lambda: _analyse(settings), daemon=True)
    if what == "the quiet hours":
        clock[0] += timedelta(seconds=10)
    elif what == "an analysis":
        analysis.start()
    else:
        queue.ask(ROLL, roll.sha256s[1])
    sleep(2.5)
    stub.let_go()
    working.ends()
    if what == "an analysis":
        analysis.join(30)
    assert rendered(stub, roll) == ([0, 1] if what == "another photo" else [0])
    assert 0 in roll.ready(settings) and left(queue) == set()


def _analyse(settings: Settings) -> None:
    with analysis_turn(settings, longest_wait=30):
        pass


def test_a_render_that_is_half_made_goes_with_the_next_run(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    """As ``systemctl stop`` leaves it: SIGTERM ends Python where it is."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    stub.goes("held")
    program = (
        "from image_roll.config import Settings\n"
        "from image_roll.render import ahead\n"
        "from image_roll.render.worker import work_off\n"
        "ahead.ROOM_FOR_A_CARD = ahead.ROOM_BESIDE_THE_CATALOGUE = 0\n"
        "work_off(Settings.from_env())"
    )
    environment = {
        "IMAGE_ROLL_PHOTOS_ROOT": str(settings.photos_root),
        "IMAGE_ROLL_CATALOGUE_DB": str(settings.catalogue_db),
        "IMAGE_ROLL_DARKTABLE_CLI": settings.darktable_cli,
        "IMAGE_ROLL_EXIFTOOL": settings.exiftool,
        "IMAGE_ROLL_QUIET_HOURS": "none",
    }
    child = subprocess.Popen([sys.executable, "-c", program], env={**os.environ, **environment})
    stub.wait_until_held(child)
    child.send_signal(signal.SIGTERM)
    assert child.wait(30) == -signal.SIGTERM
    # The keep is taken back meanwhile, so no render of the same photo clears it.
    catalogue.set_decision(roll.shots[0], Decision.UNDECIDED, actor="test")
    assert queue.is_woken(WAKE_AHEAD)
    run(settings)
    assert renders(settings) == []


# --- the count for the app ------------------------------------------------------------------------


def counted(settings: Settings, catalogue: Catalogue, name: str = ROLL) -> Count | None:
    return Ahead(settings, Queue(settings)).count(catalogue, name)


def held_up_by(settings: Settings, catalogue: Catalogue) -> Why | None:
    count = counted(settings, catalogue)
    assert count is not None
    return count.held_up_by


def noted(settings: Settings, catalogue: Catalogue, roll: Raws, number: int, **more: Any) -> None:
    """A note about this photo as it is now, but for what is given."""
    stat = roll.path(settings, number).stat()
    note: dict[str, object] = {
        "recipe": RECIPE.identity,
        "original": [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns],
        "starts": 1,
        "at": float(number),
    }
    Queue(settings).note(f"{roll.sha256s[number]}.{roll.roll.name}", {**note, **more})


def test_the_count_says_what_the_work_does(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 11)
    keep(settings, catalogue, roll, 0, 1)
    run(settings)
    keep(settings, catalogue, roll, *range(2, 10))  # And 10 is not kept.
    noted(settings, catalogue, roll, 1, given_up=True)  # Somebody made it ready after that.
    noted(settings, catalogue, roll, 3, given_up=True)
    noted(settings, catalogue, roll, 4, starts=STARTS_AT_MOST)
    noted(settings, catalogue, roll, 5, given_up=True, recipe="darktable-5.7.0-0123456789")
    noted(settings, catalogue, roll, 6, given_up=True, original=[1, 2, 3])
    noted(settings, catalogue, roll, 7, starts=STARTS_AT_MOST - 1)
    (queue.folder / f"{roll.sha256s[8]}.{ROLL}.ahead").write_bytes(b"damaged")
    noted(settings, catalogue, roll, 9)
    noted(settings, catalogue, roll, 10, given_up=True)

    assert counted(settings, catalogue) == Count(
        ready=2, of=10, given_up=2, waits_until=None, held_up_by=None
    )
    assert roll.ready(settings) == [0, 1]
    ahead, to_prepare = Ahead(settings, queue), []
    while (kept := ahead.next()) is not None:
        to_prepare.append(roll.sha256s.index(kept.sha256))
        ahead._settled.add(f"{kept.sha256}.{kept.roll}")
    assert to_prepare == [2, 5, 6, 8, 7, 9]  # 10 less the 2 ready and the 2 given up.


def test_a_photo_on_its_last_try_is_not_given_up_while_it_is_prepared(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    noted(settings, catalogue, roll, 0, starts=STARTS_AT_MOST - 1)
    stub.goes("waits")
    working = Working(settings)
    stub.wait_until_held()
    assert counted(settings, catalogue) == Count(0, 1, 0, None, None)
    stub.let_go()
    working.ends()
    assert counted(settings, catalogue) == Count(1, 1, 0, None, None)


def test_a_last_try_that_was_killed_is_given_up(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    """The command had no time to say that it is on nothing any more."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    noted(settings, catalogue, roll, 0, starts=STARTS_AT_MOST - 1)
    kill_at(settings, "ahead", f"after {AHEAD}:Ahead.start")
    assert (queue.folder / ".worker").read_text() == f"{roll.sha256s[0]}.{ROLL}"
    assert counted(settings, catalogue) == Count(0, 1, 1, None, None)


def test_a_last_try_that_failed_is_given_up_while_the_command_goes_on(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    roll = raws(settings, catalogue, 3)
    keep(settings, catalogue, roll)
    for number in range(3):  # The one that waited longest goes first.
        noted(settings, catalogue, roll, number, starts=STARTS_AT_MOST - 1)
    stub.goes("nothing", roll.sha256s[0])
    stub.goes("waits", roll.sha256s[1])
    working = Working(settings)
    stub.wait_until_held()
    assert counted(settings, catalogue) == Count(0, 3, 1, None, None)
    stub.let_go()
    working.ends()
    assert counted(settings, catalogue) == Count(2, 3, 1, None, None)


def test_a_last_try_is_given_up_at_no_moment_of_its_start(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    noted(settings, catalogue, roll, 0, starts=STARTS_AT_MOST - 1)
    seen: list[Count | None] = []

    def seen_after(name: str) -> None:
        real = getattr(Queue, name)

        def step(queue: Queue, *args: Any, **more: Any) -> None:
            real(queue, *args, **more)
            seen.append(counted(settings, catalogue))

        monkeypatch.setattr(Queue, name, step)

    ahead = Ahead(settings, queue)
    with queue.at_work():
        kept = ahead.next()
        assert kept is not None
        seen_after("note")
        seen_after("says_it_is_on")
        ahead.start(kept)
    assert seen == [Count(0, 1, 0, None, None)] * 2


def test_a_last_try_that_ends_during_the_count_is_not_given_up(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its picture comes just after the count looked for it."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    noted(settings, catalogue, roll, 0, starts=STARTS_AT_MOST)
    real = Ahead._is_ready

    def then_it_ends(ahead: Ahead, *args: Any, **more: Any) -> bool:
        ready = real(ahead, *args, **more)
        queue.says_it_is_on("")
        return ready

    monkeypatch.setattr(Ahead, "_is_ready", then_it_ends)
    with queue.at_work():
        queue.says_it_is_on(f"{roll.sha256s[0]}.{ROLL}")
        assert counted(settings, catalogue) == Count(0, 1, 0, None, None)


@pytest.mark.parametrize("what", ["begins", "gives way"])
def test_a_last_try_that_begins_or_gives_way_during_the_count_is_not_given_up(
    settings: Settings,
    catalogue: Catalogue,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    """Just before the notes are read, or just after."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    noted(settings, catalogue, roll, 0, starts=STARTS_AT_MOST - 1)
    ahead, real = Ahead(settings, queue), Queue.notes
    with queue.at_work():
        kept = ahead.next()
        assert kept is not None
        if what == "gives way":
            ahead.start(kept)

        def notes(queue: Queue) -> dict[str, dict[str, object]]:
            monkeypatch.setattr(Queue, "notes", real)
            if what == "begins":
                ahead.start(kept)
            found = real(queue)
            if what == "gives way":
                ahead.gave_way()
            return found

        monkeypatch.setattr(Queue, "notes", notes)
        assert counted(settings, catalogue) == Count(0, 1, 0, None, None)


def test_the_count_is_of_one_roll(settings: Settings, catalogue: Catalogue) -> None:
    roll = raws(settings, catalogue, 3)
    other = raws(settings, catalogue, 2, "2026-12-02_test_01")
    keep(settings, catalogue, roll, 0, 1)
    keep(settings, catalogue, other)
    count = counted(settings, catalogue)
    assert count is not None and (count.ready, count.of) == (0, 2)
    run(settings)
    assert counted(settings, catalogue) == Count(2, 2, 0, None, None)


def test_there_is_no_count_where_there_is_nothing_to_say(
    settings: Settings, catalogue: Catalogue
) -> None:
    roll = raws(settings, catalogue, 2)
    assert counted(settings, catalogue) is None  # Nothing is kept.
    keep(settings, catalogue, roll, 0)
    assert counted(settings, catalogue) is not None
    assert counted(replace(settings, prepare_ahead=False), catalogue) is None
    promote_roll(catalogue, settings, ROLL)
    assert counted(settings, catalogue) is None


def test_the_count_says_until_when_the_quiet_hours_keep_a_photo_waiting(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    quiet = quiet_now(settings)
    count = counted(quiet, catalogue)
    assert count is not None and count.waits_until is not None
    assert count.waits_until == quiet.quiet_hours.until()
    stub.goes("nothing", roll.sha256s[1])
    run(settings)
    # One is ready and one is given up, so nothing waits. The disks sleep all the same.
    assert counted(quiet, catalogue) == Count(1, 2, 1, quiet.quiet_hours.until(), None)
    assert counted(settings, catalogue) == Count(1, 2, 1, None, None)


def test_the_count_says_that_there_is_no_room_while_there_is_none(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 2))
    with monkeypatch.context() as patched:
        patched.setattr(ahead_module, "ROOM_FOR_A_CARD", 10**18)
        assert held_up_by(settings, catalogue) is None  # The work has yet to come to that.
        run(settings)
        assert queue.is_paused() and held_up_by(settings, catalogue) is Why.NO_ROOM
    # There is room again, and the work goes on by itself.
    assert queue.is_paused() and held_up_by(settings, catalogue) is None
    assert wake_if_due(settings)
    run(settings)
    assert counted(settings, catalogue) == Count(2, 2, 0, None, None)


def test_the_count_says_that_the_engine_is_missing(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 2))
    run(replace(settings, darktable_cli="/nowhere/darktable-cli"))
    assert held_up_by(settings, catalogue) is Why.PROGRAM
    with monkeypatch.context() as patched:
        # No run starts without room, whether the engine is back or not.
        patched.setattr(ahead_module, "ROOM_FOR_A_CARD", 10**18)
        assert held_up_by(settings, catalogue) is Why.NO_ROOM
    assert wake_if_due(settings)
    run(settings)
    assert not queue.is_paused() and held_up_by(settings, catalogue) is None


@pytest.mark.parametrize("why", [Why.PROGRAM, Why.NO_ROOM])
def test_a_photo_made_for_a_person_shows_that_the_engine_is_back_and_not_that_there_is_room(
    settings: Settings,
    catalogue: Catalogue,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    why: Why,
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    if why is Why.NO_ROOM:
        monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", 10**18)
    queue.rest(WAKE_AHEAD)
    queue.pause(why)
    queue.ask(ROLL, roll.sha256s[1])
    run(settings)
    assert roll.ready(settings) == [1]
    assert held_up_by(settings, catalogue) is (None if why is Why.PROGRAM else why)


def test_a_photo_that_fails_for_a_person_shows_nothing_of_the_engine(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll, 0)
    queue.rest(WAKE_AHEAD)
    queue.pause(Why.PROGRAM)
    queue.ask(ROLL, roll.sha256s[1])
    run(replace(settings, darktable_cli="/nowhere/darktable-cli"))
    assert held_up_by(settings, catalogue) is Why.PROGRAM


@pytest.mark.parametrize("why", [Why.PROGRAM, Why.NO_ROOM])
def test_what_held_up_a_roll_that_went_is_not_said_of_the_next_one(
    settings: Settings, catalogue: Catalogue, queue: Queue, why: Why
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 1))
    queue.rest(WAKE_AHEAD)
    queue.pause(why)
    assert wake_if_due(settings) and queue.is_paused()  # One is left to prepare.
    queue.rest(WAKE_AHEAD)
    promote_roll(catalogue, settings, ROLL)
    assert not wake_if_due(quiet_now(settings)) and queue.is_paused()  # Nobody looked.
    assert not wake_if_due(settings) and not queue.is_paused()

    other = "2026-12-02_test_01"
    keep(settings, catalogue, raws(settings, catalogue, 1, other))
    assert queue.is_woken(WAKE_AHEAD)
    assert counted(settings, catalogue, other) == Count(0, 1, 0, None, None)


OTHER = "2026-12-02_test_01"


@pytest.mark.parametrize("approved", [True, False])
def test_an_approval_keeps_the_reason_no_longer_than_the_next_look_does_without_one(
    settings: Settings, catalogue: Catalogue, queue: Queue, approved: bool
) -> None:
    """The program is back, and nobody has tried since: the reason is the one of the last try. The
    next look of the upload's service ends that, with the roll it was noted for or without it."""
    keep(settings, catalogue, raws(settings, catalogue, 1))
    run(replace(settings, darktable_cli="/nowhere/darktable-cli"))
    if approved:
        promote_roll(catalogue, settings, ROLL)
        assert counted(settings, catalogue) is None  # Nobody reads it on the roll that went.
    keep(settings, catalogue, raws(settings, catalogue, 1, OTHER))
    said = counted(settings, catalogue, OTHER)
    assert said is not None and said.held_up_by is Why.PROGRAM

    assert wake_if_due(settings)
    run(settings)
    assert not queue.is_paused()
    assert counted(settings, catalogue, OTHER) == Count(1, 1, 0, None, None)


def test_after_an_approval_the_reason_is_true_while_the_program_is_missing(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    without = replace(settings, darktable_cli="/nowhere/darktable-cli")
    keep(without, catalogue, raws(settings, catalogue, 1))
    run(without)
    promote_roll(catalogue, settings, ROLL)
    keep(without, catalogue, raws(settings, catalogue, 1, OTHER))
    before = counted(without, catalogue, OTHER)
    assert wake_if_due(without)
    run(without)
    assert before == counted(without, catalogue, OTHER) == Count(0, 1, 0, None, Why.PROGRAM)


def test_nothing_is_held_up_when_no_photo_waits(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    run(replace(settings, darktable_cli="/nowhere/darktable-cli"))
    noted(settings, catalogue, roll, 0, given_up=True)
    assert queue.is_paused() and counted(settings, catalogue) == Count(0, 1, 1, None, None)


def test_the_count_says_when_nobody_comes_to_prepare_them(
    settings: Settings, catalogue: Catalogue, queue: Queue
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 1))
    assert held_up_by(settings, catalogue) is None  # systemd takes some seconds.

    def woken_long_ago(which: str) -> None:
        queue._write(which, {"since": time() - NOBODY_AT_WORK_SECONDS - 5})

    queue.rest(WAKE_AHEAD)
    woken_long_ago(WAKE)  # That is for the finished photos.
    assert held_up_by(settings, catalogue) is None
    woken_long_ago(WAKE_AHEAD)
    assert held_up_by(settings, catalogue) is Why.NOT_STARTED
    with queue.at_work():
        assert held_up_by(settings, catalogue) is None
    assert held_up_by(settings, catalogue) is None  # It was at work just now.


@pytest.mark.parametrize("first", ["an analysis", "a card", "a person's render"])
def test_what_goes_first_for_a_while_holds_nothing_up(
    settings: Settings, catalogue: Catalogue, first: str
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 1))
    waiting = Count(0, 1, 0, None, None)
    if first == "a card":
        ingest_of(settings).start(Phase.COPYING)
        assert counted(settings, catalogue) == waiting
        return
    with analysis_turn(settings) if first == "an analysis" else render_turn(settings):
        assert counted(settings, catalogue) == waiting


def test_counting_changes_nothing(settings: Settings, catalogue: Catalogue, queue: Queue) -> None:
    roll = raws(settings, catalogue, 3)
    for shot in roll.shots:
        catalogue.set_decision(shot, Decision.KEEP, actor="test")
    assert counted(settings, catalogue) == Count(0, 3, 0, None, None)
    assert not queue.folder.exists()  # It wakes nothing.

    keep(settings, catalogue, roll, 0)
    run(settings)
    for number in range(3):  # All are ready. A run would take these notes away.
        noted(settings, catalogue, roll, number, given_up=True)
    queue.pause(Why.NO_ROOM)
    events = catalogue.events(roll_id=roll.roll.id)

    def there() -> dict[str, tuple[int, bytes]]:
        files = [*queue.folder.iterdir(), *settings.previews.rglob("*")]
        return {str(f): (f.stat().st_mtime_ns, f.read_bytes()) for f in files if f.is_file()}

    before = there()
    assert counted(settings, catalogue) == Count(3, 3, 0, None, None)
    assert there() == before and catalogue.events(roll_id=roll.roll.id) == events


@dataclass(frozen=True, slots=True)
class Looks:
    """What was asked of the photos dataset, by the name of each file or folder."""

    opened: list[str]
    looked_at: list[str]


@pytest.fixture
def looks(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Looks:
    found = Looks([], [])

    def spy(module: Any, function: str, names: list[str]) -> None:
        real = getattr(module, function)

        def noted_down(path: Any, *args: Any, **more: Any) -> Any:
            if isinstance(path, str | os.PathLike):
                place = Path(path)
                if any(place.is_relative_to(d) for d in (settings.previews, settings.inbox)):
                    names.append(place.name)
            return real(path, *args, **more)

        monkeypatch.setattr(module, function, noted_down)

    spy(io, "open", found.opened)
    spy(os, "stat", found.looked_at)
    spy(os, "lstat", found.looked_at)
    return found


@pytest.mark.parametrize(("ready", "failed"), [(0, 1), (2, 1), (2, 0)])
def test_an_answer_that_reads_the_dataset_in_the_quiet_hours_says_when_they_end(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    looks: Looks,
    ready: int,
    failed: int,
) -> None:
    """Also with nothing left to prepare, so that no page asks again before that."""
    roll = raws(settings, catalogue, ready + failed)
    keep(settings, catalogue, roll)
    for sha256 in roll.sha256s[ready:]:
        stub.goes("nothing", sha256)
    run(settings)
    looks.opened.clear()
    looks.looked_at.clear()

    quiet = quiet_now(settings)
    count = counted(quiet, catalogue)

    # Two files of each that is ready, and a try at the picture of the one that is not.
    pictures = [reduced_file(settings, ROLL, sha256) for sha256 in roll.sha256s]
    both = [name for each in pictures[:ready] for name in (each.name, measured_file(each).name)]
    assert sorted(looks.opened) == sorted([*both, *(each.name for each in pictures[ready:])])
    assert all(f"IMG_{number:04}.RAF" in looks.looked_at for number in range(ready, ready + failed))
    assert count == Count(ready, ready + failed, failed, quiet.quiet_hours.until(), None)


def test_an_answer_about_a_roll_without_a_kept_raw_leaves_the_dataset_alone(
    settings: Settings, catalogue: Catalogue, looks: Looks
) -> None:
    raws(settings, catalogue, 2)
    looks.opened.clear()
    looks.looked_at.clear()
    assert counted(quiet_now(settings), catalogue) is None
    assert looks == Looks([], [])


def failing(*_: Any, **__: Any) -> Any:
    raise OSError(errno.EIO, "Input/output error")


@pytest.mark.parametrize("what", ["the picture", "the original", "the free room"])
def test_a_disk_that_does_not_answer_gives_no_count(
    settings: Settings,
    catalogue: Catalogue,
    queue: Queue,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    """Zero ready, or none given up, would be made up. The work itself tries the photo."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    if what == "the picture":
        run(settings)
        monkeypatch.setattr(reduced_module, "_size_in", failing)
    elif what == "the original":
        noted(settings, catalogue, roll, 0, given_up=True)
        monkeypatch.setattr(ahead_module, "locate_original", failing)
    else:
        queue.pause(Why.NO_ROOM)
        monkeypatch.setattr(shutil, "disk_usage", failing)
    with pytest.raises(OSError, match="Input/output error"):
        counted(settings, catalogue)
    assert Ahead(settings, queue).next() is not None


def test_a_dataset_that_is_away_gives_no_count(settings: Settings, catalogue: Catalogue) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 1))
    away = settings.previews.rename(settings.photos_root / "away")
    with pytest.raises(FileNotFoundError, match=str(settings.previews)):
        counted(settings, catalogue)
    away.rename(settings.previews)
    assert counted(settings, catalogue) == Count(0, 1, 0, None, None)


def test_an_original_that_is_missing_is_no_fault_of_the_disk(
    settings: Settings, catalogue: Catalogue
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    path = roll.path(settings, 0)
    path.parent.chmod(0o755)
    path.unlink()
    run(settings)
    assert counted(settings, catalogue) == Count(0, 1, 1, None, None)


def test_an_original_that_goes_as_it_is_looked_at_is_no_fault_of_the_disk(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    noted(settings, catalogue, roll, 0, given_up=True)
    path, real = roll.path(settings, 0), locate_original
    path.parent.chmod(0o755)

    def then_it_goes(*args: Any) -> Any:
        found = real(*args)
        path.unlink()
        return found

    monkeypatch.setattr(ahead_module, "locate_original", then_it_goes)
    # The note is about the file that was there.
    assert counted(settings, catalogue) == Count(0, 1, 0, None, None)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
@pytest.mark.parametrize("which", ["the picture", "the file beside it"])
def test_a_picture_that_may_not_be_read_is_not_ready_and_the_others_are_counted(
    settings: Settings, catalogue: Catalogue, which: str
) -> None:
    roll = raws(settings, catalogue, 2)
    keep(settings, catalogue, roll)
    run(settings)
    picture = reduced_file(settings, ROLL, roll.sha256s[0])
    (picture if which == "the picture" else measured_file(picture)).chmod(0)
    assert counted(settings, catalogue) == Count(1, 2, 0, None, None)
    assert Ahead(settings, Queue(settings)).next() is not None


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a folder whatever its mode")
def test_a_cache_that_may_not_be_entered_gives_no_count(
    settings: Settings, catalogue: Catalogue
) -> None:
    """Nobody knows then which pictures are there."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    run(settings)
    area = reduced_file(settings, ROLL, roll.sha256s[0]).parent.parent
    area.chmod(0)
    try:
        with pytest.raises(PermissionError):
            counted(settings, catalogue)
    finally:
        area.chmod(0o755)


def test_a_queue_that_cannot_be_read_gives_no_count(
    settings: Settings, catalogue: Catalogue, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 1))
    monkeypatch.setattr(Queue, "_read", failing)
    with pytest.raises(ImageRollError, match="could not read its queue"):
        counted(settings, catalogue)


def test_a_roll_that_is_removed_during_the_count_has_none(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep(settings, catalogue, raws(settings, catalogue, 1))
    read = catalogue.kept_raws()
    remove_roll(catalogue, settings, ROLL)
    monkeypatch.setattr(Catalogue, "kept_raws", lambda self: read)
    assert counted(settings, catalogue) is None


def test_a_picture_through_a_link_out_of_the_cache_is_not_ready(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    """The Edit view does not serve it, so neither the work nor the count takes it as ready."""
    roll = raws(settings, catalogue, 1)
    keep(settings, catalogue, roll)
    run(settings)
    folder = reduced_file(settings, ROLL, roll.sha256s[0]).parent
    folder.rename(settings.photos_root / "elsewhere")
    folder.symlink_to(settings.photos_root / "elsewhere")
    assert counted(settings, catalogue) == Count(0, 1, 0, None, None)
    assert Ahead(settings, Queue(settings)).next() is not None
