"""``image-roll analyse`` and ``image-roll models``.

``analyse`` analyses a roll, every pending roll, or re-ranks a roll. ``models fetch`` downloads
the model files analysis runs, and ``models check`` says whether each is there and right.
"""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from image_roll.analysis import models
from image_roll.analysis.errors import AnalysisError
from image_roll.analysis.run import RollSummary, analyse_roll, pending_rolls, rerank_roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.progress.record import Phase, RunKind
from image_roll.progress.stop import recorded_stop
from image_roll.progress.writer import ProgressWriter

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


def register(subparsers: Subparsers) -> None:
    _register_analyse(subparsers)
    _register_models(subparsers)


def _register_analyse(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "analyse",
        help="Make previews for a roll, group its shots and rank them. Never sets a decision.",
        description="Analyse a roll: make cached previews, group bursts and near-duplicates, "
        "score each shot and store a suggested pick per group. A video gets a poster and is "
        "never scored. "
        "Nothing in 00_inbox is changed and no shot is marked keep.",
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


def _register_models(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "models",
        help="Fetch the model files analysis runs, or check them.",
        description="The model files live in IMAGE_ROLL_MODELS_DIR, beside the catalogue unless "
        "it is set. Each is pinned by its address, size and SHA-256. Analysis never downloads.",
    )
    actions = parser.add_subparsers(dest="action", metavar="<action>", required=True)
    fetch = actions.add_parser(
        "fetch",
        help="Download each model file that is missing or wrong, and check its size and SHA-256.",
        description="Download each model file that is missing or wrong. A download lands under "
        "a temporary name and takes the file's name only once its size and SHA-256 match.",
    )
    fetch.add_argument(
        "--force", action="store_true", help="download every file again, even one that is right"
    )
    fetch.set_defaults(handler=run_models_fetch)
    check = actions.add_parser(
        "check",
        help="Say whether each model file is present, missing or wrong. Exits 1 unless all are "
        "present.",
        description="Check each model file's size, then its SHA-256. Exits 1 unless every file "
        "is present.",
    )
    check.set_defaults(handler=run_models_check)


def run_models_fetch(args: argparse.Namespace, settings: Settings) -> int:
    """Fetch every model file that is missing or wrong, one line per file. Stops at a failure."""
    directory = settings.models_dir
    for file in models.MODEL_FILES:
        fetched = models.fetch_file(file, directory, force=args.force)
        print(f"{'fetched' if fetched else 'present':9}{file.path(directory)}", flush=True)
    return 0


def run_models_check(args: argparse.Namespace, settings: Settings) -> int:
    """List each model file as present, missing or wrong. 1 when any is not present."""
    directory = settings.models_dir
    results = [models.check_file(file, directory) for file in models.MODEL_FILES]
    for result in results:
        detail = f": {result.detail}" if result.detail else ""
        print(f"{result.state.value:9}{result.file.path(directory)}{detail}")
    bad = sum(result.state is not models.ModelState.PRESENT for result in results)
    if bad:
        print(
            f"{bad} of {_count(len(results), 'model file')} in {directory} "
            f"{'is' if bad == 1 else 'are'} missing or wrong. "
            f"Fetch them: {models.FETCH_COMMAND}",
            file=sys.stderr,
        )
        return 1
    return 0


def run_analyse(args: argparse.Namespace, settings: Settings) -> int:
    """Run the command. Returns 0, or 1 when ``--pending`` met a roll it could not analyse.

    Each roll analysed writes its progress to ``settings.progress_dir`` for the app, and so
    does a ``--pending`` that finds no roll waiting (``docs/analysis.md`` §1).
    """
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
                print(_analysed(_analyse(settings, catalogue, args.roll)))
            return 0
        waiting = pending_rolls(catalogue)
        if not waiting:
            # The card script runs this right after its unmount: the record says it got here.
            nothing = _progress(settings, None)
            nothing.start(Phase.ANALYSING)
            nothing.finish(files=0)
            _warn(nothing)
            print("No roll is waiting for analysis.")
            return 0
        failed: list[str] = []
        for roll in waiting:
            try:
                print(_analysed(_analyse(settings, catalogue, roll.name)))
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


def _progress(settings: Settings, roll: str | None) -> ProgressWriter:
    return ProgressWriter(settings.progress_dir, RunKind.ANALYSIS, roll=roll)


def _analyse(settings: Settings, catalogue: Catalogue, roll: str) -> RollSummary:
    """Analyse one roll, writing its progress, and warn once when that could not be written."""
    progress = _progress(settings, roll)
    try:
        with recorded_stop(progress):
            return analyse_roll(settings, catalogue, roll, progress=progress)
    finally:
        _warn(progress)


def _warn(progress: ProgressWriter) -> None:
    if progress.warning is not None:
        print(f"warning: {progress.warning}", file=sys.stderr)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _videos(summary: RollSummary) -> str:
    """ "2 videos (1 with no poster)", or "0 videos" for a roll with none."""
    videos = _count(summary.videos, "video")
    return f"{videos} ({summary.videos_no_poster} with no poster)" if summary.videos else videos


def _analysed(summary: RollSummary) -> str:
    return (
        f"{summary.roll}: analysed {_count(summary.shots, 'shot')} in "
        f"{_count(summary.groups, 'group')}. {summary.no_preview} with no preview, "
        f"{_videos(summary)}, "
        f"{_count(summary.previews_made, 'preview')} made, {summary.previews_reused} reused."
    )


def _reranked(summary: RollSummary) -> str:
    return (
        f"{summary.roll}: re-ranked {_count(summary.shots, 'shot')} in "
        f"{_count(summary.groups, 'group')}. {_count(summary.picks, 'pick')}, "
        f"{_count(summary.suggested_rejects, 'suggested skip')}."
    )
