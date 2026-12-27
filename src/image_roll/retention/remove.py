"""Remove a roll from the catalogue while it is under review (ADR-0003 section 5).

For a roll that should never have been ingested: the wrong card, test files. Its
rows leave the catalogue, its name stays taken and its cached previews go. Not
one file of the roll is touched: the folder stays where it is, and the caller
is told where, because nothing in the catalogue points at it any more.

A roll that is approved or further is refused: from the approval on, the
catalogue is the record of where each file went.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from image_roll.catalogue.models import Decision, RetiredRoll, Roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.run import still_set_aside
from image_roll.preview_cache import drop_roll, what_was_left

#: Who the event log names for a removal.
ACTOR = "remove-roll"


class RollBusyError(ImageRollError):
    """Another step of the roll is not finished, so the roll is not removed now."""


@dataclass(frozen=True, slots=True)
class RemovalPlan:
    """What removing a roll would take out of the catalogue. Nothing is changed yet."""

    roll: Roll
    shots: int
    files: int
    #: How many shots carry a decision: a keep, or a ``reject`` from an earlier release. Those
    #: decisions are lost.
    decided: int
    #: The roll's folder on the dataset, or ``None`` when it is in neither place.
    folder: Path | None


@dataclass(frozen=True, slots=True)
class Removal:
    """What :func:`remove_roll` did."""

    #: What the catalogue keeps of the roll: its name, its counts and each file's checksum.
    record: RetiredRoll
    #: The roll's folder, left exactly as it was. ``None`` when there was none.
    folder: Path | None
    previews_removed: int
    #: What the clean-up of the cache skipped, as a sentence. ``None`` when it skipped nothing.
    previews_left: str | None = None


def plan_removal(catalogue: Catalogue, settings: Settings, roll_name: str) -> RemovalPlan:
    """What removing the roll named ``roll_name`` would do. Changes nothing.

    Raises :class:`~image_roll.catalogue.store.RollNotRemovableError` for a roll
    that is past review, :class:`RollBusyError` for one whose bring-back stopped half way, and
    :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown one.
    """
    roll = catalogue.get_roll(roll_name)
    catalogue.check_removable(roll.id)
    _check_not_coming_back(catalogue, settings, roll)
    shots = catalogue.list_shots(roll.id)
    return RemovalPlan(
        roll=roll,
        shots=len(shots),
        files=len(catalogue.list_files(roll_id=roll.id)),
        decided=sum(shot.decision is not Decision.UNDECIDED for shot in shots),
        folder=_folder(settings, roll.name),
    )


def remove_roll(catalogue: Catalogue, settings: Settings, roll_name: str) -> Removal:
    """Remove the roll named ``roll_name`` from the catalogue and say what was left.

    The catalogue checks the roll and removes its rows in one transaction
    (``Catalogue.remove_roll``), under the lock a promote of the roll holds:
    :class:`RollBusyError` when a promote is running. Then the roll's cached previews are removed.
    The roll's folder is never opened. A cached file that cannot be removed is left and named
    in the result: the cache is no record of anything.
    """
    roll = catalogue.get_roll(roll_name)
    _check_not_coming_back(catalogue, settings, roll)
    folder = _folder(settings, roll.name)
    with _promote_lock(settings, roll):
        record = catalogue.remove_roll(roll.id, actor=ACTOR)
    dropped = drop_roll(settings, roll.name)
    return Removal(
        record=record,
        folder=folder,
        previews_removed=dropped.removed,
        previews_left=what_was_left(dropped, roll.name),
    )


def _check_not_coming_back(catalogue: Catalogue, settings: Settings, roll: Roll) -> None:
    """Refuse a roll whose folder still waits in ``_rejected/``: with its rows gone, nothing
    would say whose photos those are."""
    waiting = still_set_aside(settings, catalogue, roll)
    if waiting is not None:
        raise RollBusyError(
            f"Couldn't remove roll {roll.name!r}: it was being brought back from roll "
            f"{waiting.name!r}, and its photos are still in {waiting}. Nothing was removed.",
            hint=f"Finish that first: image-roll bring-back {waiting.name}. Then run: "
            f"image-roll remove-roll {roll.name}",
        )


@contextlib.contextmanager
def _promote_lock(settings: Settings, roll: Roll) -> Iterator[None]:
    """Hold the lock a promote of this roll holds, or raise when a promote has it.

    Promote is the one step that takes a lock per roll: an exclusive ``flock`` on
    ``Settings.promote_lock``, never waited for, with the file removed on the way
    out (``image_roll.promote.promote``). The pipeline's parts do not import
    each other's internals, so the same few lines are here. Analysis and upload
    take no lock per roll: a removal beside an analysis is settled by the
    catalogue's transactions, and an upload never touches a roll under review.
    """
    path = settings.promote_lock(roll.name)
    descriptor: int | None = None
    try:
        while descriptor is None:
            opened = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                fcntl.flock(opened, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # The last holder removes the file on its way out, and a lock on a removed
                # file keeps nobody out: only a lock on the file that is there now counts.
                held, current = os.fstat(opened), path.stat()
                if (held.st_dev, held.st_ino) == (current.st_dev, current.st_ino):
                    descriptor = opened
            except FileNotFoundError:
                pass
            finally:
                if descriptor is None:
                    os.close(opened)
    except BlockingIOError as error:
        raise RollBusyError(
            f"Couldn't remove roll {roll.name!r}: a promote of this roll is running (it holds "
            f"the lock {path}). Nothing was removed.",
            hint="Wait for the promote to finish. A roll it approved can no longer be removed. "
            f"If the roll is then still under review, run: image-roll remove-roll {roll.name}",
        ) from error
    except OSError as error:
        raise RollBusyError(
            f"Couldn't remove roll {roll.name!r}: its lock file {path} could not be made or "
            f"locked ({error.strerror or error}). Nothing was removed.",
            hint=f"Check that this user can write to {path.parent}, then run: "
            f"image-roll remove-roll {roll.name}",
        ) from error
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.unlink()
        os.close(descriptor)


def _folder(settings: Settings, roll_name: str) -> Path | None:
    """Where the roll's files are: the inbox, or the work folder of an ingest that stopped."""
    for place in (settings.inbox / roll_name, settings.incoming / roll_name):
        if place.is_dir():
            return place
    return None
