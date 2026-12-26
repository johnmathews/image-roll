"""Promote: copy the kept shots of a reviewed roll to the outbox.

Only a shot marked keep is kept (ADR-0013). An undecided shot is not, and neither is a
shot that holds the decision ``reject`` from a release before that rule.

Promote reads the inbox and never writes to it. Promote copies every file of every kept
shot to ``20_outbox/.staging/<roll>/`` and checks each copy against the
catalogue's checksum. It then approves the roll, which freezes its decisions,
and makes the copy again when a decision changed while the first one ran. Only
then does it rename the folder into ``20_outbox/`` in one step, record the
stage changes and write ``READY`` last, followed only by a nudge of the outbox
folder. The files of a shot that is not kept go to the stage ``rejected`` in the
catalogue and stay where they are until the roll is closed after its upload,
which sets them aside (ADR-0010).

What reaches the outbox is therefore decided by the decisions the roll was
approved with and by nothing else: the outbox folder is checked against them
before ``READY`` is written. One promote of a roll runs at a time, kept apart
by a lock file.

A roll with no kept shot sends nothing to Immich. Promote refuses it until the
caller confirms with ``keep_nothing`` that nothing of the roll is kept, and only
then records the roll as ``nothing_kept``. The close then sets every file
aside, like the files not kept of any other roll.

A roll approved by a release before ADR-0013 keeps what it kept: the approving
event says which rule the approval was made under, and a rerun that finishes
such a roll keeps its undecided shots, as that release did.

Once the approval has frozen the stars too, promote writes a rated keeper's stars into
the staging copy as XMP sidecars, ``<file>.<ext>.xmp`` beside each of its files, for
immich-go to send to Immich (ADR-0022). Nothing is written beside an original, a sidecar
never replaces a file, and a shot that holds an XMP of its own gets none.

The order makes a crash at any point recoverable by running promote again:
``docs/promote-upload.md`` lists the crash points. ``READY`` exists only when
the catalogue already records the roll as approved.

The systemd path unit that starts the upload watches the outbox folder itself
and not the roll folders in it, so writing ``READY`` inside a roll folder raises
no event it sees (#43). Promote therefore makes and removes a short-lived dot
file in the outbox folder right after ``READY``, and does so again when a rerun
finds ``READY`` already written.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import logging
import os
import shutil
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath

from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileRecord,
    Roll,
    RollState,
    Shot,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.catalogue.xmp import StarPlan, generated_sidecars, plan_sidecars
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.freeze import approve, check_luts
from image_roll.presets.errors import LutsNotReadError
from image_roll.readback import sha256_from_storage
from image_roll.render.queue import Queue

#: Who the event log names for every change promote makes.
ACTOR = "promote"

logger = logging.getLogger("image_roll.promote")

#: Marker files in an outbox roll folder. Promote writes ``READY``. Upload renames it
#: to ``UPLOADING``, leaves ``FAILED`` when an attempt fails and ``UPLOADED`` when one
#: succeeds. The upload package names them too, because the two packages do not import
#: each other.
READY_MARKER = "READY"
UPLOADING_MARKER = "UPLOADING"
FAILED_MARKER = "FAILED"
UPLOADED_MARKER = "UPLOADED"
#: The start of the name of the short-lived file a nudge makes in the outbox. A dot
#: name, so every reader of the outbox passes over one that a crash left behind.
NUDGE_PREFIX = ".nudge-"
MARKERS: tuple[str, ...] = (UPLOADED_MARKER, READY_MARKER, FAILED_MARKER, UPLOADING_MARKER)

#: The event promote records just before it approves a roll. Its detail holds
#: ``keep_all``, ``keep_nothing`` and the rule for an undecided shot, so a run that
#: finishes an interrupted promote keeps the same shots and needs no second confirmation.
APPROVING = "promote_approving"

#: In the approving event's detail under ``undecided``: an undecided shot is not kept
#: (ADR-0013). An approving event without it was written by an earlier release, whose
#: promote kept every shot that was not rejected.
UNDECIDED_NOT_KEPT = "not_kept"
#: What an earlier release called ``keep_nothing`` in the approving event's detail.
_OLD_KEEP_NOTHING = "reject_all"

_CHUNK = 1024 * 1024
#: How many shots a message names before it gives a count.
_NAMES_SHOWN = 5


class PromoteError(ImageRollError):
    """Promote could not run or could not finish. Nothing reached the outbox."""


class SourceChangedError(PromoteError):
    """A file in the inbox is missing, unreadable or no longer matches its checksum."""


class CopyVerificationError(PromoteError):
    """A copy in the staging folder does not read back with the catalogue's checksum."""


