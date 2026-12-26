"""Send the finished photos to Immich, each on top of the stack with its originals (ADR-0048).

``image-roll upload`` calls :func:`follow_up` once its rolls are done. Each step asks Immich first
whether it is done already, so a run that starts after a kill at any point ends with one photo and
one stack. The steps are in ``docs/promote-upload.md`` §17.3.
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta, timezone

from image_roll.catalogue.finished import Fault, FinishedPhoto, PhotoState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.finished.immich import Held, Immich, NoAnswerError, RefusedError
from image_roll.finished.make import damaged, photo_file, photos_folder, wake_if_due
from image_roll.upload.immich_check import sha1_of
from image_roll.upload.immich_go import scan_outbox

#: Who the event log names.
ACTOR = "upload"
#: The finished photo's own id in a question about checksums. The others are SHA-256 values.
_ITSELF = "finished"

_logger = logging.getLogger("image_roll.finished")


class _FailedError(Exception):
    def __init__(self, fault: Fault, why: str, *, its_own: bool = True) -> None:
        super().__init__(why)
        self.fault, self.why = fault, why
        #: Whether it is about this photo. Otherwise any other would have failed as well.
        self.its_own = its_own


class _FileGoneError(Exception):
    """The finished photo is neither on the disk nor in Immich."""


def follow_up(settings: Settings, say: Callable[[str], None]) -> None:
    """Have the photos made that can be made, and send those that are made. Not in the quiet hours.

    What goes wrong with a photo is in the catalogue, and changes nothing for the rolls. A queue
    that can't be woken raises once the photos that are made are sent.
    """
    try:
        wake_if_due(settings)
    finally:
        send_due(settings, say)


def send_due(settings: Settings, say: Callable[[str], None]) -> None:
    """Send every photo that is made. ``say`` hears one line about each.

    Before each one it looks whether to go on: not in the quiet hours, and not while a roll waits
    for the upload. That is the same service, so a roll waits for one photo at most.
    """
    if not settings.catalogue_db.is_file() or not _goes_on(settings, say):
        return
    with (
        _alone(settings) as alone,
        Catalogue.open(settings.catalogue_db) as catalogue,
    ):
        if not alone:
            return
        _drop_sent(settings, catalogue)
        due = catalogue.due_photos(datetime.now(UTC), made=True)
        # One photo that goes in shows that Immich is well. Of one alone nobody can tell.
        well = len(due) == 1
        for photo in due:
            if not _goes_on(settings, say):
                break
            went_in = _send(settings, catalogue, photo, say, well=well)
            if went_in is None:
                break
            well = well or went_in
    # A photo whose file has gone is made again.
    wake_if_due(settings)


def _goes_on(settings: Settings, say: Callable[[str], None]) -> bool:
    if settings.quiet_hours.until(datetime.now(UTC)) is not None:
        return False
    try:
        ready = scan_outbox(settings).ready
    except OSError:  # The upload says so itself.
        return True
    if ready:
        say(f"Roll {ready[0]} goes first. The finished photos wait for the next run.")
    return not ready


def _send(
    settings: Settings,
    catalogue: Catalogue,
    photo: FinishedPhoto,
    say: Callable[[str], None],
    *,
    well: bool,
) -> bool | None:
    """Send one photo, or keep why that did not work. Whether it went in, and ``None`` when what
    stopped it would meet the others too: they need not wait for it one by one, and stay as they
    are for the next run.

    ``well`` says that Immich as a whole is not ill, so an error of Immich is about this photo.
    """
    what = f"finished photo {photo.id}, {photo.name} of roll {photo.roll}"
    try:
        asset_id, detail = _sent(settings, catalogue, photo)
    except _FileGoneError:
        catalogue.photo_file_gone(photo.id, actor=ACTOR)
        say(f"{what}: its file has gone from the disk, so it is made again.")
        return False
    except Exception as error:
        # One that was found out before is no new sign that Immich is ill.
        failed = _why_failed(error, well=well or photo.tries > 0)
        if failed.fault is Fault.UNKNOWN:
            _logger.exception("An unexpected error while sending %s", what)
        catalogue.photo_failed(
            photo.id,
            failed.fault,
            failed.why,
            now=datetime.now(UTC),
            actor=ACTOR,
            its_own=failed.its_own,
        )
        say(f"error: {what}: {failed.why}")
        return False if failed.its_own else None
    catalogue.photo_in_immich(photo.id, asset_id, actor=ACTOR, detail=detail)
    _drop(settings, photo.id)
    say(f"{what}: in Immich.")
    return True


def _why_failed(error: Exception, *, well: bool) -> _FailedError:
    match error:
        case _FailedError():
            return error
        case NoAnswerError():
            its_own = error.choked and well
            return _FailedError(Fault.NO_ANSWER, str(error), its_own=its_own)
        case RefusedError():
            # The key itself is refused, or lacks a permission.
            its_own = error.status not in (401, 403)
            return _FailedError(Fault.REFUSED, str(error), its_own=its_own)
        case OSError():
            return _FailedError(
                Fault.DISK,
                "A file of the photo can't be read. Check that the photos dataset is mounted.",
            )
    return _FailedError(
        Fault.UNKNOWN,
        "The photo could not be sent. See the server's log: journalctl -u image-roll-upload.",
    )


def _sent(
    settings: Settings, catalogue: Catalogue, photo: FinishedPhoto
) -> tuple[str, dict[str, object]]:
    """The photo's id in Immich, and what its event says beside it."""
    assert photo.sha1 is not None  # A photo that is made has it.
    if photo.damaged:
        # Without its originals it would lie beside them in Immich, and not on top.
        raise _FailedError(Fault.NO_PICTURE, damaged(photo))
    immich = Immich(settings.immich_server, settings.immich_api_key)
    sha1s = _originals(settings, catalogue, photo)
    held = immich.find({_ITSELF: photo.sha1, **sha1s})
    asset_id = _in_immich(settings, immich, photo, held.get(_ITSELF))
    immich.tag(f"image-roll/{photo.roll}", asset_id)
    originals = {sha256: one for sha256, one in held.items() if sha256 != _ITSELF}
    stack_id, stacked = _stacked(immich, asset_id, originals)
    _confirm(immich, photo)
    left_out = [each.name for each in photo.frozen.originals if each.sha256 not in stacked]
    return asset_id, {"stack_id": stack_id, "left_out": left_out}


