"""Keep a render and an analysis apart: the server has the memory for one of them.

One lock file beside the catalogue. Every analysis holds it shared, so two analyses still run
side by side as they did before renders existed. A render holds it alone, so it runs beside
no analysis and no other render. The kernel drops a lock when the last process that holds it
ends, so a run that died keeps nobody out.

Between an analysis and a render that a person started nobody waits: whoever comes second gets
a :class:`BusyError` that says what is running. The queue of the renders the app asked for
gives way instead (ADR-0044). Four more lock files say who is who:

- an analysis holds ``analysis_waiting_lock`` from the moment it wants its turn, so the queue
  starts no other photo;
- the queue holds ``queue_turn_lock`` around its turn, so an analysis knows that waiting for
  it takes one photo and not hours;
- a render that a person started holds ``render_waiting_lock`` in the same way as an analysis;
- the queue holds ``ahead_turn_lock`` while it is on a kept photo that nobody opened
  (``image_roll.render.ahead``). It stops that one, so such a render waits a moment for it.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import pwd
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

from image_roll.config import Settings
from image_roll.errors import ImageRollError

_LEFT_BEHIND = (
    "When nobody is rendering, a darktable was left behind by a command that was killed: find "
    "it with `pgrep -l darktable-cli` and end it with `kill <its number>`."
)

#: The path unit goes first: it starts the service again while a request is there.
_STOP_THE_QUEUE = "sudo systemctl stop image-roll-render-queue.path image-roll-render-queue.service"
_START_THE_QUEUE = "sudo systemctl start image-roll-render-queue.path"


class BusyError(ImageRollError):
    """A render was asked for while an analysis runs, or the other way round."""


#: How long an analysis waits for the queue's photo. One takes half a minute, and darktable is
#: stopped after 10 minutes, so whoever waits longer waits for something that hangs.
LONGEST_WAIT_SECONDS = 900.0
#: How long a render that a person started waits for a kept photo that nobody opened. The photo
#: stops within seconds. When somebody opens it at that moment, it goes on to its end.
LONGEST_WAIT_FOR_A_KEPT_PHOTO_SECONDS = 90.0
#: How long it waits to see which kind of photo the queue is on.
_WHICH_PHOTO_SECONDS = 2.0
#: How often a wait looks again.
_LOOK_SECONDS = 0.5
#: A look at a lock holds it for an instant. Whoever finds it taken looks again after so long.
_INSTANT_SECONDS = 0.05


@contextmanager
def analysis_turn(
    settings: Settings,
    *,
    alive: Callable[[], None] = lambda: None,
    longest_wait: float = LONGEST_WAIT_SECONDS,
) -> Iterator[None]:
    """Hold the turn for an analysis.

    While the queue renders a photo this waits for that photo, ``longest_wait`` seconds at
    most, and calls ``alive`` about twice a second. Raises :class:`BusyError` after that, and
    at once while a render that a person started runs.
    """
    with (
        _open(settings.analysis_waiting_lock, "analyse") as wanted,
        _open(settings.heavy_work_lock, "analyse") as lock,
    ):
        while not _taken(settings.analysis_waiting_lock, wanted, fcntl.LOCK_SH):
            sleep(_INSTANT_SECONDS)  # The queue is looking whether an analysis waits.
        deadline = monotonic() + longest_wait
        while not _taken(settings.heavy_work_lock, lock, fcntl.LOCK_SH):
            if not _queue_has_it(settings, "analyse"):
                # The queue may have ended its photo since the look above.
                if _taken(settings.heavy_work_lock, lock, fcntl.LOCK_SH):
                    break
                raise BusyError(
                    "Couldn't start the analysis: a render is running, and the server does not "
                    "have the memory for both. Nothing was changed.",
                    hint="Wait for the render to end, or stop it: it goes on where it was when "
                    f"it is started again. Then run the analysis again. {_LEFT_BEHIND}",
                )
            if monotonic() >= deadline:
                raise BusyError(
                    "Couldn't start the analysis: the server is preparing a RAW file for the "
                    f"app, and it has not ended after a wait of {longest_wait / 60:.0f} "
                    "minutes. It should take less than one. Nothing was changed.",
                    hint="See what it does: journalctl -u image-roll-render-queue -e. Stop it: "
                    f"{_STOP_THE_QUEUE}. Run the analysis again, and when it has ended start "
                    f"the queue: {_START_THE_QUEUE}.",
                )
            alive()
            sleep(_LOOK_SECONDS)
        yield


@contextmanager
def render_turn(settings: Settings, *, alive: Callable[[], None] = lambda: None) -> Iterator[int]:
    """Hold the turn for a render that a person started. Raises :class:`BusyError` while
    anything else holds it, or an analysis waits for it. Only a kept photo that the queue
    prepares ahead of time gives way: this waits until it has, and calls ``alive`` meanwhile.

    Gives the lock's descriptor. The engine's process inherits it, so when the command is
    killed and the engine is not, the lock lasts until the engine ends too.
    """
    with (
        _open(settings.render_waiting_lock, "render") as wanted,
        _open(settings.heavy_work_lock, "render") as lock,
    ):
        while not _taken(settings.render_waiting_lock, wanted, fcntl.LOCK_SH):
            sleep(_INSTANT_SECONDS)  # The queue is looking whether a render waits.
        began, longest_wait = monotonic(), _WHICH_PHOTO_SECONDS
        while (analysing := analysis_wants_it(settings)) or not _taken(
            settings.heavy_work_lock, lock, fcntl.LOCK_EX
        ):
            queues = not analysing and _queue_has_it(settings, "render")
            if queues and not _is_free(settings.ahead_turn_lock, "render"):
                longest_wait = LONGEST_WAIT_FOR_A_KEPT_PHOTO_SECONDS
            if queues and monotonic() < began + longest_wait:
                alive()
                sleep(_LOOK_SECONDS)
                continue
            if queues:
                raise BusyError(
                    "Couldn't start the render: the server is preparing a RAW file for the app, "
                    "and it does not have the memory for both. Nothing was rendered.",
                    hint="Run the render again in a minute. When the app has asked for many, "
                    f"stop its queue first: {_STOP_THE_QUEUE}. Start it again afterwards: "
                    f"{_START_THE_QUEUE}.",
                )
            if not analysing and _taken(settings.heavy_work_lock, lock, fcntl.LOCK_EX):
                break  # The queue has ended its photo since the look above.
            # Only analyses share the lock, so what still leaves room for one is an analysis.
            analysing = analysing or _taken(settings.heavy_work_lock, lock, fcntl.LOCK_SH)
            other = "an analysis" if analysing else "another render"
            raise BusyError(
                f"Couldn't start the render: {other} is running, and the server does not have "
                "the memory for both. Nothing was rendered.",
                hint=f"Wait for {other} to end, then run the render again."
                + ("" if analysing else f" {_LEFT_BEHIND}"),
            )
        yield lock


@contextmanager
def queue_turn(settings: Settings) -> Iterator[int | None]:
    """The turn for one photo of the queue, or ``None`` while anybody else has or wants it.

    Gives the lock's descriptor, as :func:`render_turn` does. Never waits: the queue asks
    again a little later, before each photo.
    """
    if not analysis_wants_it(settings) and not render_wants_it(settings):
        # In this order, and let go in the other one: whoever finds the lock taken by the
        # queue also finds the mark that says so.
        with (
            _open(settings.queue_turn_lock, "render") as mark,
            _open(settings.heavy_work_lock, "render") as lock,
        ):
            if _taken(settings.queue_turn_lock, mark, fcntl.LOCK_EX) and _taken(
                settings.heavy_work_lock, lock, fcntl.LOCK_EX
            ):
                yield lock
                return
    yield None


@contextmanager
def ahead_turn(settings: Settings) -> Iterator[None]:
    """Say, inside :func:`queue_turn`, that the photo is one that nobody waits for."""
    with _open(settings.ahead_turn_lock, "render") as mark:
        while not _taken(settings.ahead_turn_lock, mark, fcntl.LOCK_EX):
            sleep(_INSTANT_SECONDS)  # A render is looking which kind it is.
        yield


def analysis_wants_it(settings: Settings) -> bool:
    """Whether an analysis runs or waits for its turn."""
    return _is_wanted(settings.analysis_waiting_lock)


def render_wants_it(settings: Settings) -> bool:
    """Whether a render that a person started runs or waits for its turn."""
    return _is_wanted(settings.render_waiting_lock)


def _is_wanted(path: Path) -> bool:
    with _open(path, "render") as wanted:
        for _ in range(3):
            if _taken(path, wanted, fcntl.LOCK_EX):
                return False
            sleep(_INSTANT_SECONDS)  # Another one may be looking, as this one is.
    return True


def _queue_has_it(settings: Settings, doing: str) -> bool:
    """Whether the render under way is the queue's."""
    return not _is_free(settings.queue_turn_lock, doing)