class OutboxConflictError(PromoteError):
    """The outbox and the catalogue disagree about a roll in a way promote will not guess at."""


class PromoteRunningError(PromoteError):
    """Another promote of the same roll holds the roll's lock. Nothing was changed."""


class NoShotKeptError(PromoteError):
    """No shot of the roll is kept, and the caller did not confirm that with ``keep_nothing``."""

    def __init__(
        self, message: str, *, hint: str | None = None, shots: int = 0, approved: bool = False
    ) -> None:
        super().__init__(message, hint=hint)
        #: How many shots the roll has. None of them is kept.
        self.shots = shots
        #: Whether the roll is approved already, so its decisions can no longer change.
        self.approved = approved


class ShotsKeptError(PromoteError):
    """``keep_nothing`` was given for a roll that has a shot marked keep. Nothing was changed."""


class PromoteStatus(StrEnum):
    """What a call to :func:`promote_roll` did."""

    #: The kept shots are in the outbox with ``READY``.
    PROMOTED = "promoted"
    #: No shot was kept and the caller confirmed it. No outbox folder exists, and the
    #: catalogue records the roll as ``nothing_kept`` with every file at ``rejected``.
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
    shots_not_kept: int
    files_promoted: int
    #: One or two sentences for the person who asked: what happened and where the roll is.
    message: str


def promote_roll(
    catalogue: Catalogue,
    settings: Settings,
    roll_name: str,
    *,
    keep_all: bool = False,
    keep_nothing: bool = False,
) -> PromoteResult:
    """Promote the roll named ``roll_name`` and return what happened.

    A shot marked keep is kept and no other shot is: an undecided shot is set
    aside at the close and deleted after the retention (ADR-0013). ``keep_all``
    keeps every shot. Running it again on an approved roll changes nothing,
    unless an earlier run was interrupted, which this call then finishes under
    the rule the roll was approved with. A roll that is uploaded, has nothing
    kept or is closed is left alone.

    A roll with no kept shot raises :class:`NoShotKeptError` and stays as it
    is. ``keep_nothing`` confirms that nothing of the roll is kept: promote
    then moves every file to ``rejected`` and sets the roll to
    ``nothing_kept``: nothing is uploaded, and the close sets its files aside.
    ``keep_nothing`` clears no keep itself, so on a roll under review that has
    a shot marked keep it raises :class:`ShotsKeptError`.

    One promote of a roll runs at a time. A second call while the first runs
    raises :class:`PromoteRunningError` and changes nothing.

    Raises :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown
    roll and :class:`PromoteError` when the promote cannot go ahead.
    ``keep_all`` with ``keep_nothing`` is a fault in the caller: ``ValueError``.
    """
    if keep_all and keep_nothing:
        raise ValueError("keep_all and keep_nothing contradict each other: give one of them")
    roll = catalogue.get_roll(roll_name)
    with _roll_lock(settings, roll):
        roll = catalogue.get_roll_by_id(roll.id)  # as it is now that no other promote runs
        if roll.state in _FINISHED:
            return _already(roll, None, f"Roll {roll.name!r} {_FINISHED[roll.state]}.")
        if roll.state is RollState.APPROVED:
            return _resume_approved(catalogue, settings, roll, keep_nothing=keep_nothing)
        return _promote_reviewable(
            catalogue, settings, roll, keep_all=keep_all, keep_nothing=keep_nothing
        )


def _promote_reviewable(
    catalogue: Catalogue, settings: Settings, roll: Roll, *, keep_all: bool, keep_nothing: bool
) -> PromoteResult:
    """The whole promote, for a roll whose decisions can still change.

    The copy comes before the approval, so a source file that is missing or
    changed stops the promote while the roll can still be reviewed. A decision
    can change while the copy runs: :func:`_complete` reads the decisions again
    once the approval has frozen them, and nothing reaches the outbox before that.
    """
    records = catalogue.list_files(roll_id=roll.id)
    folder = settings.outbox / roll.name
    _check_untouched(roll, records, folder)
    # Asked before anything is copied or approved, so a refusal leaves the roll under review.
    _check_confirmation(roll, catalogue.list_shots(roll.id), keep_all, keep_nothing)
    rule = Rule(keep_all=keep_all)
    check_luts(settings, catalogue, roll, lambda shots: _kept(shots, rule))
    with _staging(settings, roll, approved=False):
        cleared = _clear_leftovers(roll, records, settings.staging / roll.name, folder)
        if cleared:
            catalogue.record_event(
                "promote_restarted", actor=ACTOR, roll_id=roll.id, detail={"cleared": cleared}
            )
        staged_for = _kept(catalogue.list_shots(roll.id), rule)
        _stage(settings, roll, records, staged_for)
    # From here the roll's decisions are frozen, so what reaches the outbox stays true. The
    # finished photos of its edits are frozen in the same transaction (ADR-0048), and the rule it
    # is approved by is written down in it.
    approving = {
        "keep_all": keep_all,
        "keep_nothing": keep_nothing,
        "undecided": UNDECIDED_NOT_KEPT,
    }
    try:
        roll = approve(
            settings,
            catalogue,
            roll,
            lambda shots: _kept(shots, rule),
            actor=ACTOR,
            event=(APPROVING, approving),
        )
    except LutsNotReadError:
        shutil.rmtree(settings.staging / roll.name, ignore_errors=True)
        raise
    return _complete(
        catalogue,
        settings,
        roll,
        rule=rule,
        keep_nothing=keep_nothing,
        staged_for=staged_for,
    )


