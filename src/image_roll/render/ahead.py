"""Which photos are prepared before anyone opens them in Edit, and which not again.

``image-roll render-queue`` does this last, when nobody waits for a RAW file and no finished photo
is due (:mod:`image_roll.render.worker`). What there is to do is read from the catalogue and the
cache each time: the shots of a roll under review with a saved edit that reads the RAW, and then
those marked keep, whose reduced picture is not there. So a keep or an edit that is taken back is
skipped, and nothing is left of a roll that goes. ``docs/render.md`` §10.6.

The one thing that neither of the two knows is what was tried. A note of its own in the queue's
folder holds it, from before a photo is started until it is ready. It is about one original and
one recipe: with another of either it counts for nothing.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import shutil
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum, auto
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
from image_roll.render.queue import STARTS_AT_MOST, WAKE_AHEAD, Queue, Standing
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import ready_picture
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

#: In how many seconds a page may look again for a RAW file. One takes the server about a minute:
#: while the command is on it, while the command is on another or about to start, and while only the
#: upload's timer starts it, within 15 minutes.
_ON_IT, _SOON, _BY_THE_TIMER = 5, 15, 60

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

    def any_raw(_: Queue) -> bool:
        return any(catalogue.get_shot(each).shape not in _WITHOUT_RAW for each in shot_ids)

    _wake(settings, any_raw)


def wake_for_edit(settings: Settings, catalogue: Catalogue, shot_id: int) -> None:
    """The same once an edit of this shot was saved or put back. It starts nothing for an edit that
    reads no RAW, or one that is ready, as it is when the edit was made in the Edit view."""

    def its_raw(queue: Queue) -> bool:
        return Ahead(settings, queue).takes(catalogue, shot_id)

    _wake(settings, its_raw)


def _wake(settings: Settings, needed: Callable[[Queue], bool]) -> None:
    if not settings.prepare_ahead or settings.quiet_hours.until() is not None:
        return
    queue = Queue(settings)
    try:
        # The command takes the file away before it looks for the last time. So with the file
        # there it has yet to look, and finds this shot. While the work is paused, the upload's
        # timer looks whether it can go on: a run for each keep would find what the last one did.
        if queue.is_woken(WAKE_AHEAD) or queue.is_paused():
            return
        if needed(queue):
            queue.wake(WAKE_AHEAD)
    except (ImageRollError, OSError) as error:
        _logger.warning("The photos are not prepared yet: %s", error)


def wake_if_due(settings: Settings) -> bool:
    """Start the render queue's unit when a photo is to be prepared. For the upload's service,
    whose timer runs outside the quiet hours: it picks up what a night, a full disk or a lost wake
    left."""
    queue = Queue(settings)
    ahead = Ahead(settings, queue)
    if queue.is_woken(WAKE_AHEAD):
        return False
    if ahead.next() is None:
        if settings.quiet_hours.until() is None:
            queue.resume()  # What held up photos that are gone must not be said of the next ones.
        return False
    if queue.is_paused() and not ahead.has_room():
        return False
    queue.wake(WAKE_AHEAD)
    return True


class _Stands(Enum):
    """How a photo stands."""

    READY = auto()
    #: Never started, or with another file or recipe than now.
    NOT_STARTED = auto()
    #: Started before, and not ready. It is started again.
    STARTED = auto()
    #: Not ready, and not started again by itself.
    GIVEN_UP = auto()


@dataclass(frozen=True, slots=True)
class Count:
    """How the kept photos of a roll stand that have a RAW file."""

    ready: int
    of: int
    #: Those of the rest that are not started again by themselves, and not prepared right now.
    given_up: int
    #: When the quiet hours end, while they last. Also with nothing left to prepare: a count reads
    #: the dataset, so nobody should ask for another one before that.
    waits_until: datetime | None
    #: What keeps all that wait from being prepared, until a person does something about it:
    #: ``NO_ROOM``, ``PROGRAM`` or ``NOT_STARTED``.
    held_up_by: Why | None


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
    """The photos that one run of the command prepares, one after another."""

    def __init__(self, settings: Settings, queue: Queue) -> None:
        self._settings, self._queue = settings, queue
        #: Ready, or not to be tried again. Not looked at again in this run.
        self._settled: set[str] = set()
        #: Something is wrong that the next photo would meet too. The next run tries again.
        self._over = False
        self._started: _Started | None = None

    def next(self) -> KeptRaw | None:
        """The photo to prepare now: the edited ones first, for a page shows their quick version
        meanwhile, the newest edit before the others. Then the kept ones in the order of the sheet.
        ``None`` in the quiet hours, whatever waits: the dataset is not looked at then.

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
            # One that is both comes in its first place.
            waiting = dict.fromkeys([*catalogue.edited_raws(), *catalogue.kept_raws()])
            for kept in waiting:
                name = _name(kept)
                if name in self._settled:
                    continue
                note = notes.get(name)
                try:
                    stands = self._stands(catalogue, kept, note)
                except UnknownShotError:
                    continue  # Its roll was removed since the list was read.
                if stands is _Stands.NOT_STARTED:
                    return kept
                if stands is _Stands.STARTED:
                    at = _number((note or {}).get("at"))
                    if last is None or at < last[0]:
                        last = at, kept
                    continue
                if stands is _Stands.READY and note is not None:
                    self._queue.note(name, None)  # Of a run that was killed at its very end.
                self._settled.add(name)
        return None if last is None else last[1]

    def takes(self, catalogue: Catalogue, shot_id: int) -> bool:
        """Whether the saved edit of this shot has its RAW file prepared by this work."""
        for edited in catalogue.edited_raws():
            if edited.shot_id == shot_id:
                stands = self._stands(catalogue, edited, self._queue.notes().get(_name(edited)))
                return stands in (_Stands.NOT_STARTED, _Stands.STARTED)
        return False

    def look_again_in(self, catalogue: Catalogue, waiting: Sequence[KeptRaw]) -> int | None:
        """In how many seconds one of these RAW files may be ready, for a page that waits for them.
        ``None`` when none of them gets ready by itself soon.

        Each is of an edited shot under review, and was not ready a moment ago. It reads the dataset
        until it finds the first that is still to come.
        """
        settings, queue = self._settings, self._queue
        on = queue.working_on()
        if any(on == _name(each) for each in waiting):
            return _ON_IT
        if any(self._is_opened(each) for each in waiting):
            return _SOON  # A person waits for it in Edit, so it comes at any hour.
        notes = queue.notes()
        for each in waiting:
            try:
                stands = self._stands(catalogue, each, notes.get(_name(each)))
            except UnknownShotError:
                continue
            if stands is _Stands.READY:
                return _ON_IT  # Since the page's own look.
            if stands is not _Stands.GIVEN_UP:
                break
        else:
            return None
        if (
            not settings.prepare_ahead
            or settings.quiet_hours.until(datetime.now(UTC)) is not None
            or self._held_up_by() is not None
        ):
            return None
        return _SOON if on is not None or queue.is_woken(WAKE_AHEAD) else _BY_THE_TIMER

    def _is_opened(self, raw: KeptRaw) -> bool:
        """Whether a person asked for this RAW file, and somebody works that off."""
        if not self._queue.is_asked_for(_name(raw)):
            return False
        entry = self._queue.look(raw.roll, raw.sha256)
        return entry is not None and entry.standing is not Standing.FAILED

    def count(self, catalogue: Catalogue, roll: str) -> Count | None:
        """How the kept photos of a roll stand, for the app. ``None`` when none has a RAW file, for
        a roll past review, and with the work switched off.

        It changes nothing. Raises ``OSError`` when the dataset does not say how they stand, and
        :class:`~image_roll.errors.ImageRollError` when the queue can't be read.
        """
        settings = self._settings
        if not settings.prepare_ahead:
            return None
        # What the command is on is asked before the notes, for a last try that ends or gives way
        # meanwhile, and after them for one that begins: :meth:`start` says so before its note.
        before = self._queue.working_on()
        notes = self._queue.notes()
        under_way = {before, self._queue.working_on()}
        found: Counter[_Stands] = Counter()
        for kept in catalogue.kept_raws():
            if kept.roll == roll:
                with contextlib.suppress(UnknownShotError):  # Its roll was removed meanwhile.
                    name = _name(kept)
                    stands = self._stands(catalogue, kept, notes.get(name), certain=True)
                    if stands is _Stands.GIVEN_UP and name in under_way:
                        stands = _Stands.STARTED  # Its last try, or a person asked for it.
                    found[stands] += 1
        if not found:
            return None
        if not settings.previews.is_dir():  # No picture is there then, and that says nothing.
            missing = errno.ENOENT
            raise FileNotFoundError(missing, os.strerror(missing), str(settings.previews))
        waits = found[_Stands.NOT_STARTED] + found[_Stands.STARTED] > 0
        return Count(
            ready=found[_Stands.READY],
            of=found.total(),
            given_up=found[_Stands.GIVEN_UP],
            waits_until=settings.quiet_hours.until(datetime.now(UTC)),
            held_up_by=self._held_up_by() if waits else None,
        )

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
        # Before the note, or the app would take a last try that begins for one that is over.
        self._queue.says_it_is_on(name)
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

    def _stands(
        self, catalogue: Catalogue, kept: KeptRaw, note: _Note | None, *, certain: bool = False
    ) -> _Stands:
        """The one rule for what is prepared and for what the app says of it. Only :meth:`count`
        looks beside it at the photo under way.

        A disk that does not answer counts as nothing there, and the photo is tried. With
        ``certain`` that raises ``OSError``.
        """
        if self._is_ready(catalogue, kept, certain=certain):
            return _Stands.READY
        if note is None or not self._is_about(note, catalogue, kept, certain=certain):
            return _Stands.NOT_STARTED
        if note.get("given_up") or _number(note.get("starts")) >= STARTS_AT_MOST:
            return _Stands.GIVEN_UP
        return _Stands.STARTED

    def _held_up_by(self) -> Why | None:
        """What the last run could not go on for, unless that is over, or that no run comes."""
        why = self._queue.why_paused()
        if why is not None:
            try:
                self._check_room()
            except NoRoomError:
                return Why.NO_ROOM  # Whatever it was then, no run starts before there is room.
            if why is Why.PROGRAM:
                return why
        return Why.NOT_STARTED if self._queue.nobody_comes(WAKE_AHEAD) else None

    def _is_ready(self, catalogue: Catalogue, kept: KeptRaw, *, certain: bool = False) -> bool:
        shot, files = catalogue.get_shot(kept.shot_id), catalogue.list_files(shot_id=kept.shot_id)
        beside = camera_picture(self._settings, kept.roll, shot, files)
        camera = None if beside is None else beside.preview
        try:
            return ready_picture(self._settings, kept.roll, kept.sha256, camera) is not None
        except OSError:
            if certain:
                raise
            return False

    def _is_about(
        self, note: _Note, catalogue: Catalogue, kept: KeptRaw, *, certain: bool = False
    ) -> bool:
        """Whether the note is about this recipe and the original as it is now."""
        return note.get("recipe") == RECIPE.identity and note.get("original") == self._original(
            catalogue, kept, certain=certain
        )

    def _original(
        self, catalogue: Catalogue, kept: KeptRaw, *, certain: bool = False
    ) -> list[int] | None:
        """What tells the original from the one that is put in its place. ``None`` for none."""
        for record in catalogue.list_files(shot_id=kept.shot_id):
            if record.kind is FileKind.RAW and record.sha256 == kept.sha256:
                try:
                    path = locate_original(self._settings, kept.roll, record).path
                    if path is not None:
                        stat = path.stat()
                        return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
                except OSError as error:
                    if certain and not isinstance(error, FileNotFoundError):
                        raise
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
