"""Archive: move an uploaded roll's kept files from ``30_done`` into ``library/``.

Each kept file ends at ``library/YYYY/MM/DD/<name>``, by its shot's capture
date as the camera wrote it (ADR-0010). The rule above every other: at every
instant a kept file exists whole in ``30_done/<roll>/`` or in ``library/``,
and nothing in ``library/`` is ever overwritten, changed or deleted here.

For one file the order is: check the source against the catalogue's checksum,
put it in place under a name nothing holds, flush the folder, tell the
catalogue, and only then remove the source. A run that stops anywhere is
finished by the next one, which recognises its own earlier work by checksum.
``docs/promote-upload.md`` §13 has the steps and what a crash after each leaves.

A sidecar promote wrote for a keeper's stars (ADR-0022) is no catalogued file and is
not archived: once the upload has sent it, the tidy of ``30_done/<roll>/`` deletes it,
recognised by its name and its exact bytes. ``library/`` holds catalogued files only.

The inbox roll is never opened.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import re
import shutil
import stat
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date
from enum import StrEnum
from pathlib import Path, PurePosixPath

from image_roll.catalogue.models import (
    REVIEWABLE_ROLL_STATES,
    FileRecord,
    Roll,
    RollState,
    Shot,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.catalogue.xmp import generated_sidecars
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.readback import sha256_from_storage

#: Who the event log names for every change the archive makes.
ACTOR = "archive"

#: The event a run logs once every kept file of a roll is archived.
ROLL_ARCHIVED = "roll_archived"

#: The marker files upload leaves in a roll folder. ``immich_go`` names them too: it
#: imports this module, so this module cannot import them from there.
MARKERS: tuple[str, ...] = ("UPLOADED", "READY", "FAILED", "UPLOADING")

#: How many characters of a checksum a name's suffix holds.
SUFFIX_LENGTH = 8

_CHUNK = 1024 * 1024
#: A copy still being written ends in this. Only this module writes such a name.
_PART_ENDING = ".part"
#: What ``link`` fails with on a file system that has no hard links.
_NO_HARD_LINKS: frozenset[int] = frozenset(
    {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EMLINK}
)
#: What ``fsync`` fails with on a file system that cannot flush a folder at all.
_NO_FOLDER_FLUSH: frozenset[int] = frozenset({errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP})
_STARTS_WITH_A_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NAMES_SHOWN = 5


class ArchiveError(ImageRollError):
    """A roll's kept files are not all in the library, and the archive stopped."""


class ArchiveStatus(StrEnum):
    """What a call to :func:`archive_roll` did."""

    #: This call archived a file or cleared what an earlier run left.
    ARCHIVED = "archived"
    #: Every kept file was archived before this call. Nothing was changed.
    ALREADY_ARCHIVED = "already_archived"
    #: The roll has no kept file.
    NOTHING_TO_ARCHIVE = "nothing_to_archive"


@dataclass(frozen=True, slots=True)
class ArchiveResult:
    """The outcome of :func:`archive_roll`."""

    roll_name: str
    status: ArchiveStatus
    #: One or two sentences for the person who asked.
    message: str
    library: Path
    #: How many files this call recorded as archived.
    files_archived: int = 0
    #: How many of the roll's files are archived now.
    files_in_library: int = 0
    #: The day folders that hold them, relative to the library, in order.
    folders: tuple[str, ...] = ()
    #: Whether ``30_done/<roll>/`` is gone.
    done_removed: bool = True
    #: What is still in ``30_done/<roll>/``: files the archive cannot account for.
    left_in_done: tuple[str, ...] = ()


class _Holds(StrEnum):
    """What sits at a name in the library, compared with one catalogued file."""

    NOTHING = "nothing"
    SAME = "same"  # a regular file with the file's size and checksum
    OTHER = "other"  # anything else: other content, a folder, a link


@dataclass(frozen=True, slots=True)
class _Target:
    """Where one file goes, relative to the library."""

    path: PurePosixPath
    #: A file with the same content is already there. It was read and its checksum matched.
    present: bool