def _resume_approved(
    catalogue: Catalogue, settings: Settings, roll: Roll, *, keep_nothing: bool
) -> PromoteResult:
    """An approved roll: finish an interrupted promote, or report that nothing is left to do.

    ``keep_nothing`` is this call's confirmation. The one the roll was approved
    with counts too, so a rerun after a crash needs no flag. The shots kept are
    the ones the rule of the approval keeps (:func:`approved_rule`).
    """
    folder = settings.outbox / roll.name
    done = settings.done / roll.name
    if folder.is_dir():
        marker = _marker(folder)
        if marker == READY_MARKER:
            # A crash between READY and the nudge, or a nudge the path unit missed: nudge
            # again, so running promote again starts the upload (#43).
            _nudge_outbox(settings.outbox)
        if marker is not None:
            state = {
                READY_MARKER: f"and waits for upload in {folder} ({READY_MARKER}).",
                UPLOADING_MARKER: f"and its folder {folder} is marked {UPLOADING_MARKER}.",
                FAILED_MARKER: f"and its last upload failed ({FAILED_MARKER} in {folder}). To "
                f"upload it again: image-roll upload {roll.name} --retry.",
                UPLOADED_MARKER: f"and its upload finished ({UPLOADED_MARKER} in {folder}). To "
                f"finish recording the upload: image-roll upload {roll.name}.",
            }[marker]
            return _already(roll, folder, f"Roll {roll.name!r} is already promoted {state}")
    elif done.is_dir():
        return _already(
            roll,
            None,
            f"Roll {roll.name!r} is already promoted and its folder is in {done}. To finish "
            f"recording the upload: image-roll upload {roll.name}.",
        )
    rule = approved_rule(catalogue, roll)
    keep_nothing = (
        keep_nothing
        or _approved_with(catalogue, roll, "keep_nothing")
        or _approved_with(catalogue, roll, _OLD_KEEP_NOTHING)
    )
    records = catalogue.list_files(roll_id=roll.id)
    if folder.exists():
        # No marker: an earlier promote stopped between the rename and READY.
        _refuse_strangers(roll, records, folder)
        shots = catalogue.list_shots(roll.id)
        kept = _kept(shots, rule)
        stars = plan_sidecars(shots, records, kept)
        if not _missing_from_outbox(roll, records, folder, kept, stars, verify=True):
            return _finish(catalogue, settings, roll, rule=rule)
        # A kept file or a sidecar is absent or does not read back. Every file in the
        # folder is a copy of one in the inbox or a sidecar promote writes, so the folder
        # is made again from there.
        with _staging(settings, roll, approved=True):
            shutil.rmtree(folder)
        catalogue.record_event(
            "promote_restarted", actor=ACTOR, roll_id=roll.id, detail={"cleared": ["outbox"]}
        )
    elif any(record.stage not in (Stage.INBOX, Stage.REJECTED) for record in records):
        # READY was written once: the stage changes come after the rename into the outbox.
        # Files at ``rejected`` alone say no such thing: a roll with nothing kept has no
        # folder, and a crash before it became ``nothing_kept`` leaves them there.
        raise OutboxConflictError(
            f"Couldn't finish promoting roll {roll.name!r}: the catalogue records it as approved "
            f"and its files as promoted, but {folder} does not exist and neither does {done}. "
            "Nothing was changed.",
            hint="The folder was removed or renamed by hand. Put it back, from a snapshot of the "
            "dataset if need be. The originals are still in the inbox.",
        )
    return _complete(
        catalogue, settings, roll, rule=rule, keep_nothing=keep_nothing, staged_for=None
    )


