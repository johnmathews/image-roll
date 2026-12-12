"""Upload: hand an approved roll to immich-go, record it, and archive its kept files.

A roll counts as uploaded only when immich-go exits 0 and its log holds no
error entry (ADR-0006). ``READY`` is renamed to ``UPLOADING`` before immich-go
starts, so the systemd path unit that watches for ``READY`` cannot start a
second run. A failed attempt leaves ``FAILED`` with the reason, and no failed
attempt leaves ``READY`` behind. A clean run leaves ``UPLOADED``, written
before the folder moves to ``30_done``: it is the only thing that lets a later
run record an upload without running immich-go again.

Once the catalogue records the upload, the roll's kept files move on from
``30_done`` to ``library/YYYY/MM/DD`` (``image_roll.upload.archive``). A roll
that is uploaded and not yet archived is finished by the next call.

The command line, the ``IMMICH_GO_UPLOAD_API_KEY`` variable and the JSON log
format come from immich-go v0.32.0's documentation and source. No real
immich-go has run against this code: ``docs/promote-upload.md`` lists what is
unverified.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePath
from typing import TypedDict

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Roll, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_IMMICH_API_KEY, ENV_IMMICH_GO, ENV_IMMICH_SERVER, Settings
from image_roll.errors import ImageRollError
from image_roll.upload.archive import ArchiveError, ArchiveResult, ArchiveStatus, archive_roll
from image_roll.upload.close import CloseError, CloseResult, CloseStatus, close_roll

#: Who the event log names for every change upload makes.
ACTOR = "upload"

#: Marker files in a roll folder. The promote package names them too, because the two
#: packages do not import each other.
READY_MARKER = "READY"
UPLOADING_MARKER = "UPLOADING"
FAILED_MARKER = "FAILED"
#: Written only when immich-go has exited 0 with a clean log, before the folder moves to
#: ``30_done``, and removed once the catalogue records the upload.
UPLOADED_MARKER = "UPLOADED"
#: Every marker, in the order that decides which one counts when a folder holds several.
#: ``UPLOADED`` says the upload is done, so it comes first. ``READY`` beside ``FAILED`` or
#: ``UPLOADING`` is a person asking for another upload, so it comes before them.
MARKERS: tuple[str, ...] = (UPLOADED_MARKER, READY_MARKER, FAILED_MARKER, UPLOADING_MARKER)

#: immich-go's logs go to this folder in the outbox, outside every roll folder:
#: immich-go scans the roll folder it is given.
LOG_FOLDER = ".logs"

#: The variable immich-go v0.32.0 reads in place of ``--api-key``. An environment is
#: private to its user. A command line is visible to everyone on the host.
API_KEY_VARIABLE = "IMMICH_GO_UPLOAD_API_KEY"

#: How much of immich-go's stderr is kept in memory, and how much of that is shown.
STDERR_LINES_KEPT = 200
STDERR_LINES_SHOWN = 20
#: How many of the log's error entries are quoted in a failure.
ERRORS_QUOTED = 5

#: The ``msg`` of a log entry that says immich-go v0.32.0 left a file out of the upload.
#: They are the names of its file events (``internal/fileevent/fileevents.go``) that are
#: logged at ``WARN``: a file type it does not know, a banned name, a filtered-out file, a
#: second copy of a file in the same folder. Each entry names the file in ``file``.
NOT_ACCEPTED_MESSAGES: frozenset[str] = frozenset(
    {
        "not handled",
        "discovered unknown file",
        "discovered banned file",
        "discovered unsupported file",
        "discarded banned",
        "discarded unsupported",
        "discarded filtered",
        "discarded local duplicate",
        "discarded not selected",
    }
)

_REDACTED = "***"
#: How an ``UPLOADED`` file starts the line that names the log of the clean run.
_LOG_LINE = "immich-go log: "


#: The roll states upload has nothing to send for, each with how the catalogue records it.
_FINISHED_STATES: dict[RollState, str] = {
    RollState.UPLOADED: "the catalogue records it as uploaded",
    RollState.NOTHING_KEPT: "the catalogue records that nothing of it was kept",
    RollState.CLOSED: "the catalogue records it as uploaded and closed",
}


class UploadError(ImageRollError):
    """The roll was not uploaded."""


class UploadSkippedError(UploadError):
    """The roll's marker says it is not ready, and ``--retry`` was not given."""


class UploadFailedError(UploadError):
    """An upload was attempted and did not succeed. The roll is marked ``FAILED``."""

    def __init__(
        self,
        message: str,
        *,
        hint: str,
        roll_name: str,
        reason: str,
        exit_code: int | None,
        stderr: str,
        log_path: Path | None,
    ) -> None:
        super().__init__(message, hint=hint)
        self.roll_name = roll_name
        #: What failed and why, in one sentence. The API key is never in it.
        self.reason = reason
        #: immich-go's exit code. ``None`` when immich-go did not run.
        self.exit_code = exit_code
        #: The end of immich-go's stderr, with the API key replaced.
        self.stderr = stderr
        #: immich-go's log for this attempt. ``None`` when immich-go did not run.
        self.log_path = log_path


