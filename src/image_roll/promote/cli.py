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
        help="Copy a reviewed roll's kept shots to the outbox and mark it ready for upload.",
    )
    parser.add_argument("roll", help="the roll's name, for example 2026-12-01_x100vi_01")
    whole_roll = parser.add_mutually_exclusive_group()
    whole_roll.add_argument(
        "--keep-all",
        action="store_true",
        help="promote every shot, rejected ones included (the fallback when culling broke)",
    )
    whole_roll.add_argument(
        "--reject-all",
        action="store_true",
        help="confirm that every shot of the roll is rejected: nothing is uploaded, and the "
        f"close sets every file aside for deletion after {REJECT_RETENTION.days} days. "
        "Promote refuses such a roll without it. It rejects no shot itself",
    )
    parser.set_defaults(handler=run_promote)


def run_promote(args: argparse.Namespace, settings: Settings) -> int:
    """Promote one roll and say what happened. Promoting twice is a no-op that says so.

    A roll with no kept shot raises ``NoShotKeptError`` unless ``--reject-all`` confirms it.
    """
    with Catalogue.open(settings.catalogue_db) as catalogue:
        result = promote_roll(
            catalogue, settings, args.roll, keep_all=args.keep_all, reject_all=args.reject_all
        )
    print(result.message)
    return 0