def _complete(
    catalogue: Catalogue,
    settings: Settings,
    roll: Roll,
    *,
    rule: Rule,
    keep_nothing: bool,
    staged_for: frozenset[int] | None,
) -> PromoteResult:
    """Bring an approved roll that has no outbox folder to ``READY``.

    The roll's decisions are frozen, so the shots read here are the ones it was
    approved with. ``staged_for`` holds the ids of the shots whose verified
    copies this run put in the staging folder, and is ``None`` when the run
    finishes another one. The staging folder is made again when it was built
    from other decisions.

    A roll with no kept shot is finished only when ``keep_nothing`` confirmed it.
    Without that it stays approved, which happens when the last keep was cleared
    while the copy ran, and the error says how to confirm.
    """
    # Nobody edits its photos any more, so nothing in the render queue is about them.
    Queue(settings).forget(roll.name)
    shots = catalogue.list_shots(roll.id)
    kept = _kept(shots, rule)
    staged = settings.staging / roll.name
    with _staging(settings, roll, approved=True):
        records = catalogue.list_files(roll_id=roll.id)
        if staged_for != kept:
            if staged.exists():
                shutil.rmtree(staged)
            _stage(settings, roll, records, kept)
        if kept:
            # The stars are frozen with the decisions, so they are read only now.
            _write_sidecars(staged, plan_sidecars(shots, records, kept).sidecars, roll.name)
            _publish(staged, settings.outbox / roll.name)
    if not kept:
        if not keep_nothing:
            raise _no_shot_kept(roll, shots, inbox=settings.inbox / roll.name)
        return _nothing_to_upload(catalogue, settings, roll, shots)
    return _finish(catalogue, settings, roll, rule=rule)


def _finish(catalogue: Catalogue, settings: Settings, roll: Roll, *, rule: Rule) -> PromoteResult:
    """Check the outbox folder against the decisions, record the stages, then write ``READY``.

    The roll is approved and its folder is in the outbox. A kept shot must be in
    the folder whole and a shot that is not kept must be absent from it: anything else is
    refused and ``READY`` is not written. A first run and a run that finishes an
    interrupted one take the same path, and a stage change already made is not
    made or logged twice.
    """
    folder = settings.outbox / roll.name
    shots = catalogue.list_shots(roll.id)
    records = catalogue.list_files(roll_id=roll.id)
    kept = _kept(shots, rule)
    stars = plan_sidecars(shots, records, kept)
    absent = _missing_from_outbox(roll, records, folder, kept, stars, verify=False)
    if absent:
        raise OutboxConflictError(
            f"Couldn't finish promoting roll {roll.name!r}: {folder} lacks "
            f"{_count(len(absent), 'file')} of its kept shots. Missing: "
            f"{', '.join(str(path) for path in absent[:3])}"
            f"{' and more' if len(absent) > 3 else ''}. {READY_MARKER} was not written.",
            hint=f"Files were removed from {folder} while promote ran. Run it again, and it "
            f"copies them from the inbox: image-roll promote {roll.name}",
        )
    promoted = [shot for shot in shots if shot.id in kept]
    not_kept = [shot for shot in shots if shot.id not in kept]
    rejected = {record.shot_id for record in records if record.stage is Stage.REJECTED}
    moves: list[tuple[int, Stage]] = []
    for shot in promoted:
        if shot.id in rejected:
            moves.append((shot.id, Stage.INBOX))
        moves.append((shot.id, Stage.PROMOTED))
    moves.extend((shot.id, Stage.REJECTED) for shot in not_kept)
    # One transaction: a commit per shot locked the review app's reads out each time (#56).
    catalogue.move_roll_files(roll.id, moves, actor=ACTOR)
    files = sum(1 for record in records if record.shot_id in kept)
    catalogue.record_event(
        "roll_promoted",
        actor=ACTOR,
        roll_id=roll.id,
        detail={
            "shots_promoted": len(promoted),
            "shots_not_kept": len(not_kept),
            "files": files,
            "keep_all": rule.keep_all,
            "outbox": str(folder),
            "sidecars_written": len(stars.sidecars),
            "stars_not_sent": [shot.key for shot in stars.own_sidecar],
        },
    )
    summary = f"{_count(len(promoted), 'shot')} ({_count(files, 'file')})"
    _write_ready(folder, f"Roll {roll.name}: {summary} promoted at {_now()}.\n")
    return PromoteResult(
        roll=roll,
        status=PromoteStatus.PROMOTED,
        outbox_path=folder,
        shots_promoted=len(promoted),
        shots_not_kept=len(not_kept),
        files_promoted=files,
        message=f"Promoted roll {roll.name!r}: {summary} copied to {folder}. It is ready for "
        f"upload.{_stars_sentence(stars)}{_not_kept_sentence(settings, roll, len(not_kept))}",
    )