def _originals(settings: Settings, catalogue: Catalogue, photo: FinishedPhoto) -> dict[str, str]:
    """The SHA-1 of each of the shot's photos, by its SHA-256. One that the library lacks, and whose
    SHA-1 nobody took before, is left out."""
    if not settings.library.is_dir():
        raise FileNotFoundError(settings.library)
    wanted = [each.sha256 for each in photo.frozen.originals]
    unknown = [sha256 for sha256 in wanted if sha256 not in photo.sha1s]
    found: dict[str, str] = {}
    for sha256, copy in catalogue.library_copies(unknown).items():
        with contextlib.suppress(FileNotFoundError):
            found[sha256] = sha1_of(settings.library / copy)
    if found:
        catalogue.note_sha1s(photo.id, found)
    known = {**photo.sha1s, **found}
    return {sha256: known[sha256] for sha256 in wanted if sha256 in known}


def _in_immich(settings: Settings, immich: Immich, photo: FinishedPhoto, held: Held | None) -> str:
    """The photo's id in Immich, which gets its bytes when it has not got them."""
    if held is not None:
        if held.trashed:
            raise _FailedError(
                Fault.IN_TRASH,
                f"{photo.name} is in Immich's trash. Restore it there, then try again. To be "
                "without it, leave it there: its originals are as they were.",
            )
        return held.asset_id
    assert photo.sha1 is not None
    path = photo_file(settings, photo.id)
    try:
        whole = sha1_of(path) == photo.sha1
    except FileNotFoundError:  # Any other error is the disk's, and the file may be as it was.
        whole = False
    if not whole:
        raise _FileGoneError
    return immich.upload(path, photo.name, photo.sha1, _taken(photo))


def _taken(photo: FinishedPhoto) -> datetime:
    """What Immich shows until it has read the file's own tags. A time without a zone counts as
    UTC there too."""
    time, offset = photo.frozen.capture_time, photo.frozen.utc_offset
    if time is None:
        return photo.approved_at
    return time.replace(tzinfo=timezone(timedelta(minutes=offset or 0)))


def _stacked(
    immich: Immich, asset_id: str, originals: dict[str, Held]
) -> tuple[str | None, set[str]]:
    """Make the photo the cover of one stack with its originals, unless it is. The stack's id, and
    the originals in it. An original that is not to be seen in Immich is no failure."""
    seen = {}
    for sha256, held in originals.items():
        asset = None if held.trashed else immich.look(held.asset_id)
        if asset is not None and not asset.trashed:
            seen[sha256] = asset
    if not seen:
        return None, set()
    itself = immich.look(asset_id)
    if itself is None or itself.trashed:
        raise _FailedError(
            Fault.IN_TRASH,
            "The finished photo was deleted in Immich before its stack was made. Restore it "
            "there, then try again.",
        )
    members = [itself, *seen.values()]
    if itself.cover == asset_id and len({each.stack_id for each in members}) == 1:
        return itself.stack_id, set(seen)
    wanted = [asset_id, *(each.asset_id for each in seen.values())]
    # Immich merges a stack whole when its cover is in the request, and only then.
    for cover in dict.fromkeys(each.cover for each in members):
        if cover is not None and cover not in wanted and immich.look(cover) is not None:
            wanted.append(cover)
    return immich.stack(list(dict.fromkeys(wanted))), set(seen)


def _confirm(immich: Immich, photo: FinishedPhoto) -> None:
    """Ask once more before the only copy on the disk goes."""
    assert photo.sha1 is not None
    held = immich.find({_ITSELF: photo.sha1}).get(_ITSELF)
    if held is None:
        raise _FailedError(
            Fault.NO_ANSWER, "Immich took the finished photo, and does not find it by its checksum."
        )
    if held.trashed:
        raise _FailedError(
            Fault.IN_TRASH,
            f"{photo.name} is in Immich's trash, on top of the stack with its originals, so "
            "Immich's timeline does not show them. Restore it there, then try again. To be "
            "without it, take the stack apart first.",
        )


# --- files ---------------------------------------------------------------------------------------


def _drop(settings: Settings, photo_id: int) -> None:
    # One that can't be removed now goes with the next run.
    with contextlib.suppress(OSError):
        photos_folder(settings)
        photo_file(settings, photo_id).unlink(missing_ok=True)


def _drop_sent(settings: Settings, catalogue: Catalogue) -> None:
    """Remove the files of photos that Immich has, which a killed run left."""
    try:
        there = {path.stem for path in photos_folder(settings).glob("*.jpg")}
    except OSError:
        return
    if there:
        for photo in catalogue.finished_photos(states={PhotoState.IN_IMMICH}):
            if str(photo.id) in there:
                _drop(settings, photo.id)


@contextlib.contextmanager
def _alone(settings: Settings) -> Iterator[bool]:
    """Whether no other run sends. Two at once would send the same bytes."""
    with settings.finished_send_lock.open("ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True
