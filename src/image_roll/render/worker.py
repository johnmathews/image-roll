"""Work off the queue: prepare the RAW files the app asked for, the last one first. Then make the
finished photos of closed rolls that can be made now (``image_roll.finished.make``), and last
prepare the RAW files of edited and kept photos that nobody has opened yet
(``image_roll.render.ahead``).

``image-roll render-queue`` runs this, started by systemd. It ends when there is nothing left to do,
and leaves no request behind that it did not answer: systemd would start it again at once. Each
photo has a turn of its own (``image_roll.heavy_work.queue_turn``), so an analysis gets in
between two photos. ``docs/render.md`` §10 and ADR-0044.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from functools import partial
from time import perf_counter, sleep

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, FileKind, FileRecord
from image_roll.catalogue.store import Catalogue, KeptRaw, UnknownRollError
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.make import make, next_to_make, on
from image_roll.heavy_work import ahead_turn, queue_turn
from image_roll.lut.errors import ExportError
from image_roll.progress.writer import Progress
from image_roll.render.ahead import Ahead, GaveWayError, ingest_is_on
from image_roll.render.camera import camera_picture
from image_roll.render.errors import FileNotRenderedError, RenderError, Why, why_the_disk
from image_roll.render.queue import WAKE, WAKE_AHEAD, Queue, Request
from image_roll.render.reduced import (
    measured_file,
    measured_with,
    reduced_file,
    size_of,
    write_reduced_apart,
)
from image_roll.render.run import AHEAD, finished_render, render_one

#: How often the queue asks again for a turn while an analysis, or a render by hand, has it.
_AGAIN_SECONDS = 1.0

_logger = logging.getLogger("image_roll.render")


class _NotNeededError(Exception):
    """The shot has gone, or its roll is past review. Nobody edits it any more."""


def work_off(settings: Settings, say: Callable[[str], None] = lambda line: None) -> None:
    """Prepare every RAW file in the queue, and those asked for meanwhile, then make the finished
    photos that are due, then prepare the edited and kept photos. Before each it looks again for one
    that goes first.

    ``say`` hears one line about each. A second run waits until the first has ended. Raises
    :class:`RenderError` while the photos dataset is missing. The requests stay then, and
    systemd starts the command again after a pause, until the dataset is back.
    """
    queue = Queue(settings)
    ahead = Ahead(settings, queue)
    with queue.at_work():
        _set_aside_strange_wakes(queue, say)
        waited = ""
        while _something_to_do(settings, queue, ahead):
            _check_dataset(settings)
            waits = ""
            with queue_turn(settings) as turn:
                # Taken with the turn in hand: a newer request may have come during the wait.
                request = None if turn is None else queue.take()
                if turn is None:
                    waits = "an analysis or a render started by hand"
                elif request is not None:
                    _answer(settings, queue, request, turn, say)
                elif (photo := next_to_make(settings)) is not None:
                    queue.says_it_is_on(on(photo))
                    make(settings, photo, turn, say)
                    queue.says_it_is_on("")
                elif ingest_is_on(settings):
                    waits = "an ingest"
                else:
                    with ahead_turn(settings):
                        if (kept := ahead.next()) is not None:
                            _prepare_ahead(settings, queue, ahead, kept, turn, say)
            if waits:
                if waits != waited:
                    say(f"Waiting: {waits} is running.")
                sleep(_AGAIN_SECONDS)
            waited = waits
        if settings.quiet_hours.until() is None:
            ahead.clean_up()  # What a killed run left, of a photo that is not prepared any more.
        for path in queue.strangers():
            raise RenderError(
                f"{path} looks like a request for a RAW file and is none.",
                hint="Delete it. systemd starts this command again for as long as it is there.",
            )


def _set_aside_strange_wakes(queue: Queue, say: Callable[[str], None]) -> None:
    try:
        for path, target in queue.set_aside_strange_wakes():
            say(
                f"{path} was set aside as {target.name}: this release does not know it, and "
                "systemd starts this command for as long as it is there."
            )
    except OSError as error:
        raise RenderError(
            f"Couldn't set aside a file that this release does not know "
            f"({error.filename or queue.folder}: {error.strerror or error}).",
            hint=f"Delete every .wake file in {queue.folder}. systemd starts this command again "
            "for as long as an unknown one is there.",
        ) from error


def _something_to_do(settings: Settings, queue: Queue, ahead: Ahead) -> bool:
    return (
        not queue.is_empty()
        or _is_due(queue, WAKE, lambda: next_to_make(settings) is not None)
        or _is_due(queue, WAKE_AHEAD, lambda: ahead.next() is not None)
    )


def _is_due(queue: Queue, wake: str, due: Callable[[], bool]) -> bool:
    """Whether there is work of the kind that this wake is for. Without any, the wake goes."""
    if not queue.is_woken(wake):
        return False
    if due():
        return True
    queue.rest(wake)
    # A last look, for a photo that came due before the wake was taken away.
    if not due():
        return False
    queue.wake(wake)
    return True


def _check_dataset(settings: Settings) -> None:
    if not settings.previews.is_dir():
        raise RenderError(
            f"Couldn't prepare the RAW files: the cache folder {settings.previews} is missing. "
            "The requests are kept.",
            hint="Check that the photos dataset is mounted.",
            why=Why.DISK,
        )


def _answer(
    settings: Settings, queue: Queue, request: Request, turn: int, say: Callable[[str], None]
) -> None:
    """Prepare one RAW file and take its request away, or keep why that did not work."""
    began = perf_counter()
    what = f"{request.sha256[:12]} of roll {request.roll}"
    try:
        if not settings.catalogue_db.is_file():
            # Opened, it would be made: an empty one, that knows no roll.
            raise RenderError(f"There is no catalogue at {settings.catalogue_db}.", why=Why.DISK)
        with Catalogue.open(settings.catalogue_db) as catalogue:
            try:
                name, note = _prepare(settings, catalogue, request, turn)
            except (ImageRollError, OSError):
                # Whatever went wrong, it does not matter when the shot has gone meanwhile.
                _needed(catalogue, request)
                raise
    except _NotNeededError:
        queue.done(request)
        say(f"{what}: left out, because its roll has gone or is past review.")
    except Exception as error:
        queue.fail(request, _why(error))
        if isinstance(error, ImageRollError | OSError):
            say(f"error: {what}: {error}")
        else:
            _logger.exception("An unexpected error while preparing %s", what)
    else:
        queue.done(request)
        with contextlib.suppress(ImageRollError, OSError):
            # The engine is there again. Whether a card has room is another question.
            if queue.why_paused() is Why.PROGRAM:
                queue.resume()
        say(f"{name} of roll {request.roll}: ready after {perf_counter() - began:.0f} s.{note}")


def _prepare_ahead(
    settings: Settings,
    queue: Queue,
    ahead: Ahead,
    kept: KeptRaw,
    turn: int,
    say: Callable[[str], None],
) -> None:
    """Prepare the RAW file of one edited or kept photo that nobody waits for."""
    began = perf_counter()
    request = Request(kept.sha256, kept.roll)
    what = f"{request.sha256[:12]} of roll {request.roll}, ahead of time"
    try:
        try:
            watch = ahead.start(kept)
            with Catalogue.open(settings.catalogue_db) as catalogue:
                try:
                    name, note = _prepare(settings, catalogue, request, turn, watch)
                    ahead.check()
                except (ImageRollError, OSError):
                    _needed(catalogue, request)
                    raise
        finally:
            ahead.clean_up()
    except _NotNeededError:
        queue.done(request)
    except GaveWayError as reason:
        ahead.gave_way()
        say(f"{what}: stopped after {perf_counter() - began:.0f} s, because {reason}.")
    except Exception as error:
        left = ahead.failed(error, _why(error))
        if isinstance(error, ImageRollError | OSError):
            if left is not None:
                say(f"error: {what}: {error} {left}")
        else:
            _logger.exception("An unexpected error while preparing %s", what)
    else:
        queue.done(request)
        took = perf_counter() - began
        say(f"{name} of roll {request.roll}: ready ahead of time after {took:.0f} s.{note}")


def _prepare(
    settings: Settings,
    catalogue: Catalogue,
    request: Request,
    turn: int,
    watch: Progress | None = None,
) -> tuple[str, str]:
    """Make the render and the reduced picture with what was measured, each unless it is there.
    The file's name, and what a person who reads the log should know beside it.

    ``watch`` is for a photo that nobody waits for. Its render goes into a folder of its own, and
    one that is in the roll's folder is only read: a person may have made it.
    """
    record = _needed(catalogue, request)
    target = reduced_file(settings, request.roll, request.sha256)
    shot = catalogue.get_shot(record.shot_id)
    beside = camera_picture(settings, request.roll, shot, catalogue.list_files(shot_id=shot.id))
    camera = None if beside is None else beside.preview
    if size_of(target) is None or measured_with(target, camera) is None:
        make = partial(
            render_one,
            settings,
            catalogue,
            request.roll,
            record,
            turn=turn,
            progress=watch,
            cache_folder=None if watch is None else AHEAD,
        )
        there = None if watch is None else finished_render(settings, request.roll, request.sha256)
        render = there or make()
        try:
            write_reduced_apart(render, target, camera)
        except ExportError:
            # A render of an earlier day can be damaged. It is made again, once.
            if render != there:
                render.unlink(missing_ok=True)
            render = make()
            try:
                write_reduced_apart(render, target, camera)
            except ExportError as error:
                render.unlink(missing_ok=True)
                raise FileNotRenderedError(
                    f"its render cannot be read back: {error.message}", why=Why.NO_PICTURE
                ) from error
    try:
        _needed(catalogue, request)
    except _NotNeededError:
        # The roll was closed or removed meanwhile, and its cache cleaned up.
        target.unlink(missing_ok=True)
        measured_file(target).unlink(missing_ok=True)
        raise
    measured = measured_with(target, camera)
    note = ""
    if measured is not None and measured.unplaced is not None:
        note = f" Where it lies beside the camera's picture can't be told: {measured.detail}"
    return record.rel_path.name, note


def _needed(catalogue: Catalogue, request: Request) -> FileRecord:
    """The RAW file that was asked for, while its roll is under review."""
    try:
        roll = catalogue.get_roll(request.roll)
    except UnknownRollError as error:
        raise _NotNeededError from error
    if roll.state in REVIEWABLE_ROLL_STATES:
        for record in catalogue.list_files(roll_id=roll.id):
            if record.sha256 == request.sha256 and record.kind is FileKind.RAW:
                return record
    raise _NotNeededError


def _why(error: Exception) -> Why:
    if isinstance(error, RenderError | FileNotRenderedError):
        return error.why
    return why_the_disk(error) if isinstance(error, OSError) else Why.UNKNOWN