def _stars_sentence(stars: StarPlan) -> str:
    """Which rated keepers reach Immich without their stars, and why. Empty for none."""
    own = stars.own_sidecar
    if not own:
        return ""
    names = [shot.key.rsplit("/", 1)[-1] for shot in own]
    more = len(names) - _NAMES_SHOWN
    shown = ", ".join(names[:_NAMES_SHOWN]) + (f" and {more} more" if more > 0 else "")
    if len(own) == 1:
        return (
            f" 1 rated shot holds an XMP sidecar of its own, so Immich gets no stars for it: "
            f"{shown}. Set its stars in Immich after the upload."
        )
    return (
        f" {len(own)} rated shots hold an XMP sidecar of their own, so Immich gets no stars "
        f"for them: {shown}. Set their stars in Immich after the upload."
    )


def _not_kept_sentence(settings: Settings, roll: Roll, not_kept: int) -> str:
    """What happens to the shots a promote did not keep, with their count. Empty for none."""
    if not_kept == 0:
        return " Every shot is kept."
    are, they = ("is", "its files are") if not_kept == 1 else ("are", "their files are")
    return (
        f" {_count(not_kept, 'shot')} {are} not kept: once the upload is recorded and the roll "
        f"is closed, {they} set aside in {settings.rejected / roll.name} and deleted "
        f"{REJECT_RETENTION.days} days later."
    )


def _nothing_to_upload(
    catalogue: Catalogue, settings: Settings, roll: Roll, shots: list[Shot]
) -> PromoteResult:
    """No shot is kept and the caller confirmed it: record that and finish the roll.

    The roll ends at ``nothing_kept`` with every file at ``rejected``, which
    upload never takes for a roll Immich holds. The files stay in the inbox
    until the close sets them aside (``image_roll.upload.close``).
    """
    catalogue.move_roll_files(roll.id, [(shot.id, Stage.REJECTED) for shot in shots], actor=ACTOR)
    catalogue.record_event(
        "nothing_to_upload",
        actor=ACTOR,
        roll_id=roll.id,
        detail={"shots_not_kept": len(shots), "keep_nothing": True},
    )
    roll = catalogue.set_roll_state(roll.id, RollState.NOTHING_KEPT, actor=ACTOR)
    why = (
        f"no shot is marked keep ({_count(len(shots), 'shot')} not kept)"
        if shots
        else "it has no shots"
    )
    return PromoteResult(
        roll=roll,
        status=PromoteStatus.NOTHING_TO_UPLOAD,
        outbox_path=None,
        shots_promoted=0,
        shots_not_kept=len(shots),
        files_promoted=0,
        message=f"Roll {roll.name!r}: {why}, so nothing was promoted and nothing will be "
        "uploaded. The catalogue records that nothing of it was kept, with every file at "
        "stage 'rejected'. Its files stay in the inbox until the roll is closed. The close "
        f"moves them to {settings.rejected / roll.name}, and they are deleted "
        f"{REJECT_RETENTION.days} days later. The next upload run closes the roll, and so "
        f"does: image-roll close {roll.name}",
    )


def _check_confirmation(roll: Roll, shots: list[Shot], keep_all: bool, keep_nothing: bool) -> None:
    """Refuse a roll under review whose decisions and ``keep_nothing`` do not agree."""
    kept = _kept(shots, Rule(keep_all=keep_all))
    if not kept and not keep_nothing:
        raise _no_shot_kept(roll, shots, inbox=None)
    if kept and keep_nothing:
        are = "is" if len(kept) == 1 else "are"
        raise ShotsKeptError(
            f"Couldn't approve roll {roll.name!r} with nothing kept: {len(kept)} of its "
            f"{_count(len(shots), 'shot')} {are} marked keep. --keep-nothing (keep_nothing in "
            "the review API) confirms a roll with no shot marked keep, and clears no keep "
            "itself. Nothing was changed.",
            hint=f"To promote the kept shots, run: image-roll promote {roll.name}. To drop "
            "the whole roll, clear every keep in the review app first, then confirm with "
            "--keep-nothing or keep_nothing.",
        )


