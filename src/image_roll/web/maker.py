"""One thread that makes pictures one at a time, those that someone wants to see now first
(``docs/edit.md`` §2.3).

A picture takes 190 to 255 MB of memory and a second or more of the processor, so two are never
made side by side. Nobody waits in here: whoever asks gets a :class:`~concurrent.futures.Future`.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from enum import IntEnum
from time import monotonic

#: Who asked for a picture and has not asked again in so many seconds does not look at it any
#: more. The app's page asks again every 15 seconds at the latest, and a sheet's tiles take turns.
WANTED_FOR = 60.0
#: What a picture is taken to need before one was made, in seconds, and what a quick version is: it
#: has no LUT, and mostly takes a tenth of the time.
_FIRST_GUESS = 2.0
_FIRST_GUESS_QUICK = 0.2

logger = logging.getLogger(__name__)


class DroppedError(Exception):
    """The photo has another edit by now, so this picture was not made."""


class Hurry(IntEnum):
    """Who asks for a picture. The lowest comes first."""

    #: One photo that a person has opened.
    OPENED = 0
    #: One of many on the contact sheet.
    ON_THE_SHEET = 1
    #: One of a search, which finds other photos with each letter that is typed.
    IN_A_SEARCH = 2
    #: Nobody yet: the edit was just saved.
    AHEAD = 3


#: Behind them all: someone asked, and has stopped asking.
_LEFT = 4


@dataclass(slots=True)
class _Job:
    key: str
    work: Callable[[], None]
    #: Whether it is a quick version, for how long it takes.
    quick: bool = False
    #: When each kind of asker last asked.
    asked: dict[Hurry, float] = field(default_factory=dict)
    #: Higher for what was asked for later.
    turn: int = 0
    done: Future[None] = field(default_factory=Future)

    def place(self) -> tuple[int, int]:
        """What it is sorted by: the hurry, and then what was asked for last comes first."""
        now = monotonic()
        for hurry in (Hurry.OPENED, Hurry.ON_THE_SHEET, Hurry.IN_A_SEARCH):
            if hurry in self.asked and now - self.asked[hurry] < WANTED_FOR:
                return hurry, -self.turn
        return (Hurry.AHEAD if set(self.asked) == {Hurry.AHEAD} else _LEFT), -self.turn


class Maker:
    """The pictures that wait, and the thread that makes them. It ends when none waits."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        #: By photo: only its latest edit is worth a picture.
        self._waiting: dict[str, _Job] = {}
        #: The photo whose picture is being made, and the picture.
        self._now: tuple[str, _Job] | None = None
        self._begun = 0.0
        self._running = False
        self._turns = 0
        #: What a picture has needed lately, in seconds, and what a quick version has.
        self._typical = {False: _FIRST_GUESS, True: _FIRST_GUESS_QUICK}

    def ask(
        self,
        photo: str,
        key: str,
        work: Callable[[], None],
        hurry: Hurry,
        *,
        quick: bool = False,
    ) -> Future[None]:
        """Have ``work`` done, once for each ``key``, and get what tells its end.

        Asking again for one that waits brings it to the front again. One of the same photo with
        another key that still waits is dropped. Its future ends with :class:`DroppedError`, and
        whoever waits for it asks again for what the photo has now. A failure of ``work`` is the
        future's exception. No future can be cancelled, for others may wait for it too.
        """
        dropped: _Job | None = None
        with self._lock:
            if self._now is not None and self._now[0] == photo and self._now[1].key == key:
                job = self._now[1]
                # An edit that came meanwhile was undone.
                dropped = self._waiting.pop(photo, None)
            else:
                waits = self._waiting.get(photo)
                if waits is not None and waits.key == key:
                    job = waits
                else:
                    dropped, job = waits, _Job(key, work, quick)
                    job.done.set_running_or_notify_cancel()
                    self._waiting[photo] = job
                self._turns += 1
                job.turn, job.asked[hurry] = self._turns, monotonic()
                self._start()
        if dropped is not None:
            dropped.done.set_exception(DroppedError())
        return job.done

    def seconds_until(self, photo: str) -> float:
        """About how long it takes until the photo's picture is made, as things stand now."""
        with self._lock:
            left = 0.0
            if self._now is not None:
                typical = self._typical[self._now[1].quick]
                left = max(0.0, typical - (monotonic() - self._begun))
            job = self._waiting.get(photo)
            if job is None:
                return left
            mine = job.place()
            return left + sum(
                self._typical[each.quick] for each in self._waiting.values() if each.place() <= mine
            )

    def _start(self) -> None:
        """Have a thread at work. The lock is held."""
        if self._running:
            return
        try:
            # A daemon: the server stops without waiting for a picture, and one that was not
            # finished has no name yet.
            threading.Thread(target=self._run, name="edited pictures", daemon=True).start()
        except RuntimeError as error:
            # The system has no thread to give. What waits stays, and the next who asks tries again.
            logger.warning("no edited picture is made now: %s", error)
        else:
            self._running = True

    def _run(self) -> None:
        while True:
            with self._lock:
                self._now = None
                if not self._waiting:
                    self._running = False
                    return
                photo = min(self._waiting, key=lambda each: self._waiting[each].place())
                job = self._waiting.pop(photo)
                self._now, self._begun = (photo, job), monotonic()
            try:
                job.work()
            except BaseException as error:
                # Whatever it was, the next photo still gets its picture.
                job.done.set_exception(error)
            else:
                took = monotonic() - self._begun
                self._typical[job.quick] = (self._typical[job.quick] + took) / 2
                job.done.set_result(None)