class UploadStatus(StrEnum):
    """What a call to :func:`upload_roll` did."""

    UPLOADED = "uploaded"
    #: The roll was uploaded before this call. immich-go did not run. An archive or a
    #: close that had not finished was finished: ``files_archived`` and ``closed`` say so.
    ALREADY_UPLOADED = "already_uploaded"
    #: Every shot of the roll was rejected and confirmed (``nothing_kept``). immich-go
    #: did not run. The roll was closed, unless this was a dry run.
    NOTHING_TO_UPLOAD = "nothing_to_upload"
    #: immich-go's dry run exited 0 with a clean log. Nothing was changed.
    DRY_RUN_PASSED = "dry_run_passed"


@dataclass(frozen=True, slots=True)
class UploadResult:
    """The outcome of :func:`upload_roll`."""

    roll_name: str
    status: UploadStatus
    #: One or two sentences for the person who asked.
    message: str
    #: immich-go's log for this run, when immich-go ran.
    log_path: Path | None = None
    #: How many ``WARN`` entries immich-go's log holds, of every kind.
    warnings: int = 0
    #: How many of the roll's files immich-go left out of the upload, by its log. The
    #: catalogue records them as uploaded with the rest of the roll.
    files_not_accepted: int = 0
    #: How many files this call moved into the library and recorded as archived.
    files_archived: int = 0
    #: The day folders under the library that hold the roll's kept files.
    library_folders: tuple[str, ...] = ()
    #: Whether the roll is closed now: its kept files are only in the library and its
    #: rejected files are set aside.
    closed: bool = False
    #: How many files this call set aside in ``_rejected/<roll>``.
    files_set_aside: int = 0
    #: What the close wants a person to know (a library that could not be made read-only).
    close_warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OutboxScan:
    """What sits in the outbox: the rolls to upload and the folders left alone."""

    #: Names of the folders that hold ``READY`` (and no ``UPLOADED``), in name order.
    ready: tuple[str, ...] = ()
    #: Every other roll folder, each with the reason it is skipped and what to do.
    skipped: tuple[tuple[str, str], ...] = ()
    #: Names of the folders that hold ``UPLOADED``, in the outbox or in ``30_done``: an
    #: upload that finished cleanly and whose record in the catalogue did not.
    unrecorded: tuple[str, ...] = ()
    #: Names of the other roll folders in ``30_done``. One whose roll the catalogue
    #: records as uploaded is an archive that has not finished.
    in_done: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LogScan:
    """What an immich-go log file holds."""

    entries: int = 0
    #: Every ``WARN`` entry.
    warnings: int = 0
    #: Files immich-go left out of the upload (:data:`NOT_ACCEPTED_MESSAGES`), each
    #: counted once. The roll folder's own marker file is not one of them.
    not_accepted: int = 0
    #: ``WARN`` entries that are not about a file left out.
    other_warnings: int = 0
    error_count: int = 0
    #: The first few error entries, each as one line.
    errors: tuple[str, ...] = ()
    #: Why the log cannot be trusted (missing, empty or unreadable). ``None`` when it can.
    problem: str | None = None


@dataclass(frozen=True, slots=True)
class _Outcome:
    """How one run of immich-go went. ``problem`` is ``None`` on success."""

    problem: str | None = None
    #: What to do about the problem, as the start of a sentence.
    fix: str = "Fix the cause"
    exit_code: int | None = None
    stderr: str = ""
    log_path: Path | None = None
    warnings: int = 0
    not_accepted: int = 0
    other_warnings: int = 0


