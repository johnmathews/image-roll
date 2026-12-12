"""Fixtures for the retention tests: one clock for the whole system, finished rolls, and
the check that no sweep touches the library or an open inbox roll.

Every sweep in these tests runs through :func:`guarded_sweep`, which the autouse
``guard`` fixture puts in place of ``image_roll.retention.sweep.sweep``. So the
before-and-after comparison of ``library/`` and of every inbox roll the run did
not close holds for every test here, whether it calls the function or the command.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue import store as store_module
from image_roll.catalogue.models import Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.retention import sweep as sweep_module
from image_roll.retention.sweep import SweepResult
from tests.ingest.support import finish_roll
from tests.promote.rolls import OTHER, VIDEO, BuiltRoll, build_roll, snapshot, tree

START = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
#: The shots the reviewer does not keep in a finished test roll: two files in two folders.
NOT_KEPT = (VIDEO, OTHER)
NOT_KEPT_PATHS = ("DCIM/100TEST/MOV_0005.MP4", "MISC/notes.bin")


class Clock:
    """The one clock of a test: the store and the sweep both read it. Each reading is a
    millisecond after the last, so no two events share a time."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        self.now += timedelta(milliseconds=1)
        return self.now

    def advance(self, by: timedelta) -> datetime:
        self.now += by
        return self.now

    def set(self, moment: datetime) -> None:
        self.now = moment


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    held = Clock()
    monkeypatch.setattr(store_module, "_now", held)
    monkeypatch.setattr(sweep_module, "_now", held)
    return held


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


@dataclass
class Guard:
    """What the guarded sweep saw. ``runs`` counts the sweeps it checked."""

    runs: int = 0
    results: list[SweepResult] = field(default_factory=list)


def inbox_rolls(settings: Settings) -> dict[str, Any]:
    """Every folder in the inbox, with every path, mode, time and byte under it."""
    return {
        entry.name: snapshot(entry)
        for entry in sorted(settings.inbox.iterdir())
        if entry.is_dir() and not entry.is_symlink()
    }


@pytest.fixture(autouse=True)
def guard(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Guard:
    """Acceptance criterion 3, around every sweep of every test in this folder.

    ``library/`` holds the same files with the same bytes before and after, and
    every inbox roll the run did not close is identical to the last mode bit and
    modification time. A dry run closes nothing, so then every inbox roll is.
    """
    seen = Guard()
    real = sweep_module.sweep

    def guarded_sweep(catalogue: Catalogue, used: Settings, **options: Any) -> SweepResult:
        library_before = tree(used.library)
        inbox_before = inbox_rolls(used)
        try:
            result = real(catalogue, used, **options)
        finally:
            # Also when the sweep stops with an error or is killed part-way.
            assert tree(used.library) == library_before, "a sweep changed library/"
            seen.runs += 1
        closed = {each.roll_name for each in result.closed}
        inbox_after = inbox_rolls(used)
        for name, before in inbox_before.items():
            if name in closed:
                assert not result.dry_run
                continue
            assert inbox_after.get(name) == before, f"a sweep changed the inbox roll {name}"
        seen.results.append(result)
        return result

    monkeypatch.setattr(sweep_module, "sweep", guarded_sweep)
    return seen


type MakeRoll = Callable[..., BuiltRoll]


@pytest.fixture
def closed_roll(settings: Settings, catalogue: Catalogue) -> MakeRoll:
    """Build a roll with one shot of every shape and take it to ``closed`` with the real
    promote, archive and close. Every shot is marked keep but the video and the unknown
    file, by default."""

    def make(
        name: str = "2026-12-01_test_01",
        *,
        not_kept: tuple[str, ...] = NOT_KEPT,
        keep_all: bool = False,
        close: bool = True,
    ) -> BuiltRoll:
        built = build_roll(settings, catalogue, name)
        finish_roll(settings, name, not_kept=not_kept, keep_all=keep_all, close=close)
        return built

    return make


def set_aside_at(catalogue: Catalogue, built: BuiltRoll) -> datetime:
    """The one time the roll's files not kept were set aside."""
    times = {
        record.set_aside_at
        for record in catalogue.list_files(roll_id=built.roll.id)
        if record.set_aside_at is not None
    }
    assert len(times) == 1
    return times.pop()


def stages(catalogue: Catalogue, built: BuiltRoll) -> dict[str, Stage]:
    return {
        str(record.rel_path): record.stage for record in catalogue.list_files(roll_id=built.roll.id)
    }


def whole_tree(root: Path) -> dict[str, Any]:
    """Every path under ``root`` with its mode, modification time and bytes."""
    return snapshot(root)


# The fake ntfy server, the read-only synthetic card and the fake immich-go of the ingest
# and upload tests, for the tests here that run the whole pipeline.
from tests.ingest.conftest import card, ntfy  # noqa: E402, F401
from tests.upload.conftest import fake  # noqa: E402, F401