def _no_shot_kept(roll: Roll, shots: list[Shot], *, inbox: Path | None) -> NoShotKeptError:
    """The refusal of a roll with no kept shot.

    ``inbox`` is the roll's inbox folder once the roll is approved, and ``None``
    while it is still under review.
    """
    count = _count(len(shots), "shot")
    why = f"no shot of its {count} is marked keep" if shots else "it has no shots"
    confirm = f"image-roll promote {roll.name} --keep-nothing"
    days = REJECT_RETENTION.days
    if inbox is None:
        return NoShotKeptError(
            f"Couldn't promote roll {roll.name!r}: {why}, so nothing would go to Immich and "
            f"every file of the roll would be set aside and deleted {days} days later. "
            "Nothing was changed and the roll is still under review.",
            hint="To keep a shot, mark it keep in the review app and promote again. To keep "
            f"every shot, run: image-roll promote {roll.name} --keep-all. To confirm that "
            f"nothing of the roll is kept, run: {confirm}",
            shots=len(shots),
            approved=False,
        )
    return NoShotKeptError(
        f"Couldn't finish promoting roll {roll.name!r}: {why}, so nothing would go to "
        "Immich, and nobody has confirmed that nothing of the roll is kept. The last keep "
        "was cleared while promote was copying. The roll is approved already, so its "
        "decisions are fixed. Nothing reached the outbox.",
        hint=f"To confirm that nothing of the roll is kept, run: {confirm}. Until then the "
        f"originals stay in {inbox}. Once it is confirmed and the roll is closed, they are "
        f"set aside and deleted {days} days later.",
        shots=len(shots),
        approved=True,
    )


#: The roll states promote has nothing left to do for, each as the end of a sentence.
_FINISHED: dict[RollState, str] = {
    RollState.UPLOADED: "is already uploaded",
    RollState.NOTHING_KEPT: "has nothing to upload: no shot was kept and that was confirmed",
    RollState.CLOSED: "is closed",
}


def _already(roll: Roll, outbox_path: Path | None, message: str) -> PromoteResult:
    return PromoteResult(
        roll=roll,
        status=PromoteStatus.ALREADY_PROMOTED,
        outbox_path=outbox_path,
        shots_promoted=0,
        shots_not_kept=0,
        files_promoted=0,
        message=f"{message} Nothing was changed.",
    )


def _check_untouched(roll: Roll, records: list[FileRecord], folder: Path) -> None:
    """Refuse a roll under review whose files or outbox folder say it was promoted before."""
    for record in records:
        if record.stage is not Stage.INBOX:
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
        _refuse_strangers(roll, records, folder)
        shutil.rmtree(folder)
        cleared.append("outbox")
    return cleared


def _refuse_strangers(roll: Roll, records: list[FileRecord], folder: Path) -> None:
    """Refuse an outbox folder that is no folder, or holds a file that is not the roll's.

    A sidecar promote writes for stars (ADR-0022) counts as the roll's.
    """
    known = {str(record.rel_path) for record in records}
    known |= {str(name) for name in generated_sidecars(folder, records)}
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


def _missing_from_outbox(
    roll: Roll,
    records: list[FileRecord],
    folder: Path,
    kept: frozenset[int],
    stars: StarPlan,
    *,
    verify: bool,
) -> list[PurePosixPath]:
    """What ``folder`` lacks of the kept shots, by path. Refuses a folder that holds any other
    shot.

    With ``verify`` a file that does not read back with the catalogue's checksum
    counts as missing too. A sidecar of ``stars`` that is absent or holds other bytes
    counts as missing, and so does a sidecar promote writes where ``stars`` has none:
    either way the folder is not the one the approval gives.
    """
    missing: list[PurePosixPath] = []
    for record in records:
        path = _inside(folder, record)
        if record.shot_id not in kept:
            if path.exists():
                raise OutboxConflictError(
                    f"Couldn't finish promoting roll {roll.name!r}: {folder} holds "
                    f"{record.rel_path}, a file of a shot that was not kept when the roll was "
                    f"approved. {READY_MARKER} was not written and nothing in the folder was "
                    "changed.",
                    hint="Promote copies kept shots only, so something else put the file "
                    f"there. Move it out of {folder}, then run: image-roll promote {roll.name}",
                )
        elif not path.is_file() or (verify and not _reads_back(path, record)):
            missing.append(record.rel_path)
    for name, packet in stars.sidecars.items():
        if not _holds(folder.joinpath(*name.parts), packet):
            missing.append(name)
    stray = generated_sidecars(folder, records)
    missing.extend(name for name in stray if name not in stars.sidecars)
    return missing


def _holds(path: Path, content: bytes) -> bool:
    """Whether ``path`` is a file that holds exactly ``content``."""
    try:
        return path.is_file() and path.read_bytes() == content
    except OSError:
        return False


def _reads_back(path: Path, record: FileRecord) -> bool:
    try:
        return _sha256_of(path) == record.sha256
    except OSError:
        return False


