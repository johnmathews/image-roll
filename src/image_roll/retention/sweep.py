"""The retention sweep: delete the set-aside files whose 14 days are up, and retire finished rolls.

This is the only code in image-roll that deletes a photo for good (ADR-0010).
The rules above every other:

* The catalogue alone says which files may go. ``Catalogue.deletable_files`` is
  asked once, with one time, and its answer is the only list of candidates. The
  sweep never reads ``_rejected/`` to decide what to delete.
* A candidate is deleted only when it is found at ``_rejected/<roll>/<path>``
  through real folders (no link anywhere below ``_rejected/``), is a regular
  file, and has the size and the SHA-256 the catalogue holds. Anything else is
  left exactly as it was and reported.
* A file the catalogue does not list is never deleted, and no folder is removed
  unless it is empty.

One run does three things in order: it closes every roll that is ready to be
closed, it deletes what is due, and it retires every roll that has nothing left
to do, with its cached previews and renders. A failure on one roll or one file is
reported and the run goes on.
``docs/promote-upload.md`` section 15 has the steps and what a crash after each leaves.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import stat
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath

from image_roll.catalogue.models import (
    CLOSABLE_ROLL_STATES,
    REJECT_RETENTION,
    DeletableFile,
    Roll,
    RollState,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.run import still_set_aside
from image_roll.preview_cache import drop_roll, what_was_left
from image_roll.readback import drop_cache
from image_roll.upload.archive import library_lock
from image_roll.upload.close import CloseResult, close_roll, set_aside_file, set_aside_folder

#: Who the event log names for every deletion and every retirement the sweep records.
ACTOR = "sweep"

_CHUNK = 1024 * 1024
_NAMES_SHOWN = 5
#: What ``rmdir`` answers for a folder that still holds something.
_NOT_EMPTY: frozenset[int] = frozenset({errno.ENOTEMPTY, errno.EEXIST})


class SweepError(ImageRollError):
    """The sweep could not start its deletions. Nothing was deleted or recorded."""


#: What to do when a folder under ``_rejected/`` cannot be read.
_CHECK_MOUNT = (
    "Check that the photos dataset is mounted and readable (a stale NFS handle means the "
    "share must be mounted again), then run the sweep again: image-roll sweep."
)


class Outcome(StrEnum):
    """What the sweep did with one file the catalogue said may be deleted."""

    #: Checked and removed from disk (in a dry run: checked, and a real run removes it).
    DELETED = "deleted"
    #: Not on disk any more. Recorded as deleted, since nothing is left to delete.
    MISSING = "missing"
    #: Left exactly as it was found. ``SweptFile.reason`` says why.
    LEFT = "left"


@dataclass(frozen=True, slots=True)
class SweptFile:
    """One file ``Catalogue.deletable_files`` returned, and what became of it."""

    roll: str
    rel_path: PurePosixPath
    #: The size the catalogue holds, in bytes.
    size: int
    outcome: Outcome
    #: Why the file was left, as a sentence. Empty for the other outcomes.
    reason: str = ""

    @property
    def name(self) -> str:
        """``<roll>/<path in the roll>``: the file's path under ``_rejected/``."""
        return f"{self.roll}/{self.rel_path}"


@dataclass(frozen=True, slots=True)
class Waiting:
    """A closed roll's set-aside files that are kept because their 14 days are not up."""

    roll: str
    files: int
    #: The first moment they may be deleted. Time zone aware, UTC.
    due: datetime


@dataclass(frozen=True, slots=True)
class Strays:
    """A folder in ``_rejected/`` that holds entries the catalogue does not list there."""

    folder: Path
    #: Paths inside the folder, in order. Empty when the folder itself is the stray.
    names: tuple[str, ...]
    #: The new roll these photos belong to, when its ``image-roll bring-back`` stopped before
    #: it moved the folder. They are the only copies.
    coming_back: str | None = None