def archive_roll(catalogue: Catalogue, settings: Settings, roll_name: str) -> ArchiveResult:
    """Move the kept files of the uploaded roll ``roll_name`` into the library.

    Every file at stage ``uploaded`` moves from ``30_done/<roll>/`` to
    ``library/YYYY/MM/DD/`` and becomes ``archived``. A roll that was archived
    in part is finished, and one that is archived already is left alone.
    ``30_done/<roll>/`` is removed once it is empty. One archive runs at a time:
    a second call waits for the first.

    Raises :class:`ArchiveError` for a roll whose upload is not recorded and
    for anything that stops the archive, and
    :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown roll.
    Whatever is raised, every kept file is still whole in ``30_done`` or in the
    library.
    """
    roll = catalogue.get_roll(roll_name)
    if roll.state is RollState.NOTHING_KEPT:
        return ArchiveResult(
            roll.name,
            ArchiveStatus.NOTHING_TO_ARCHIVE,
            f"Roll {roll.name!r} has no kept file, so nothing was archived.",
            settings.library,
        )
    if roll.state is RollState.CLOSED:
        return ArchiveResult(
            roll.name,
            ArchiveStatus.ALREADY_ARCHIVED,
            f"Roll {roll.name!r} is closed: every kept file of it was archived before it "
            "closed. Nothing was changed.",
            settings.library,
        )
    if roll.state is not RollState.UPLOADED:
        step = (
            f"Finish the review, then run: image-roll promote {roll.name}"
            if roll.state in REVIEWABLE_ROLL_STATES
            else f"Upload it first: image-roll upload {roll.name}"
        )
        raise ArchiveError(
            f"Couldn't archive roll {roll.name!r}: its upload is not recorded (its state is "
            f"'{roll.state}'), and only an uploaded roll's files move to the library. Nothing "
            "was changed.",
            hint=step,
        )
    done = settings.done / roll.name
    try:
        with library_lock(settings):
            return _archive(catalogue, settings, roll, done)
    except OSError as error:
        raise ArchiveError(
            f"Couldn't finish archiving roll {roll.name!r}: a file operation failed ({error}).",
            hint=f"Every kept file is whole in {done} or in {settings.library}, and nothing in "
            f"the library was replaced. Check that this user can write to {done}, "
            f"{settings.library} and {settings.archive_lock.parent}, then run: "
            f"image-roll archive {roll.name}",
        ) from error


def capture_day(roll: Roll, shot: Shot) -> date:
    """The day whose library folder holds every file of ``shot``.

    It is the date part of the shot's capture time exactly as the catalogue
    holds it: the camera's local wall-clock time. Nothing is converted, so the
    day does not depend on the server's time zone. A shot with no capture time
    goes by its roll's date (:func:`roll_day`).
    """
    if shot.capture_time is not None:
        return shot.capture_time.date()
    return roll_day(roll)


def roll_day(roll: Roll) -> date:
    """The date that starts the roll's name, or the UTC date the roll was created.

    Ingest names a roll after the earliest capture date in it, or after the day
    of the ingest when no file has a capture time.
    """
    if _STARTS_WITH_A_DATE.match(roll.name):
        with contextlib.suppress(ValueError):
            return date.fromisoformat(roll.name[:10])
    return roll.created_at.astimezone(UTC).date()


def library_file(settings: Settings, record: FileRecord) -> Path:
    """Where an archived file is on disk. Raises :class:`ArchiveError` when it is not archived."""
    if record.library_path is None:
        raise ArchiveError(
            f"{record.rel_path} (file {record.id}) has no place in the library: the catalogue "
            f"has it at stage '{record.stage}', not 'archived'.",
            hint="A file gets its library path when the archive moves it. Run the archive of "
            "its roll first: image-roll archive <roll>",
        )
    return settings.library.joinpath(*record.library_path.parts)


