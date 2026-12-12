"""Close: remove a finished roll from the inbox and set its rejects aside.

This is the only code that removes a file from an inbox roll (ADR-0010). The
rule above every other: a kept file's inbox copy is removed only after its
``library/`` copy has been read back in this same run and matches the
catalogue's SHA-256. Every kept file of the roll is read back before the first
one is removed, so one bad copy stops the close with the inbox roll as it was.

A file is removed only when its catalogue row is at stage ``archived``. A
rejected file is never deleted here: it moves with the roll's folder to
``_rejected/<roll>/``, and so does anything in the folder that the catalogue
does not list. The file's stage is read, never the shot's decision, so a roll
promoted with "keep everything" sets nothing aside.

The order is: check, read every keeper back, make those library files
read-only, remove the keepers' inbox copies, remove the folders left empty,
rename what remains to ``_rejected/<roll>/``, drop the rejects' previews, and
only then tell the catalogue, which sets the rejects aside and closes the roll
in one transaction. A run that stops anywhere is finished by the next one.
``docs/promote-upload.md`` §14 has the steps and what a crash after each leaves.
"""

from __future__ import annotations

import contextlib
import errno
import glob
import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath

from image_roll.catalogue.models import (
    CLOSABLE_ROLL_STATES,
    REJECT_RETENTION,
    REVIEWABLE_ROLL_STATES,
    FileRecord,
    Roll,
    RollState,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.upload.archive import (
    ArchiveError,
    library_file,
    library_lock,
    sha256_of,
    verify_library_copy,
)

#: Who the event log names for every change the close makes.
ACTOR = "close"

#: The event a run logs once the catalogue has closed a roll.
ROLL_CLOSED = "roll_closed"

_NAMES_SHOWN = 5
_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH


class CloseError(ImageRollError):
    """A roll was not closed. The message says what is intact."""


class CloseStatus(StrEnum):
    """What a call to :func:`close_roll` did."""

    #: This call closed the roll.
    CLOSED = "closed"
    #: The roll was closed before this call. Nothing was changed.
    ALREADY_CLOSED = "already_closed"


@dataclass(frozen=True, slots=True)
class CloseResult:
    """The outcome of :func:`close_roll`."""

    roll_name: str
    status: CloseStatus
    #: A few sentences for the person who asked.
    message: str
    #: How many kept files were read back from the library and matched the catalogue.
    keepers_verified: int = 0
    #: How many inbox copies of kept files this call removed.
    inbox_copies_removed: int = 0
    #: How many files are at stage ``set_aside`` now.
    files_set_aside: int = 0
    #: ``_rejected/<roll>``, when the roll has that folder: it had something to set aside.
    set_aside_path: Path | None = None
    #: Files in the roll's folder that the catalogue does not list as rejected. They were
    #: not deleted: they went along to ``_rejected/<roll>``. Paths in the roll, in order.
    unlisted: tuple[str, ...] = ()
    #: Rejected files that were not in the folder, or not with the size the catalogue has.
    rejects_missing: tuple[str, ...] = ()
    #: How many cached previews of rejected files were removed.
    previews_removed: int = 0
    #: What a person should know and need not act on at once.
    warnings: tuple[str, ...] = ()


def close_roll(catalogue: Catalogue, settings: Settings, roll_name: str) -> CloseResult:
    """Close the roll named ``roll_name`` and return what happened.

    The roll must be ``uploaded`` or ``nothing_kept`` and every file of it
    ``archived`` or ``rejected``. Every kept file is read back from the library
    first. Then the kept files' inbox copies are removed, what remains of
    ``00_inbox/<roll>/`` is renamed to ``_rejected/<roll>/``, and the catalogue
    sets the rejected files aside and closes the roll. A roll that is closed
    already is left alone. One close runs at a time, and never beside an
    archive: a second call waits.

    Raises :class:`CloseError` for a roll that is not ready and for anything
    that stops the close, :class:`~image_roll.catalogue.store.ClockBehindError`
    when the clock reads earlier than the catalogue's newest event, and
    :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown roll.
    Whatever is raised, every kept file is whole in the library and every
    rejected file is where it was or in ``_rejected/<roll>/``.
    """
    roll = catalogue.get_roll(roll_name)
    inbox = settings.inbox / roll.name
    aside = set_aside_folder(settings, roll.name)
    try:
        with library_lock(settings):
            # As it is now that no archive and no other close runs.
            roll = catalogue.get_roll_by_id(roll.id)
            if roll.state is RollState.CLOSED:
                return CloseResult(
                    roll.name,
                    CloseStatus.ALREADY_CLOSED,
                    f"Roll {roll.name!r} is already closed. Nothing was changed.",
                )
            return _close(catalogue, settings, roll, inbox, aside)
    except OSError as error:
        raise CloseError(
            f"Couldn't finish closing roll {roll.name!r}: a file operation failed ({error}). "
            "The roll is not closed.",
            hint=f"Every kept file of the roll is whole in {settings.library}: each was read "
            f"back before anything was removed. Its files not kept are whole in {inbox} or in "
            f"{aside}, and none was deleted. Check that this user can write to {inbox}, "
            f"{settings.rejected} and {settings.archive_lock.parent}, and that "
            f"{settings.inbox} and {settings.rejected} are on one file system. Then run: "
            f"image-roll close {roll.name}",
        ) from error


def set_aside_folder(settings: Settings, roll_name: str) -> Path:
    """Where a closed roll's rejected files are: ``_rejected/<roll>``."""
    return settings.rejected / roll_name


def set_aside_file(settings: Settings, roll_name: str, rel_path: PurePosixPath) -> Path:
    """Where a file at stage ``set_aside`` is on disk: ``_rejected/<roll>/<rel_path>``.

    ``roll_name`` is the name of the file's roll and ``rel_path`` its path in
    the catalogue: the close moves a roll's folder whole, so a file keeps the
    path it had in the roll.
    """
    return set_aside_folder(settings, roll_name).joinpath(*rel_path.parts)


# --- one roll ------------------------------------------------------------------------------


def _close(
    catalogue: Catalogue, settings: Settings, roll: Roll, inbox: Path, aside: Path
) -> CloseResult:
    if roll.state not in CLOSABLE_ROLL_STATES:
        step = (
            f"Finish the review, then run: image-roll promote {roll.name}"
            if roll.state in REVIEWABLE_ROLL_STATES
            else f"Upload it first: image-roll upload {roll.name}"
        )
        raise CloseError(
            f"Couldn't close roll {roll.name!r}: its upload is not recorded (its state is "
            f"'{roll.state}'), and a roll leaves the inbox only after that. Nothing was changed.",
            hint=step,
        )
    records = catalogue.list_files(roll_id=roll.id)
    keepers = [record for record in records if record.stage is Stage.ARCHIVED]
    rejects = [record for record in records if record.stage is Stage.REJECTED]
    waiting = [record for record in records if record.stage not in (Stage.ARCHIVED, Stage.REJECTED)]
    if waiting:
        first = waiting[0]
        raise CloseError(
            f"Couldn't close roll {roll.name!r}: {len(waiting)} of its files "
            f"{'is' if len(waiting) == 1 else 'are'} neither archived nor at stage 'rejected' "
            "(the first "
            f"is {first.rel_path}, at stage '{first.stage}'), so the library does not hold "
            "every kept file yet. Nothing was changed.",
            hint=f"Finish the archive first: image-roll archive {roll.name}. Then run: "
            f"image-roll close {roll.name}",
        )
    renamed = _check_folders(roll, inbox, aside, keepers, rejects)

    # Every keeper is read back before anything is removed. Only these files may go.
    verified = _verify_keepers(settings, roll, keepers, inbox)
    warnings: list[str] = []
    if not _protect_library(sorted(set(verified.values()))):
        warnings.append(
            f"The kept files of roll {roll.name} are in {settings.library}, but they could not "
            "be made read-only: the filesystem refused or ignored the permission change. "
            "Nothing on disk stops a write to them."
        )
    removed = 0
    missing: list[str] = []
    unlisted: list[str] = []
    if not renamed and os.path.lexists(inbox):
        missing = _rejects_missing(inbox, rejects)
        _make_folders_writable(inbox)
        for record in keepers:
            copy = _inside(inbox, record)
            if record.id in verified and _is_regular(copy):
                _remove_inbox_copy(copy)
                removed += 1
        _remove_empty_folders(inbox)
        if os.path.lexists(inbox):
            unlisted = _unlisted(inbox, rejects)
            _move_aside(inbox, aside)
            renamed = True
    elif renamed:
        missing = _rejects_missing(aside, rejects)
        unlisted = _unlisted(aside, rejects)
    previews = _drop_previews(settings, roll, rejects)

    catalogue.close_roll(roll.id, actor=ACTOR)
    catalogue.record_event(
        ROLL_CLOSED,
        actor=ACTOR,
        roll_id=roll.id,
        detail={
            "keepers_verified": len(keepers),
            "inbox_copies_removed": removed,
            "files_set_aside": len(rejects),
            "set_aside": str(aside) if renamed else None,
            "rejects_missing": missing,
            "unlisted": unlisted,
            "previews_removed": previews,
        },
    )
    return CloseResult(
        roll.name,
        CloseStatus.CLOSED,
        _message(catalogue, settings, roll, aside, keepers, rejects, renamed, missing, unlisted),
        keepers_verified=len(keepers),
        inbox_copies_removed=removed,
        files_set_aside=len(rejects),
        set_aside_path=aside if renamed else None,
        unlisted=tuple(unlisted),
        rejects_missing=tuple(missing),
        previews_removed=previews,
        warnings=tuple(warnings),
    )


def _check_folders(
    roll: Roll,
    inbox: Path,
    aside: Path,
    keepers: Sequence[FileRecord],
    rejects: Sequence[FileRecord],
) -> bool:
    """Refuse a pair of folders the close cannot explain. Nothing is changed.

    Returns whether ``aside`` is this roll's folder already: an earlier close
    renamed it and stopped before the catalogue closed the roll. The rename is
    one step, so the close itself never leaves both folders. With the inbox
    folder gone, ``aside`` is taken as the roll's own only when it holds no kept
    file of the roll and at least one of its rejected files, with the
    catalogue's size and checksum.
    """
    again = f"image-roll close {roll.name}"
    if os.path.lexists(inbox):
        if inbox.is_symlink() or not inbox.is_dir():
            raise CloseError(
                f"Couldn't close roll {roll.name!r}: {inbox} is not a folder, so it is not "
                "the roll ingest made. Nothing was changed.",
                hint=f"Look at what is there and move it out of {inbox.parent}. Put the roll's "
                f"folder back at {inbox}, from a snapshot of the dataset if need be, then "
                f"run: {again}",
            )
        if os.path.lexists(aside):
            raise CloseError(
                f"Couldn't close roll {roll.name!r}: {aside} already exists while the roll's "
                f"folder {inbox} is still in the inbox. The close moves the folder there in "
                "one step, so it did not make it, and it does not merge into or replace a "
                "folder it did not make. Nothing was changed.",
                hint=f"Look inside {aside}. Move it out of {aside.parent} under another name, "
                f"then run: {again}",
            )
        return False
    if not rejects:
        # Every file is a keeper and the emptied folder was removed. Whatever sits at the
        # set-aside name is not needed and not touched.
        return False
    back = (
        f"If the roll's folder is somewhere else, put it back at {inbox}, from a snapshot of "
        f"the dataset if need be. Then run: {again}"
    )
    if not os.path.lexists(aside):
        raise CloseError(
            f"Couldn't close roll {roll.name!r}: its folder {inbox} is missing, and {aside} "
            f"does not exist either, so its {_count(len(rejects), 'file')} not kept cannot be "
            "set aside. Nothing was changed.",
            hint=f"The roll's kept files are not affected: they are in the library. {back}",
        )
    held = next((record for record in keepers if os.path.lexists(_inside(aside, record))), None)
    if aside.is_symlink() or not aside.is_dir() or held is not None:
        what = (
            "is not a folder"
            if held is None
            else f"holds a kept file of the roll ({held.rel_path})"
        )
        raise CloseError(
            f"Couldn't close roll {roll.name!r}: its folder {inbox} is missing, and {aside} "
            f"{what}, so it is not what an earlier close left: the close moves the folder "
            "only once every kept file is out of it. Nothing was changed.",
            hint=f"If {aside} is the roll's folder, move it back with: mv {aside} {inbox}. "
            f"Otherwise move it out of {aside.parent}. {back}",
        )
    if not any(_is_the_file(_inside(aside, record), record) for record in rejects):
        raise CloseError(
            f"Couldn't close roll {roll.name!r}: its folder {inbox} is missing, and {aside} "
            "holds none of the roll's files not kept with the catalogue's size and checksum, "
            "so nothing shows it is this roll's folder. Nothing was changed.",
            hint=f"If {aside} is the roll's folder all the same, move it back with: "
            f"mv {aside} {inbox}. Otherwise move it out of {aside.parent}. {back}",
        )
    return True


def _verify_keepers(
    settings: Settings, roll: Roll, keepers: Sequence[FileRecord], inbox: Path
) -> dict[int, Path]:
    """Read every kept file back from the library. Returns each one's library path, by file id.

    Raises :class:`CloseError` at the first copy that is missing or does not
    match the catalogue. Nothing is changed here, so the caller has removed
    nothing in this run when that happens. Two rows can share one library file
    (identical sidecars): it is read once.
    """
    verified: dict[int, Path] = {}
    read: set[tuple[Path, str, int]] = set()
    for record in keepers:
        try:
            target = library_file(settings, record)
            if (target, record.sha256, record.size) not in read:
                verify_library_copy(settings, record)
                read.add((target, record.sha256, record.size))
        except ArchiveError as error:
            raise CloseError(
                f"Couldn't close roll {roll.name!r}: {_lower_first(error.message)} No file "
                f"was removed from {inbox} and nothing was renamed in this run.",
                hint=f"{_inbox_copy_state(_inside(inbox, record), record)} Check the disk "
                f"that holds {settings.library} (dmesg, zpool status). The catalogue expects "
                f"sha256 {record.sha256} for this file. Once a copy with that checksum is "
                f"back at its place in the library, run: image-roll close {roll.name}",
            ) from error
        verified[record.id] = target
    return verified


def _inbox_copy_state(copy: Path, record: FileRecord) -> str:
    """Which copies of one kept file are intact, as sentences for a hint."""
    if not os.path.lexists(copy):
        return (
            f"The inbox copy at {copy} is gone: an earlier close removed it after the library "
            "copy had read back correctly. Immich holds the uploaded copy, and a snapshot of "
            "the dataset holds the library file as it was."
        )
    try:
        intact = _is_the_file(copy, record)
    except OSError:
        intact = False
    if intact:
        return (
            f"The inbox copy at {copy} is intact: it matches the catalogue's checksum. Move "
            "the damaged library file aside and copy the inbox copy to its place."
        )
    return (
        f"The inbox copy at {copy} does not match the catalogue's checksum either. Immich "
        "holds the uploaded copy, and a snapshot of the dataset may hold the file as it was."
    )


def _protect_library(paths: Sequence[Path]) -> bool:
    """Take the write bits off the verified library files. ``False`` when one stays writable.

    A filesystem that refuses the change counts like one that ignores it, as in
    ingest: the files are complete either way, so this is never an error. The
    day folders stay writable: the next roll of the day adds its files there.
    """
    protected = True
    for path in paths:
        try:
            mode = stat.S_IMODE(os.lstat(path).st_mode)
            if mode & _WRITE_BITS:
                path.chmod(mode & ~_WRITE_BITS)
            protected = protected and not stat.S_IMODE(os.lstat(path).st_mode) & _WRITE_BITS
        except OSError:
            protected = False
    return protected


def _make_folders_writable(inbox: Path) -> None:
    """Give the folders of this roll, and no other, their owner's write bit.

    Ingest made the roll read-only. A file can be removed, and a folder renamed
    into another, only where the owner may write. Files keep their modes. A
    filesystem that refuses is left to the step that then fails.
    """
    for current, _, _ in os.walk(inbox):
        with contextlib.suppress(OSError):
            mode = stat.S_IMODE(os.lstat(current).st_mode)
            if not mode & stat.S_IWUSR:
                Path(current).chmod(mode | stat.S_IWUSR)


def _remove_inbox_copy(copy: Path) -> None:
    """Remove the inbox copy of one kept file. The caller read its library copy back first."""
    copy.unlink(missing_ok=True)


def _remove_empty_folders(inbox: Path) -> None:
    """Remove the folders under ``inbox`` that hold nothing, ``inbox`` itself last."""
    for current, _, _ in os.walk(inbox, topdown=False):
        try:
            Path(current).rmdir()
        except OSError as error:
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
    _flush(inbox.parent)


def _move_aside(inbox: Path, aside: Path) -> None:
    """Rename what is left of the roll's folder to ``_rejected/<roll>`` in one step."""
    aside.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(aside):
        # A rename would replace an empty folder without a word.
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(aside))
    inbox.rename(aside)
    _flush(aside.parent)
    _flush(inbox.parent)