def upload_roll(
    catalogue: Catalogue,
    settings: Settings,
    roll_name: str,
    *,
    retry: bool = False,
    dry_run: bool = False,
) -> UploadResult:
    """Upload the roll named ``roll_name`` with immich-go and return what happened.

    The roll must be approved and its outbox folder must hold ``READY``. With
    ``retry`` a folder marked ``FAILED`` or ``UPLOADING`` is uploaded too.
    ``dry_run`` passes ``--dry-run`` to immich-go and changes nothing. A roll
    whose folder holds ``UPLOADED`` was uploaded cleanly by an earlier run that
    stopped early: this call finishes its record and does not run immich-go.

    Once the upload is recorded, the roll's kept files are archived into the
    library and the roll is closed: the kept files' inbox copies are removed and
    its rejected files are set aside (``image_roll.upload.close``). Uploading a
    roll that is already uploaded finishes an archive or a close that stopped. A
    roll with nothing kept is closed without immich-go. A closed roll is left
    alone.

    Raises :class:`UploadFailedError` when the attempt fails,
    :class:`UploadSkippedError` when the marker says the roll is not ready,
    :class:`UploadError` for a roll in any other unusable state,
    :class:`~image_roll.upload.archive.ArchiveError` when the upload is recorded
    and the archive stops, :class:`~image_roll.upload.close.CloseError` when the
    roll is archived and the close stops, and
    :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown roll.
    Whatever is raised, a real attempt never leaves ``READY`` in the roll's
    folder: the marker becomes ``FAILED`` holding the error. The command does the
    same with :func:`fail_ready_rolls` for a run that stops before it gets here.
    """
    try:
        try:
            return _upload_roll(catalogue, settings, roll_name, retry=retry, dry_run=dry_run)
        except OSError as error:
            raise UploadError(
                f"Couldn't upload roll {roll_name!r}: a file operation failed ({error}).",
                hint=f"Check that this user can write to {settings.outbox} and "
                f"{settings.done}, then run: image-roll upload {roll_name} --retry",
            ) from error
    except ImageRollError as error:
        if not dry_run:
            fail_ready_rolls(settings, [roll_name], error)
        raise


def fail_ready_rolls(
    settings: Settings, roll_names: Iterable[str], error: ImageRollError
) -> tuple[str, ...]:
    """Turn ``READY`` into ``FAILED`` holding ``error`` for each named roll that has it.

    The systemd path unit starts an upload for as long as any ``READY`` exists. A
    roll that was due and did not get an upload must therefore lose its ``READY``,
    whatever stopped the run. Returns the names of the rolls marked. A name with no
    ``READY`` in its outbox folder is left alone, and so is a name that is a path.
    """
    marked: list[str] = []
    for name in roll_names:
        if PurePath(name).name != name or name.startswith("."):
            continue
        folder = settings.outbox / name
        if not (folder / READY_MARKER).is_file():
            continue
        try:
            _mark_failed(
                folder,
                f"Upload of roll {name} was not attempted at {_stamp()}.\n"
                f"Reason: {error.message}\n"
                f"What to do: {error.hint or 'Fix the cause.'}\n"
                f"Once the cause is fixed, run: image-roll upload {name} --retry\n",
            )
        except OSError:
            continue  # the error being raised matters more
        marked.append(name)
    return tuple(marked)


def scan_outbox(settings: Settings) -> OutboxScan:
    """Sort the outbox's roll folders into ready, skipped and unrecorded.

    Dot folders are ignored. A folder in ``30_done`` that still holds
    ``UPLOADED`` is unrecorded too. Every other roll folder there is ``in_done``.
    """
    ready: list[str] = []
    skipped: list[tuple[str, str]] = []
    unrecorded: list[str] = []
    for folder in _roll_folders(settings.outbox):
        marker = _marker(folder)
        if marker == UPLOADED_MARKER:
            unrecorded.append(folder.name)
        elif marker == READY_MARKER:
            ready.append(folder.name)
        else:
            why, step = _why_not_ready(folder, marker)
            skipped.append((folder.name, f"{why}. {step}"))
    in_done: list[str] = []
    for folder in _roll_folders(settings.done):
        if (folder / UPLOADED_MARKER).exists():
            if folder.name not in unrecorded:
                unrecorded.append(folder.name)
        else:
            in_done.append(folder.name)
    return OutboxScan(
        ready=tuple(ready),
        skipped=tuple(skipped),
        unrecorded=tuple(unrecorded),
        in_done=tuple(in_done),
    )


def _roll_folders(parent: Path) -> list[Path]:
    """The roll folders directly in ``parent``, in name order. None when it does not exist."""
    try:
        return sorted(
            path for path in parent.iterdir() if path.is_dir() and not path.name.startswith(".")
        )
    except FileNotFoundError:
        return []


def build_command(
    settings: Settings, folder: Path, log_path: Path, *, dry_run: bool = False
) -> list[str]:
    """The immich-go command line for one roll folder. The API key is not on it."""
    command = [
        settings.immich_go,
        "upload",
        "from-folder",
        f"--server={settings.immich_server}",
        "--no-ui",  # no terminal under systemd
        "--pause-immich-jobs=false",  # pausing jobs needs an admin key
        "--manage-raw-jpeg=StackCoverJPG",
        f"--log-file={log_path}",
        "--log-type=JSON",  # one JSON object per line. The value is case-sensitive
    ]
    if dry_run:
        command.append("--dry-run")
    command.append(str(folder))
    return command