def verify_library_copy(settings: Settings, record: FileRecord) -> Path:
    """Read an archived file back and return its path when it matches the catalogue.

    Raises :class:`ArchiveError` when the copy is missing, is not a regular
    file, or does not have the catalogued size and SHA-256. Nothing is changed.
    """
    target = library_file(settings, record)
    problem = _copy_problem(target, record)
    if problem is not None:
        raise ArchiveError(
            f"The library copy of {record.rel_path} can't be trusted: {target} {problem}. "
            "Nothing was changed.",
            hint=f"Check the disk that holds {settings.library} (dmesg, zpool status) and "
            f"restore {target} from a snapshot. The catalogue expects sha256 {record.sha256}.",
        )
    return target


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file's bytes, as the catalogue writes it.

    Read from the dataset, not from this machine's memory (#73): the archive removes a
    file from ``30_done`` and the close removes an inbox original on this answer.
    """
    return sha256_from_storage(path)


# --- one roll ------------------------------------------------------------------------------


def _archive(catalogue: Catalogue, settings: Settings, roll: Roll, done: Path) -> ArchiveResult:
    archived = cleared = in_library = 0
    folders: set[str] = set()
    for shot in catalogue.list_shots(roll.id):
        records = catalogue.list_files(shot_id=shot.id)
        kept = [record for record in records if record.stage in (Stage.UPLOADED, Stage.ARCHIVED)]
        if not kept:
            continue
        day = capture_day(roll, shot)
        folder = PurePosixPath(f"{day.year:04d}", f"{day.month:02d}", f"{day.day:02d}")
        targets = _targets(settings.library, folder, records, kept)
        for record in kept:
            source = done.joinpath(*record.rel_path.parts)
            if record.library_path is not None:
                cleared += _clear_archived(settings, roll, record, source)
                path = record.library_path
            else:
                path = targets[record.id].path
                _archive_file(catalogue, settings, roll, record, source, targets[record.id])
                archived += 1
            folders.add(str(path.parent))
            in_library += 1
    was_there = os.path.lexists(done)
    removed, left, sidecars = _tidy_done(done, catalogue.list_files(roll_id=roll.id))
    changed = bool(archived or cleared or sidecars or (was_there and removed))
    days = tuple(sorted(folders))
    if changed and in_library:
        catalogue.record_event(
            ROLL_ARCHIVED,
            actor=ACTOR,
            roll_id=roll.id,
            detail={
                "files": in_library,
                "folders": list(days),
                "library": str(settings.library),
                "done_removed": removed,
                "sidecars_removed": sidecars,
            },
        )
    if not in_library:
        status = ArchiveStatus.NOTHING_TO_ARCHIVE
        message = f"Roll {roll.name!r} has no kept file, so nothing was archived."
    elif archived:
        status = ArchiveStatus.ARCHIVED
        message = (
            f"Archived {_count(archived, 'file')} of roll {roll.name!r} into "
            f"{settings.library}, in {_some(days)}."
        )
    elif changed:
        status = ArchiveStatus.ARCHIVED
        message = (
            f"Finished the archive of roll {roll.name!r}: its {_count(in_library, 'file')} "
            f"were already in {settings.library} ({_some(days)}), and what an earlier run "
            f"left in {done} was cleared."
        )
    else:
        status = ArchiveStatus.ALREADY_ARCHIVED
        message = (
            f"Roll {roll.name!r} is already archived: its {_count(in_library, 'file')} are in "
            f"{settings.library} ({_some(days)}). Nothing was changed."
        )
    if left:
        message += (
            f" {done} was left in place: it holds {_count(len(left), 'file')} the catalogue "
            f"does not list as kept ({_some(left)}). Check them, then remove the folder by hand."
        )
    return ArchiveResult(
        roll.name,
        status,
        message,
        settings.library,
        files_archived=archived,
        files_in_library=in_library,
        folders=days,
        done_removed=removed,
        left_in_done=left,
    )


def _archive_file(
    catalogue: Catalogue,
    settings: Settings,
    roll: Roll,
    record: FileRecord,
    source: Path,
    planned: _Target,
) -> None:
    """Archive one file at stage ``uploaded``: in place, flushed, recorded, then the source goes."""
    target = settings.library.joinpath(*planned.path.parts)
    try:
        if not planned.present:
            _make_folder(settings.library, planned.path.parent)
            _check_source(settings, roll, record, source, target)
            try:
                _place(source, target, record)
            except FileExistsError as error:
                raise ArchiveError(
                    f"Couldn't archive {record.rel_path} of roll {roll.name!r}: the name "
                    f"{target} was free when the archive picked it and taken when the file "
                    "was put there. Nothing was replaced, and the archive stopped.",
                    hint=f"{_where_it_is(source, target)} Only image-roll should write to "
                    f"{settings.library}. Run: image-roll archive {roll.name}, which picks a "
                    "name again.",
                ) from error
        # The file is in place under its final name. A work name an earlier run left for
        # this file and this name has no use any more.
        _part(target, record).unlink(missing_ok=True)
        _sync_folder(target.parent)
        catalogue.mark_archived(record.id, planned.path, actor=ACTOR)
        _remove_source(source)
    except OSError as error:
        raise ArchiveError(
            f"Couldn't archive {record.rel_path} of roll {roll.name!r}: a file operation "
            f"failed ({error}). The archive stopped.",
            hint=f"{_where_it_is(source, target)} Nothing in {settings.library} was replaced. "
            f"Check that this user can write to {settings.library} and that the disk has room, "
            f"then run: image-roll archive {roll.name}",
        ) from error


def _clear_archived(settings: Settings, roll: Roll, record: FileRecord, source: Path) -> int:
    """Remove the ``30_done`` copy an earlier run left of a file the catalogue has archived.

    The library copy is read back first. Returns 1 when a copy was removed.
    """
    if not os.path.lexists(source):
        return 0
    target = library_file(settings, record)
    problem = _copy_problem(target, record)
    if problem is not None:
        raise ArchiveError(
            f"Couldn't finish archiving {record.rel_path} of roll {roll.name!r}: the catalogue "
            f"records it as archived at {target}, but that file {problem}. The copy at "
            f"{source} was left in place, and the archive stopped.",
            hint=f"Check the disk that holds {settings.library} (dmesg, zpool status). The "
            f"catalogue expects sha256 {record.sha256}: check {source} with sha256sum, and "
            f"when it matches, it is the copy to restore {target} from. Then run: "
            f"image-roll archive {roll.name}",
        )
    _remove_source(source)
    return 1


def _check_source(
    settings: Settings, roll: Roll, record: FileRecord, source: Path, target: Path
) -> None:
    """Stop the archive unless the ``30_done`` copy is a regular file with its checksum."""
    original = settings.inbox.joinpath(roll.name, *record.rel_path.parts)
    restore = (
        f"The original at {original} is not touched by the archive. Check the disk (dmesg, "
        f"zpool status), check the original with: sha256sum {original} (the catalogue expects "
        f"{record.sha256}), then copy it into place with: cp {original} {source}. Then run: "
        f"image-roll archive {roll.name}"
    )
    try:
        regular = stat.S_ISREG(os.lstat(source).st_mode)
    except FileNotFoundError:
        raise ArchiveError(
            f"Couldn't archive {record.rel_path} of roll {roll.name!r}: {source} is missing, "
            f"and the library holds no copy of it at {target}. The archive stopped.",
            hint=restore,
        ) from None
    if not regular:
        raise ArchiveError(
            f"Couldn't archive {record.rel_path} of roll {roll.name!r}: {source} is not a "
            "regular file, so it is not the copy promote made. Nothing was put in the library "
            "for it, and the archive stopped.",
            hint=restore,
        )
    found = sha256_of(source)
    if found != record.sha256:
        raise ArchiveError(
            f"Couldn't archive {record.rel_path} of roll {roll.name!r}: the copy at {source} "
            f"does not match its checksum in the catalogue (recorded sha256 "
            f"{record.sha256[:12]}…, found {found[:12]}…), so it is damaged. Nothing was put in "
            "the library for it, and the archive stopped.",
            hint=restore,
        )


# --- names ---------------------------------------------------------------------------------


def _targets(
    library: Path,
    folder: PurePosixPath,
    records: Sequence[FileRecord],
    kept: Sequence[FileRecord],
) -> dict[int, _Target]:
    """Where each file of a shot that is not archived yet goes, by file id.

    A file whose content already sits under one of its possible names is found
    there first: that is the copy, whoever put it there. Otherwise a file keeps
    its own name. When that name holds other content for any file of the shot,
    every file still to be placed gets the shot's suffix, so the files of a shot
    go on sharing a stem. The answer depends on the catalogue and on what the
    library holds, and the library only grows, so a rerun gives the same names.
    """
    waiting = [record for record in kept if record.library_path is None]
    settled = [record.library_path for record in kept if record.library_path is not None]
    claimed: set[PurePosixPath] = set(settled)
    tag = records[0].sha256[:SUFFIX_LENGTH]
    names = {record.id: _names(record, tag) for record in waiting}
    seen: dict[tuple[PurePosixPath, int], _Holds] = {}

    def holds(path: PurePosixPath, record: FileRecord) -> _Holds:
        if path in claimed:
            return _Holds.OTHER  # another file of this shot has the name
        if (path, record.id) not in seen:
            seen[path, record.id] = _compare(library.joinpath(*path.parts), record)
        return seen[path, record.id]

    targets: dict[int, _Target] = {}
    for record in waiting:
        for name in names[record.id]:
            if holds(folder / name, record) is _Holds.SAME:
                targets[record.id] = _Target(folder / name, present=True)
                claimed.add(folder / name)
                break
    rest = [record for record in waiting if record.id not in targets]
    # An archived file of the shot that carries a suffix says an earlier run met a collision.
    suffixed = any(
        path.name != record.rel_path.name
        for record, path in ((record, record.library_path) for record in kept)
        if path is not None
    )
    plain: set[PurePosixPath] = set()
    for record in rest:
        path = folder / record.rel_path.name
        suffixed = suffixed or path in plain or holds(path, record) is _Holds.OTHER
        plain.add(path)
    for record in rest:
        own, *others = names[record.id]
        free = next(
            (
                folder / name
                for name in (others if suffixed else [own])
                if holds(folder / name, record) is _Holds.NOTHING
            ),
            None,
        )
        if free is None:
            raise ArchiveError(
                f"Couldn't archive {record.rel_path}: every name the archive can give it in "
                f"{library.joinpath(*folder.parts)} is taken by other content "
                f"({', '.join(names[record.id])}). Nothing was changed for this file.",
                hint="The copy in 30_done is still in place. Something else wrote those names: "
                "only image-roll should write to the library. Move them aside and run the "
                "archive again.",
            )
        claimed.add(free)
        targets[record.id] = _Target(free, present=False)
    return targets


def _names(record: FileRecord, tag: str) -> list[str]:
    """Every name a file can have in its day folder: its own first, then the suffixed ones."""
    name = record.rel_path.name
    return [
        name,
        _with_suffix(name, tag),
        _with_suffix(name, f"{tag}-{record.sha256[:SUFFIX_LENGTH]}"),
        _with_suffix(name, f"{tag}-{record.sha256}"),
    ]


def _with_suffix(name: str, tag: str) -> str:
    """``name`` with ``-tag`` before its first dot: ``A.RAF.xmp`` gives ``A-tag.RAF.xmp``."""
    stem, dot, rest = name.partition(".")
    if not stem:  # a name that starts with a dot has no stem to extend
        return f"{name}-{tag}"
    return f"{stem}-{tag}{dot}{rest}"


def _compare(path: Path, record: FileRecord) -> _Holds:
    """What is at ``path``. The file is read only when its size could be the record's."""
    try:
        status = os.lstat(path)
    except FileNotFoundError:
        return _Holds.NOTHING
    if not stat.S_ISREG(status.st_mode) or status.st_size != record.size:
        return _Holds.OTHER
    return _Holds.SAME if sha256_of(path) == record.sha256 else _Holds.OTHER