def _drop_previews(settings: Settings, roll: Roll, rejects: Sequence[FileRecord]) -> int:
    """Remove the cached previews made from the rejected files. Returns how many went.

    A preview is ``previews/<cache version>/<roll>/<sha256 of its source file>.<size>.jpg``
    (``image_roll.analysis.preview.cache_path``). The pipeline's parts do not import each
    other, so the files are found by pattern under ``Settings.previews``: every version and
    every size of a rejected file's preview goes. Previews of kept files stay.
    """
    removed = 0
    folders: set[Path] = set()
    for sha256 in sorted({record.sha256 for record in rejects}):
        for path in sorted(settings.previews.glob(f"*/{glob.escape(roll.name)}/{sha256}.*")):
            path.unlink(missing_ok=True)
            folders.add(path.parent)
            removed += 1
    for folder in folders:
        with contextlib.suppress(OSError):
            folder.rmdir()  # only when its last preview went
    return removed


# --- what is in a folder -------------------------------------------------------------------


def _rejects_missing(folder: Path, rejects: Sequence[FileRecord]) -> list[str]:
    """The rejected files that are not in ``folder`` as a regular file of the recorded size."""
    missing: list[str] = []
    for record in rejects:
        try:
            status = os.lstat(_inside(folder, record))
        except OSError:
            missing.append(str(record.rel_path))
            continue
        if not stat.S_ISREG(status.st_mode) or status.st_size != record.size:
            missing.append(str(record.rel_path))
    return missing