@dataclass(frozen=True, slots=True)
class Rule:
    """Which shots a promote keeps."""

    #: Every shot is kept, whatever its decision.
    keep_all: bool = False
    #: An undecided shot is kept too: the rule of a roll approved before ADR-0013.
    undecided_kept: bool = False

    def keeps(self, shot: Shot) -> bool:
        if self.keep_all or shot.decision is Decision.KEEP:
            return True
        return self.undecided_kept and shot.decision is Decision.UNDECIDED


def _kept(shots: Sequence[Shot], rule: Rule) -> frozenset[int]:
    """The ids of the shots a promote keeps under ``rule``."""
    return frozenset(shot.id for shot in shots if rule.keeps(shot))


def approved_rule(catalogue: Catalogue, roll: Roll) -> Rule:
    """The rule an approved roll was approved with, from its approving event.

    Every approval records ``undecided: not_kept`` just before it is made. An
    approving event without it, and an approved roll with no approving event,
    come from a release before ADR-0013, which kept every shot that was not
    rejected: such a roll keeps its undecided shots.
    """
    recorded = [event for event in catalogue.events(roll_id=roll.id) if event.action == APPROVING]
    detail = recorded[-1].detail if recorded else {}
    return Rule(
        keep_all=bool(detail.get("keep_all")),
        undecided_kept=detail.get("undecided") != UNDECIDED_NOT_KEPT,
    )


def kept_shots(catalogue: Catalogue, roll: Roll, shots: list[Shot]) -> frozenset[int]:
    """The ids of the shots that promote keeps, or kept, for a roll that is not finished:
    the shots marked keep while the roll is under review, and the shots the approval's
    rule keeps once it is approved.
    """
    rule = approved_rule(catalogue, roll) if roll.state is RollState.APPROVED else Rule()
    return _kept(shots, rule)


def _approved_with(catalogue: Catalogue, roll: Roll, option: str) -> bool:
    """Whether the promote that approved the roll was given ``option``. ``False`` when not
    recorded.
    """
    recorded = [event for event in catalogue.events(roll_id=roll.id) if event.action == APPROVING]
    return bool(recorded and recorded[-1].detail.get(option))


def _stage(settings: Settings, roll: Roll, records: list[FileRecord], kept: frozenset[int]) -> None:
    """Copy every file of the kept shots to the staging folder, verified and flushed."""
    source_root = settings.inbox / roll.name
    staged = settings.staging / roll.name
    for record in records:
        if record.shot_id in kept:
            _copy_verified(_inside(source_root, record), _inside(staged, record), record)
    _sync_tree(staged)


