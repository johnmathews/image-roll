"""``image-roll finish``: what the finished photos of edits wait for, and another try."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from image_roll.catalogue.finished import FinishedPhoto, PhotoState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.make import wake_if_due
from image_roll.finished.status import (
    NOT_STARTED,
    NOT_STARTED_HINT,
    Standing,
    needs_this_recipe,
    retry,
    standing,
)

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

#: Who the event log names: a person ran the command.
ACTOR = "finish"
_USAGE = "Use: image-roll finish [<roll>], or: image-roll finish <roll> --retry [--with-new-recipe]"


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "finish",
        help="Show which finished photos of edits wait or failed, and have the failed ones of a "
        "roll tried again.",
        description="A kept photo with an edit gets one more photo in Immich, on top of its "
        "originals. The server makes and sends them by itself once the roll is closed. This shows "
        "what is still to come, and what failed and why. It makes and sends nothing itself.",
    )
    parser.add_argument("roll", nargs="?", help="the roll's name. Without it: every roll")
    parser.add_argument(
        "--retry",
        action="store_true",
        help="put the roll's failed photos back, for the server to try again",
    )
    parser.add_argument(
        "--with-new-recipe",
        action="store_true",
        help="with --retry: also those whose recipe or preset the server no longer has. They are "
        "made with what it has today, and can look different from what was approved",
    )
    parser.set_defaults(handler=run_finish)


def run_finish(args: argparse.Namespace, settings: Settings) -> int:
    """Say how the photos stand, after a retry when one is asked for. 0 also when some failed."""
    if (args.retry and args.roll is None) or (args.with_new_recipe and not args.retry):
        raise ImageRollError(
            "Couldn't try again: "
            + ("--with-new-recipe goes with --retry." if args.roll else "--retry needs a roll."),
            hint=_USAGE,
        )
    with Catalogue.open(settings.catalogue_db) as catalogue:
        photos = catalogue.finished_photos(args.roll)
        if args.roll is not None and not photos:
            catalogue.get_roll(args.roll)  # Raises for a name that no roll has.
            print(
                f"Roll {args.roll} has no finished photos: it is not approved yet, or no kept "
                "photo of it has an edit."
            )
            return 0
        if args.retry:
            retried = retry(
                settings, catalogue, args.roll, actor=ACTOR, with_new_recipe=args.with_new_recipe
            )
            print(f"To be tried again: {len(retried.again)}. Still failed: {len(retried.left)}.")
            photos = catalogue.finished_photos(args.roll)
    if args.retry:
        wake_if_due(settings)
    _print_all(settings, photos, every_roll=args.roll is None)
    return 0


def _print_all(settings: Settings, photos: Sequence[FinishedPhoto], *, every_roll: bool) -> None:
    by_roll: dict[str, list[FinishedPhoto]] = {}
    for photo in photos:
        by_roll.setdefault(photo.roll, []).append(photo)
    waits_until: datetime | None = None
    listed, not_started = 0, False
    for roll, theirs in by_roll.items():
        if every_roll and all(photo.state is PhotoState.IN_IMMICH for photo in theirs):
            continue
        listed += 1
        found = standing(settings, theirs)
        waits_until = waits_until or found.waits_until
        not_started = not_started or found.not_started
        _print_roll(settings, roll, found)
    if not listed:
        print("Every finished photo is in Immich.")
    if waits_until is not None:
        print(f"Nothing is made or sent before {_clock(settings, waits_until)}.")
    if not_started:
        print(f"{NOT_STARTED} {NOT_STARTED_HINT}")
    if every_roll:
        bound = sum(needs_this_recipe(photo) for photo in photos)
        print(
            "No photo waits for this version's recipe: a version with another one can be installed."
            if not bound
            else f"Still to be made with this version's recipe: {bound}. Install a version with "
            "another recipe only when there are none."
        )


def _print_roll(settings: Settings, roll: str, found: Standing) -> None:
    print(
        f"Roll {roll}: {found.in_immich} in Immich, {found.making} being made, "
        f"{found.waiting} waiting, {len(found.failed)} failed."
    )
    for photo in found.failed:
        again = "Not tried again by itself."
        if photo.next_try_at is not None:
            again = f"Tried again by itself after {_clock(settings, photo.next_try_at)}."
            if photo.next_try_at <= datetime.now(UTC):
                again = "Tried again with the next run of the upload or the render queue."
        print(f"  {photo.name}: failed ({photo.fault}). {photo.why} {again}")


def _clock(settings: Settings, moment: datetime) -> str:
    """The time by the owner's clock."""
    return moment.astimezone(settings.quiet_hours.zone).strftime("%Y-%m-%d %H:%M %Z")