def scan_log(path: Path, *, secret: str | None = None) -> LogScan:
    """Read an immich-go JSON log line by line and count its warnings and errors.

    Every line must be a JSON object with a string ``level``, as Go's ``slog``
    JSON handler writes it. Anything else makes the log unreadable, and an
    unreadable log is a failed upload (ADR-0006). A warning does not fail an
    upload. The warnings that say a file was left out are counted by file.
    ``secret`` is the API key: it is replaced in every entry quoted, before the
    entry is cut to length.
    """
    entries = warnings = other_warnings = error_count = 0
    errors: list[str] = []
    refused: set[str] = set()
    try:
        with path.open(encoding="utf-8", errors="replace") as lines:
            for number, line in enumerate(lines, start=1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    entry = None
                if not isinstance(entry, dict):
                    return LogScan(problem=f"line {number} of the log is not a JSON object")
                level = entry.get("level")
                if not isinstance(level, str):
                    return LogScan(problem=f"line {number} of the log has no level")
                entries += 1
                if level.startswith("ERROR"):
                    error_count += 1
                    if len(errors) < ERRORS_QUOTED:
                        errors.append(_one_line(entry, secret))
                elif level.startswith("WARN"):
                    warnings += 1
                    message, file = entry.get("msg"), entry.get("file")
                    if not (
                        isinstance(message, str)
                        and message in NOT_ACCEPTED_MESSAGES
                        and isinstance(file, str)
                    ):
                        other_warnings += 1
                    elif not _is_marker(file):
                        refused.add(file)
    except FileNotFoundError:
        return LogScan(problem=f"immich-go wrote no log at {path}")
    except OSError as error:
        return LogScan(problem=f"the log at {path} can't be read ({error.strerror})")
    if entries == 0:
        return LogScan(problem=f"the log at {path} is empty")
    return LogScan(
        entries=entries,
        warnings=warnings,
        not_accepted=len(refused),
        other_warnings=other_warnings,
        error_count=error_count,
        errors=tuple(errors),
    )


def _upload_roll(
    catalogue: Catalogue, settings: Settings, roll_name: str, *, retry: bool, dry_run: bool
) -> UploadResult:
    roll = catalogue.get_roll(roll_name)
    folder = settings.outbox / roll.name
    done = settings.done / roll.name
    if roll.state in REVIEWABLE_ROLL_STATES:
        raise UploadError(
            f"Couldn't upload roll {roll.name!r}: it is not promoted yet (its state is "
            f"'{roll.state}').",
            hint=f"Finish the review, then run: image-roll promote {roll.name}",
        )
    if roll.state in _FINISHED_STATES:
        if folder.exists():
            raise UploadError(
                f"Couldn't upload roll {roll.name!r}: {_FINISHED_STATES[roll.state]}, but "
                f"{folder} is still in the outbox. Nothing was sent to Immich.",
                hint="The roll's events in the catalogue say what was done with it and when. "
                f"Nothing more is sent for this roll. Move {folder} out of {folder.parent} if "
                "it is a leftover: the catalogue does not count on any file in it.",
            )
        if roll.state is RollState.CLOSED:
            return UploadResult(
                roll.name,
                UploadStatus.ALREADY_UPLOADED,
                f"Roll {roll.name!r} is already uploaded and closed. Nothing was changed.",
                closed=True,
            )
        if roll.state is RollState.NOTHING_KEPT:
            nothing = f"Roll {roll.name!r} has nothing to upload: every shot was rejected."
            if dry_run:
                return UploadResult(
                    roll.name, UploadStatus.NOTHING_TO_UPLOAD, f"{nothing} Nothing was changed."
                )
            closed = _close(catalogue, settings, roll, "has nothing to upload")
            return UploadResult(
                roll.name,
                UploadStatus.NOTHING_TO_UPLOAD,
                f"{nothing} {closed.message}",
                **_closed_fields(closed),
            )
        unchanged = f"Roll {roll.name!r} is already uploaded. Nothing was changed."
        if dry_run:
            return UploadResult(roll.name, UploadStatus.ALREADY_UPLOADED, unchanged)
        # A run that stopped right after its last catalogue change leaves the marker.
        with contextlib.suppress(OSError):
            (done / UPLOADED_MARKER).unlink(missing_ok=True)
        archived = _archive(catalogue, settings, roll)
        closed = _close(catalogue, settings, roll)
        said = (
            f" {archived.message}"
            if archived.status is ArchiveStatus.ARCHIVED or archived.left_in_done
            else ""
        )
        return UploadResult(
            roll.name,
            UploadStatus.ALREADY_UPLOADED,
            f"Roll {roll.name!r} is already uploaded.{said} {closed.message}",
            files_archived=archived.files_archived,
            library_folders=archived.folders,
            **_closed_fields(closed),
        )
    if not folder.is_dir():
        if not done.is_dir():
            raise UploadError(
                f"Couldn't upload roll {roll.name!r}: the catalogue records it as approved, "
                f"but {folder} does not exist and neither does {done}.",
                hint="The folder was removed or renamed by hand. Put it back, from a snapshot "
                "of the dataset if need be. The originals are still in the inbox.",
            )
        if dry_run:
            raise UploadError(
                f"Couldn't dry-run roll {roll.name!r}: an earlier upload already moved it to "
                f"{done}. Nothing was changed.",
                hint=f"To finish recording that upload, run: image-roll upload {roll.name}",
            )
        return _finish_record(catalogue, settings, roll, folder, done)
    marker = _marker(folder)
    if marker == UPLOADED_MARKER:
        # An earlier run uploaded the roll cleanly and stopped before the move.
        if dry_run:
            raise UploadError(
                f"Couldn't dry-run roll {roll.name!r}: an earlier upload of it already "
                f"finished cleanly ({UPLOADED_MARKER} in {folder}). Nothing was changed.",
                hint=f"To finish recording that upload, run: image-roll upload {roll.name}",
            )
        if done.exists():
            raise UploadError(
                f"Couldn't finish the upload of roll {roll.name!r}: it was uploaded cleanly "
                f"({UPLOADED_MARKER} in {folder}), but {done} already exists, so the folder "
                "has nowhere to go. Nothing was changed.",
                hint=f"Move {done} aside, then run: image-roll upload {roll.name}",
            )
        _move_to_done(folder, done)
        return _finish_record(catalogue, settings, roll, folder, done)
    if marker is None or (marker != READY_MARKER and not retry):
        why, step = _why_not_ready(folder, marker)
        raise UploadSkippedError(
            f"Skipped roll {roll.name!r}: {why}. Nothing was uploaded.", hint=step
        )

    log_path = _new_log_path(settings, roll.name, dry_run=dry_run)
    if not dry_run:
        if marker != UPLOADING_MARKER:
            (folder / marker).rename(folder / UPLOADING_MARKER)
        # READY beside another marker asks for a new attempt, which this one is.
        for stale in (READY_MARKER, FAILED_MARKER):
            (folder / stale).unlink(missing_ok=True)
        (folder / UPLOADING_MARKER).write_text(
            f"Upload started at {_stamp()} by process {os.getpid()}.\n"
        )
        catalogue.record_event(
            "upload_started",
            actor=ACTOR,
            roll_id=roll.id,
            detail={"log": str(log_path), "retry": marker != READY_MARKER},
        )
    outcome = _run_immich_go(settings, folder, done, log_path, dry_run=dry_run)
    if outcome.problem is None and not dry_run:
        try:
            # The proof of a clean run, written before the move: a later run finishes the
            # record from it and from nothing else.
            (folder / UPLOADED_MARKER).write_text(
                f"Upload of roll {roll.name} finished at {_stamp()}: immich-go exited 0 with "
                "no error in its log.\n"
                f"{_LOG_LINE}{log_path}\n"
                "The catalogue does not record the upload yet. To finish it, run: "
                f"image-roll upload {roll.name}\n"
            )
            (folder / UPLOADING_MARKER).unlink(missing_ok=True)
            _move_to_done(folder, done)
        except OSError as error:
            outcome = replace(
                outcome,
                problem=f"immich-go finished, but {folder} could not be moved to {done} "
                f"({error.strerror or error})",
                fix=f"Check that this user can write to {folder} and to {done.parent}",
            )
    if outcome.problem is not None:
        raise _failure(catalogue, roll, folder, outcome, dry_run=dry_run)

    noted = _noted(outcome, log_path, dry_run=dry_run)
    if dry_run:
        return UploadResult(
            roll.name,
            UploadStatus.DRY_RUN_PASSED,
            f"Dry run of roll {roll.name!r} passed: immich-go exited 0 with no error in its "
            f"log ({log_path}). Nothing was changed.{noted}",
            log_path=log_path,
            warnings=outcome.warnings,
            files_not_accepted=outcome.not_accepted,
        )
    files = _record_uploaded(catalogue, roll, done, log_path=log_path, outcome=outcome)
    archived = _archive(catalogue, settings, roll)
    closed = _close(catalogue, settings, roll)
    return UploadResult(
        roll.name,
        UploadStatus.UPLOADED,
        f"Uploaded roll {roll.name!r}: immich-go exited 0 with no error in its log. "
        f"{_count(files, 'file')} recorded as uploaded.{noted} {archived.message} "
        f"{closed.message}",
        log_path=log_path,
        warnings=outcome.warnings,
        files_not_accepted=outcome.not_accepted,
        files_archived=archived.files_archived,
        library_folders=archived.folders,
        **_closed_fields(closed),
    )


def _archive(catalogue: Catalogue, settings: Settings, roll: Roll) -> ArchiveResult:
    """Archive a roll whose upload the catalogue records. An error says the upload stands."""
    try:
        return archive_roll(catalogue, settings, roll.name)
    except ArchiveError as error:
        raise ArchiveError(
            f"Roll {roll.name!r} is uploaded and the catalogue records it, but its kept files "
            f"are not all in the library yet. {error.message}",
            hint=f"{error.hint} immich-go does not run again for this roll.",
        ) from error


def _close(
    catalogue: Catalogue,
    settings: Settings,
    roll: Roll,
    stands: str = "is uploaded and its kept files are in the library",
) -> CloseResult:
    """Close a roll whose archive is finished. An error says what stands already."""
    try:
        return close_roll(catalogue, settings, roll.name)
    except CloseError as error:
        raise CloseError(
            f"Roll {roll.name!r} {stands}, but the roll is not closed yet: its folder is "
            f"still in the inbox. {error.message}",
            hint=f"{error.hint} immich-go does not run again for this roll.",
        ) from error


class _ClosedFields(TypedDict):
    closed: bool
    files_set_aside: int
    close_warnings: tuple[str, ...]


def _closed_fields(closed: CloseResult) -> _ClosedFields:
    """What an :class:`UploadResult` says about a close that returned."""
    return {
        "closed": True,
        "files_set_aside": closed.files_set_aside if closed.status is CloseStatus.CLOSED else 0,
        "close_warnings": closed.warnings,
    }


def _noted(outcome: _Outcome, log_path: Path, *, dry_run: bool) -> str:
    """What to add to a success message about the warnings in immich-go's log."""
    parts: list[str] = []
    if outcome.not_accepted:
        effect = (
            "an upload would leave them out of Immich"
            if dry_run
            else "Immich may not hold them although the catalogue records them as uploaded"
        )
        parts.append(
            f"immich-go did not accept {_count(outcome.not_accepted, 'file')} of this roll "
            f"(a file type it does not support, a banned name or a duplicate), so {effect}."
        )
    if outcome.other_warnings:
        also, other = ("also ", "other ") if parts else ("", "")
        parts.append(f"immich-go {also}logged {_count(outcome.other_warnings, f'{other}warning')}.")
    if not parts:
        return ""
    return " " + " ".join(parts) + f" Its log has the details: {log_path}"


def _run_immich_go(
    settings: Settings, folder: Path, done: Path, log_path: Path, *, dry_run: bool
) -> _Outcome:
    """Run immich-go on one roll folder and judge the result. No timeout: a roll can take hours."""
    if done.exists():
        return _Outcome(
            problem=f"{done} already exists, so the roll would have nowhere to go after the "
            "upload. immich-go was not started",
            fix=f"Move {done} aside",
        )
    key = settings.immich_api_key
    if not settings.immich_server or not key:
        missing = "the Immich server address" if not settings.immich_server else "the API key"
        return _Outcome(
            problem=f"{missing} is not set, so immich-go was not started",
            fix=f"Set {ENV_IMMICH_SERVER} and {ENV_IMMICH_API_KEY} (in "
            "/etc/image-roll/image-roll.env on the server)",
        )
    try:
        process = subprocess.Popen(
            build_command(settings, folder, log_path, dry_run=dry_run),
            stdin=subprocess.DEVNULL,
            # Without a terminal immich-go prints a progress line twice a second.
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env={**os.environ, API_KEY_VARIABLE: key},
            text=True,
            errors="replace",
        )
    except OSError as error:
        return _Outcome(
            problem=f"immich-go ({settings.immich_go}) could not be started: {error.strerror}",
            fix=f"Install immich-go v0.32.0, or set {ENV_IMMICH_GO} to where it is",
        )
    kept: deque[str] = deque(maxlen=STDERR_LINES_KEPT)
    with process:
        assert process.stderr is not None  # stderr=PIPE
        for line in process.stderr:
            kept.append(_redact(line, key))
    outcome = _Outcome(exit_code=process.returncode, stderr="".join(kept), log_path=log_path)
    if outcome.exit_code != 0:
        how = (
            f"was stopped by signal {-process.returncode}"
            if process.returncode < 0
            else f"exited with code {process.returncode}"
        )
        return replace(outcome, problem=f"immich-go {how}")
    scan = scan_log(log_path, secret=key)
    if scan.problem is not None:
        return replace(
            outcome,
            problem=f"immich-go exited 0, but {scan.problem}, so nothing shows the upload is "
            "complete",
        )
    if scan.error_count:
        quoted = "; ".join(scan.errors)
        more = scan.error_count - len(scan.errors)
        return replace(
            outcome,
            problem=f"immich-go exited 0, but its log holds "
            f"{_count(scan.error_count, 'error entry', 'error entries')}: {quoted}"
            f"{f' (and {more} more)' if more else ''}",
        )
    return replace(
        outcome,
        warnings=scan.warnings,
        not_accepted=scan.not_accepted,
        other_warnings=scan.other_warnings,
    )


def _failure(
    catalogue: Catalogue, roll: Roll, folder: Path, outcome: _Outcome, *, dry_run: bool
) -> UploadFailedError:
    """Record a failed attempt (unless it was a dry run) and build the error to raise."""
    assert outcome.problem is not None
    shown = log = ""
    if outcome.exit_code is not None:  # immich-go ran
        lines = outcome.stderr.splitlines()[-STDERR_LINES_SHOWN:]
        shown = (
            "\nimmich-go's stderr:\n" + "\n".join(f"    {line}" for line in lines)
            if lines
            else " immich-go wrote no output on stderr."
        )
        log = f" immich-go's log: {outcome.log_path}."
    again = f"image-roll upload {roll.name} --retry"
    if dry_run:
        message = f"Dry run of roll {roll.name!r} failed: {outcome.problem}.{shown}"
        hint = f"Nothing was changed.{log} {outcome.fix}, then run the dry run again."
    else:
        _mark_failed(
            folder,
            f"Upload of roll {roll.name} failed at {_stamp()}.\n"
            f"Reason: {outcome.problem}\n"
            f"immich-go exit code: "
            f"{'immich-go did not run' if outcome.exit_code is None else outcome.exit_code}\n"
            f"immich-go log: {outcome.log_path or 'none'}\n"
            f"What to do: {outcome.fix}, then run: {again}\n"
            f"{shown.strip()}\n",
        )
        catalogue.record_event(
            "upload_failed",
            actor=ACTOR,
            roll_id=roll.id,
            detail={
                "reason": outcome.problem,
                "exit_code": outcome.exit_code,
                "log": None if outcome.log_path is None else str(outcome.log_path),
            },
        )
        message = f"Couldn't upload roll {roll.name!r}: {outcome.problem}.{shown}"
        hint = (
            f"The roll stays in the outbox and its files stay at stage 'promoted'. The reason "
            f"is also in {folder / FAILED_MARKER}.{log} {outcome.fix}, then run: {again}"
        )
    return UploadFailedError(
        message,
        hint=hint,
        roll_name=roll.name,
        reason=outcome.problem,
        exit_code=outcome.exit_code,
        stderr=outcome.stderr,
        log_path=outcome.log_path,
    )


def _finish_record(
    catalogue: Catalogue, settings: Settings, roll: Roll, folder: Path, done: Path
) -> UploadResult:
    """Record an approved roll whose folder is in ``30_done`` as uploaded, when that is proven.

    The proof is ``UPLOADED``, which only a clean run of immich-go writes
    (ADR-0006). A folder that reached ``30_done`` any other way is refused.
    The roll is then archived and closed like any other uploaded roll.
    """
    marker = _marker(done)
    if marker != UPLOADED_MARKER:
        holds = "no marker" if marker is None else f"a {marker} marker"
        after = (
            f"image-roll promote {roll.name}, which checks the folder and marks it "
            f"{READY_MARKER} for upload"
            if marker is None
            else f"image-roll upload {roll.name} --retry"
        )
        raise UploadError(
            f"Couldn't record roll {roll.name!r} as uploaded: its folder is in {done}, but it "
            f"holds {holds} and no {UPLOADED_MARKER}, so nothing shows that an upload of it "
            "finished cleanly. Nothing was changed.",
            hint=f"Only a clean run of immich-go leaves {UPLOADED_MARKER}. To upload the roll, "
            f"move the folder back with: mv {done} {folder}. Then run: {after}",
        )
    log = _recorded_log(done / UPLOADED_MARKER)
    files = _record_uploaded(catalogue, roll, done, log_path=log, outcome=None)
    archived = _archive(catalogue, settings, roll)
    closed = _close(catalogue, settings, roll)
    return UploadResult(
        roll.name,
        UploadStatus.UPLOADED,
        f"Uploaded roll {roll.name!r}: an earlier run had already uploaded it cleanly "
        f"({UPLOADED_MARKER} in {done}). The catalogue now records its "
        f"{_count(files, 'file')} as uploaded. {archived.message} {closed.message}",
        log_path=log,
        files_archived=archived.files_archived,
        library_folders=archived.folders,
        **_closed_fields(closed),
    )


def _record_uploaded(
    catalogue: Catalogue,
    roll: Roll,
    done: Path,
    *,
    log_path: Path | None,
    outcome: _Outcome | None,
) -> int:
    """The roll's folder is in ``30_done`` with ``UPLOADED``: bring the catalogue in line.

    Returns the number of files now at stage ``uploaded``. Safe to run again
    after an interruption: a change already made is not made or logged twice.
    ``outcome`` is ``None`` when an earlier run uploaded the roll and this one
    only finishes the record, so the log's counts are not known. The marker goes
    last: until the catalogue holds the record, it is what proves the upload.
    The caller archives the roll next.
    """
    files = 0
    for shot in catalogue.list_shots(roll.id):
        records = catalogue.list_files(shot_id=shot.id)
        if all(record.stage in (Stage.PROMOTED, Stage.UPLOADED) for record in records):
            catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor=ACTOR)
            files += len(records)
    catalogue.record_event(
        "upload_succeeded",
        actor=ACTOR,
        roll_id=roll.id,
        detail={
            "log": None if log_path is None else str(log_path),
            "warnings": None if outcome is None else outcome.warnings,
            "files_not_accepted": None if outcome is None else outcome.not_accepted,
            "files": files,
            "done": str(done),
        },
    )
    catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor=ACTOR)
    for name in MARKERS:
        # A marker that stays is cleared by the next upload of the roll.
        with contextlib.suppress(OSError):
            (done / name).unlink(missing_ok=True)
    return files


