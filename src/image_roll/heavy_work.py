"""Keep a render and an analysis apart: the server has the memory for one of them.

One lock file beside the catalogue. Every analysis holds it shared, so two analyses still run
side by side as they did before renders existed. A render holds it alone, so it runs beside
no analysis and no other render. Nobody waits: whoever comes second gets a :class:`BusyError`
that says what is running. The kernel drops a lock when the last process that holds it ends,
so a run that died keeps nobody out.
"""

from __future__ import annotations

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager

from image_roll.config import Settings
from image_roll.errors import ImageRollError

_LEFT_BEHIND = (
    "When nobody is rendering, a darktable was left behind by a command that was killed: find "
    "it with `pgrep -l darktable-cli` and end it with `kill <its number>`."
)


class BusyError(ImageRollError):
    """A render was asked for while an analysis runs, or the other way round."""


@contextmanager
def analysis_turn(settings: Settings) -> Iterator[None]:
    """Hold the turn for an analysis. Raises :class:`BusyError` while a render runs."""
    descriptor = _opened(settings, "analyse")
    try:
        if not _taken(descriptor, fcntl.LOCK_SH):
            raise BusyError(
                "Couldn't start the analysis: a render is running, and the server does not have "
                "the memory for both. Nothing was changed.",
                hint="Wait for the render to end, or stop it: it goes on where it was when it is "
                f"started again. Then run the analysis again. {_LEFT_BEHIND}",
            )
        yield
    finally:
        os.close(descriptor)


@contextmanager
def render_turn(settings: Settings) -> Iterator[int]:
    """Hold the turn for a render. Raises :class:`BusyError` while anything else holds it.

    Gives the lock's descriptor. The engine's process inherits it, so when the command is
    killed and the engine is not, the lock lasts until the engine ends too.
    """
    descriptor = _opened(settings, "render")
    try:
        if not _taken(descriptor, fcntl.LOCK_EX):
            # Only analyses share the lock, so what still leaves room for one is an analysis.
            analysing = _taken(descriptor, fcntl.LOCK_SH)
            other = "an analysis" if analysing else "another render"
            raise BusyError(
                f"Couldn't start the render: {other} is running, and the server does not have "
                "the memory for both. Nothing was rendered.",
                hint=f"Wait for {other} to end, then run the render again."
                + ("" if analysing else f" {_LEFT_BEHIND}"),
            )
        yield descriptor
    finally:
        os.close(descriptor)


def _opened(settings: Settings, doing: str) -> int:
    """The lock file, open. It is never removed: two runs would then lock two files."""
    path = settings.heavy_work_lock
    try:
        return os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as error:
        raise ImageRollError(
            f"Couldn't {doing}: the lock file {path} could not be opened "
            f"({error.strerror or error}). Nothing was changed.",
            hint=f"Check that {path.parent} exists and that this user can write to it and to the "
            "file.",
        ) from error


def _taken(descriptor: int, how: int) -> bool:
    try:
        fcntl.flock(descriptor, how | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True
