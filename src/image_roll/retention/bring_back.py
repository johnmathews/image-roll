"""Bring a closed roll's photos back under review (ADR-0051).

For a roll that was approved too early, or only to try the app. The shots that were
not kept become a new roll with nothing decided. The shots that were kept stay as they
are, in Immich and in ``library/``, and the old roll retires with them.

No file is copied, changed or deleted: the roll's folder is renamed from
``_rejected/<old>/`` to ``00_inbox/<new>/``. The catalogue changes first, in one
transaction, and the folder follows. From that commit on the files are at stage
``inbox``, so no sweep can delete them. A run that stops between the two is finished by
the next one: the new roll's first event names the old roll.
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, FileRecord, Roll, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.run import (
    differences,
    flush_folder,
    make_read_only,
    next_roll_name,
    still_set_aside,
)
from image_roll.preview_cache import drop_roll, what_was_left
from image_roll.upload.archive import library_lock
from image_roll.upload.close import set_aside_folder

#: Who the event log names for the change.
ACTOR = "bring-back"

_NAMES_SHOWN = 3
_COUNTER = re.compile(r"_\d+$")


class BringBackError(ImageRollError):
    """A roll was not brought back, or not to the end. The message says where its files are."""


@dataclass(frozen=True, slots=True)
class BringBackPlan:
    """What bringing a roll back would do. Nothing is changed yet."""

    old_name: str
    #: The shots and files that come back.
    shots: int
    files: int
    #: The shots that were kept. They stay where they are.
    kept: int
    #: Where those files are now.
    folder: Path
    #: The new roll, when an earlier run made it. This run does what is left.
    unfinished: Roll | None = None


@dataclass(frozen=True, slots=True)
class BroughtBack:
    """What :func:`bring_back` did."""

    roll: Roll
    folder: Path
    shots: int
    files: int
    #: What a person should know and need not act on at once.
    warnings: tuple[str, ...] = ()


def plan_bring_back(catalogue: Catalogue, settings: Settings, roll_name: str) -> BringBackPlan:
    """What bringing back the roll named ``roll_name`` would do. Changes nothing.

    Raises :class:`~image_roll.catalogue.store.RollNotReturnableError` for a roll the
    catalogue refuses, :class:`~image_roll.catalogue.store.UnknownRollError` for an unknown
    one and :class:`BringBackError` when the folder is not what the catalogue lists.
    """
    aside = set_aside_folder(settings, roll_name)
    new = catalogue.brought_back_as(roll_name)
    if new is not None:
        # A roll that was approved while its folder waited needs the folder to go on.
        folder = still_set_aside(settings, catalogue, new)
        if folder is None and new.state in REVIEWABLE_ROLL_STATES:
            folder = settings.inbox / new.name
        if folder is None:
            raise BringBackError(
                f"Roll {roll_name!r} was already brought back, as roll {new.name!r}. Nothing "
                "was changed.",
                hint=f"Open {new.name} in the app.",
            )
        files = catalogue.list_files(roll_id=new.id)
        _check_folders(settings, roll_name, folder, files)
        return BringBackPlan(
            roll_name, _shots(files), len(files), kept=0, folder=folder, unfinished=new
        )
    old = catalogue.get_roll(roll_name)
    catalogue.check_returnable(old.id)
    records = catalogue.list_files(roll_id=old.id)
    files = [record for record in records if record.stage is Stage.SET_ASIDE]
    _check_folders(settings, roll_name, aside, files)
    kept = _shots(records) - _shots(files)
    return BringBackPlan(roll_name, _shots(files), len(files), kept, aside)


def bring_back(catalogue: Catalogue, settings: Settings, roll_name: str) -> BroughtBack:
    """Bring back the roll named ``roll_name`` and return the new roll.

    Holds the lock of the archive, the close and the sweep, so none of them runs meanwhile.
    Raises what :func:`plan_bring_back` raises, and :class:`BringBackError` when the folder
    could not be moved: the same command then finishes the job.
    """
    with library_lock(settings):
        plan = plan_bring_back(catalogue, settings, roll_name)
        new = plan.unfinished
        if new is None:
            old = catalogue.get_roll(roll_name)
            name = next_roll_name(_COUNTER.sub("", old.name) + "_", settings, catalogue)
            new = catalogue.bring_back_roll(old.id, name, actor=ACTOR)
        final = settings.inbox / new.name
        if plan.folder != final:
            _move_back(plan.folder, final, roll_name)
        warnings: list[str] = []
        if not make_read_only(final):
            warnings.append(
                f"{final} could not be made read-only: the filesystem refused or ignored the "
                "permission change. Its files are complete."
            )
        left = what_was_left(drop_roll(settings, roll_name), roll_name)
    if left is not None:
        warnings.append(left)
    return BroughtBack(new, final, plan.shots, plan.files, tuple(warnings))


def _check_folders(
    settings: Settings, roll_name: str, folder: Path, files: Sequence[FileRecord]
) -> None:
    """Refuse unless ``folder`` holds exactly ``files`` and can be renamed into the inbox.

    Sizes are compared, as ingest does for a copy it knows. Promote reads every byte of a
    kept file against its checksum before anything is sent.
    """
    why = f"Couldn't bring back roll {roll_name!r}: "
    if folder.is_symlink() or not folder.is_dir():
        raise BringBackError(
            f"{why}its folder {folder} is not there. Nothing was changed.",
            hint=f"Check that the dataset is mounted: findmnt {settings.photos_root}. If the "
            "folder was moved, put it back, then run the command again.",
        )
    try:
        wrong = differences(folder, {record.rel_path: record.size for record in files})
        one_disk = folder.stat().st_dev == settings.inbox.stat().st_dev
    except OSError as error:
        raise BringBackError(
            f"{why}{folder} or {settings.inbox} could not be read "
            f"({error.strerror or error}). Nothing was changed.",
            hint="Check that the dataset is mounted and answers, then run the command again.",
        ) from error
    if wrong:
        more = f" and {len(wrong) - _NAMES_SHOWN} more" if len(wrong) > _NAMES_SHOWN else ""
        raise BringBackError(
            f"{why}{folder} does not hold what the catalogue lists "
            f"({', '.join(wrong[:_NAMES_SHOWN])}{more}). Nothing was changed.",
            hint="Put back what is missing from a snapshot of the dataset, or move out what "
            "does not belong, then run the command again.",
        )
    if not one_disk:
        raise BringBackError(
            f"{why}{folder.parent} and {settings.inbox} are on two file systems, so the folder "
            "can't be moved in one step. Nothing was changed.",
            hint="Keep every pipeline folder on one dataset (docs/runbook.md §2).",
        )


def _move_back(aside: Path, final: Path, roll_name: str) -> None:
    """Rename the set-aside folder into the inbox. The catalogue has the new roll already."""
    try:
        if os.path.lexists(final):
            # A rename would replace an empty folder without a word.
            raise FileExistsError(f"{final} already exists")
        # A folder can be moved into another only where its owner may write to it.
        aside.chmod(stat.S_IMODE(aside.stat().st_mode) | stat.S_IWUSR)
        aside.rename(final)
    except OSError as error:
        raise BringBackError(
            f"Couldn't finish bringing back roll {roll_name!r}: moving {aside} to {final} "
            f"failed ({error}). The catalogue has the new roll {final.name!r}, and its files "
            f"are complete in {aside}. Nothing deletes them there.",
            hint=f"Check that nothing sits at {final} and that this user can write to "
            f"{final.parent} and {aside.parent}. Then run: image-roll bring-back {roll_name}",
        ) from error
    flush_folder(final.parent)
    flush_folder(aside.parent)


def _shots(files: Sequence[FileRecord]) -> int:
    return len({record.shot_id for record in files})
