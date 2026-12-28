"""Pictures are made one at a time, and those that someone waits for come first."""

from __future__ import annotations

import threading
from collections.abc import Callable

import pytest

from image_roll.web import maker as making
from image_roll.web.maker import WANTED_FOR, DroppedError, Hurry, Maker

SOON = 10


class Bench:
    """A maker whose first picture holds the others up until it is let go."""

    def __init__(self) -> None:
        self.maker, self.made = Maker(), list[str]()
        self.go, self.started = threading.Event(), threading.Event()
        self.first = self.maker.ask("first", "first", self._slow, Hurry.AHEAD)
        assert self.started.wait(SOON)

    def _slow(self) -> None:
        self.started.set()
        assert self.go.wait(SOON)
        self.made.append("first")

    def work(self, name: str) -> Callable[[], None]:
        return lambda: self.made.append(name)


def test_what_somebody_waits_for_comes_first_and_then_what_was_asked_for_last() -> None:
    bench = Bench()
    asked = [
        bench.maker.ask(name, name, bench.work(name), hurry)
        for name, hurry in (
            ("saved", Hurry.AHEAD),
            ("tile 1", Hurry.ON_THE_SHEET),
            ("tile 2", Hurry.ON_THE_SHEET),
            ("opened", Hurry.OPENED),
            ("found", Hurry.IN_A_SEARCH),
        )
    ]
    bench.go.set()
    for each in asked:
        each.result(SOON)
    assert bench.made == ["first", "opened", "tile 2", "tile 1", "found", "saved"]


def test_one_asked_for_twice_is_made_once_and_as_soon_as_the_more_urgent_wants() -> None:
    bench = Bench()
    ahead = bench.maker.ask("a", "a", bench.work("a"), Hurry.AHEAD)
    tile = bench.maker.ask("b", "b", bench.work("b"), Hurry.ON_THE_SHEET)
    assert bench.maker.ask("a", "a", bench.work("a"), Hurry.OPENED) is ahead
    assert bench.maker.ask("first", "first", bench.work("again"), Hurry.OPENED) is bench.first
    bench.go.set()
    tile.result(SOON)
    assert bench.made == ["first", "a", "b"]


def test_a_later_edit_of_the_photo_takes_the_place_of_one_that_waits() -> None:
    bench = Bench()
    old = bench.maker.ask("photo", "old", bench.work("old"), Hurry.OPENED)
    new = bench.maker.ask("photo", "new", bench.work("new"), Hurry.AHEAD)
    with pytest.raises(DroppedError):
        old.result(SOON)
    bench.go.set()
    new.result(SOON)
    assert bench.made == ["first", "new"]


def test_a_failure_is_told_and_the_next_is_made_all_the_same() -> None:
    bench = Bench()

    def fails() -> None:
        raise MemoryError

    failed = bench.maker.ask("a", "a", fails, Hurry.OPENED)
    after = bench.maker.ask("b", "b", bench.work("b"), Hurry.OPENED)
    assert not failed.cancel()  # Somebody else may wait for it too.
    bench.go.set()
    with pytest.raises(MemoryError):
        failed.result(SOON)
    after.result(SOON)
    assert bench.made == ["first", "b"]


def test_asking_again_brings_a_tile_to_the_front() -> None:
    bench = Bench()
    asked = [bench.maker.ask(name, name, bench.work(name), Hurry.ON_THE_SHEET) for name in "abcab"]
    bench.go.set()
    for each in asked:
        each.result(SOON)
    assert bench.made == ["first", "b", "a", "c"]


def test_what_nobody_asks_for_any_more_sinks_behind_the_rest_and_is_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    monkeypatch.setattr(making, "monotonic", lambda: clock[0])
    bench = Bench()
    asked = [
        bench.maker.ask("left open", "o", bench.work("left open"), Hurry.OPENED),
        bench.maker.ask("scrolled away", "s", bench.work("scrolled away"), Hurry.ON_THE_SHEET),
        bench.maker.ask("in view", "v", bench.work("in view"), Hurry.ON_THE_SHEET),
        bench.maker.ask("found", "f", bench.work("found"), Hurry.IN_A_SEARCH),
        bench.maker.ask("saved", "a", bench.work("saved"), Hurry.AHEAD),
    ]
    clock[0] = WANTED_FOR + 1
    bench.maker.ask("in view", "v", bench.work("in view"), Hurry.ON_THE_SHEET)
    bench.go.set()
    for each in asked:
        each.result(SOON)
    assert bench.made == ["first", "in view", "saved", "found", "scrolled away", "left open"]


