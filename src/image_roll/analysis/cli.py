"""``image-roll analyse``: analyse a roll, every pending roll, or re-rank a roll."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from image_roll.analysis.errors import AnalysisError
from image_roll.analysis.run import RollSummary, analyse_roll, pending_rolls, rerank_roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "analyse",
        help="Make previews for a roll, group its shots and rank them. Never sets a decision.",
        description="Analyse a roll: make cached previews, group bursts and near-duplicates, "
        "score each shot and store a suggested pick per group. Videos are skipped. "
        "Nothing in 00_inbox is changed and no keep or reject decision is set.",
    )
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("roll", nargs="?", help="the name of the roll to analyse")
    which.add_argument(
        "--pending",
        action="store_true",
        help="analyse every roll that has not been analysed yet, oldest first",
    )
    parser.add_argument(
        "--rerank",
        action="store_true",
        help="rank an analysed roll again from its stored readings and the tuning file, "
        "without opening any image",
    )
    parser.set_defaults(handler=run_analyse)


def run_analyse(args: argparse.Namespace, settings: Settings) -> int:
    """Run the command. Returns 0, or 1 when ``--pending`` met a roll it could not analyse."""
    if args.pending and args.rerank:
        raise AnalysisError(
            "Couldn't run analyse with both --pending and --rerank: --pending names rolls that "
            "have not been analysed, and --rerank needs a roll that has.",
            hint="Re-rank one analysed roll by name: image-roll analyse <roll> --rerank",
        )
    with Catalogue.open(settings.catalogue_db) as catalogue:
        if not args.pending:
            if args.rerank:
                print(_reranked(rerank_roll(settings, catalogue, args.roll)))
            else:
                print(_analysed(analyse_roll(settings, catalogue, args.roll)))
            return 0
        waiting = pending_rolls(catalogue)
        if not waiting:
            print("No roll is waiting for analysis.")
            return 0
        failed: list[str] = []
        for roll in waiting:
            try:
                print(_analysed(analyse_roll(settings, catalogue, roll.name)))
            except ImageRollError as error:
                # One roll that cannot be analysed must not hold up the ones behind it.
                failed.append(roll.name)
                print(f"error: {error}", file=sys.stderr)
        if failed:
            print(
                f"{len(failed)} of {_count(len(waiting), 'roll')} could not be analysed: "
                f"{', '.join(failed)}. Each is still 'ingested' and can be approved as it is. "
                "Fix the cause above and run this again.",
                file=sys.stderr,
            )
            return 1
        return 0


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _analysed(summary: RollSummary) -> str:
    return (
        f"{summary.roll}: analysed {_count(summary.shots, 'shot')} in "
        f"{_count(summary.groups, 'group')}. {summary.no_preview} with no preview, "
        f"{_count(summary.videos_skipped, 'video')} skipped, "
        f"{_count(summary.previews_made, 'preview')} made, {summary.previews_reused} reused."
    )


def _reranked(summary: RollSummary) -> str:
    return (
        f"{summary.roll}: re-ranked {_count(summary.shots, 'shot')} in "
        f"{_count(summary.groups, 'group')}. {_count(summary.picks, 'pick')}, "
        f"{_count(summary.suggested_rejects, 'suggested reject')}."
    )
