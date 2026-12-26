"""The queue's own files: order, asking twice, a damaged or a strange file, and a full disk."""

from __future__ import annotations

import errno
import os
import threading
from pathlib import Path
from time import time

import pytest

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.render.errors import Why
from image_roll.render.queue import STARTS_AT_MOST, Entry, Queue, Request, Standing

ROLL = "2026-12-01_test_01"
OTHER_ROLL = "2026-12-01_test_010"
ONE, TWO, THREE = "1" * 64, "2" * 64, "3" * 64

WAITING = Entry(Standing.WAITING)


@pytest.fixture
def queue(settings: Settings) -> Queue:
    return Queue(settings)


def requests_in(queue: Queue) -> list[str]:
    return sorted(path.name for path in queue.folder.glob("*.request"))


def taken(queue: Queue) -> list[str]:
    """The checksums in the order they are worked off."""
    order: list[str] = []
    with queue.at_work():
        while (request := queue.take()) is not None:
            order.append(request.sha256)
            queue.done(request)
    return order


def test_the_photo_asked_for_last_comes_first(queue: Queue) -> None:
    for sha256 in (ONE, TWO, THREE):
        queue.ask(ROLL, sha256)
    assert taken(queue) == [THREE, TWO, ONE]


def test_asking_twice_moves_a_photo_up_and_leaves_one_request(queue: Queue) -> None:
    for sha256 in (ONE, TWO, ONE):
        queue.ask(ROLL, sha256)
    assert len(requests_in(queue)) == 2
    assert taken(queue) == [ONE, TWO]


def test_many_asks_at_once_leave_one_request_each(queue: Queue) -> None:
    together = threading.Barrier(8)

    def ask(sha256: str) -> None:
        together.wait(30)
        queue.ask(ROLL, sha256)

    threads = [threading.Thread(target=ask, args=(each,)) for each in (ONE, TWO) * 4]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert requests_in(queue) == [f"{ONE}.{ROLL}.request", f"{TWO}.{ROLL}.request"]
    assert sorted(taken(queue)) == [ONE, TWO]


def test_the_name_is_the_one_the_path_unit_waits_for(queue: Queue) -> None:
    queue.ask(ROLL, ONE)
    [path] = queue.folder.glob("*.request")
    assert path.name == f"{ONE}.{ROLL}.request"
    assert not path.name.startswith(".")


def test_a_photo_nobody_asked_for_has_no_standing(queue: Queue) -> None:
    assert queue.look(ROLL, ONE) is None
    assert not queue.folder.exists()  # Looking makes nothing.
    queue.ask(ROLL, TWO)
    assert queue.look(ROLL, ONE) is None


def test_a_photo_waits_then_is_prepared_then_leaves(queue: Queue) -> None:
    queue.ask(ROLL, ONE)
    queue.ask(ROLL, TWO)
    assert queue.look(ROLL, ONE) == WAITING
    with queue.at_work():
        assert queue.look(ROLL, TWO) == WAITING
        request = queue.take()
        assert request is not None
        assert queue.look(ROLL, TWO) == Entry(Standing.PREPARING)
        assert queue.look(ROLL, ONE) == WAITING
        queue.done(request)
        assert queue.look(ROLL, TWO) is None


def test_a_photo_a_dead_run_was_on_waits_again(queue: Queue) -> None:
    queue.ask(ROLL, ONE)
    with queue.at_work():
        assert queue.take() is not None
    # The run has ended without an answer, as a kill ends it.
    assert queue.look(ROLL, ONE) == WAITING
    with queue.at_work():
        assert queue.look(ROLL, ONE) == WAITING


def test_a_failure_stays_until_somebody_asks_again(queue: Queue) -> None:
    queue.ask(ROLL, ONE)
    with queue.at_work():
        request = queue.take()
        assert request is not None
        queue.fail(request, Why.NO_ROOM)
        assert queue.is_empty()
    assert queue.look(ROLL, ONE) == Entry(Standing.FAILED, Why.NO_ROOM)
    queue.ask(ROLL, ONE)
    assert queue.look(ROLL, ONE) == WAITING
    assert list(queue.folder.glob("*.failed")) == []