@dataclass(frozen=True, slots=True)
class Failure:
    """A roll the sweep could not close or retire, with the error a person reads."""

    roll: str
    error: str


@dataclass(frozen=True, slots=True)
class SweepResult:
    """Everything one run of the sweep did, or in a dry run would do."""

    dry_run: bool
    #: The one time the catalogue was asked about and told. Time zone aware, UTC.
    now: datetime
    #: ``Settings.rejected``: the folder that holds the set-aside files.
    rejected: Path
    #: The rolls that were ready to be closed when the run started, oldest first.
    closable: tuple[str, ...] = ()
    #: The rolls this run closed. Empty in a dry run.
    closed: tuple[CloseResult, ...] = ()
    close_failed: tuple[Failure, ...] = ()
    #: Every file the catalogue said may be deleted, in the catalogue's order.
    files: tuple[SweptFile, ...] = ()
    waiting: tuple[Waiting, ...] = ()
    #: The roll folders under ``_rejected/`` this run removed because they were empty.
    folders_removed: tuple[Path, ...] = ()
    strays: tuple[Strays, ...] = ()
    #: The rolls this run retired (in a dry run: would retire), oldest first.
    retired: tuple[str, ...] = ()
    retire_failed: tuple[Failure, ...] = ()
    #: The rolls with files due whose folder ``_rejected/<roll>/`` does not exist. Their
    #: files are in ``left`` and nothing was recorded for them.
    folders_missing: tuple[str, ...] = ()
    #: Other things that went wrong, as sentences: a folder that could not be read or tidied.
    problems: tuple[str, ...] = ()

    @property
    def deleted(self) -> tuple[SweptFile, ...]:
        return tuple(each for each in self.files if each.outcome is Outcome.DELETED)

    @property
    def missing(self) -> tuple[SweptFile, ...]:
        return tuple(each for each in self.files if each.outcome is Outcome.MISSING)

    @property
    def left(self) -> tuple[SweptFile, ...]:
        return tuple(each for each in self.files if each.outcome is Outcome.LEFT)

    @property
    def left_in_place(self) -> tuple[SweptFile, ...]:
        """The files that were found, or could have been, and were left: ``left`` without
        the files of the rolls in ``folders_missing``, which were not looked for."""
        return tuple(each for each in self.left if each.roll not in self.folders_missing)

    @property
    def bytes_deleted(self) -> int:
        """The bytes removed from disk. A file that was already gone counts nothing."""
        return sum(each.size for each in self.deleted)

    @property
    def ok(self) -> bool:
        """False when anything that should have gone, closed or retired did not."""
        return not (self.left or self.close_failed or self.retire_failed or self.problems)

    @property
    def worth_telling(self) -> bool:
        """Whether a person should hear of this run: it deleted something or it failed."""
        return bool(self.deleted or self.missing) or not self.ok


