"""Promote: copy the kept shots of a reviewed roll to the outbox.

The inbox is read and never written. Promote copies every file of every kept
shot to ``20_outbox/.staging/<roll>/``, checks each copy against the
catalogue's checksum, renames the folder into ``20_outbox/`` in one step, then
records the change in the catalogue and writes ``READY`` last. Rejected shots
change stage in the catalogue and their files stay where they are (ADR-0004).

The order makes a crash at any point recoverable by running promote again:
``docs/promote-upload.md`` lists the crash points. ``READY`` exists only when
the catalogue already records the roll as approved.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from image_roll.catalogue.models import Decision, FileRecord, Roll, RollState, Shot, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError

#: Who the event log names for every change promote makes.
ACTOR = "promote"

#: Marker files in an outbox roll folder. Promote writes ``READY``. Upload renames it
#: to ``UPLOADING`` and leaves ``FAILED`` when an attempt fails. The upload package
#: names them too, because the two packages do not import each other.
READY_MARKER = "READY"
UPLOADING_MARKER = "UPLOADING"
FAILED_MARKER = "FAILED"
MARKERS: tuple[str, ...] = (FAILED_MARKER, UPLOADING_MARKER, READY_MARKER)

_CHUNK = 1024 * 1024


class PromoteError(ImageRollError):
    """Promote could not run or could not finish. Nothing reached the outbox."""


class SourceChangedError(PromoteError):
    """A file in the inbox is missing, unreadable or no longer matches its checksum."""


class CopyVerificationError(PromoteError):
    """A copy in the staging folder does not read back with the catalogue's checksum."""


class OutboxConflictError(PromoteError):
    """The outbox and the catalogue disagree about a roll in a way promote will not guess at."""


class PromoteStatus(StrEnum):
    """What a call to :func:`promote_roll` did."""

    #: The kept shots are in the outbox with ``READY``.
    PROMOTED = "promoted"
    #: No shot was kept. No outbox folder exists and the roll is recorded as uploaded.
    NOTHING_TO_UPLOAD = "nothing_to_upload"
    #: The roll was approved or uploaded before this call. Nothing was changed.
    ALREADY_PROMOTED = "already_promoted"


@dataclass(frozen=True, slots=True)
class PromoteResult:
    """The outcome of :func:`promote_roll`."""

    #: The roll as it now is.
    roll: Roll
    status: PromoteStatus
    #: The roll's folder in the outbox. ``None`` when it has none.
    outbox_path: Path | None
    shots_promoted: int
    shots_rejected: int
    files_promoted: int
    #: One or two sentences for the person who asked: what happened and where the roll is.
    message: str


def promote_roll(
    catalogue: Catalogue, settings: Settings, roll_name: str, *, keep_all: bool = False
) -> PromoteResult:
    """Promote the roll named ``roll_name`` and return what happened.

    A shot with decision ``reject`` is rejected and every other shot is kept,
    undecided ones included. ``keep_all`` keeps every shot. Running it again on
    an approved or uploaded roll changes nothing, unless an earlier run was
    interrupted, which this call then finishes.

    Raises :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown
    roll and :class:`PromoteError` when the promote cannot go ahead.
    """
    roll = catalogue.get_roll(roll_name)
    if roll.state is RollState.UPLOADED:
        return _already(roll, None, f"Roll {roll.name!r} is already uploaded.")
    if roll.state is RollState.APPROVED:
        return _resume_approved(catalogue, settings, roll)
    return _promote_reviewable(catalogue, settings, roll, keep_all=keep_all)