def _is_free(path: Path, doing: str) -> bool:
    with _open(path, doing) as mark:
        return _taken(path, mark, fcntl.LOCK_SH)


@contextmanager
def _open(path: Path, doing: str) -> Iterator[int]:
    descriptor = open_lock(path, doing)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def open_lock(path: Path, doing: str) -> int:
    """A lock file, open. It is never removed: two runs would then lock two files."""
    try:
        try:
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            return _reopened(path)
        _given_to_the_folders_owner(descriptor, path)
        return descriptor
    except OSError as error:
        raise ImageRollError(
            f"Couldn't {doing}: the lock file {path} could not be opened "
            f"({error.strerror or error}).{_whose(path)} Nothing was changed.",
            hint=_fix(path),
        ) from error


def _reopened(path: Path) -> int:
    try:
        return os.open(path, os.O_RDWR)
    except PermissionError:
        # Another user's file. Reading it is enough to lock it on a local disk.
        return os.open(path, os.O_RDONLY)


def _given_to_the_folders_owner(descriptor: int, path: Path) -> None:
    """Make a new lock file one that every user of the catalogue can lock.

    A command run once as root would otherwise leave a file that keeps the service user out
    of every later analysis.
    """
    with contextlib.suppress(OSError):
        os.fchmod(descriptor, 0o644)
        if os.geteuid() == 0:
            folder = path.parent.stat()
            os.fchown(descriptor, folder.st_uid, folder.st_gid)