def sweep(
    catalogue: Catalogue,
    settings: Settings,
    *,
    dry_run: bool = False,
    clock: Callable[[], datetime] | None = None,
) -> SweepResult:
    """Run the retention sweep once and return what it did.

    A dry run makes the same selection and the same checks on every file, reads
    every byte a real run reads, and changes nothing: no roll is closed, no file
    is removed, no folder is tidied, nothing is written to the catalogue and no
    lock file is made.

    Raises :class:`~image_roll.catalogue.store.ClockBehindError`, before anything
    is changed, when the clock reads earlier than the newest time in the
    catalogue, and :class:`SweepError` when files are due and ``_rejected/`` is
    not there. A failure on one roll or one file is in the result, never raised.
    """
    read_clock = _now if clock is None else clock
    catalogue.check_clock(read_clock(), "run the retention sweep")

    closable = _closable(catalogue)
    closed: list[CloseResult] = []
    close_failed: list[Failure] = []
    if not dry_run:
        for roll in closable:
            try:
                closed.append(close_roll(catalogue, settings, roll.name))
            except ImageRollError as error:
                close_failed.append(Failure(roll.name, str(error)))

    with contextlib.ExitStack() as held:
        if not dry_run:
            # No archive, close or second sweep runs beside the deletions.
            held.enter_context(library_lock(settings))
        now = read_clock()
        # The single source of truth, asked once. Nothing below adds a candidate.
        due = catalogue.deletable_files(now)
        if due and not _is_folder(settings.rejected):
            raise SweepError(
                f"Couldn't run the retention sweep: {_count(len(due), 'file')} may be "
                f"deleted, and the folder that holds set-aside files, {settings.rejected}, "
                "does not exist. Nothing was deleted and nothing was recorded.",
                hint="Check that the photos dataset is mounted, then run the sweep again: "
                "image-roll sweep. A file that is missing while its roll's folder is there "
                "is recorded as deleted, so the sweep does not guess when the folder is gone.",
            )
        # A roll with files due and no folder of its own: nothing says the files are gone
        # rather than out of sight, so nothing is recorded for them (see _folder_absent).
        absent = sorted(
            roll for roll in {each.roll for each in due} if _folder_absent(settings, roll)
        )
        files: list[SweptFile] = []
        gone: set[int] = set()
        for each in due:
            if each.roll in absent:
                files.append(
                    SweptFile(
                        each.roll,
                        each.rel_path,
                        each.size,
                        Outcome.LEFT,
                        f"The roll's folder {set_aside_folder(settings, each.roll)} does not "
                        "exist, so the file was not looked for and nothing was recorded.",
                    )
                )
                continue
            swept = _sweep_file(catalogue, settings, each, now, dry_run=dry_run)
            files.append(swept)
            if swept.outcome is not Outcome.LEFT:
                gone.add(each.file_id)

        problems: list[str] = []
        removed: list[Path] = []
        if not dry_run:
            for roll in catalogue.list_rolls():
                if roll.state is RollState.CLOSED:
                    # The roll's own folder stays while a file of the roll is still set
                    # aside: its presence is what lets a missing file be recorded as gone.
                    waiting_here = any(
                        record.stage is Stage.SET_ASIDE
                        for record in catalogue.list_files(roll_id=roll.id)
                    )
                    _tidy(
                        set_aside_folder(settings, roll.name),
                        removed,
                        problems,
                        keep_top=waiting_here,
                    )
        strays = _strays(catalogue, settings, problems)
        waiting = _waiting(catalogue, {each.file_id for each in due})

        retired: list[str] = []
        retire_failed: list[Failure] = []
        if dry_run:
            retired = _would_retire(catalogue, closable, gone)
        else:
            for roll in catalogue.retirable_rolls():
                try:
                    catalogue.retire_roll(roll.id, actor=ACTOR)
                except ImageRollError as error:
                    retire_failed.append(Failure(roll.name, str(error)))
                else:
                    retired.append(roll.name)
                    # Nothing reads a retired roll's previews and renders again, and nothing
                    # later would remove them: a render is about 200 MB.
                    left = what_was_left(drop_roll(settings, roll.name), roll.name)
                    if left is not None:
                        problems.append(left)

    return SweepResult(
        dry_run=dry_run,
        now=now,
        rejected=settings.rejected,
        closable=tuple(roll.name for roll in closable),
        closed=tuple(closed),
        close_failed=tuple(close_failed),
        files=tuple(files),
        waiting=tuple(waiting),
        folders_removed=tuple(removed),
        strays=tuple(strays),
        retired=tuple(retired),
        retire_failed=tuple(retire_failed),
        folders_missing=tuple(absent),
        problems=tuple(problems),
    )


# --- which rolls ---------------------------------------------------------------------------


def _closable(catalogue: Catalogue) -> list[Roll]:
    """The rolls that are ready to be closed, oldest first.

    A roll whose upload is recorded, or that had nothing kept, and whose every
    file is ``archived`` or ``rejected``. A roll with a file still at
    ``uploaded`` is waiting for its archive, which is the upload's work.
    """
    ready: list[Roll] = []
    for roll in reversed(catalogue.list_rolls()):
        if roll.state not in CLOSABLE_ROLL_STATES:
            continue
        stages = {record.stage for record in catalogue.list_files(roll_id=roll.id)}
        if stages <= {Stage.ARCHIVED, Stage.REJECTED}:
            ready.append(roll)
    return ready