def _promote_reviewable(
    catalogue: Catalogue, settings: Settings, roll: Roll, *, keep_all: bool
) -> PromoteResult:
    """The whole promote, for a roll whose decisions can still change."""
    shots = catalogue.list_shots(roll.id)
    records = catalogue.list_files(roll_id=roll.id)
    folder = settings.outbox / roll.name
    staged = settings.staging / roll.name
    source_root = settings.inbox / roll.name
    _check_untouched(roll, records, folder)
    kept = {shot.id for shot in shots if keep_all or shot.decision is not Decision.REJECT}
    try:
        cleared = _clear_leftovers(roll, records, staged, folder)
        if cleared:
            catalogue.record_event(
                "promote_restarted", actor=ACTOR, roll_id=roll.id, detail={"cleared": cleared}
            )
        if not kept:
            return _nothing_to_upload(catalogue, roll, shots)
        for record in records:
            if record.shot_id in kept:
                _copy_verified(_inside(source_root, record), _inside(staged, record), record)
        _sync_tree(staged)
        _publish(staged, folder)
    except PromoteError:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    except OSError as error:
        shutil.rmtree(staged, ignore_errors=True)
        raise PromoteError(
            f"Couldn't copy roll {roll.name!r} to {staged}: {error}. Nothing reached the outbox "
            "and the catalogue is unchanged.",
            hint=f"Check that this user can write to {settings.outbox} and that the disk has "
            f"room, then run: image-roll promote {roll.name}",
        ) from error
    # From here the roll's decisions are frozen, so what is in the outbox stays true.
    roll = catalogue.set_roll_state(roll.id, RollState.APPROVED, actor=ACTOR)
    return _finish(catalogue, settings, roll, keep_all=keep_all)


def _resume_approved(catalogue: Catalogue, settings: Settings, roll: Roll) -> PromoteResult:
    """An approved roll: finish an interrupted promote, or report that nothing is left to do."""
    folder = settings.outbox / roll.name
    done = settings.done / roll.name
    if folder.is_dir():
        marker = _marker(folder)
        if marker is None:
            return _finish(catalogue, settings, roll, keep_all=None)
        state = {
            READY_MARKER: f"and waits for upload in {folder} ({READY_MARKER}).",
            UPLOADING_MARKER: f"and its folder {folder} is marked {UPLOADING_MARKER}.",
            FAILED_MARKER: f"and its last upload failed ({FAILED_MARKER} in {folder}). To "
            f"upload it again: image-roll upload {roll.name} --retry.",
        }[marker]
        return _already(roll, folder, f"Roll {roll.name!r} is already promoted {state}")
    if done.is_dir():
        return _already(
            roll,
            None,
            f"Roll {roll.name!r} is already promoted and its folder is in {done}. To finish "
            f"recording the upload: image-roll upload {roll.name}.",
        )
    shots = catalogue.list_shots(roll.id)
    if all(shot.decision is Decision.REJECT for shot in shots):
        return _nothing_to_upload(catalogue, roll, shots)
    raise OutboxConflictError(
        f"Couldn't finish promoting roll {roll.name!r}: the catalogue records it as approved, "
        f"but {folder} does not exist and neither does {done}. Nothing was changed.",
        hint="The folder was removed or renamed by hand. Put it back, from a snapshot of the "
        "dataset if need be. The originals are still in the inbox.",
    )


