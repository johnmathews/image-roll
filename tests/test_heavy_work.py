"""A render and an analysis never run together, in either order. Two analyses still may."""

from __future__ import annotations

import errno
import fcntl
import os
import pwd
import stat
import threading
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

import pytest

from image_roll import heavy_work
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import BusyError, analysis_turn, queue_turn, render_turn


def test_a_render_waits_for_the_analysis_to_end(settings: Settings) -> None:
    with analysis_turn(settings), pytest.raises(BusyError) as caught, render_turn(settings):
        pass
    assert "an analysis is running" in caught.value.message
    assert "Wait for an analysis to end" in (caught.value.hint or "")
    with render_turn(settings):
        pass


def test_a_second_render_is_told_that_it_is_a_render_that_runs(settings: Settings) -> None:
    with render_turn(settings), pytest.raises(BusyError) as caught, render_turn(settings):
        pass
    assert "another render is running" in caught.value.message


def test_an_analysis_waits_for_the_render_to_end(settings: Settings) -> None:
    with render_turn(settings), pytest.raises(BusyError) as caught, analysis_turn(settings):
        pass
    assert "a render is running" in caught.value.message
    assert "pgrep -l darktable-cli" in (caught.value.hint or "")
    with analysis_turn(settings):
        pass


def test_a_refused_render_does_not_keep_the_next_one_out(settings: Settings) -> None:
    with analysis_turn(settings), pytest.raises(BusyError), render_turn(settings):
        pass
    with render_turn(settings):
        pass


def test_two_analyses_may_run_together(settings: Settings) -> None:
    with analysis_turn(settings), analysis_turn(settings):
        pass


def test_the_lock_is_beside_the_catalogue_and_stays(settings: Settings, tmp_path: Path) -> None:
    moved = Settings(
        photos_root=settings.photos_root, catalogue_db_override=tmp_path / "catalogue.db"
    )
    with render_turn(moved):
        pass
    assert (tmp_path / ".heavy-work.lock").is_file()


def test_a_lock_that_cannot_be_opened_says_which_file(settings: Settings) -> None:
    settings.heavy_work_lock.mkdir()
    for turn in (analysis_turn, render_turn):
        with pytest.raises(ImageRollError, match="heavy-work"), turn(settings):
            pass


def test_a_lock_file_that_can_only_be_read_still_locks(settings: Settings) -> None:
    """As root's file is to the service user, when a command was once run as root."""
    settings.heavy_work_lock.touch()
    settings.heavy_work_lock.chmod(0o444)
    with analysis_turn(settings), pytest.raises(BusyError), render_turn(settings):
        pass
    with render_turn(settings), pytest.raises(BusyError), analysis_turn(settings):
        pass


def test_a_lock_file_root_makes_belongs_to_the_folders_owner(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[tuple[int, int]] = []
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "fchown", lambda descriptor, user, group: given.append((user, group)))
    before = os.umask(0o077)  # A strict root shell.
    try:
        for _ in range(2):  # Only the run that makes the file gives it away.
            with analysis_turn(settings):
                pass
    finally:
        os.umask(before)
    folder = settings.heavy_work_lock.parent.stat()
    # The lock itself, and the one that says that an analysis wants its turn.
    assert given == [(folder.st_uid, folder.st_gid)] * 2
    for path in (settings.heavy_work_lock, settings.analysis_waiting_lock):
        assert stat.S_IMODE(path.stat().st_mode) == 0o644


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_a_lock_file_nobody_else_may_read_names_its_owner_and_the_fix(settings: Settings) -> None:
    path = settings.heavy_work_lock
    path.touch()
    path.chmod(0)
    user = pwd.getpwuid(os.getuid()).pw_name
    with pytest.raises(ImageRollError) as caught, analysis_turn(settings):
        pass
    assert f"belongs to {user} with mode 000" in caught.value.message
    assert f"sudo chown {user} {path} && sudo chmod 644 {path}" in (caught.value.hint or "")


def no_locks(descriptor: int, operation: int) -> None:
    raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))


def test_a_disk_that_cannot_lock_is_an_error_a_person_can_read(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fcntl, "flock", no_locks)
    for turn in (analysis_turn, render_turn):
        with pytest.raises(ImageRollError, match="could not be locked") as caught, turn(settings):
            pass
        assert "IMAGE_ROLL_CATALOGUE_DB" in (caught.value.hint or "")


# --- the queue gives way -------------------------------------------------------------------


def started(work: Callable[[], None]) -> threading.Thread:
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def until(happened: Callable[[], bool]) -> None:
    deadline = monotonic() + 30
    while not happened():
        assert monotonic() < deadline, "it did not happen within 30 seconds"
        sleep(0.01)


def test_an_analysis_waits_for_the_photo_the_queue_is_on_and_then_runs(settings: Settings) -> None:
    alive: list[bool] = []
    ran: list[bool] = []

    def analyse() -> None:
        with analysis_turn(settings, alive=lambda: alive.append(True)):
            ran.append(True)

    with queue_turn(settings) as turn:
        assert turn is not None
        analysis = started(analyse)
        until(lambda: len(alive) >= 2)  # It says that it is alive while it waits.
        assert not ran
    analysis.join(30)
    assert ran