def _copy_problem(target: Path, record: FileRecord) -> str | None:
    """Why the file at ``target`` is not a copy of ``record``, or ``None`` when it is one."""
    try:
        status = os.lstat(target)
    except FileNotFoundError:
        return "is missing"
    if not stat.S_ISREG(status.st_mode):
        return "is not a regular file"
    if status.st_size != record.size:
        return f"is {status.st_size} bytes where the catalogue records {record.size}"
    found = sha256_of(target)
    if found != record.sha256:
        return (
            f"does not match its checksum in the catalogue (recorded sha256 "
            f"{record.sha256[:12]}…, found {found[:12]}…)"
        )
    return None


# --- putting one file in place -------------------------------------------------------------


def _place(source: Path, target: Path, record: FileRecord) -> None:
    """Give the checked file at ``source`` the name ``target``, replacing nothing.

    A hard link is tried first: it is atomic and fails when the name is taken.
    ``EXDEV`` says the two are on different file systems, and the file is then
    copied. A file system without hard links gets a rename after a check.
    Raises ``FileExistsError`` when the name is taken.
    """
    try:
        os.link(source, target)
    except OSError as error:
        if error.errno == errno.EXDEV:
            _copy_in(source, target, record)
        elif error.errno in _NO_HARD_LINKS:
            try:
                _rename_free(source, target)
            except OSError as renaming:
                if renaming.errno != errno.EXDEV:
                    raise
                _copy_in(source, target, record)
        else:
            raise