def _finish(
    catalogue: Catalogue, settings: Settings, roll: Roll, *, keep_all: bool | None
) -> PromoteResult:
    """Bring the catalogue in line with the outbox folder, then write ``READY``.

    The roll is approved and its folder is in the outbox. A shot whose files are
    in the folder is promoted and every other shot is rejected. A first run and
    a run that finishes an interrupted one (``keep_all`` is ``None``) take the
    same path, and a stage change already made is not made or logged twice.
    """
    folder = settings.outbox / roll.name
    promoted: list[tuple[Shot, list[FileRecord]]] = []
    rejected: list[tuple[Shot, list[FileRecord]]] = []
    for shot in catalogue.list_shots(roll.id):
        records = catalogue.list_files(shot_id=shot.id)
        absent = [record for record in records if not _inside(folder, record).is_file()]
        if not absent:
            promoted.append((shot, records))
        elif len(absent) == len(records):
            rejected.append((shot, records))
        else:
            raise OutboxConflictError(
                f"Couldn't finish promoting roll {roll.name!r}: {folder} holds only part of "
                f"shot {shot.key}. Missing: "
                f"{', '.join(str(record.rel_path) for record in absent)}. {READY_MARKER} was "
                "not written.",
                hint=f"Promote copies a shot whole, so files were removed from {folder} "
                f"afterwards. Copy them back from {settings.inbox / roll.name}, then run: "
                f"image-roll promote {roll.name}",
            )
    for shot, records in promoted:
        if any(record.stage is Stage.REJECTED for record in records):
            catalogue.move_shot_files(shot.id, Stage.INBOX, actor=ACTOR)
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor=ACTOR)
    for shot, _ in rejected:
        catalogue.move_shot_files(shot.id, Stage.REJECTED, actor=ACTOR)
    files = sum(len(records) for _, records in promoted)
    if keep_all is None:
        keep_all = any(shot.decision is Decision.REJECT for shot, _ in promoted)
    catalogue.record_event(
        "roll_promoted",
        actor=ACTOR,
        roll_id=roll.id,
        detail={
            "shots_promoted": len(promoted),
            "shots_rejected": len(rejected),
            "files": files,
            "keep_all": keep_all,
            "outbox": str(folder),
        },
    )
    summary = f"{_count(len(promoted), 'shot')} ({_count(files, 'file')})"
    _write_ready(folder, f"Roll {roll.name}: {summary} promoted at {_now()}.\n")
    return PromoteResult(
        roll=roll,
        status=PromoteStatus.PROMOTED,
        outbox_path=folder,
        shots_promoted=len(promoted),
        shots_rejected=len(rejected),
        files_promoted=files,
        message=f"Promoted roll {roll.name!r}: {summary} copied to {folder}, "
        f"{len(rejected)} rejected. It is ready for upload.",
    )


def _nothing_to_upload(catalogue: Catalogue, roll: Roll, shots: list[Shot]) -> PromoteResult:
    """No shot is kept: record the rejections and close the roll without an outbox folder."""
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor=ACTOR)
    for shot in shots:
        catalogue.move_shot_files(shot.id, Stage.REJECTED, actor=ACTOR)
    catalogue.record_event(
        "nothing_to_upload", actor=ACTOR, roll_id=roll.id, detail={"shots_rejected": len(shots)}
    )
    roll = catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor=ACTOR)
    why = "every shot is rejected" if shots else "it has no shots"
    return PromoteResult(
        roll=roll,
        status=PromoteStatus.NOTHING_TO_UPLOAD,
        outbox_path=None,
        shots_promoted=0,
        shots_rejected=len(shots),
        files_promoted=0,
        message=f"Roll {roll.name!r}: {why}, so nothing was promoted and nothing will be "
        "uploaded. Its files stay in the inbox and the roll is recorded as uploaded.",
    )


def _already(roll: Roll, outbox_path: Path | None, message: str) -> PromoteResult:
    return PromoteResult(
        roll=roll,
        status=PromoteStatus.ALREADY_PROMOTED,
        outbox_path=outbox_path,
        shots_promoted=0,
        shots_rejected=0,
        files_promoted=0,
        message=f"{message} Nothing was changed.",
    )


def _check_untouched(roll: Roll, records: list[FileRecord], folder: Path) -> None:
    """Refuse a roll under review whose files or outbox folder say it was promoted before."""
    for record in records:
        if record.stage not in (Stage.INBOX, Stage.REJECTED):
            raise PromoteError(
                f"Couldn't promote roll {roll.name!r}: its file {record.rel_path} is at stage "
                f"'{record.stage}', although the roll is still '{roll.state}'. Nothing was "
                "changed.",
                hint="Promote is what moves files past the inbox, so the catalogue was changed "
                "some other way. Read the file's history in the catalogue's events table "
                "before going further.",
            )
    marker = _marker(folder)
    if marker is not None:
        raise OutboxConflictError(
            f"Couldn't promote roll {roll.name!r}: {folder} already exists and holds a "
            f"{marker} marker, but the catalogue says the roll is still '{roll.state}'. "
            "Nothing was changed.",
            hint=f"Promote writes {READY_MARKER} only after it approves a roll, so something "
            f"else made this folder. Look inside it, move it out of {folder.parent} if it is "
            f"not needed, then run: image-roll promote {roll.name}",
        )