def _move_to_done(folder: Path, done: Path) -> None:
    done.parent.mkdir(parents=True, exist_ok=True)
    folder.rename(done)


def _mark_failed(folder: Path, text: str) -> None:
    (folder / FAILED_MARKER).write_text(text)
    (folder / UPLOADING_MARKER).unlink(missing_ok=True)
    (folder / READY_MARKER).unlink(missing_ok=True)


def _is_marker(logged_file: str) -> bool:
    """Whether a file named in immich-go's log is the roll folder's own marker file.

    immich-go writes a file as its path in the folder it was given, with the
    folder's name and a colon in front for some sources.
    """
    return PurePath(logged_file.rsplit(":", 1)[-1]).name in MARKERS


def _marker(folder: Path) -> str | None:
    """The marker that counts in a roll folder, if it holds any: the first of ``MARKERS``."""
    return next((name for name in MARKERS if (folder / name).exists()), None)


def _why_not_ready(folder: Path, marker: str | None) -> tuple[str, str]:
    """Why a folder without ``READY`` is not uploaded, and what to do about it."""
    name = folder.name
    retry = f"image-roll upload {name} --retry"
    if marker == FAILED_MARKER:
        return (
            f"its last upload failed and it is marked {FAILED_MARKER} "
            f"({_recorded_reason(folder / FAILED_MARKER)})",
            f"Fix the cause (the details are in {folder / FAILED_MARKER}), then run: {retry}",
        )
    if marker == UPLOADING_MARKER:
        return (
            f"it is marked {UPLOADING_MARKER}, so an upload of it is still running or one "
            "did not finish",
            f"If no upload is running (pgrep immich-go; {folder / UPLOADING_MARKER} says when "
            f"it started), run: {retry}",
        )
    return (
        f"{folder} has no {READY_MARKER} marker, so its promote did not finish",
        f"Run: image-roll promote {name}",
    )