def test_a_photo_that_takes_the_run_down_each_time_is_given_up(queue: Queue) -> None:
    queue.ask(ROLL, ONE)
    queue.ask(ROLL, TWO)
    for _ in range(STARTS_AT_MOST):
        with queue.at_work():
            request = queue.take()
        assert request is not None and request.sha256 == TWO
    with queue.at_work():
        request = queue.take()
        assert request is not None and request.sha256 == ONE
    assert queue.look(ROLL, TWO) == Entry(Standing.FAILED, Why.UNKNOWN)
    # Asked for again, it starts from none.
    queue.ask(ROLL, TWO)
    with queue.at_work():
        request = queue.take()
        assert request is not None and (request.sha256, request.starts) == (TWO, 0)


def test_asking_again_does_not_forget_how_often_it_took_the_run_down(queue: Queue) -> None:
    """A page that asks each time it is opened would else keep the others out for ever."""
    for _ in range(STARTS_AT_MOST):
        queue.ask(ROLL, ONE)
        with queue.at_work():
            assert queue.take() is not None
    queue.ask(ROLL, ONE)
    with queue.at_work():
        assert queue.take() is None
    assert queue.look(ROLL, ONE) == Entry(Standing.FAILED, Why.UNKNOWN)


def test_a_request_nobody_starts_is_told_as_one(
    queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue.ask(ROLL, ONE)
    now = time()
    monkeypatch.setattr("image_roll.render.queue.time", lambda: now + 119)
    assert queue.look(ROLL, ONE) == WAITING
    monkeypatch.setattr("image_roll.render.queue.time", lambda: now + 122)
    assert queue.look(ROLL, ONE) == Entry(Standing.FAILED, Why.NOT_STARTED)
    with queue.at_work():
        assert queue.look(ROLL, ONE) == WAITING


def test_a_second_run_waits_for_the_first(queue: Queue) -> None:
    entered = threading.Event()

    def second() -> None:
        with queue.at_work():
            entered.set()

    with queue.at_work():
        thread = threading.Thread(target=second, daemon=True)
        thread.start()
        assert not entered.wait(0.2)
    assert entered.wait(30)
    thread.join(30)


@pytest.mark.parametrize("content", ["", "{", "[1]", '{"asked": "x", "starts": -1}'])
def test_a_request_with_damaged_content_still_counts(queue: Queue, content: str) -> None:
    queue.ask(ROLL, ONE)
    (queue.folder / f"{TWO}.{ROLL}.request").write_text(content)
    assert taken(queue) == [ONE, TWO]


@pytest.mark.parametrize("content", ["", '{"why": "of another release"}', '{"why": 3}'])
def test_a_failure_with_damaged_content_is_still_one(queue: Queue, content: str) -> None:
    queue.folder.mkdir()
    (queue.folder / f"{ONE}.{ROLL}.failed").write_text(content)
    assert queue.look(ROLL, ONE) == Entry(Standing.FAILED, Why.UNKNOWN)


def test_what_only_looks_like_a_request_is_none(queue: Queue) -> None:
    folder = queue.folder / f"{ONE}.{ROLL}.request"
    folder.mkdir(parents=True)
    note = queue.folder / "mine.request"
    note.write_text("a note")
    queue.ask(ROLL, TWO)
    assert sorted(queue.strangers()) == [folder, note]
    assert taken(queue) == [TWO]
    assert queue.is_empty()


# --- the clean-up --------------------------------------------------------------------------


def test_a_roll_is_forgotten_whole_and_no_other_is(queue: Queue) -> None:
    for roll in (ROLL, OTHER_ROLL):
        queue.ask(roll, ONE)
        (queue.folder / f"{TWO}.{roll}.failed").write_text("{}")
        (queue.folder / f".{THREE}.{roll}.request.tmp").write_text("")  # From a killed writer.
    assert queue.forget(ROLL) == []
    left = {path.name for path in queue.folder.iterdir()} - {".lock", ".worker"}
    assert left == {
        f"{ONE}.{OTHER_ROLL}.request",
        f"{TWO}.{OTHER_ROLL}.failed",
        f".{THREE}.{OTHER_ROLL}.request.tmp",
    }


def test_a_failure_of_a_forgotten_roll_leaves_nothing(queue: Queue) -> None:
    """The roll is removed while the queue is on one of its photos."""
    queue.ask(ROLL, ONE)
    with queue.at_work():
        request = queue.take()
        assert request is not None
        queue.forget(ROLL)
        queue.fail(request, Why.DISK)
    assert queue.look(ROLL, ONE) is None


def test_what_cannot_be_forgotten_is_named_and_the_rest_goes(queue: Queue) -> None:
    (queue.folder / f"{ONE}.{ROLL}.request").mkdir(parents=True)
    queue.ask(ROLL, TWO)
    [(path, reason)] = queue.forget(ROLL)
    assert path.name == f"{ONE}.{ROLL}.request" and reason
    assert queue.look(ROLL, TWO) is None


def test_a_queue_that_cannot_be_used_never_stops_a_clean_up(queue: Queue) -> None:
    (queue.folder / ".lock").mkdir(parents=True)
    [(path, reason)] = queue.forget(ROLL)
    assert path == queue.folder and "lock" in reason


def test_a_folder_that_cannot_be_read_never_stops_a_clean_up(
    queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue.ask(ROLL, ONE)

    def broken(self: Path) -> None:
        raise OSError(errno.EIO, os.strerror(errno.EIO))

    monkeypatch.setattr(Path, "iterdir", broken)
    assert queue.forget(ROLL) == [(queue.folder, os.strerror(errno.EIO))]


# --- a full disk ---------------------------------------------------------------------------


@pytest.fixture
def full(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """From here on nothing new can be written to the queue's disk."""

    def refuse(self: Queue, name: str, content: dict[str, object]) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(Queue, "_write", refuse)
    return monkeypatch


def test_asking_on_a_full_disk_says_why(queue: Queue, full: pytest.MonkeyPatch) -> None:
    with pytest.raises(ImageRollError, match="No space left") as caught:
        queue.ask(ROLL, ONE)
    assert "Couldn't ask for the RAW file" in caught.value.message
    assert queue.look(ROLL, ONE) is None


def test_a_failure_on_a_full_disk_still_takes_the_request_away(
    queue: Queue, request: pytest.FixtureRequest
) -> None:
    """Left there, systemd would start the command again at once, and for ever."""
    queue.ask(ROLL, ONE)
    request.getfixturevalue("full")
    with queue.at_work():
        taken = queue.take()
        assert taken == Request(ONE, ROLL, 1, 0)
        queue.fail(taken, Why.NO_ROOM)
        assert queue.is_empty()
    assert queue.look(ROLL, ONE) == Entry(Standing.FAILED, Why.UNKNOWN)


def test_a_write_that_fails_leaves_no_half_file(
    queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(descriptor: int) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(os, "fsync", refuse)
    with pytest.raises(ImageRollError):
        queue.ask(ROLL, ONE)
    assert {path.name for path in queue.folder.iterdir()} == {".lock"}


def test_a_queue_that_cannot_be_read_says_so(queue: Queue, monkeypatch: pytest.MonkeyPatch) -> None:
    queue.ask(ROLL, ONE)
    (queue.folder / f"{ONE}.{ROLL}.request").rename(queue.folder / f"{ONE}.{ROLL}.failed")

    def broken(self: Queue, path: Path) -> dict[str, object]:
        raise OSError(errno.EIO, os.strerror(errno.EIO))

    monkeypatch.setattr(Queue, "_read", broken)
    with pytest.raises(ImageRollError, match="Couldn't see how the RAW file stands"):
        queue.look(ROLL, ONE)