def _clear_leftovers(
    roll: Roll, records: list[FileRecord], staged: Path, folder: Path
) -> list[str]:
    """Remove what an interrupted promote of this roll left behind. Returns what was removed.

    The staging folder is promote's own. An outbox folder without a marker is a
    copy that was renamed in just before a crash: it is removed only when every
    file in it is a file of this roll.
    """
    cleared: list[str] = []
    if staged.exists():
        shutil.rmtree(staged)
        cleared.append("staging")
    if folder.exists():
        known = {str(record.rel_path) for record in records}
        strangers = sorted(
            path.relative_to(folder).as_posix()
            for path in folder.rglob("*")
            if not path.is_dir() and path.relative_to(folder).as_posix() not in known
        )
        if not folder.is_dir() or strangers:
            raise OutboxConflictError(
                f"Couldn't promote roll {roll.name!r}: {folder} already exists and holds "
                f"something that is not a file of this roll ({', '.join(strangers[:3]) or 'it'}"
                f"{' and more' if len(strangers) > 3 else ''}). Nothing in it was changed.",
                hint=f"Move it out of {folder.parent}, then run: image-roll promote {roll.name}",
            )
        shutil.rmtree(folder)
        cleared.append("outbox")
    return cleared


def _copy_verified(source: Path, target: Path, record: FileRecord) -> None:
    """Copy one file to the staging folder and prove both ends match the catalogue.

    The source is opened for reading only. The copy is a new, writable file with
    the source's modification time.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        reader = source.open("rb")
    except OSError as error:
        raise SourceChangedError(
            f"Couldn't read {source}: {error.strerror}. The catalogue lists this file, so the "
            "promote stopped and nothing reached the outbox.",
            hint="Restore the file from a snapshot of the dataset. To promote the roll without "
            "it, reject its shot. Then run promote again.",
        ) from error
    digest = hashlib.sha256()
    with reader, target.open("wb") as writer:
        while chunk := reader.read(_CHUNK):
            digest.update(chunk)
            writer.write(chunk)
        writer.flush()
        os.fsync(writer.fileno())
        status = os.fstat(reader.fileno())
    if digest.hexdigest() != record.sha256:
        raise SourceChangedError(
            f"{source} no longer matches its checksum in the catalogue (recorded sha256 "
            f"{record.sha256[:12]}…, found {digest.hexdigest()[:12]}…): the file changed after "
            "ingest. The promote stopped and nothing reached the outbox.",
            hint="Restore the original from a snapshot of the dataset or from the card. To "
            "promote the roll without it, reject its shot. Then run promote again.",
        )
    if _sha256_of(target) != record.sha256:
        raise CopyVerificationError(
            f"The copy of {source} at {target} does not read back with the catalogue's "
            "checksum, so the copy is damaged. The promote stopped and nothing reached the "
            "outbox.",
            hint="The original is intact. Check the disk that holds the outbox (dmesg, zpool "
            "status), then run promote again.",
        )
    os.utime(target, ns=(status.st_atime_ns, status.st_mtime_ns))


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        while chunk := reader.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _publish(staged: Path, folder: Path) -> None:
    """Move the verified copy into the outbox in one step."""
    staged.rename(folder)
    _sync(folder.parent)


def _write_ready(folder: Path, text: str) -> None:
    """Write ``READY``. Nothing may follow this call: the upload unit starts on it."""
    (folder / READY_MARKER).write_text(text)


def _sync_tree(root: Path) -> None:
    """Flush every folder under ``root`` to disk, so the rename publishes a complete copy."""
    for current, _, _ in os.walk(root):
        _sync(Path(current))


def _sync(folder: Path) -> None:
    # Not every filesystem lets a folder be flushed. The copies themselves are flushed
    # when written, and a rerun repairs anything a power cut still loses.
    with contextlib.suppress(OSError):
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _marker(folder: Path) -> str | None:
    """The marker file an outbox roll folder holds, if any."""
    return next((name for name in MARKERS if (folder / name).exists()), None)


def _inside(root: Path, record: FileRecord) -> Path:
    return root.joinpath(*record.rel_path.parts)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