def test_an_opened_photo_that_was_closed_is_one_of_the_sheet_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    monkeypatch.setattr(making, "monotonic", lambda: clock[0])
    bench = Bench()
    bench.maker.ask("a", "a", bench.work("a"), Hurry.OPENED)
    clock[0] = WANTED_FOR + 1
    a = bench.maker.ask("a", "a", bench.work("a"), Hurry.ON_THE_SHEET)
    b = bench.maker.ask("b", "b", bench.work("b"), Hurry.ON_THE_SHEET)
    bench.go.set()
    a.result(SOON), b.result(SOON)
    assert bench.made == ["first", "b", "a"]


def test_an_edit_that_is_undone_while_the_one_before_is_made_costs_nothing() -> None:
    bench = Bench()
    undone = bench.maker.ask("first", "second edit", bench.work("second edit"), Hurry.AHEAD)
    assert bench.maker.ask("first", "first", bench.work("again"), Hurry.AHEAD) is bench.first
    with pytest.raises(DroppedError):
        undone.result(SOON)
    last = bench.maker.ask("b", "b", bench.work("b"), Hurry.AHEAD)
    bench.go.set()
    last.result(SOON)
    assert bench.made == ["first", "b"]


def test_a_thread_that_cannot_start_is_tried_again_with_the_next(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def none(self: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    maker, made = Maker(), list[str]()
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", none)
        first = maker.ask("a", "a", lambda: made.append("a"), Hurry.AHEAD)
        assert not first.done()
    maker.ask("b", "b", lambda: made.append("b"), Hurry.OPENED).result(SOON)
    first.result(SOON)
    assert made == ["b", "a"]


def test_how_long_it_takes_goes_by_what_is_made_before(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [0.0]
    monkeypatch.setattr(making, "monotonic", lambda: clock[0])
    maker = Maker()

    def slow() -> None:
        clock[0] += 6

    maker.ask("a", "a", slow, Hurry.OPENED).result(SOON)
    # From here on 4 seconds: half of the first guess of 2, and half of 6.
    monkeypatch.setattr(maker, "_start", lambda: None)
    for name in "abc":
        maker.ask(name, name, slow, Hurry.ON_THE_SHEET)
    assert [maker.seconds_until(name) for name in "abc"] == [12, 8, 4]


def test_a_quick_version_is_expected_by_what_quick_versions_took(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    monkeypatch.setattr(making, "monotonic", lambda: clock[0])
    maker = Maker()

    def takes(seconds: float) -> Callable[[], None]:
        def work() -> None:
            clock[0] += seconds

        return work

    maker.ask("a", "a", takes(6), Hurry.OPENED).result(SOON)
    maker.ask("b", "b", takes(0.6), Hurry.OPENED, quick=True).result(SOON)
    monkeypatch.setattr(maker, "_start", lambda: None)
    maker.ask("exact", "x", takes(6), Hurry.ON_THE_SHEET)
    maker.ask("quick", "q", takes(0.6), Hurry.ON_THE_SHEET, quick=True)
    # Halfway from the first guesses of 2 and 0.2 seconds.
    assert maker.seconds_until("quick") == pytest.approx(0.4)
    assert maker.seconds_until("exact") == pytest.approx(4.4)


def test_how_long_the_one_being_made_still_takes(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [0.0]
    monkeypatch.setattr(making, "monotonic", lambda: clock[0])
    bench = Bench()
    bench.maker.ask("next", "n", bench.work("next"), Hurry.AHEAD)
    for now, first, then in ((0.0, 2, 4), (1.5, 0.5, 2.5), (9.0, 0, 2)):
        clock[0] = now
        assert (bench.maker.seconds_until("first"), bench.maker.seconds_until("next")) == (
            first,
            then,
        )
    bench.go.set()


def test_it_starts_again_after_it_ran_out_of_work() -> None:
    maker, made = Maker(), list[int]()
    for number in range(3):
        maker.ask("a", str(number), lambda: made.append(1), Hurry.OPENED).result(SOON)
    assert len(made) == 3