def test_the_queue_starts_no_photo_while_an_analysis_waits_or_runs(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Longer between two looks, so that the next photo could get in between them.
    monkeypatch.setattr("image_roll.heavy_work._LOOK_SECONDS", 1.5)
    waits, runs, ends = threading.Event(), threading.Event(), threading.Event()

    def analyse() -> None:
        with analysis_turn(settings, alive=waits.set):
            runs.set()
            ends.wait(30)

    with queue_turn(settings) as turn:
        assert turn is not None
        analysis = started(analyse)
        assert waits.wait(30)
    # The photo has ended, and the analysis has not looked again yet.
    with queue_turn(settings) as next_turn:
        assert next_turn is None
    assert not runs.is_set()
    assert runs.wait(30)
    with queue_turn(settings) as next_turn:
        assert next_turn is None
    ends.set()
    analysis.join(30)
    with queue_turn(settings) as next_turn:
        assert next_turn is not None


def test_an_analysis_that_has_waited_too_long_is_refused_and_says_what_to_look_at(
    settings: Settings,
) -> None:
    with (
        queue_turn(settings) as turn,
        pytest.raises(BusyError) as caught,
        analysis_turn(settings, longest_wait=0.1),
    ):
        pass
    assert turn is not None
    assert "a RAW file for the app" in caught.value.message
    assert "Nothing was changed" in caught.value.message
    hint = caught.value.hint or ""
    # The path unit starts the service again while a request is there, so both have to stop.
    assert "systemctl stop image-roll-render-queue.path image-roll-render-queue.service" in hint
    assert "systemctl start image-roll-render-queue.path" in hint
    # It wants nothing any more, so the queue goes on.
    with queue_turn(settings) as turn:
        assert turn is not None


def test_a_render_by_hand_is_refused_beside_the_queue_and_the_queue_waits_for_it(
    settings: Settings,
) -> None:
    with (
        queue_turn(settings) as turn,
        pytest.raises(BusyError, match="preparing a RAW file for the app") as caught,
        render_turn(settings),
    ):
        pass
    assert turn is not None
    assert "image-roll-render-queue.path" in (caught.value.hint or "")
    with render_turn(settings), queue_turn(settings) as turn:
        assert turn is None


def test_a_render_by_hand_does_not_slip_in_before_an_analysis_that_waits(
    settings: Settings,
) -> None:
    waits, ends = threading.Event(), threading.Event()

    def analyse() -> None:
        with analysis_turn(settings, alive=waits.set):
            ends.wait(30)

    with queue_turn(settings):
        analysis = started(analyse)
        assert waits.wait(30)
        with pytest.raises(BusyError, match="an analysis is running"), render_turn(settings):
            pass
    ends.set()
    analysis.join(30)


def test_an_analysis_is_not_refused_when_the_queue_ends_its_photo_at_that_moment(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The queue lets go between the look at the lock and the look at who holds it."""
    queue = queue_turn(settings)
    queue.__enter__()
    real = heavy_work._queue_has_it

    def lets_go_first(settings: Settings, doing: str) -> bool:
        queue.__exit__(None, None, None)
        return real(settings, doing)

    monkeypatch.setattr(heavy_work, "_queue_has_it", lets_go_first)
    with analysis_turn(settings):
        pass


def test_a_look_at_the_lock_does_not_refuse_a_render_by_hand(settings: Settings) -> None:
    """The queue looks for an analysis by taking its lock for an instant."""
    settings.analysis_waiting_lock.touch()
    with settings.analysis_waiting_lock.open() as looking:
        fcntl.flock(looking, fcntl.LOCK_EX)
        threading.Timer(0.02, lambda: fcntl.flock(looking, fcntl.LOCK_UN)).start()
        with render_turn(settings):
            pass


def test_a_render_by_hand_waits_only_for_a_kept_photo_that_nobody_opened(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran, alive = threading.Event(), threading.Event()

    def render() -> None:
        with render_turn(settings, alive=alive.set):
            ran.set()

    monkeypatch.setattr(heavy_work, "_WHICH_PHOTO_SECONDS", 0.5)
    with queue_turn(settings) as turn:
        assert turn is not None and not heavy_work.render_wants_it(settings)
        with heavy_work.ahead_turn(settings):
            by_hand = started(render)
            assert alive.wait(30)
            sleep(1.2)
            assert heavy_work.render_wants_it(settings) and not ran.is_set()
        # The mark goes a moment before the turn does.
        sleep(0.7)
    with queue_turn(settings) as turn:
        assert turn is None or ran.is_set()  # The queue does not slip in.
    by_hand.join(30)
    assert ran.is_set() and not heavy_work.render_wants_it(settings)


def test_a_render_by_hand_does_not_wait_for_ever(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(heavy_work, "_WHICH_PHOTO_SECONDS", 0.1)
    monkeypatch.setattr(heavy_work, "LONGEST_WAIT_FOR_A_KEPT_PHOTO_SECONDS", 0.6)
    with (
        queue_turn(settings),
        heavy_work.ahead_turn(settings),
        pytest.raises(BusyError, match="preparing a RAW file for the app"),
        render_turn(settings),
    ):
        pass
    with queue_turn(settings) as turn:
        assert turn is not None