def _recorded_reason(failed: Path) -> str:
    """The reason line of a ``FAILED`` file, for a one-line message."""
    try:
        lines = failed.read_text(errors="replace").splitlines()
    except OSError:
        return "its reason can't be read"
    reason = next((line[8:] for line in lines if line.startswith("Reason: ")), None)
    reason = reason or next((line for line in lines if line.strip()), "no reason was recorded")
    return reason.strip().rstrip(".")[:300]


def _recorded_log(uploaded: Path) -> Path | None:
    """The log an ``UPLOADED`` file names, when it can be read."""
    try:
        lines = uploaded.read_text(errors="replace").splitlines()
    except OSError:
        return None
    named = next((line[len(_LOG_LINE) :] for line in lines if line.startswith(_LOG_LINE)), "")
    return Path(named.strip()) if named.strip() else None


def _new_log_path(settings: Settings, roll_name: str, *, dry_run: bool) -> Path:
    """A log file name no earlier attempt used. immich-go appends to an existing log."""
    folder = settings.outbox / LOG_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{roll_name}_{_now().strftime('%Y%m%dT%H%M%S.%fZ')}"
    ending = "_dry-run.log" if dry_run else ".log"
    path = folder / f"{stem}{ending}"
    attempt = 1
    while path.exists():
        attempt += 1
        path = folder / f"{stem}_{attempt}{ending}"
    return path


def _one_line(entry: dict[str, object], secret: str | None) -> str:
    """A log entry as one line: its message, then its other fields. Redacted, then cut."""
    message = str(entry.get("msg") or "(no message)").strip()
    fields = ", ".join(
        f"{key}: {value}" for key, value in entry.items() if key not in ("time", "level", "msg")
    )
    return _redact(f"{message} ({fields})" if fields else message, secret)[:300]


def _redact(text: str, secret: str | None) -> str:
    """``text`` with the API key replaced.

    Everything that comes from immich-go, a line of its stderr or an entry of
    its log, passes through here before it is cut to length, kept or shown: a
    cut made first can leave the start of the key behind.
    """
    return text.replace(secret, _REDACTED) if secret else text


def _count(number: int, noun: str, plural: str | None = None) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {plural or noun + 's'}"


def _now() -> datetime:
    return datetime.now(UTC)


def _stamp() -> str:
    return _now().isoformat(timespec="seconds")
