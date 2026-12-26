"""Which kept photos are prepared before anyone opens them in Edit, and which not again.

``image-roll render-queue`` does this last, when nobody waits for a RAW file and no finished photo
is due (:mod:`image_roll.render.worker`). What there is to do is read from the catalogue and the
cache each time: the shots marked keep, with a RAW, on a roll under review, whose reduced picture
is not there. So a keep that is taken back is skipped, and nothing is left of a roll that goes.
``docs/render.md`` §10.6.

The one thing that neither of the two knows is what was tried. A note of its own in the queue's
folder holds it, from before a photo is started until it is ready. It is about one original and
one recipe: with another of either it counts for nothing.
"""

from __future__ import annotations

import contextlib
import logging
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import time

from image_roll.catalogue.db import CatalogueError
from image_roll.catalogue.models import FileKind, ShotShape
from image_roll.catalogue.store import Catalogue, KeptRaw, UnknownShotError
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import analysis_wants_it, render_wants_it
from image_roll.originals import locate_original
from image_roll.preview_cache import drop_roll
from image_roll.progress.reader import ingest_under_way
from image_roll.progress.writer import Progress
from image_roll.render.camera import camera_picture
from image_roll.render.errors import (
    FileNotRenderedError,
    NoRoomError,
    RenderError,
    Why,
    why_the_disk,
)
from image_roll.render.queue import STARTS_AT_MOST, WAKE_AHEAD, Queue
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import measured_with, reduced_file, size_of
from image_roll.render.run import AHEAD

#: With less than this free where the rolls are, no photo is started: a full card of 64 GB, its
#: previews, and more.
ROOM_FOR_A_CARD = 100 * 1000**3
#: The same for the disk of the catalogue. A render that a person waits for needs 1 GB there.
ROOM_BESIDE_THE_CATALOGUE = 2 * 1000**3

#: Shots of these shapes have no RAW file (``image_roll.catalogue.shots``).
_WITHOUT_RAW = frozenset({ShotShape.RENDERED, ShotShape.VIDEO, ShotShape.OTHER})
#: What would have stopped any other photo too, so it is no try of this one.
_NOT_THE_PHOTO = frozenset({Why.NO_ROOM, Why.PROGRAM})

_LATER = "This work goes on later."

_logger = logging.getLogger("image_roll.render")

type _Note = dict[str, object]


class GaveWayError(Exception):
    """The photo was stopped for something that goes first. It is as if it was not started."""


def wake_for(settings: Settings, catalogue: Catalogue, shot_ids: Iterable[int]) -> None:
    """Have the kept photos prepared, now that these shots are marked keep.

    For the app, once the keep is saved. It costs one look at a file while the command is at work,
    and it never raises: the next run of the upload's timer wakes the command too.
    """
    if not settings.prepare_ahead or settings.quiet_hours.until() is not None:
        return
    queue = Queue(settings)
    try:
        # The command takes the file away before it looks for the last time. So with the file
        # there it has yet to look, and finds this keep. While the work is paused, the upload's
        # timer looks whether it can go on: a run for each keep would find what the last one did.
        if queue.is_woken(WAKE_AHEAD) or queue.is_paused():
            return
        if any(catalogue.get_shot(shot_id).shape not in _WITHOUT_RAW for shot_id in shot_ids):
            queue.wake(WAKE_AHEAD)
    except (ImageRollError, OSError) as error:
        _logger.warning("The kept photos are not prepared yet: %s", error)


def wake_if_due(settings: Settings) -> bool:
    """Start the render queue's unit when a kept photo is to be prepared. For the upload's service,
    whose timer runs outside the quiet hours: it picks up what a night, a full disk or a lost wake
    left."""
    queue = Queue(settings)
    ahead = Ahead(settings, queue)
    if queue.is_woken(WAKE_AHEAD) or ahead.next() is None:
        return False
    if queue.is_paused() and not ahead.has_room():
        return False
    queue.wake(WAKE_AHEAD)
    return True


@dataclass(frozen=True, slots=True)
class _Started:
    """The photo that is being prepared."""

    kept: KeptRaw
    #: The note that was there, or ``None``.
    before: _Note | None
    note: _Note