def _waiting(catalogue: Catalogue, due: set[int]) -> list[Waiting]:
    """The set-aside files the catalogue did not hand over: their 14 days are not up."""
    waiting: list[Waiting] = []
    for roll in reversed(catalogue.list_rolls()):
        if roll.state is not RollState.CLOSED:
            continue
        times = [
            record.set_aside_at
            for record in catalogue.list_files(roll_id=roll.id)
            if record.stage is Stage.SET_ASIDE
            and record.id not in due
            and record.set_aside_at is not None
        ]
        if times:
            waiting.append(Waiting(roll.name, len(times), min(times) + REJECT_RETENTION))
    return waiting


def _would_retire(catalogue: Catalogue, closable: Sequence[Roll], gone: set[int]) -> list[str]:
    """The rolls a real run would retire: what a dry run reports without changing anything.

    A closed roll whose every file is archived, deleted, or about to be recorded
    as deleted by this run. And a roll this run would close with nothing to set
    aside: every file of it is archived, so it retires in the same run.
    """
    names: list[str] = []
    about_to_close = {roll.id for roll in closable}
    for roll in reversed(catalogue.list_rolls()):
        records = catalogue.list_files(roll_id=roll.id)
        if roll.state is RollState.CLOSED:
            finished = all(
                record.stage in (Stage.ARCHIVED, Stage.DELETED) or record.id in gone
                for record in records
            )
        else:
            finished = roll.id in about_to_close and all(
                record.stage is Stage.ARCHIVED for record in records
            )
        if finished:
            names.append(roll.name)
    return names


# --- one file ------------------------------------------------------------------------------


def _sweep_file(
    catalogue: Catalogue, settings: Settings, due: DeletableFile, now: datetime, *, dry_run: bool
) -> SweptFile:
    """Check one candidate, remove it and tell the catalogue. Never raises for one file.

    The order is: find the file through real folders, check that it is a regular
    file with the catalogue's size and SHA-256, remove it, flush its folder, and
    only then record the deletion. A file that is not there is recorded as
    deleted. A dry run stops after the checks.
    """

    def result(outcome: Outcome, reason: str = "") -> SweptFile:
        return SweptFile(due.roll, due.rel_path, due.size, outcome, reason)

    try:
        outcome = _remove(settings, due, dry_run=dry_run)
    except _Refused as refused:
        return result(Outcome.LEFT, str(refused))
    except OSError as error:
        return result(
            Outcome.LEFT,
            f"It could not be checked or removed ({error.strerror or error}). It was left "
            f"as it was. Check that this user may read and write {settings.rejected}.",
        )
    if dry_run:
        return result(outcome)
    try:
        catalogue.mark_deleted(due.file_id, now=now, actor=ACTOR)
    except ImageRollError as error:
        was = "It was removed from disk" if outcome is Outcome.DELETED else "It is not on disk"
        return result(
            Outcome.LEFT,
            f"{was}, and the catalogue could not record the deletion: {error.message} The "
            "next sweep finds the file gone and records it.",
        )
    return result(outcome)


class _Refused(Exception):
    """A candidate that is not what the catalogue describes. It is left as it was."""


