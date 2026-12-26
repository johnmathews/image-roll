"""Making the finished photos: in the queue's turns, one at a time, and whole after any kill."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from collections import namedtuple
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from image_roll.catalogue.edit import Edit
from image_roll.catalogue.finished import PAUSES, Fault, FinishedPhoto, PhotoState
from image_roll.catalogue.store import FINISHED_PHOTO_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.finished import make as make_module
from image_roll.finished.make import PHOTOS, next_to_make, photo_file, wake_if_due
from image_roll.heavy_work import analysis_turn
from image_roll.lut.cube import Lut
from image_roll.lut.errors import LutError
from image_roll.quiet_hours import QuietHours
from image_roll.render import ahead as ahead_module
from image_roll.render import worker as worker_module
from image_roll.render.errors import FileNotRenderedError, Why
from image_roll.render.queue import WAKE_AHEAD, Queue, Request
from image_roll.render.run import AREA, FINISHED
from image_roll.render.worker import work_off
from tests.finished.killed import kill_at
from tests.finished.rolls import (
    BRIGHTER,
    CROPPED,
    JPG_ONLY,
    NAMESAKE,
    PAIR,
    RAW_ONLY,
    ROLL,
    build,
    closed,
    edit,
    keep,
)
from tests.presets.luts import leave_lut
from tests.promote.rolls import snapshot
from tests.render.stub import StubEngine, StubExiftool

ALL = {PAIR: BRIGHTER, NAMESAKE: CROPPED, RAW_ONLY: BRIGHTER, JPG_ONLY: CROPPED}


@pytest.fixture(autouse=True)
def _short_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker_module, "_AGAIN_SECONDS", 0.02)


def make_all(settings: Settings) -> list[str]:
    said: list[str] = []
    wake_if_due(settings)
    work_off(settings, said.append)
    return said


def now_of(catalogue: Catalogue, photo: FinishedPhoto) -> FinishedPhoto:
    return catalogue.finished_photo(photo.id)


def left_in_cache(settings: Settings) -> set[str]:
    """What is in the caches of the finished photos and of their renders."""
    folders = (settings.previews / PHOTOS, settings.previews / AREA / FINISHED)
    return {path.name for folder in folders if folder.exists() for path in folder.iterdir()}


def whole(settings: Settings, catalogue: Catalogue, photo: FinishedPhoto) -> bool:
    """The photo is made: its file is a whole JPEG, and the catalogue has its SHA-1."""
    path = photo_file(settings, photo.id)
    content = path.read_bytes()
    with Image.open(path) as image:
        image.load()
    sha1 = hashlib.sha1(content, usedforsecurity=False).hexdigest()
    made = now_of(catalogue, photo)
    return (made.state, made.sha1) == (PhotoState.MADE, sha1)


# --- what a run does -----------------------------------------------------------------------------


def test_every_edited_photo_is_made_from_its_original(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    built, photos = closed(settings, catalogue, ALL)
    before = snapshot(settings.library)

    said = make_all(settings)

    for photo in photos.values():
        assert whole(settings, catalogue, photo)
    assert left_in_cache(settings) == {f"{photo.id}.jpg" for photo in photos.values()}
    sizes = {}
    for key, photo in photos.items():
        with Image.open(photo_file(settings, photo.id)) as image:
            sizes[key] = image.size
    # The crop of the pair's JPG lies in the RAW's frame, which has the same proportions.
    assert sizes == {
        **{PAIR: (1500, 1000), RAW_ONLY: (1500, 1000)},
        **{NAMESAKE: (450, 300), JPG_ONLY: (450, 300)},
    }
    # darktable had a copy of the bytes that came from the card.
    raws = [built.contents[key + ".RAF"] for key in (PAIR, RAW_ONLY)]
    assert sorted(stub.raws) == sorted(raws)
    assert snapshot(settings.library) == before
    assert [line.rpartition(" in ")[0] for line in said] == [
        f"finished photo {photo.id}, {photo.name} of roll {ROLL}: made" for photo in photos.values()
    ]
    changes = [e for e in catalogue.events() if e.action == FINISHED_PHOTO_CHANGED]
    assert [(e.old, e.new, e.actor) for e in changes[4:]] == [
        ("waiting", "made", "render-queue")
    ] * 4
    assert not Queue(settings).is_woken()


def test_nothing_is_made_before_the_originals_are_in(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    from image_roll.promote.promote import promote_roll

    built = build(settings, catalogue)
    edit(catalogue, built.roll, {PAIR: BRIGHTER})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)
    assert not wake_if_due(settings)
    Queue(settings).wake()
    work_off(settings)
    assert stub.calls == []


def test_a_photo_of_a_retired_roll_is_still_made(settings: Settings, catalogue: Catalogue) -> None:
    built, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    catalogue.retire_roll(built.roll.id, actor="test")
    make_all(settings)
    assert whole(settings, catalogue, photos[PAIR])


def test_the_lut_of_the_approval_is_the_one_applied(
    settings: Settings, catalogue: Catalogue
) -> None:
    leave_lut(settings, "Warm", Lut(1 - Lut.identity(5).table))
    _, photos = closed(settings, catalogue, {PAIR: Edit(preset="Warm")})
    leave_lut(settings, "Warm", Lut.identity(5))
    make_all(settings)
    with Image.open(photo_file(settings, photos[PAIR].id)) as image:
        left, right = image.getpixel((5, 500)), image.getpixel((1490, 500))
    # The stand-in's render goes from black to nearly white, and this LUT turns it round.
    assert isinstance(left, tuple) and isinstance(right, tuple)
    assert left[1] > 240 and right[1] < 40


def test_a_photo_that_someone_waits_for_goes_first(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One asked for in the Edit view while finished photos are made is next, not last."""
    closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    other = build(settings, catalogue, "2026-12-05_test_01")
    asked = other.sha256(PAIR + ".RAF")
    real: Callable[..., None] = make_module.make
    on: list[str | None] = []

    def make(settings: Settings, photo: FinishedPhoto, turn: int, say: Any) -> None:
        on.append(Queue(settings).working_on())
        real(settings, photo, turn, say)
        if len(on) == 1:
            Queue(settings).ask(other.roll.name, asked)

    monkeypatch.setattr(worker_module, "make", make)
    make_all(settings)
    assert [call["raw_sha256"] == asked for call in stub.calls] == [False, True, False]
    assert on == [f"finished.{photo.id}" for photo in catalogue.finished_photos()]
    assert Queue(settings).working_on() is None