def _unlisted(folder: Path, rejects: Sequence[FileRecord]) -> list[str]:
    """Everything under ``folder`` that is no folder and not one of the roll's rejected files."""
    known = {str(record.rel_path) for record in rejects}
    found: list[str] = []
    for current, folders, names in os.walk(folder):
        links = [name for name in folders if Path(current, name).is_symlink()]
        for name in (*names, *links):
            rel_path = Path(current, name).relative_to(folder).as_posix()
            if rel_path not in known:
                found.append(rel_path)
    return sorted(found)


def _is_regular(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except FileNotFoundError:
        return False


def _is_the_file(path: Path, record: FileRecord) -> bool:
    """Whether ``path`` is a regular file with the record's size and checksum."""
    try:
        status = os.lstat(path)
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(status.st_mode) or status.st_size != record.size:
        return False
    return sha256_of(path) == record.sha256


def _inside(root: Path, record: FileRecord) -> Path:
    return root.joinpath(*record.rel_path.parts)


def _flush(folder: Path) -> None:
    """Ask the disk to keep a folder's entries. A rerun repairs what a power cut still loses."""
    with contextlib.suppress(OSError):
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


# --- words ---------------------------------------------------------------------------------


def _message(
    catalogue: Catalogue,
    settings: Settings,
    roll: Roll,
    aside: Path,
    keepers: Sequence[FileRecord],
    rejects: Sequence[FileRecord],
    renamed: bool,
    missing: Sequence[str],
    unlisted: Sequence[str],
) -> str:
    parts = [f"Closed roll {roll.name!r}."]
    if keepers:
        parts.append(
            f"Its {_count(len(keepers), 'kept file')} read back correctly from "
            f"{settings.library}, and their copies in the inbox were removed."
        )
    if rejects:
        times = [
            record.set_aside_at
            for record in catalogue.list_files(roll_id=roll.id)
            if record.set_aside_at is not None
        ]
        when = (
            f" (on or after {(min(times) + REJECT_RETENTION).date().isoformat()})" if times else ""
        )
        parts.append(
            f"Its {_count(len(rejects), 'file')} not kept "
            f"{'was' if len(rejects) == 1 else 'were'} set aside in {aside} and will be deleted "
            f"{REJECT_RETENTION.days} days from now{when}. To rescue one, copy it out of that "
            "folder before then."
        )
    else:
        parts.append("Nothing was set aside: every file of the roll was kept.")
    if missing:
        parts.append(
            f"{_count(len(missing), 'file')} not kept of the roll "
            f"{'was' if len(missing) == 1 else 'were'} missing from its folder or not the size "
            f"the catalogue records ({_some(missing)}), so {aside} does not hold "
            f"{'it' if len(missing) == 1 else 'them'} whole."
        )
    if unlisted:
        where = f" to {aside}" if renamed else ""
        parts.append(
            f"The folder also held {_count(len(unlisted), 'file')} the catalogue does not list "
            f"at stage 'rejected' ({_some(unlisted)}). Nothing was deleted: "
            f"{'it' if len(unlisted) == 1 else 'they'} went along{where}, and the retention "
            f"does not delete {'it' if len(unlisted) == 1 else 'them'}."
        )
    return " ".join(parts)


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def _some(names: Sequence[str]) -> str:
    shown = ", ".join(names[:_NAMES_SHOWN])
    more = len(names) - _NAMES_SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