def _whose(path: Path) -> str:
    try:
        found = path.stat()
    except OSError:
        return ""
    return f" It belongs to {_user(found.st_uid)} with mode {stat.S_IMODE(found.st_mode):03o}."


def _fix(path: Path) -> str:
    if not path.is_file():
        return f"Check that {path.parent} exists and that this user can write to it."
    try:
        owner = _user(path.parent.stat().st_uid)
    except OSError:
        return f"Check that this user can read {path.parent}."
    return (
        f"Give the file to the user that runs image-roll: sudo chown {owner} {path} && "
        f"sudo chmod 644 {path}"
    )


def _user(number: int) -> str:
    try:
        return pwd.getpwuid(number).pw_name
    except KeyError:
        return str(number)


def _taken(path: Path, descriptor: int, how: int) -> bool:
    try:
        fcntl.flock(descriptor, how | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    except OSError as error:
        raise ImageRollError(
            f"Couldn't start: the lock file {path}, which keeps a render and an analysis apart, "
            f"could not be locked ({error.strerror or error}). Nothing was changed.",
            hint="The catalogue's folder has to be on a disk that can lock files, which a "
            "network share may not. Set IMAGE_ROLL_CATALOGUE_DB to a path on local disk "
            "(docs/runbook.md §1), or run the command again if the share was away for a moment.",
        ) from error
    return True