class _Watch(Progress):
    """Stops darktable for what goes first. Asked about once a second while it runs."""

    def __init__(self, settings: Settings, queue: Queue, name: str) -> None:
        self._settings, self._queue, self._name = settings, queue, name

    def tick(self) -> None:
        settings, queue = self._settings, self._queue
        # Once somebody waits for this one, it is as good as asked for, and those are not stopped.
        if self._holds(lambda: queue.is_asked_for(self._name)):
            return
        first: tuple[tuple[str, Callable[[], bool]], ...] = (
            ("someone opened another photo", lambda: queue.someone_waits_for_another(self._name)),
            ("an analysis is waiting", lambda: analysis_wants_it(settings)),
            ("a person started a render", lambda: render_wants_it(settings)),
            ("a card is copied", lambda: ingest_is_on(settings)),
            (
                "the quiet hours have begun",
                lambda: settings.quiet_hours.until(datetime.now(UTC)) is not None,
            ),
        )
        for reason, goes_first in first:
            if self._holds(goes_first):
                raise GaveWayError(reason)

    @staticmethod
    def _holds(question: Callable[[], bool]) -> bool:
        """The answer. A look that fails is no fault of the photo, and the next one is near."""
        try:
            return question()
        except (ImageRollError, OSError):
            return False


def ingest_is_on(settings: Settings) -> bool:
    """Whether a card is copied. It wants the disk of the dataset for itself."""
    return ingest_under_way(settings.progress_dir, datetime.now(UTC))


