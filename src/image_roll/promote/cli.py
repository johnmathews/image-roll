"""``image-roll promote``: copy a reviewed roll's kept shots to the outbox."""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from image_roll.catalogue.models import REJECT_RETENTION
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import promote_roll

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "promote",
        help="Copy the shots marked keep of a reviewed roll to the outbox and mark it ready "
        f"for upload. Every other shot is set aside at the close and deleted "
        f"{REJECT_RETENTION.days} days later.",
    )
    parser.add_argument("roll", help="the roll's name, for example 2026-12-01_x100vi_01")
    whole_roll = parser.add_mutually_exclusive_group()
    whole_roll.add_argument(
        "--keep-all",
        action="store_true",
        help="keep every shot, marked keep or not (the fallback when culling broke)",
    )
    whole_roll.add_argument(
        "--keep-nothing",
        action="store_true",
        help="confirm that no shot of the roll is marked keep: nothing is uploaded, and the "
        f"close sets every file aside for deletion after {REJECT_RETENTION.days} days. "
        "Promote refuses such a roll without it. It clears no keep itself",
    )
    parser.set_defaults(handler=run_promote)


def run_promote(args: argparse.Namespace, settings: Settings) -> int:
    """Promote one roll and say what happened. Promoting twice is a no-op that says so.

    A roll with no kept shot raises ``NoShotKeptError`` unless ``--keep-nothing`` confirms it.
    """
    with Catalogue.open(settings.catalogue_db) as catalogue:
        result = promote_roll(
            catalogue, settings, args.roll, keep_all=args.keep_all, keep_nothing=args.keep_nothing
        )
    print(result.message)
    return 0