def _remove(settings: Settings, due: DeletableFile, *, dry_run: bool) -> Outcome:
    """Remove the file at ``_rejected/<roll>/<rel_path>`` when it is what the catalogue says.

    Every step below ``_rejected/`` is taken through a folder that is already
    open, by name, without following a link. So the file that is checked is the
    file that is removed, and it is inside the roll's folder whatever stands at
    those names a moment later.
    """
    parts = (due.roll, *due.rel_path.parts)
    path = set_aside_file(settings, due.roll, due.rel_path)
    if due.rel_path.is_absolute() or len(parts) < 2 or any(_unsafe(part) for part in parts):
        raise _Refused(
            f"The catalogue's path for it ('{due.rel_path}' in roll {due.roll!r}) does not "
            f"stay inside {set_aside_folder(settings, due.roll)}, so nothing was looked for "
            "and nothing was removed. This is a fault in the catalogue's rows: tell the "
            "developer."
        )
    with contextlib.ExitStack() as opened:
        folder = os.open(settings.rejected, os.O_RDONLY | os.O_DIRECTORY)
        opened.callback(os.close, folder)
        at = settings.rejected
        for part in parts[:-1]:
            at = at / part
            status = _lstat(part, folder)
            if status is None:
                return Outcome.MISSING
            if stat.S_ISLNK(status.st_mode):
                raise _Refused(
                    f"A symbolic link stands in place of the folder {at}, so the file is not "
                    "inside the roll's own folder. Nothing was removed. Look at where the "
                    "link leads, then remove the link by hand."
                )
            if not stat.S_ISDIR(status.st_mode):
                raise _Refused(f"{at} is not a folder, so the file is not there as catalogued.")
            folder = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            opened.callback(os.close, folder)
            if not _same(status, os.fstat(folder)):
                raise _Refused(f"{at} changed while it was being checked. Nothing was removed.")

        name = parts[-1]
        status = _lstat(name, folder)
        if status is None:
            return Outcome.MISSING
        if stat.S_ISLNK(status.st_mode):
            raise _Refused(
                f"A symbolic link stands in its place at {path}. The sweep deletes a file, "
                "never a link or what a link leads to. Look at where the link leads, then "
                "remove the link by hand."
            )
        if not stat.S_ISREG(status.st_mode):
            raise _Refused(f"{path} is not a regular file. It was left as it was.")
        if status.st_size != due.size:
            raise _Refused(
                f"It is {status.st_size} bytes on disk and the catalogue holds {due.size} "
                "bytes, so it is not the file that was set aside. It was left as it was."
            )
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder)
        with os.fdopen(descriptor, "rb") as handle:
            read = os.fstat(handle.fileno())
            if not stat.S_ISREG(read.st_mode) or not _same(status, read):
                raise _Refused(f"{path} changed while it was being checked. It was left.")
            drop_cache(handle.fileno())
            digest = hashlib.sha256()
            while chunk := handle.read(_CHUNK):
                digest.update(chunk)
        if digest.hexdigest() != due.sha256:
            raise _Refused(
                f"Its checksum (sha256 {digest.hexdigest()[:12]}…) differs from the "
                f"catalogue's ({due.sha256[:12]}…), so it is not the file that was set "
                "aside. It was left as it was."
            )
        if dry_run:
            return Outcome.DELETED
        last = _lstat(name, folder)
        if last is None or not _same(status, last):
            raise _Refused(f"{path} changed while it was being checked. It was left.")
        try:
            os.unlink(name, dir_fd=folder)
        except OSError as error:
            raise _Refused(
                f"It could not be removed ({error.strerror or error}). It was left as it "
                f"was. Check that this user may write to {path.parent}."
            ) from error
        # So the removal survives a power cut before the catalogue is told. A file system
        # that cannot flush a folder loses nothing here: the next run finds the file gone.
        with contextlib.suppress(OSError):
            os.fsync(folder)
    return Outcome.DELETED


def _unsafe(part: str) -> bool:
    return part in ("", ".", "..") or "/" in part or "\x00" in part


def _lstat(name: str, folder: int) -> os.stat_result | None:
    """The entry ``name`` in the open folder, links not followed. ``None`` when absent."""
    try:
        return os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _same(one: os.stat_result, other: os.stat_result) -> bool:
    return (one.st_dev, one.st_ino) == (other.st_dev, other.st_ino)


# --- folders -------------------------------------------------------------------------------


