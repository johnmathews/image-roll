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
import glob
from dataclasses import dataclass
from pathlib import Path

from image_roll.catalogue.models import Decision, RetiredRoll, Roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings

#: Who the event log names for a removal.
ACTOR = "remove-roll"


@dataclass(frozen=True, slots=True)
class RemovalPlan:
    """What removing a roll would take out of the catalogue. Nothing is changed yet."""

    roll: Roll
    shots: int
    files: int
    #: How many shots carry a keep or a reject. Those decisions are lost.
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


def plan_removal(catalogue: Catalogue, settings: Settings, roll_name: str) -> RemovalPlan:
    """What removing the roll named ``roll_name`` would do. Changes nothing.

    Raises :class:`~image_roll.catalogue.store.RollNotRemovableError` for a roll
    that is past review, and
    :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown one.
    """
    roll = catalogue.get_roll(roll_name)
    catalogue.check_removable(roll.id)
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
    (``Catalogue.remove_roll``). Then the roll's cached previews are removed.
    The roll's folder is never opened.
    """
    roll = catalogue.get_roll(roll_name)
    folder = _folder(settings, roll.name)
    record = catalogue.remove_roll(roll.id, actor=ACTOR)
    return Removal(record=record, folder=folder, previews_removed=_drop_previews(settings, roll))


def _folder(settings: Settings, roll_name: str) -> Path | None:
    """Where the roll's files are: the inbox, or the work folder of an ingest that stopped."""
    for place in (settings.inbox / roll_name, settings.incoming / roll_name):
        if place.is_dir():
            return place
    return None


def _drop_previews(settings: Settings, roll: Roll) -> int:
    """Remove the roll's cached previews, of every cache version. Returns how many went.

    A preview is ``previews/<cache version>/<roll>/<checksum>.<size>.jpg``. Only
    regular files directly in such a folder go, then the folder when it is
    empty. A cache that cannot be changed is left: it is no record of anything.
    """
    removed = 0
    for folder in sorted(settings.previews.glob(f"*/{glob.escape(roll.name)}")):
        if folder.is_symlink() or not folder.is_dir():
            continue
        with contextlib.suppress(OSError):
            for path in sorted(folder.iterdir()):
                if path.is_file() and not path.is_symlink():
                    path.unlink()
                    removed += 1
            folder.rmdir()
    return removed
