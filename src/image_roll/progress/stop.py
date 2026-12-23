"""Record that a run was stopped, when systemd or a person stops it with SIGTERM.

Python dies of SIGTERM at once and runs no ``except``, so the run's record stayed at the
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


@contextmanager
def recorded_stop(progress: Progress) -> Iterator[None]:
    """While inside, a SIGTERM ends ``progress`` as failed, then takes its usual effect.

    Further ones are ignored while the record is written, which is one small file.
    A run that has not started or has ended keeps its record as it is. A process
    that ignores SIGTERM goes on ignoring it. Python sets signal handlers from the
    main thread only: on another one this does nothing.
    """
    previous = signal.getsignal(signal.SIGTERM)
    on_main = threading.current_thread() is threading.main_thread()
    # ``None`` is a handler Python did not install and could not put back.
    if not on_main or previous is None or previous is signal.SIG_IGN:
        yield
        return

    def stopped(number: int, frame: FrameType | None) -> None:
        # First of all: systemd signals every process of a unit and ``runuser`` signals its
        # child again, and a second SIGTERM would end the process in the middle of the write.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        try:
            progress.fail(ImageRollError(STOPPED_MESSAGE, hint=STOPPED_HINT))
        finally:
            signal.signal(signal.SIGTERM, previous)
            signal.raise_signal(signal.SIGTERM)

    signal.signal(signal.SIGTERM, stopped)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)