def _copy_in(source: Path, target: Path, record: FileRecord) -> None:
    """Copy across file systems: a work name first, the final name only once it reads back."""
    part = _part(target, record)
    _copy_to_part(source, part)
    found = sha256_of(part)
    if found != record.sha256:
        part.unlink()
        raise ArchiveError(
            f"Couldn't archive {record.rel_path}: its copy at {part} did not read back with "
            f"the catalogue's checksum (recorded sha256 {record.sha256[:12]}…, found "
            f"{found[:12]}…), so the copy was damaged. It was removed, and nothing got the name "
            f"{target}. The archive stopped.",
            hint=f"The copy at {source} is intact: it was checked just before. Check the disk "
            f"that holds {target.parent} (dmesg, zpool status), then run the archive again.",
        )
    try:
        _name_part(part, target)
    except FileExistsError:
        # The name was taken meanwhile. The next run picks another name, and with it
        # another work name, so this copy would be left behind for good.
        part.unlink(missing_ok=True)
        raise


def _copy_to_part(source: Path, part: Path) -> None:
    """Write ``source``'s bytes, times and mode to the work name and flush them to disk.

    A work name an earlier run left is removed first and never opened: it can be
    a second name of a file that is already in the library.
    """
    part.unlink(missing_ok=True)
    with source.open("rb") as reader, part.open("xb") as writer:
        shutil.copyfileobj(reader, writer, _CHUNK)
        writer.flush()
        shutil.copystat(source, part)
        os.fsync(writer.fileno())


