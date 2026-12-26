"""Work off the queue: prepare the RAW files the app asked for, the last one first. Then make the
finished photos of closed rolls that can be made now (``image_roll.finished.make``).

``image-roll render-queue`` runs this, started by systemd. It ends when there is nothing left to do,
and leaves no request behind that it did not answer: systemd would start it again at once. Each
photo has a turn of its own (``image_roll.heavy_work.queue_turn``), so an analysis gets in
between two photos. ``docs/render.md`` §10 and ADR-0044.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from time import perf_counter, sleep

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, FileKind, FileRecord
from image_roll.catalogue.store import Catalogue, UnknownRollError
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.make import make, next_to_make, on
from image_roll.heavy_work import queue_turn
from image_roll.lut.errors import ExportError
from image_roll.render.camera import camera_picture
from image_roll.render.errors import FileNotRenderedError, RenderError, Why, why_the_disk
from image_roll.render.queue import Queue, Request
from image_roll.render.reduced import (
    measured_file,
    measured_with,
    reduced_file,
    size_of,
    write_reduced_apart,
)
from image_roll.render.run import render_one

#: How often the queue asks again for a turn while an analysis, or a render by hand, has it.
_AGAIN_SECONDS = 1.0

_logger = logging.getLogger("image_roll.render")


class _NotNeededError(Exception):
    """The shot has gone, or its roll is past review. Nobody edits it any more."""


def work_off(settings: Settings, say: Callable[[str], None] = lambda line: None) -> None:
    """Prepare every RAW file in the queue, and those asked for meanwhile, then make the finished
    photos that are due. A RAW file that is asked for goes before the next finished photo.

    ``say`` hears one line about each. A second run waits until the first has ended. Raises
    :class:`RenderError` while the photos dataset is missing. The requests stay then, and
    systemd starts the command again after a pause, until the dataset is back.
    """
    queue = Queue(settings)
    with queue.at_work():
        waited = False
        while _something_to_do(settings, queue):
            _check_dataset(settings)
            with queue_turn(settings) as turn:
                # Taken with the turn in hand: a newer request may have come during the wait.
                request = None if turn is None else queue.take()
                if turn is not None and request is not None:
                    _answer(settings, queue, request, turn, say)
                elif turn is not None and (photo := next_to_make(settings)) is not None:
                    queue.says_it_is_on(on(photo))
                    make(settings, photo, turn, say)
                    queue.says_it_is_on("")
            if turn is None:
                if not waited:
                    say("Waiting: an analysis or a render started by hand is running.")
                sleep(_AGAIN_SECONDS)
            waited = turn is None
        for path in queue.strangers():
            raise RenderError(
                f"{path} looks like a request for a RAW file and is none.",
                hint="Delete it. systemd starts this command again for as long as it is there.",
            )


def _something_to_do(settings: Settings, queue: Queue) -> bool:
    if not queue.is_empty():
        return True
    if not queue.is_woken():
        return False
    if next_to_make(settings) is not None:
        return True
    queue.rest()
    # A last look, for a photo that came due before the wake was taken away.
    if next_to_make(settings) is None:
        return False
    queue.wake()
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
        say(f"{name} of roll {request.roll}: ready after {perf_counter() - began:.0f} s.{note}")


def _prepare(
    settings: Settings, catalogue: Catalogue, request: Request, turn: int
) -> tuple[str, str]:
    """Make the render and the reduced picture with what was measured, each unless it is there.
    The file's name, and what a person who reads the log should know beside it."""
    record = _needed(catalogue, request)
    target = reduced_file(settings, request.roll, request.sha256)
    shot = catalogue.get_shot(record.shot_id)
    beside = camera_picture(settings, request.roll, shot, catalogue.list_files(shot_id=shot.id))
    camera = None if beside is None else beside.preview
    if size_of(target) is None or measured_with(target, camera) is None:
        render = render_one(settings, catalogue, request.roll, record, turn=turn)
        try:
            write_reduced_apart(render, target, camera)
        except ExportError:
            # A render of an earlier day can be damaged. It is made again, once.
            render.unlink(missing_ok=True)
            render = render_one(settings, catalogue, request.roll, record, turn=turn)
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