class Ahead:
    """The kept photos that one run of the command prepares, one after another."""

    def __init__(self, settings: Settings, queue: Queue) -> None:
        self._settings, self._queue = settings, queue
        #: Ready, or not to be tried again. Not looked at again in this run.
        self._settled: set[str] = set()
        #: Something is wrong that the next photo would meet too. The next run tries again.
        self._over = False
        self._started: _Started | None = None

    def next(self) -> KeptRaw | None:
        """The photo to prepare now, in the order of the sheet. ``None`` in the quiet hours,
        whatever waits: the dataset is not looked at then.

        One that was started before and is not ready goes last, so that it holds up no other.
        """
        settings = self._settings
        if (
            self._over
            or not settings.prepare_ahead
            or settings.quiet_hours.until(datetime.now(UTC)) is not None
            or not settings.catalogue_db.is_file()
        ):
            return None
        notes = self._queue.notes()
        last: tuple[float, KeptRaw] | None = None
        with Catalogue.open(settings.catalogue_db) as catalogue:
            for kept in catalogue.kept_raws():
                name = _name(kept)
                if name in self._settled:
                    continue
                note = notes.get(name)
                try:
                    ready = self._is_ready(catalogue, kept)
                except UnknownShotError:
                    continue  # Its roll was removed since the list was read.
                if ready:
                    if note is not None:  # Of a run that was killed at its very end.
                        self._queue.note(name, None)
                    self._settled.add(name)
                elif note is None or not self._is_about(note, catalogue, kept):
                    return kept
                elif note.get("given_up") or _number(note.get("starts")) >= STARTS_AT_MOST:
                    self._settled.add(name)
                elif last is None or _number(note.get("at")) < last[0]:
                    last = _number(note.get("at")), kept
        return None if last is None else last[1]

    def start(self, kept: KeptRaw) -> Progress:
        """Note that this photo is started. Gives what stops it for something that goes first.

        Raises :class:`~image_roll.render.errors.NoRoomError` when that would take the room of a
        card, and :class:`~image_roll.render.errors.RenderError` when the note can't be written.
        Without it, a photo that takes the
        command down with it would be started for ever.
        """
        settings, name = self._settings, _name(kept)
        note = self._queue.notes().get(name)
        with Catalogue.open(settings.catalogue_db) as catalogue:
            if note is not None and not self._is_about(note, catalogue, kept):
                note = None
            fresh: _Note = {
                "recipe": RECIPE.identity,
                "original": self._original(catalogue, kept),
                "starts": 0,
            }
        now = {**fresh, **(note or {})}
        now |= {"starts": _number(now["starts"]) + 1, "at": time()}
        self._started = _Started(kept, note, now)
        self._check_room()
        try:
            self._queue.note(name, now)
        except ImageRollError as error:
            raise RenderError(error.message, hint=error.hint, why=Why.DISK) from error
        except OSError as error:
            raise RenderError(
                f"No photo is prepared ahead of time: the server could not write to its queue "
                f"{self._queue.folder} ({error.strerror or error}).",
                why=why_the_disk(error),
            ) from error
        self._queue.says_it_is_on(name)
        return _Watch(settings, self._queue, name)

    def check(self) -> None:
        """Look at what was made as the app will. Raises
        :class:`~image_roll.render.errors.FileNotRenderedError` when it is not ready after all:
        each run would make it again."""
        if self._started is None:
            return
        with Catalogue.open(self._settings.catalogue_db) as catalogue:
            if not self._is_ready(catalogue, self._started.kept):
                raise FileNotRenderedError("its reduced picture does not read back")
        self._settled.add(_name(self._started.kept))
        self._queue.resume()

    def clean_up(self) -> None:
        """Remove the renders of this work, also one that a killed run left whole or half made. One
        takes 200 MB, twelve times what the Edit view needs of it."""
        for left in drop_roll(self._settings, AHEAD).left:
            _logger.warning("a render stays: %s: %s", left.path, left.reason)

    def gave_way(self) -> None:
        """The photo was stopped. It was no try, and its turn comes again."""
        if self._started is not None:
            name, before = _name(self._started.kept), self._started.before
            self._queue.note(name, before, only_in_place=True)
            self._queue.says_it_is_on("")

    def failed(self, error: Exception, why: Why) -> str | None:
        """Keep that the photo failed. What becomes of it, for the log, or ``None`` when an earlier
        run has told the same.

        A photo is given up until its original or the recipe is another one. When the fault is not
        the photo's, nothing else is prepared ahead of time in this run."""
        started = self._started
        if started is None or why in _NOT_THE_PHOTO:
            self._over = True
            with contextlib.suppress(ImageRollError, OSError):
                self.gave_way()
            return _LATER if self._queue.pause(why) else None
        left = _LATER
        name = _name(started.kept)
        if isinstance(error, CatalogueError) or (why is Why.DISK and not self._is_missing()):
            # The disk, most likely. The note stays, so another photo comes first next time.
            self._over = True
        else:
            left = "It is not tried again."
            self._settled.add(name)
            self._queue.resume()  # It had room and an engine, so what stopped all is over.
            try:
                self._queue.note(name, {**started.note, "given_up": True}, only_in_place=True)
            except (
                ImageRollError,
                OSError,
            ):  # It is started again by the next run, three times at most.
                self._over = True
        self._queue.says_it_is_on("")
        return left

    def has_room(self) -> bool:
        try:
            self._check_room()
        except (NoRoomError, OSError):
            return False
        return True

    # ---------------------------------------------------------------------------------------

    def _is_ready(self, catalogue: Catalogue, kept: KeptRaw) -> bool:
        picture = reduced_file(self._settings, kept.roll, kept.sha256)
        if size_of(picture) is None:
            return False
        shot, files = catalogue.get_shot(kept.shot_id), catalogue.list_files(shot_id=kept.shot_id)
        beside = camera_picture(self._settings, kept.roll, shot, files)
        return measured_with(picture, None if beside is None else beside.preview) is not None

    def _is_about(self, note: _Note, catalogue: Catalogue, kept: KeptRaw) -> bool:
        """Whether the note is about this recipe and the original as it is now."""
        return note.get("recipe") == RECIPE.identity and note.get("original") == self._original(
            catalogue, kept
        )

    def _original(self, catalogue: Catalogue, kept: KeptRaw) -> list[int] | None:
        """What tells the original from the one that is put in its place. ``None`` for none."""
        for record in catalogue.list_files(shot_id=kept.shot_id):
            if record.kind is FileKind.RAW and record.sha256 == kept.sha256:
                with contextlib.suppress(OSError):
                    path = locate_original(self._settings, kept.roll, record).path
                    if path is not None:
                        stat = path.stat()
                        return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        return None

    def _is_missing(self) -> bool:
        """Whether the original of the photo that was started is not there, on a disk that is."""
        return (
            self._started is not None
            and self._started.note["original"] is None
            and self._settings.inbox.is_dir()
        )

    def _check_room(self) -> None:
        settings = self._settings
        for folder, needed, whom in (
            (settings.previews, ROOM_FOR_A_CARD, "the next card"),
            (settings.catalogue_db.parent, ROOM_BESIDE_THE_CATALOGUE, "the catalogue"),
        ):
            free = shutil.disk_usage(folder).free
            if free < needed:
                raise NoRoomError(
                    f"No photo is prepared ahead of time: the disk of {folder} has "
                    f"{free / 1000**3:,.0f} GB free, and this work leaves "
                    f"{needed / 1000**3:,.0f} GB for {whom}. The Edit view works as before.",
                    hint="Free some room. It goes on by itself.",
                )


def _name(kept: KeptRaw) -> str:
    """The name that a request for the photo has in the queue."""
    return f"{kept.sha256}.{kept.roll}"


def _number(value: object) -> float:
    return value if isinstance(value, (int, float)) else 0
