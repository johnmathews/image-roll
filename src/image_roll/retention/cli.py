"""``image-roll sweep``, ``image-roll remove-roll`` and ``image-roll bring-back``.

``sweep`` is the daily retention run: it closes every roll that is ready,
deletes the files that were set aside 14 days ago or more, and retires the
rolls that have nothing left to do. ``remove-roll`` backs a roll out of the
catalogue while it is still under review. ``bring-back`` puts the photos that a
closed roll did not keep under review again, as a new roll.
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from image_roll.catalogue.models import REJECT_RETENTION, REVIEWABLE_ROLL_STATES
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_CATALOGUE_DB, Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.notify import NotificationError, send
from image_roll.retention import sweep as sweep_module
from image_roll.retention.bring_back import (
    BringBackPlan,
    BroughtBack,
    bring_back,
    plan_bring_back,
)
from image_roll.retention.remove import Removal, RemovalPlan, plan_removal, remove_roll
from image_roll.retention.sweep import SweepError, SweepResult

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

#: How many left files a notification names before it only counts the rest.
_NAMES_SHOWN = 5


def register(subparsers: Subparsers) -> None:
    sweep = subparsers.add_parser(
        "sweep",
        help="Close every roll that is ready, delete the files that were set aside "
        f"{REJECT_RETENTION.days} days ago or more, and retire finished rolls. The systemd "
        "timer runs it every day.",
    )
    sweep.add_argument(
        "--dry-run",
        action="store_true",
        help="make the same selection and the same checks, print the same list, and change nothing",
    )
    sweep.set_defaults(handler=run_sweep)
    remove = subparsers.add_parser(
        "remove-roll",
        help="Remove a roll from the catalogue while it is under review (not yet approved). "
        "Its files are left exactly where they are.",
    )
    remove.add_argument("roll", help="the roll's name, for example 2026-12-01_x100vi_01")
    remove.add_argument("--yes", action="store_true", help="do not ask before removing the roll")
    remove.set_defaults(handler=run_remove_roll)
    back = subparsers.add_parser(
        "bring-back",
        help="Put the photos that a closed roll did not keep under review again, as a new "
        "roll, before the sweep deletes them. The photos that were kept stay as they are.",
    )
    back.add_argument("roll", help="the closed roll's name, for example 2026-12-01_x100vi_01")
    back.add_argument("--yes", action="store_true", help="do not ask before bringing it back")
    back.set_defaults(handler=run_bring_back)


def run_sweep(args: argparse.Namespace, settings: Settings) -> int:
    """Run the sweep, print what it did, and notify when it deleted something or failed.

    Exits non-zero when anything that should have gone, closed or retired did
    not. A dry run never notifies.
    """
    dry_run: bool = args.dry_run
    try:
        _check_catalogue(settings, "run the retention sweep")
        with Catalogue.open(settings.catalogue_db) as catalogue:
            result = sweep_module.sweep(catalogue, settings, dry_run=dry_run)
    except ImageRollError as error:
        if not dry_run:
            _notify(settings, f"image-roll sweep failed. {error.message}")
        raise
    except Exception as error:
        if not dry_run:
            _notify(
                settings,
                f"image-roll sweep failed. An unexpected error stopped it "
                f"({type(error).__name__}). The command's output has the details: "
                "journalctl -u image-roll-sweep -e",
            )
        raise
    for line in sweep_module.report(result):
        print(line, flush=True)
    if result.worth_telling and not dry_run:
        _notify(settings, notification(result))
    return 0 if result.ok else 1


def notification(result: SweepResult) -> str:
    """The summary line, and the files that were left when there are any."""
    lines = [sweep_module.summary(result)]
    left = [each.name for each in result.left_in_place]
    lines.extend(f"Left: {name}" for name in left[:_NAMES_SHOWN])
    if len(left) > _NAMES_SHOWN:
        lines.append(f"and {len(left) - _NAMES_SHOWN} more")
    return "\n".join(lines)


def run_remove_roll(args: argparse.Namespace, settings: Settings) -> int:
    """Remove one roll from the catalogue, after a yes. Exits 1 when the answer is no."""
    _check_catalogue(settings, f"remove roll {args.roll!r}")
    with Catalogue.open(settings.catalogue_db) as catalogue:
        plan = plan_removal(catalogue, settings, args.roll)
        for line in _planned(plan):
            print(line, flush=True)
        if not args.yes and not _confirmed(
            f"Remove roll {plan.roll.name} from the catalogue?",
            unasked=f"Couldn't ask whether to remove roll {plan.roll.name!r}",
            nothing="Nothing was removed.",
            without=f"To remove the roll without the question, run: image-roll remove-roll "
            f"{plan.roll.name} --yes",
        ):
            print("Nothing was removed.")
            return 1
        removal = remove_roll(catalogue, settings, args.roll)
    for line in _removed(plan, removal):
        print(line)
    if removal.previews_left is not None:
        print(f"warning: {removal.previews_left}", file=sys.stderr)
    return 0


def run_bring_back(args: argparse.Namespace, settings: Settings) -> int:
    """Bring one closed roll back under review, after a yes. Exits 1 when the answer is no."""
    _check_catalogue(settings, f"bring back roll {args.roll!r}")
    with Catalogue.open(settings.catalogue_db) as catalogue:
        plan = plan_bring_back(catalogue, settings, args.roll)
        for line in _coming_back(plan):
            print(line, flush=True)
        if not args.yes and not _confirmed(
            f"Bring back roll {plan.old_name}?",
            unasked=f"Couldn't ask whether to bring back roll {plan.old_name!r}",
            nothing="Nothing was changed.",
            without=f"To go on without the question, run: image-roll bring-back "
            f"{plan.old_name} --yes",
        ):
            print("Nothing was changed.")
            return 1
        done = bring_back(catalogue, settings, args.roll)
    for line in _came_back(plan, done):
        print(line)
    for warning in done.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


def _confirmed(question: str, *, unasked: str, nothing: str, without: str) -> bool:
    try:
        answer = input(f"{question} Type yes to go on: ")
    except EOFError as error:
        raise ImageRollError(
            f"{unasked}: the command has no terminal to read the answer from. {nothing}",
            hint=without,
        ) from error
    return answer.strip().lower() in ("y", "yes")


def _coming_back(plan: BringBackPlan) -> list[str]:
    what = f"{_count(plan.shots, 'shot')}, {_count(plan.files, 'file')}"
    if plan.unfinished is not None:
        return [
            f"An earlier run made roll {plan.unfinished.name!r} from {plan.old_name!r} ({what}). "
            "This run does what that one left."
        ]
    return [
        f"Roll {plan.old_name!r} did not keep {what}. They become a new roll with nothing decided.",
        f"Its {_count(plan.kept, 'kept shot')} {'stays' if plan.kept == 1 else 'stay'} in "
        "Immich and in the library. The old roll leaves the catalogue, with its decisions and "
        "history."
        if plan.kept
        else "The old roll leaves the catalogue, with its history.",
    ]


def _came_back(plan: BringBackPlan, done: BroughtBack) -> list[str]:
    if done.roll.state not in REVIEWABLE_ROLL_STATES:
        return [
            f"Moved the files of roll {done.roll.name!r} to {done.folder}. The roll was approved "
            f"while they waited (it is {done.roll.state}), so what it did not keep is set aside "
            "again when it closes, and deleted "
            f"{REJECT_RETENTION.days} days later.",
            f"To review them, wait until it is closed, then run: image-roll bring-back "
            f"{done.roll.name}",
        ]
    return [
        f"Brought back {_count(done.shots, 'shot')} ({_count(done.files, 'file')}) of roll "
        f"{plan.old_name!r} as roll {done.roll.name!r}. Its files are in {done.folder}, and the "
        "sweep no longer deletes them.",
        f"Next, analyse it for its previews: image-roll analyse {done.roll.name}",
    ]


def _planned(plan: RemovalPlan) -> list[str]:
    lines = [
        f"Roll {plan.roll.name!r} is {plan.roll.state}: {_count(plan.shots, 'shot')}, "
        f"{_count(plan.files, 'file')}.",
        "Removing it takes its rows out of the catalogue. Its "
        f"{_count(plan.decided, 'decision')}, its analysis results and its history are lost. "
        "Its files are not touched.",
    ]
    return lines


def _removed(plan: RemovalPlan, removal: Removal) -> list[str]:
    name = removal.record.name
    lines = [
        f"Removed roll {name!r} from the catalogue: {_count(removal.record.shots, 'shot')}, "
        f"{_count(removal.record.files_removed, 'file')}, {_count(plan.decided, 'decision')}. "
        "The name is never given to another roll."
    ]
    if removal.previews_removed:
        lines.append(f"Removed its {_count(removal.previews_removed, 'cached preview')}.")
    folder = removal.folder
    if folder is None:
        lines.append(
            "No folder of the roll is on the dataset, so nothing is left to tidy. A card "
            "that holds its files can be ingested again."
        )
        return lines
    lines.extend(
        [
            f"Its files were not touched. They are in {folder}, which belongs to no roll "
            "now. Nothing deletes that folder for you.",
            f"  To import the files again, as a new roll:  image-roll ingest {folder}",
            f"  To discard them:  chmod -R u+w {folder} && rm -r {folder}",
            "The card they came from can be ingested again too. After either ingest the "
            "folder is a second copy: discard it the same way.",
        ]
    )
    return lines


def _check_catalogue(settings: Settings, doing: str) -> None:
    """Refuse to run against a dataset that is not there.

    Opening a catalogue that does not exist creates an empty one. When the
    dataset is a mount that is down, that file would land on the disk
    underneath, and the command would report a clean run over nothing.
    """
    if not settings.catalogue_db.is_file():
        raise SweepError(
            f"Couldn't {doing}: there is no catalogue at {settings.catalogue_db}. Nothing "
            "was changed.",
            hint=f"Check that the dataset is mounted and that {ENV_CATALOGUE_DB}, when set, "
            "names the right file. If the dataset is new, run `image-roll init` once.",
        )


def _notify(settings: Settings, message: str) -> None:
    """Send a notification when a URL is set. A failure to send is a warning, never an error."""
    if settings.ntfy_url is None:
        return
    try:
        send(settings.ntfy_url, message)
    except NotificationError as error:
        print(f"warning: {error}", file=sys.stderr)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