def _name_part(part: Path, target: Path) -> None:
    """Give a verified work copy its final name, replacing nothing, then drop the work name."""
    try:
        os.link(part, target)
    except OSError as error:
        if error.errno not in _NO_HARD_LINKS:
            raise
        _rename_free(part, target)
        return
    _sync_folder(target.parent)
    part.unlink()


def _rename_free(source: Path, target: Path) -> None:
    """Rename onto a name that is free. The check and the rename are two steps (§13.5)."""
    if os.path.lexists(target):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target))
    source.rename(target)


def _part(target: Path, record: FileRecord) -> Path:
    """The work name of a copy on its way to ``target``. The same on every run."""
    return target.with_name(f".{target.name}.{record.sha256[:16]}{_PART_ENDING}")


def _remove_source(source: Path) -> None:
    """Remove the ``30_done`` copy. The caller has checked the library copy first."""
    source.unlink(missing_ok=True)


def _make_folder(library: Path, folder: PurePosixPath) -> None:
    """Create ``library/<folder>`` level by level and flush the parent of each new level."""
    current = library
    if not current.is_dir():
        current.mkdir(parents=True, exist_ok=True)
        _sync_folder(current.parent)
    for part in folder.parts:
        current = current / part
        try:
            current.mkdir()
        except FileExistsError:
            continue  # there already. Something that is not a folder fails the next step
        _sync_folder(current.parent)


def _sync_folder(folder: Path) -> None:
    """Flush a folder's entries to disk, so a new name survives a power cut.

    A file system that cannot flush a folder at all is tolerated. Any other
    failure stops the archive, before the source is removed.
    """
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    except OSError as error:
        if error.errno not in _NO_FOLDER_FLUSH:
            raise
    finally:
        os.close(descriptor)


def _tidy_done(done: Path, records: Sequence[FileRecord]) -> tuple[bool, tuple[str, ...], int]:
    """Remove the markers, promote's star sidecars and the empty folders of ``30_done/<roll>/``.

    Returns whether the folder is gone, what it still holds and how many sidecars went.
    Nothing but a marker file, a sidecar that holds exactly the bytes promote writes
    beside one of ``records`` (ADR-0022) and an empty folder is removed.
    """
    if not done.is_dir():
        return not os.path.lexists(done), (), 0
    for name in MARKERS:
        marker = done / name
        if marker.is_file():
            marker.unlink()
    sidecars = generated_sidecars(done, records)
    for sidecar in sidecars:
        done.joinpath(*sidecar.parts).unlink()
    for current, _, _ in os.walk(done, topdown=False):
        try:
            Path(current).rmdir()
        except OSError as error:
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
    if not done.exists():
        _sync_folder(done.parent)
        return True, (), len(sidecars)
    left = sorted(
        path.relative_to(done).as_posix() for path in done.rglob("*") if not path.is_dir()
    )
    return False, tuple(left), len(sidecars)


@contextlib.contextmanager
def library_lock(settings: Settings) -> Iterator[None]:
    """Hold the one archive lock, waiting for an archive or a close that already runs.

    The close holds it too (``image_roll.upload.close``): it reads the library
    back and must not run beside an archive or a second close.

    An exclusive ``flock`` on a file beside the catalogue. The kernel drops it
    when its process ends. The file stays: removing it would let two waiters
    each lock a different file.
    """
    descriptor = os.open(settings.archive_lock, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def _where_it_is(source: Path, target: Path) -> str:
    """Which copy of a file exists right now, as a sentence for a hint."""
    if os.path.lexists(source):
        return f"The copy at {source} is still in place."
    return f"The file is at {target}, and its copy in 30_done is gone."


def _some(names: Sequence[str]) -> str:
    shown = ", ".join(names[:_NAMES_SHOWN])
    more = len(names) - _NAMES_SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
