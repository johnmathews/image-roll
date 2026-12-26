"""Make the finished photos: one at a time, in the turns of the render queue (ADR-0048).

:func:`image_roll.render.worker.work_off` calls this between the RAW files that a person waits for.
It has no network, so it only leaves the photo's file in the cache, for
:mod:`image_roll.finished.send`. Everything it reads is in the catalogue and in ``library/``: the
roll can have retired.

The order makes a kill at any moment one that the next run mends. The file gets its name once it is
whole and on the disk, and only then the catalogue has its SHA-1. A file whose SHA-1 the catalogue
lacks is made again.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import logging
import os
import re
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from image_roll.catalogue.finished import Fault, FinishedPhoto, FrozenOriginal
from image_roll.catalogue.models import FileKind
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.picture import NoPictureError, Source, write_picture
from image_roll.finished.tags import write_tags
from image_roll.lut.errors import LutError
from image_roll.preview_cache import drop_some, through_a_link
from image_roll.render.errors import FileNotRenderedError, RenderError, Why, why_the_disk
from image_roll.render.queue import Queue
from image_roll.render.recipe import ENGINE_VERSION, RECIPE
from image_roll.render.reduced import in_own_process
from image_roll.render.run import AREA, FINISHED, render_archived

#: Who the event log names.
ACTOR = "render-queue"
#: The cache's area of the finished photos. They lie in it by their number and in no roll's folder,
#: so no clean-up of a roll removes one that is still to be sent.
PHOTOS = "finished-v1"
#: A photo that has taken down so many runs is not started again before a pause.
STARTS_AT_MOST = 3
#: What must be free for a photo: the JPEG of 170 megapixels, twice, for exiftool writes a copy.
ROOM_FOR_A_PHOTO = 512 * 1024**2
#: The original that a file of the renders is named for.
_NAMED_FOR = re.compile(r"\.?([0-9a-f]{64})")
_LOG = "See the server's log: journalctl -u image-roll-render-queue."

_logger = logging.getLogger("image_roll.finished")


class _FailedError(Exception):
    def __init__(self, fault: Fault, why: str) -> None:
        super().__init__(why)
        self.fault, self.why = fault, why


def photo_file(settings: Settings, photo_id: int) -> Path:
    """Where the finished photo with this number is, or will be, until Immich has it."""
    return settings.previews / PHOTOS / f"{photo_id}.jpg"


def photos_folder(settings: Settings) -> Path:
    """The folder of the finished photos, for a caller that writes or removes in it. ``OSError``
    when it is reached through a link: nothing outside the cache may be changed by that."""
    folder = settings.previews / PHOTOS
    if through_a_link(settings, folder):
        raise OSError(errno.ELOOP, "is reached through a link", str(folder))
    return folder


def damaged(photo: FinishedPhoto) -> str:
    """What a person reads of a photo whose row is damaged."""
    return (
        f"What the catalogue holds for {photo.name} is damaged, so nobody knows what was approved "
        "or which originals belong to it. Its originals are in the library and in Immich as they "
        "were. To have it made, restore the catalogue from its backup (docs/runbook.md)."
    )


def next_to_make(settings: Settings) -> FinishedPhoto | None:
    """The photo that is to be made now. ``None`` in the quiet hours, whatever waits: the dataset
    is not looked at then."""
    now = datetime.now(UTC)
    if settings.quiet_hours.until(now) is not None or not settings.catalogue_db.is_file():
        return None
    with Catalogue.open(settings.catalogue_db) as catalogue:
        due = catalogue.due_photos(now, made=False)
    return due[0] if due else None


def wake_if_due(settings: Settings) -> bool:
    """Start the render queue's unit when a photo can be made now. For the services that nobody
    keeps from the network, which this work is kept from."""
    if next_to_make(settings) is None:
        return False
    Queue(settings).wake()
    return True


def on(photo: FinishedPhoto) -> str:
    """What the queue says it is on while it makes this photo."""
    return f"finished.{photo.id}"


def make(settings: Settings, photo: FinishedPhoto, turn: int, say: Callable[[str], None]) -> None:
    """Make one photo, or keep why that did not work. ``turn`` is the lock of the render queue."""
    began = perf_counter()
    what = f"finished photo {photo.id}, {photo.name} of roll {photo.roll}"
    with Catalogue.open(settings.catalogue_db) as catalogue:
        try:
            if photo.starts >= STARTS_AT_MOST:
                raise _FailedError(
                    Fault.UNKNOWN,
                    f"The server was stopped {photo.starts} times while it made {photo.name}. "
                    f"{_LOG}",
                )
            if photo.damaged:
                raise _FailedError(Fault.NO_PICTURE, damaged(photo))
            catalogue.photo_started(photo.id)
            sha1 = _made(settings, catalogue, photo, turn)
        except Exception as error:
            failed = _why_failed(photo, error)
            catalogue.photo_failed(
                photo.id, failed.fault, failed.why, now=datetime.now(UTC), actor=ACTOR
            )
            say(f"error: {what}: {error if isinstance(error, ImageRollError) else failed.why}")
            if failed.fault is Fault.UNKNOWN and not isinstance(error, _FailedError):
                _logger.exception("An unexpected error while making %s", what)
        else:
            catalogue.photo_made(photo.id, sha1, actor=ACTOR)
            say(f"{what}: made in {perf_counter() - began:.0f} s.")
        finally:
            _drop_renders(settings)


def _made(settings: Settings, catalogue: Catalogue, photo: FinishedPhoto, turn: int) -> str:
    """Leave the photo's file under its name, whole and on the disk. Its SHA-1."""
    frozen = photo.frozen
    if frozen.edit is None:
        raise _FailedError(
            Fault.NO_PICTURE,
            f"The edit of {photo.name} is none that this version of image-roll can read.",
        )
    original = frozen.original
    if original.kind is FileKind.RAW and frozen.recipe != RECIPE.identity:
        raise _FailedError(
            Fault.RECIPE,
            f"{photo.name} was approved with another recipe for RAW files than this version of "
            "image-roll has, so it would look different. To have it made with this one: "
            f"image-roll finish {photo.roll} --retry --with-new-recipe",
        )
    target = photo_file(settings, photo.id)
    part = target.with_name(f".{photo.id}.part.jpg")
    photos_folder(settings).mkdir(exist_ok=True)
    _drop_parts(target.parent)
    _check_room(target.parent)
    path = _in_library(settings, catalogue, original)
    camera = None
    if original.kind is FileKind.RAW:
        picture = render_archived(settings, path, original.sha256, turn=turn)
        beside = next((each for each in frozen.originals if each.kind is FileKind.RENDERED), None)
        if beside is not None and not frozen.lies.measured:
            camera = _in_library(settings, catalogue, beside)
        _check_room(target.parent)
    else:
        if _sha256_of(path) != original.sha256:
            raise _changed(path)
        picture = path
    lut = None
    if photo.lut_sha256 is not None:
        lut = catalogue.finished_lut(photo.lut_sha256).content()
    source = Source(picture, original.kind is FileKind.RAW, lut, camera)
    try:
        # Nothing of it may be left in memory when darktable starts on the next one.
        size = in_own_process(write_picture, source, frozen, part)
        write_tags(settings.exiftool, part, path, frozen, size, keep_open=(turn,))
        sha1 = _flushed(part)
        part.replace(target)
        _flush_names(target.parent)
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
    return sha1