def test_an_analysis_goes_first(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    turn = analysis_turn(settings)
    turn.__enter__()
    waited: list[float] = []

    def sleep(seconds: float) -> None:
        assert now_of(catalogue, photos[PAIR]).state is PhotoState.WAITING
        waited.append(seconds)
        turn.__exit__(None, None, None)

    monkeypatch.setattr(worker_module, "sleep", sleep)
    make_all(settings)
    assert waited and whole(settings, catalogue, photos[PAIR])


def test_the_finished_photos_go_before_the_kept_ones(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also one that comes due while a kept photo is prepared."""
    monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", 0)
    monkeypatch.setattr(ahead_module, "ROOM_BESIDE_THE_CATALOGUE", 0)
    review = build(settings, catalogue, "2026-12-09_test_01")
    keep(catalogue, review.roll, PAIR, RAW_ONLY)
    closed(settings, catalogue, {PAIR: BRIGHTER})
    assert ahead_module.wake_if_due(settings)
    real = Queue.done

    def done(queue: Queue, request: Request) -> None:
        real(queue, request)
        if len(stub.calls) == 2:
            closed(settings, catalogue, {RAW_ONLY: BRIGHTER}, "2026-12-08_test_01")
            wake_if_due(settings)

    monkeypatch.setattr(Queue, "done", done)
    said = make_all(settings)
    assert ["ahead of time" in line for line in said] == [False, True, False, True]
    assert not Queue(settings).is_woken() and not Queue(settings).is_woken(WAKE_AHEAD)


def test_nothing_is_made_in_the_quiet_hours(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    now = datetime.now(UTC)
    hours = f"{now - timedelta(hours=1):%H:%M}-{now + timedelta(hours=1):%H:%M}"
    quiet = replace(settings, quiet_hours=QuietHours.read(hours, "UTC"))
    assert not wake_if_due(quiet)
    Queue(settings).wake()
    # The dataset can sleep, or be away: it is not looked at.
    shutil.move(settings.previews, settings.previews.with_name("away"))
    work_off(quiet)
    shutil.move(settings.previews.with_name("away"), settings.previews)
    # With the wake left there, systemd would start the command again and again until the morning.
    assert not Queue(settings).is_woken()
    assert (stub.calls, now_of(catalogue, photos[PAIR]).state) == ([], PhotoState.WAITING)


def test_a_run_that_reaches_the_quiet_hours_makes_no_other(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    clock = [datetime(2026, 12, 26, 22, 55, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return clock[0]

    monkeypatch.setattr(make_module, "datetime", Clock)
    hours = QuietHours.read("00:00-09:00", "Europe/Amsterdam")
    quiet = replace(settings, quiet_hours=hours)
    assert wake_if_due(quiet)
    work_off(quiet, lambda line: clock.append(clock.pop() + timedelta(minutes=6)))
    states = [photo.state for photo in catalogue.finished_photos()]
    assert states == [PhotoState.MADE, PhotoState.WAITING]
    assert not Queue(settings).is_woken()


def test_a_damaged_row_fails_alone(settings: Settings, catalogue: Catalogue) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE finished_photos SET frozen = '{}' WHERE shot = ?", (PAIR,))
    make_all(settings)
    fault, why, again = failed_with(catalogue, photos[PAIR])
    assert (fault, "backup" in why, again) == (Fault.NO_PICTURE, True, False)
    assert whole(settings, catalogue, photos[RAW_ONLY])


def test_a_photo_that_comes_due_as_the_run_ends_is_made_too(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Queue.rest
    rested: list[int] = []

    def rest(queue: Queue, which: str) -> None:
        if not rested:
            closed(settings, catalogue, {PAIR: BRIGHTER})
        rested.append(1)
        real(queue, which)

    monkeypatch.setattr(Queue, "rest", rest)
    Queue(settings).wake()
    work_off(settings)
    assert len(rested) == 2
    assert [photo.state for photo in catalogue.finished_photos()] == [PhotoState.MADE]


def test_without_a_catalogue_there_is_nothing_to_make(settings: Settings) -> None:
    assert next_to_make(settings) is None
    assert not settings.catalogue_db.exists()


# --- a kill --------------------------------------------------------------------------------------

STORE = "image_roll.catalogue.store:Catalogue"
MAKE = "image_roll.finished.make"


@pytest.mark.parametrize(
    ("step", "key"),
    [
        (f"before {STORE}.photo_started", PAIR),
        (f"after {STORE}.photo_started", PAIR),
        (f"before {MAKE}:render_archived", PAIR),
        ("before image_roll.render.run:tiff_fault", PAIR),
        (f"after {MAKE}:render_archived", PAIR),
        (f"before {MAKE}:in_own_process", JPG_ONLY),
        (f"after {MAKE}:in_own_process", PAIR),
        (f"after {MAKE}:write_tags", PAIR),
        (f"before {MAKE}:_flush_names", PAIR),
        (f"before {STORE}.photo_made", PAIR),
        (f"after {STORE}.photo_made", PAIR),
        (f"before {MAKE}:_drop_renders", PAIR),
        ("before image_roll.render.queue:Queue.rest", PAIR),
        ("after image_roll.render.queue:Queue.rest", PAIR),
    ],
)
def test_a_kill_at_any_step_is_mended_by_the_next_run(
    settings: Settings, catalogue: Catalogue, step: str, key: str
) -> None:
    _, photos = closed(settings, catalogue, {key: ALL[key]})
    before = snapshot(settings.library)
    assert wake_if_due(settings)

    kill_at(settings, "make", step)

    # A photo that counts as made is one that can be sent.
    if now_of(catalogue, photos[key]).state is PhotoState.MADE:
        assert whole(settings, catalogue, photos[key])
    else:
        # The wake is there still, so systemd starts the command again.
        assert Queue(settings).is_woken()
    work_off(settings)
    assert whole(settings, catalogue, photos[key])
    # Of a kill after the photo was made, the next photo's turn takes the render away.
    if "_drop_renders" not in step and step != "after " + STORE + ".photo_made":
        assert left_in_cache(settings) == {f"{photos[key].id}.jpg"}
    assert snapshot(settings.library) == before


def test_a_photo_that_takes_the_run_down_each_time_gets_a_pause(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    assert wake_if_due(settings)
    for _ in range(make_module.STARTS_AT_MOST):
        kill_at(settings, "make", f"after {STORE}.photo_started")
    make_all(settings)
    failed = now_of(catalogue, photos[PAIR])
    assert (failed.state, failed.fault) == (PhotoState.FAILED, Fault.UNKNOWN)
    assert failed.why is not None and "stopped 3 times" in failed.why
    # The others are made, and this one starts anew after its pause.
    assert whole(settings, catalogue, photos[RAW_ONLY])
    assert (failed.starts, failed.next_try_at is not None) == (0, True)


# --- failures ------------------------------------------------------------------------------------


def failed_with(catalogue: Catalogue, photo: FinishedPhoto) -> tuple[Fault | None, str, bool]:
    found = now_of(catalogue, photo)
    assert found.state is PhotoState.FAILED and found.why is not None
    return found.fault, found.why, found.next_try_at is not None


def in_library(settings: Settings, catalogue: Catalogue, photo: FinishedPhoto) -> Path:
    sha256 = photo.frozen.reads
    return settings.library / catalogue.library_copies([sha256])[sha256]


@pytest.mark.parametrize(
    ("how", "fault", "words", "again"),
    [
        ("nothing", Fault.NO_PICTURE, "darktable makes no whole picture", False),
        ("cut short", Fault.NO_PICTURE, "darktable makes no whole picture", False),
        ("killed", Fault.MEMORY, "ran out of memory", True),
    ],
)
def test_a_render_that_fails_is_told_and_holds_up_no_other(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    how: str,
    fault: Fault,
    words: str,
    again: bool,
) -> None:
    built, photos = closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    stub.goes(how, built.sha256(PAIR + ".RAF"))
    said = make_all(settings)
    found, why, later = failed_with(catalogue, photos[PAIR])
    assert (found, words in why, later) == (fault, True, again)
    assert said[0].startswith(f"error: finished photo {photos[PAIR].id}, ")
    assert whole(settings, catalogue, photos[RAW_ONLY])
    assert left_in_cache(settings) == {f"{photos[RAW_ONLY].id}.jpg"}


def test_an_original_that_changed_is_never_used_and_never_touched(
    settings: Settings, catalogue: Catalogue
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED})
    for photo in photos.values():
        path = in_library(settings, catalogue, photo)
        path.chmod(0o644)
        path.write_bytes(b"damaged")
        path.chmod(0o444)
    before = snapshot(settings.library)
    make_all(settings)
    for photo in photos.values():
        fault, why, again = failed_with(catalogue, photo)
        assert (fault, again) == (Fault.ORIGINAL, False)
        assert "no longer the file that was copied from the card" in why
    assert snapshot(settings.library) == before
    assert left_in_cache(settings) == set()


def test_an_original_that_is_gone_is_told_with_its_place(
    settings: Settings, catalogue: Catalogue
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    path = in_library(settings, catalogue, photos[PAIR])
    path.unlink()
    make_all(settings)
    fault, why, again = failed_with(catalogue, photos[PAIR])
    assert (fault, again) == (Fault.ORIGINAL, False)
    assert str(path) in why and "snapshot" in why


def test_a_library_that_is_away_is_tried_again(settings: Settings, catalogue: Catalogue) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    away = settings.library.with_name("away")
    settings.library.rename(away)
    make_all(settings)
    assert failed_with(catalogue, photos[PAIR])[::2] == (Fault.DISK, True)
    away.rename(settings.library)
    assert not wake_if_due(settings)  # not before its pause


def test_an_original_that_the_disk_does_not_give_is_not_taken_for_gone(
    settings: Settings, catalogue: Catalogue
) -> None:
    _, photos = closed(settings, catalogue, {JPG_ONLY: CROPPED})
    folder = in_library(settings, catalogue, photos[JPG_ONLY]).parent
    mode = folder.stat().st_mode
    folder.chmod(0)  # asking for the file is an error then, and no "no"
    try:
        make_all(settings)
    finally:
        folder.chmod(mode)
    assert failed_with(catalogue, photos[JPG_ONLY])[::2] == (Fault.DISK, True)


def test_a_cache_that_is_a_link_is_never_followed(
    settings: Settings, catalogue: Catalogue, tmp_path: Path
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "photos").mkdir(parents=True)
    (elsewhere / "renders").mkdir()
    (elsewhere / "photos" / ".hidden").write_text("not ours")
    sha256 = photos[PAIR].frozen.original.sha256
    (elsewhere / "renders" / f"{sha256}.older.tif").write_text("not ours")
    before = snapshot(elsewhere)
    (settings.previews / PHOTOS).symlink_to(elsewhere / "photos")
    (settings.previews / AREA).mkdir(exist_ok=True)
    (settings.previews / AREA / FINISHED).symlink_to(elsewhere / "renders")
    make_all(settings)
    assert failed_with(catalogue, photos[PAIR])[::2] == (Fault.DISK, True)
    assert snapshot(elsewhere) == before


def test_another_recipe_is_never_used_in_silence(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED})
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute(
            "UPDATE finished_photos SET frozen = json_set(frozen, '$.recipe', 'older') "
            "WHERE shot = ?",
            (PAIR,),
        )
    make_all(settings)
    fault, why, again = failed_with(catalogue, photos[PAIR])
    assert (fault, again, stub.calls) == (Fault.RECIPE, False, [])
    assert f"image-roll finish {ROLL} --retry --with-new-recipe" in why
    # A crop of the camera's own JPG knows no recipe.
    assert whole(settings, catalogue, photos[JPG_ONLY])


@pytest.mark.parametrize(("key", "made"), [(PAIR, BRIGHTER), (JPG_ONLY, CROPPED)])
def test_room_is_checked_before_anything_is_written(
    settings: Settings,
    catalogue: Catalogue,
    stub: StubEngine,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    made: Edit,
) -> None:
    _, photos = closed(settings, catalogue, {key: made})
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(
        shutil, "disk_usage", lambda _: usage(10**12, 0, make_module.ROOM_FOR_A_PHOTO - 1)
    )
    make_all(settings)
    assert failed_with(catalogue, photos[key])[::2] == (Fault.NO_ROOM, True)
    assert (stub.calls, left_in_cache(settings)) == ([], set())


def test_no_darktable_and_no_exiftool_are_told(
    settings: Settings, catalogue: Catalogue, exiftool: StubExiftool
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED, RAW_ONLY: BRIGHTER})
    wake_if_due(settings)
    work_off(replace(settings, darktable_cli="/nowhere/d", exiftool="/nowhere/e"))
    for photo in photos.values():
        fault, why, again = failed_with(catalogue, photo)
        assert (fault, again, "docs/runbook.md §3" in why) == (Fault.PROGRAM, True, True)


@pytest.mark.parametrize(
    ("error", "fault", "words"),
    [
        (OSError(28, "No space left on device"), Fault.NO_ROOM, "too full"),
        (OSError(5, "Input/output error"), Fault.DISK, "can't be used"),
        (MemoryError(), Fault.MEMORY, "out of memory"),
        (FileNotRenderedError("gone", why=Why.MEMORY), Fault.MEMORY, "out of memory"),
        (LutError("The LUT is damaged."), Fault.NO_PICTURE, "The LUT is damaged."),
        (ZeroDivisionError("odd"), Fault.UNKNOWN, "journalctl"),
    ],
)
def test_what_goes_wrong_afterwards_has_its_kind_and_its_sentence(
    settings: Settings,
    catalogue: Catalogue,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    fault: Fault,
    words: str,
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})

    def fails(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(make_module, "write_tags", fails)
    make_all(settings)
    found, why, again = failed_with(catalogue, photos[PAIR])
    assert (found, words in why, again) == (fault, True, fault.passes)
    assert left_in_cache(settings) == set()
    assert ("Traceback" in caplog.text) == (fault is Fault.UNKNOWN)


def test_a_jpg_that_is_no_picture_is_told(settings: Settings, catalogue: Catalogue) -> None:
    _, photos = closed(
        settings, catalogue, {JPG_ONLY: CROPPED}, contents={JPG_ONLY + ".JPG": b"no picture"}
    )
    make_all(settings)
    fault, why, again = failed_with(catalogue, photos[JPG_ONLY])
    assert (fault, again) == (Fault.NO_PICTURE, False)
    assert why.startswith("The original DSCF0076.JPG can't be read: ")


def test_an_edit_of_another_release_is_told(settings: Settings, catalogue: Catalogue) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute(
            "UPDATE finished_photos SET frozen = "
            "json_set(frozen, '$.edit', json_object('sparkle', 1))"
        )
    make_all(settings)
    assert failed_with(catalogue, photos[PAIR])[::2] == (Fault.NO_PICTURE, False)


def test_a_failure_that_passes_is_tried_again_after_growing_pauses(
    settings: Settings, catalogue: Catalogue, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    built, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    stub.goes("killed", built.sha256(PAIR + ".RAF"))
    clock = [datetime.now(UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return clock[0]

    monkeypatch.setattr(make_module, "datetime", Clock)
    for pause in (*PAUSES, PAUSES[-1]):
        make_all(settings)
        failed = now_of(catalogue, photos[PAIR])
        assert failed.next_try_at is not None
        assert abs(failed.next_try_at - clock[0] - pause) < timedelta(seconds=1)
        clock[0] += pause - timedelta(seconds=2)
        assert next_to_make(settings) is None
        clock[0] += timedelta(seconds=4)
    stub.goes("well", built.sha256(PAIR + ".RAF"))
    make_all(settings)
    assert whole(settings, catalogue, photos[PAIR])


def test_the_photos_folder_is_left_alone_by_the_clean_up_of_a_roll(
    settings: Settings, catalogue: Catalogue
) -> None:
    from image_roll.preview_cache import drop_roll

    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    make_all(settings)
    drop_roll(settings, ROLL)
    assert whole(settings, catalogue, photos[PAIR])
