"""Record that a run was stopped, by SIGTERM or because its terminal went away (SIGHUP).

Python dies of either at once and runs no ``except``, so the run's record stayed at the
phase it was in and the app showed it as stalled (#41). :func:`recorded_stop` writes the
record first, then lets the signal do what it did before: nothing of the run is unwound,
so a stop still leaves what a kill leaves (``docs/ingest.md`` §6).
"""

from __future__ import annotations

import signal
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType

from image_roll.errors import ImageRollError
from image_roll.progress.writer import Progress

STOPPED_MESSAGE = "The run was stopped before it finished."
STOPPED_HINT = "Run the command again."


#: What stops a run: systemd or a person, and a terminal or SSH session that goes away.
_STOPS = (signal.SIGTERM, signal.SIGHUP)


@contextmanager
def recorded_stop(progress: Progress) -> Iterator[None]:
    """While inside, a SIGTERM or SIGHUP ends ``progress`` as failed, then takes its usual effect.

    Further ones are ignored while the record is written, which is one small file.
    A run that has not started or has ended keeps its record as it is. A process
    that ignores one of them goes on ignoring it. Python sets signal handlers from the
    main thread only: on another one this does nothing.
    """
    previous = {number: signal.getsignal(number) for number in _STOPS}
    handled = [
        number
        for number, handler in previous.items()
        # ``None`` is a handler Python did not install and could not put back.
        if handler is not None and handler is not signal.SIG_IGN
    ]
    if threading.current_thread() is not threading.main_thread():
        handled = []

    def stopped(number: int, frame: FrameType | None) -> None:
        # First of all: systemd signals every process of a unit and ``runuser`` signals its
        # child again, and a second SIGTERM would end the process in the middle of the write.
        for each in handled:
            signal.signal(each, signal.SIG_IGN)
        try:
            progress.fail(ImageRollError(STOPPED_MESSAGE, hint=STOPPED_HINT))
        finally:
            put_back()
            signal.raise_signal(number)

    def put_back() -> None:
        for each in handled:
            signal.signal(each, previous[each])

    for number in handled:
        signal.signal(number, stopped)
    try:
        yield
    finally:
        put_back()