def _write_sidecars(staged: Path, sidecars: Mapping[PurePosixPath, bytes], roll_name: str) -> None:
    """Write each sidecar into the staging folder, flushed, and never over a file.

    The create fails when the name is taken, so nothing that is there, a copy of a
    catalogued file above all, is ever replaced (ADR-0022).
    """
    for name, packet in sidecars.items():
        path = staged.joinpath(*name.parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError as error:
            raise PromoteError(
                f"Couldn't write the stars of {name.with_suffix('')} into the copy of roll "
                f"{roll_name!r}: {path} already exists, and promote never writes over a file. "
                "Nothing reached the outbox.",
                hint=f"Something other than promote wrote into {staged.parent}. Run promote "
                f"again, which makes the copy afresh: image-roll promote {roll_name}",
            ) from error
        with os.fdopen(descriptor, "wb") as writer:
            writer.write(packet)
            writer.flush()
            os.fsync(writer.fileno())
    if sidecars:
        _sync_tree(staged)


@contextlib.contextmanager
def _staging(settings: Settings, roll: Roll, *, approved: bool) -> Iterator[None]:
    """Run the copy steps: on a failure, clear the staging folder and say where the roll stands.

    ``approved`` says whether the roll's decisions are frozen already. Before the
    approval a failed copy leaves the catalogue unchanged. After it the roll
    stays approved and running promote again finishes it.
    """
    staged = settings.staging / roll.name
    again = f"image-roll promote {roll.name}"
    try:
        yield
    except SourceChangedError as error:
        shutil.rmtree(staged, ignore_errors=True)
        if not approved:
            raise
        raise SourceChangedError(
            f"{error.message} The roll is approved already, so its decisions are fixed.",
            hint="Restore the original from a snapshot of the dataset or from the card, then "
            f"run: {again}",
        ) from error
    except PromoteError:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    except OSError as error:
        shutil.rmtree(staged, ignore_errors=True)
        stands = (
            "The roll is approved and its promote is not finished."
            if approved
            else "The catalogue is unchanged."
        )
        raise PromoteError(
            f"Couldn't copy roll {roll.name!r} to {staged}: {error}. Nothing reached the "
            f"outbox. {stands}",
            hint=f"Check that this user can write to {settings.outbox} and that the disk has "
            f"room, then run: {again}",
        ) from error


@contextlib.contextmanager
def _roll_lock(settings: Settings, roll: Roll) -> Iterator[None]:
    """Hold the roll's promote lock, or raise when another promote of the roll holds it.

    The lock is an exclusive ``flock`` on a file beside the catalogue. It keeps
    apart two commands, two threads, and a command and the review API. Nobody
    waits for it. The kernel drops it when its process dies, and the file is
    removed on the way out.
    """
    path = settings.promote_lock(roll.name)
    try:
        descriptor = _lock(path)
    except OSError as error:
        raise PromoteError(
            f"Couldn't promote roll {roll.name!r}: its lock file {path} could not be made or "
            f"locked ({error.strerror or error}). Nothing was changed.",
            hint=f"Check that this user can write to {path.parent}, then run: "
            f"image-roll promote {roll.name}",
        ) from error
    if descriptor is None:
        raise PromoteRunningError(
            f"Couldn't promote roll {roll.name!r}: another promote of this roll is running "
            f"(it holds the lock {path}). Nothing was changed.",
            hint="Wait for it to finish. If the roll is then still not promoted, run: "
            f"image-roll promote {roll.name}. The lock ends with the process that holds it, "
            "so a promote that died does not keep it.",
        )
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.unlink()
        os.close(descriptor)


def _lock(path: Path) -> int | None:
    """A descriptor that holds the lock on ``path``, or ``None`` when another one holds it."""
    while True:
        descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # The last holder removes the file on its way out. A lock on a removed file
            # keeps nobody out, so only a lock on the file that is there now counts.
            held = os.fstat(descriptor)
            current = path.stat()
            if (held.st_dev, held.st_ino) == (current.st_dev, current.st_ino):
                return descriptor
        except BlockingIOError:
            os.close(descriptor)
            return None
        except FileNotFoundError:
            pass
        except BaseException:
            os.close(descriptor)
            raise
        os.close(descriptor)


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
            "it, clear its shot's keep in the review app. Then run promote again.",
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
            "promote the roll without it, clear its shot's keep in the review app. Then run "
            "promote again.",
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
    """The SHA-256 of a copy as the dataset holds it, not as this machine remembers it (#73)."""
    return sha256_from_storage(path)


def _publish(staged: Path, folder: Path) -> None:
    """Move the verified copy into the outbox in one step."""
    staged.rename(folder)
    _sync(folder.parent)


def _write_ready(folder: Path, text: str) -> None:
    """Write ``READY``, then nudge the outbox. Nothing may follow: the upload unit starts on it.

    ``folder`` is the roll's folder in the outbox, so its parent is the outbox.
    """
    (folder / READY_MARKER).write_text(text)
    _nudge_outbox(folder.parent)


def _nudge_outbox(outbox: Path) -> None:
    """Make and remove a dot file in the outbox, so the systemd path unit checks its glob (#43).

    The path unit's glob is ``20_outbox/*/READY``. systemd watches the deepest folder
    of it that exists, ``20_outbox/`` itself. It checks the glob when the unit starts,
    when the service it starts goes inactive, and on any event on that folder.
    ``READY`` written inside a roll folder triggers none of these, and the rename of
    the roll folder into the outbox comes before ``READY``. Creating a file in the
    outbox raises ``IN_CREATE`` there after ``READY`` exists. systemd v252 and v257
    both watch for ``IN_CREATE``; v257 no longer watches ``IN_ATTRIB``, so a change to
    the folder's times is not enough.

    The file's name starts with :data:`NUDGE_PREFIX`. A dot name matches no glob of
    the path unit and every reader of the outbox skips it, so one that a crash leaves
    behind is harmless. A nudge that fails does not fail the promote: ``READY`` is
    written, and ``image-roll-upload.timer`` starts the upload within its interval.
    """
    try:
        descriptor, name = tempfile.mkstemp(dir=outbox, prefix=NUDGE_PREFIX)
    except OSError as error:
        logger.warning(
            "READY is written, but no file could be made in the outbox folder %s (%s), so "
            "the upload path unit may not see it. image-roll-upload.timer starts the upload "
            "at its next run, every 15 minutes from 09:00 to 23:45. To start it now: "
            "systemctl start image-roll-upload.service",
            outbox,
            error.strerror or error,
        )
        return
    with contextlib.suppress(OSError):
        os.close(descriptor)
    try:
        Path(name).unlink()
    except OSError as error:
        logger.warning(
            "The upload path unit was nudged, but its file %s could not be removed (%s). "
            "Every reader of the outbox skips a dot file, so it is harmless: remove it by "
            "hand.",
            name,
            error.strerror or error,
        )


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