def _in_library(settings: Settings, catalogue: Catalogue, original: FrozenOriginal) -> Path:
    if not settings.library.is_dir():
        raise _FailedError(
            Fault.DISK,
            f"The library {settings.library} is not there. Check that the photos dataset is "
            "mounted.",
        )
    copy = catalogue.library_copies([original.sha256]).get(original.sha256)
    path = None if copy is None else settings.library / copy
    if path is None or not path.is_file():
        raise _FailedError(
            Fault.ORIGINAL,
            f"The original {original.name} is not in the library any more. Put it back from a "
            f"snapshot of the dataset{'' if path is None else f', at {path}'}, then try again.",
        )
    return path


def _changed(path: Path) -> _FailedError:
    return _FailedError(
        Fault.ORIGINAL,
        f"The original {path} is no longer the file that was copied from the card. It was not "
        "touched. Look at it: it or its disk is damaged. Put it back from a snapshot of the "
        "dataset, then try again.",
    )


#: What a person reads of a render that failed. The log has darktable's own words.
_RENDER: dict[Why, tuple[Fault, str]] = {
    Why.PROGRAM: (
        Fault.PROGRAM,
        "darktable or exiftool is missing, does not start or is another version. Install "
        f"darktable {ENGINE_VERSION} and exiftool as docs/runbook.md §3 says.",
    ),
    Why.NO_ROOM: (Fault.NO_ROOM, "A disk of the server is too full. Free some room on it."),
    Why.DISK: (
        Fault.DISK,
        "A file or a folder on the server can't be used. Check that the photos dataset is mounted.",
    ),
    Why.MEMORY: (Fault.MEMORY, "The server most likely ran out of memory."),
    Why.NO_PICTURE: (
        Fault.NO_PICTURE,
        f"darktable makes no whole picture of the original. {_LOG}",
    ),
}


def _why_failed(photo: FinishedPhoto, error: Exception) -> _FailedError:
    """The kind of the failure, and the sentence that a person reads."""
    match error:
        case _FailedError():
            return error
        case FileNotRenderedError(why=Why.CHANGED):
            return _changed(Path(photo.frozen.original.name))
        case FileNotRenderedError() | RenderError() if error.why in _RENDER:
            return _FailedError(*_RENDER[error.why])
        case NoPictureError():
            return _FailedError(
                Fault.NO_PICTURE,
                f"The original {photo.frozen.original.name} can't be read: {error}.",
            )
        case LutError():
            return _FailedError(Fault.NO_PICTURE, f"{error.message} {_LOG}")
        case OSError():
            return _FailedError(*_RENDER[why_the_disk(error)])
        case MemoryError():
            return _FailedError(*_RENDER[Why.MEMORY])
    return _FailedError(Fault.UNKNOWN, f"The photo could not be made. {_LOG}")


# --- files ---------------------------------------------------------------------------------


def _check_room(folder: Path) -> None:
    free = shutil.disk_usage(folder).free
    if free < ROOM_FOR_A_PHOTO:
        raise _FailedError(*_RENDER[Why.NO_ROOM])


def _sha256_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _flushed(path: Path) -> str:
    """Put the file on the disk. Its SHA-1."""
    with path.open("rb") as file:
        os.fsync(file.fileno())
        return hashlib.file_digest(file, lambda: hashlib.sha1(usedforsecurity=False)).hexdigest()


def _flush_names(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _drop_parts(folder: Path) -> None:
    """Remove what a killed run left half made: exiftool refuses to start on one of its own."""
    for path in folder.glob(".*"):
        path.unlink(missing_ok=True)


def _drop_renders(settings: Settings) -> None:
    """Remove the render, and those that a killed run left: one can take 600 MB."""
    try:
        names = [each.name for each in (settings.previews / AREA / FINISHED).iterdir()]
    except OSError:
        return
    for sha256 in {named[1] for name in names if (named := _NAMED_FOR.match(name))}:
        dropped = drop_some(settings, AREA, FINISHED, sha256, lambda _: True, empty_folder=True)
        for left in dropped.left:
            _logger.warning("a render stays: %s: %s", left.path, left.reason)