def _folder_absent(settings: Settings, roll: str) -> bool:
    """Whether nothing at all stands at ``_rejected/<roll>``.

    The sweep removes a roll's folder only once no file of the roll is set aside
    any more (``_tidy``), so a roll with files due always has its folder unless
    the dataset is not the one mounted, or a person removed the folder. The
    sweep cannot tell those two apart, and the first must never be recorded as
    "the files are gone". So it records nothing and asks: a person who puts the
    empty folder back has said the files are gone.

    An entry that cannot be read, such as a stale NFS handle, is not an absent one:
    it raises :class:`SweepError` before anything is deleted or recorded.
    """
    folder = set_aside_folder(settings, roll)
    try:
        os.lstat(folder)
    except FileNotFoundError:
        return True
    except OSError as error:
        raise _unreadable(folder, error) from error
    return False


def _is_folder(path: Path) -> bool:
    """Whether a folder stands at ``path``. Raises :class:`SweepError` when it cannot be read."""
    try:
        return stat.S_ISDIR(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        raise _unreadable(path, error) from error


def _unreadable(path: Path, error: OSError) -> SweepError:
    return SweepError(
        f"Couldn't run the retention sweep: {path} could not be read "
        f"({error.strerror or error}). Nothing was deleted and nothing was recorded.",
        hint=_CHECK_MOUNT,
    )


def _tidy(folder: Path, removed: list[Path], problems: list[str], *, keep_top: bool) -> None:
    """Remove the empty folders under a closed roll's set-aside folder, the folder last.

    Only ``rmdir`` is used, which removes nothing but an empty folder. A folder
    that still holds anything stays. A link is never followed and never removed.
    With ``keep_top`` the roll's own folder stays even when it is empty.
    """
    try:
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            return
    except FileNotFoundError:
        return
    except OSError as error:
        problems.append(
            f"The folder {folder} could not be read ({error.strerror or error}), so it was "
            f"not tidied. {_CHECK_MOUNT}"
        )
        return
    for current, _, _ in os.walk(folder, topdown=False):
        if keep_top and Path(current) == folder:
            continue
        try:
            Path(current).rmdir()
        except OSError as error:
            if error.errno in _NOT_EMPTY:
                continue
            problems.append(
                f"The empty folder {current} could not be removed "
                f"({error.strerror or error}). Check that this user may write to its parent, "
                "or remove it by hand."
            )
        else:
            if Path(current) == folder:
                removed.append(folder)


def _strays(catalogue: Catalogue, settings: Settings, problems: list[str]) -> list[Strays]:
    """What ``_rejected/`` holds that the catalogue does not list there. Reported, never deleted.

    For a live roll's folder: everything but the roll's own rejected and
    set-aside files. For any other entry: everything, because no roll in the
    catalogue has files there (a retired roll's folder that could not be
    emptied, or something a person put there). When ``_rejected/`` cannot be
    read, a line goes to ``problems`` and no stray is reported.
    """
    try:
        return _find_strays(catalogue, settings)
    except OSError as error:
        problems.append(
            f"{settings.rejected} could not be read ({error.strerror or error}), so it was "
            f"not searched for files the catalogue does not list. {_CHECK_MOUNT}"
        )
        return []


def _find_strays(catalogue: Catalogue, settings: Settings) -> list[Strays]:
    if not settings.rejected.is_dir():
        return []
    listed: dict[str, set[str]] = {}
    coming_back: dict[Path, str] = {}
    for roll in catalogue.list_rolls():
        waiting = still_set_aside(settings, catalogue, roll)
        if waiting is not None:
            coming_back[waiting] = roll.name
        if roll.state in (*CLOSABLE_ROLL_STATES, RollState.CLOSED):
            listed[roll.name] = {
                str(record.rel_path)
                for record in catalogue.list_files(roll_id=roll.id)
                if record.stage in (Stage.REJECTED, Stage.SET_ASIDE)
            }
    found: list[Strays] = []
    for entry in sorted(settings.rejected.iterdir()):
        if entry.is_symlink() or not entry.is_dir():
            found.append(Strays(entry, ()))
            continue
        if entry in coming_back:
            found.append(Strays(entry, (), coming_back[entry]))
            continue
        names = sorted(set(_entries(entry)) - listed.get(entry.name, set()))
        if names or entry.name not in listed:
            found.append(Strays(entry, tuple(names)))
    return found


def _entries(folder: Path) -> Iterator[str]:
    """Every entry under ``folder`` that is not a real folder, as a path inside it."""
    for current, folders, names in os.walk(folder):
        links = [name for name in folders if Path(current, name).is_symlink()]
        for name in (*names, *links):
            yield Path(current, name).relative_to(folder).as_posix()


# --- words ---------------------------------------------------------------------------------


def summary(result: SweepResult) -> str:
    """One line that says what the run did, short enough for a notification."""
    will = "would have " if result.dry_run else ""
    parts: list[str] = []
    if result.deleted:
        rolls = len({each.roll for each in result.deleted})
        parts.append(
            f"{will}deleted {_count(len(result.deleted), 'file')} "
            f"({_size(result.bytes_deleted)}) from {_count(rolls, 'roll')}"
        )
    else:
        parts.append(f"{will}deleted nothing")
    if result.missing:
        count = len(result.missing)
        parts.append(
            f"{_count(count, 'file')} {'was' if count == 1 else 'were'} already gone from "
            f"disk and {'would be' if result.dry_run else 'recorded as'} deleted"
        )
    closed = len(result.closable) if result.dry_run else len(result.closed)
    if closed:
        parts.append(f"{will}closed {_count(closed, 'roll')}")
    if result.retired:
        parts.append(f"{will}retired {_count(len(result.retired), 'roll')}")
    text = f"image-roll sweep{' (dry run)' if result.dry_run else ''}: {', '.join(parts)}."
    wrong: list[str] = []
    if result.left_in_place:
        count = len(result.left_in_place)
        wrong.append(
            f"{_count(count, 'file')} that {'was' if count == 1 else 'were'} due "
            f"{'was' if count == 1 else 'were'} left in place"
        )
    if result.folders_missing:
        count = len(result.folders_missing)
        wrong.append(
            f"{_count(count, 'roll')} {'has' if count == 1 else 'have'} no folder in "
            "_rejected/ (is the dataset mounted?)"
        )
    if result.close_failed:
        count = len(result.close_failed)
        wrong.append(f"{_count(count, 'roll')} could not be closed")
    if result.retire_failed:
        count = len(result.retire_failed)
        wrong.append(f"{_count(count, 'roll')} could not be retired")
    if result.problems:
        wrong.append(f"{_count(len(result.problems), 'folder')} could not be read or tidied")
    if wrong:
        text += (
            f" Needs a look: {', '.join(wrong)}. The command's output says why: "
            "journalctl -u image-roll-sweep -e"
        )
    return text


def report(result: SweepResult) -> list[str]:
    """The lines a person reads after a run: what was closed, deleted, kept and retired.

    The lines that name a file start with two spaces and are the same in a dry
    run and in the real run that follows it.
    """
    dry = result.dry_run
    lines = [
        f"Dry run of the retention sweep at {_shown(result.now)}: nothing is changed."
        if dry
        else f"Retention sweep at {_shown(result.now)}."
    ]
    if dry:
        lines.extend(f"Would close roll {name}." for name in result.closable)
    for closed in result.closed:
        lines.append(closed.message)
        lines.extend(f"Warning: {warning}" for warning in closed.warnings)
    lines.extend(f"Could not close roll {each.roll}: {each.error}" for each in result.close_failed)

    gone = [each for each in result.files if each.outcome is not Outcome.LEFT]
    if gone:
        lines.append(
            f"{'Would delete' if dry else 'Deleted'} from _rejected/, "
            f"{REJECT_RETENTION.days} days or more after the set-aside:"
        )
        for each in gone:
            note = _size(each.size) if each.outcome is Outcome.DELETED else "already gone from disk"
            lines.append(f"  {each.name}  ({note})")
        for roll in dict.fromkeys(each.roll for each in gone):
            of_roll = [each for each in gone if each.roll == roll]
            removed = [each for each in of_roll if each.outcome is Outcome.DELETED]
            absent = len(of_roll) - len(removed)
            lines.append(
                f"Roll {roll}: {_count(len(removed), 'file')} "
                f"({_size(sum(each.size for each in removed))}) "
                f"{'would be deleted' if dry else 'deleted'}"
                + (f", {absent} already gone from disk" if absent else "")
                + "."
            )
    else:
        lines.append("No file is due for deletion." if dry else "No file was due for deletion.")

    if result.left_in_place:
        lines.append("Left in place, although the 14 days are up:")
        lines.extend(f"  {each.name}: {each.reason}" for each in result.left_in_place)
    for roll in result.folders_missing:
        count = sum(each.roll == roll for each in result.left)
        folder = result.rejected / roll
        lines.append(
            f"Roll {roll}: {_count(count, 'file')} {'is' if count == 1 else 'are'} due, and "
            f"the roll's folder {folder} does not exist. Nothing was recorded for "
            f"{'it' if count == 1 else 'them'}: the sweep cannot tell files that are gone "
            "from a dataset that is out of sight. The photos dataset may not be mounted: "
            "check that first. If it is mounted and the folder was removed by hand, put the "
            f"empty folder back and run the sweep again, which then records the files as "
            f"gone: mkdir {folder} && image-roll sweep"
        )
    lines.extend(
        f"Kept: {_count(each.files, 'set-aside file')} of roll {each.roll}, not due until "
        f"{_shown(each.due)}."
        for each in result.waiting
    )
    for stray in result.strays:
        if stray.coming_back is not None:
            lines.append(
                f"Not deleted: {stray.folder} holds the only copies of roll {stray.coming_back}, "
                "which was being brought back. Leave them there. To finish it, run: "
                f"image-roll bring-back {stray.folder.name}"
            )
        elif stray.names:
            count = len(stray.names)
            lines.append(
                f"Not deleted: {stray.folder} holds {_count(count, 'entry', 'entries')} the "
                f"catalogue does not list ({_some(stray.names)}). The sweep never deletes "
                f"{'it' if count == 1 else 'them'}. Look, then move or remove "
                f"{'it' if count == 1 else 'them'} by hand."
            )
        else:
            lines.append(
                f"Not deleted: {stray.folder} belongs to no roll in the catalogue. The sweep "
                "never deletes it. Look, then move or remove it by hand."
            )
    lines.extend(f"Removed the empty folder {folder}." for folder in result.folders_removed)
    lines.extend(result.problems)
    lines.extend(
        f"{'Would retire' if dry else 'Retired'} roll {name}: it has left the catalogue's "
        "live tables, and its record says what became of each file."
        for name in result.retired
    )
    lines.extend(
        f"Could not retire roll {each.roll}: {each.error}" for each in result.retire_failed
    )
    lines.append(summary(result))
    return lines


def _now() -> datetime:
    return datetime.now(UTC)


def _shown(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%d %H:%M:%S} UTC"


def _size(count: int) -> str:
    """A byte count for a person: ``812 bytes``, ``81.3 kB``, ``1.2 GB``."""
    if count < 1000:
        return f"{count} bytes"
    value = float(count)
    for unit in ("kB", "MB", "GB"):
        value /= 1000
        if value < 1000:
            return f"{value:.1f} {unit}"
    return f"{value / 1000:.1f} TB"


def _some(names: Sequence[str]) -> str:
    shown = ", ".join(names[:_NAMES_SHOWN])
    more = len(names) - _NAMES_SHOWN
    return f"{shown} and {more} more" if more > 0 else shown


def _count(number: int, noun: str, plural: str | None = None) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {plural or noun + 's'}"
