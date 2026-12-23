"""``image-roll ingest``: copy a card or folder into a new roll in the inbox."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.notify import NotificationError, failure_message, roll_message, send
from image_roll.ingest.run import IngestResult, Repair, format_size, ingest
from image_roll.progress.record import RunKind
from image_roll.progress.stop import recorded_stop
from image_roll.progress.writer import ProgressWriter

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

#: How many housekeeping entries the summary names before it only counts the rest.
_NAMES_SHOWN = 5


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "ingest",
        help="Copy a card or folder into a new roll in the inbox, verified and catalogued. "
        "The source is only read.",
    )
    parser.add_argument(
        "path", type=Path, help="The folder to ingest, for example a card's mount point."
    )
    parser.add_argument(
        "--source",
        metavar="NAME",
        help="The source part of the roll name (lower-case letters, digits and hyphens). "
        "The default is the device model most of the files name.",
    )
    parser.set_defaults(handler=run_ingest)


def run_ingest(args: argparse.Namespace, settings: Settings) -> int:
    """Ingest ``args.path``, print what happened, and notify when an ntfy URL is set.

    The run's progress goes to ``settings.progress_dir`` for the app (``docs/ingest.md`` §9).
    """
    source: Path = args.path
    progress = ProgressWriter(
        settings.progress_dir,
        RunKind.INGEST,
        source_path=source,
        source_label=args.source or source.name,
    )
    try:
        with recorded_stop(progress):
            result = ingest(source, settings, source_name=args.source, progress=progress)
    except ImageRollError as error:
        _notify(settings, failure_message(source, error.message))
        raise
    except Exception as error:
        _notify(
            settings,
            failure_message(
                source,
                f"An unexpected error stopped it ({type(error).__name__}). "
                "The command's output has the details.",
            ),
        )
        raise
    for line in format_summary(result):
        print(line)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    message = roll_message(result)
    if message is not None:
        _notify(settings, message)
    return 0


def format_summary(result: IngestResult) -> list[str]:
    """The lines a person reads after a run: the roll, the counts, and what stayed behind."""
    lines: list[str] = []
    for roll in result.finished:
        if roll.repair is Repair.MOVED:
            lines.append(
                f"Finished roll {roll.name}: an earlier run catalogued it and stopped before "
                f"moving it into the inbox. It is now in {roll.path}."
            )
        else:
            lines.append(
                f"Made roll {roll.name} read-only: an earlier run stopped before that step."
            )

    if result.roll is not None:
        shapes = ", ".join(f"{shape} {count}" for shape, count in result.shots_by_shape.items())
        lines.append(f"Roll {result.roll.name} is in {result.roll_path}")
        lines.append(_count("files copied", result.files_copied, format_size(result.bytes_copied)))
        lines.append(_count("shots", result.shots, shapes))
    elif result.files_found:
        lines.append(
            f"Nothing new on {result.source}: every file ({result.files_found}) is already in "
            "the catalogue. No roll was made."
        )
    else:
        lines.append(
            f"Nothing new on {result.source}: it holds no files to ingest. No roll was made."
        )

    lines.append(_count("duplicates skipped", len(result.duplicates)))
    if result.already_kept or result.already_rejected:
        lines.append(
            f"    {_files(result.already_kept)} already kept, {result.already_rejected} already "
            "set aside or deleted: not imported again."
        )
    lines.extend(
        f"    {duplicate.rel_path}: same content as {duplicate.same_as}"
        for duplicate in result.duplicates
        if duplicate.same_as is not None
    )
    names = [str(rel_path) for rel_path in result.housekeeping[:_NAMES_SHOWN]]
    more = len(result.housekeeping) - len(names)
    lines.append(
        _count(
            "housekeeping left out",
            len(result.housekeeping),
            ", ".join(names) + (f" and {more} more" if more else ""),
        )
    )
    if result.outside_dcim:
        names = [str(rel_path) for rel_path in result.outside_dcim[:_NAMES_SHOWN]]
        more = len(result.outside_dcim) - len(names)
        lines.append(
            _count(
                "left out beside DCIM",
                len(result.outside_dcim),
                ", ".join(names) + (f" and {more} more" if more else ""),
            )
        )
    lines.append(_count("not copied", len(result.not_copied)))
    lines.extend(f"    {entry.rel_path}: {entry.reason}" for entry in result.not_copied)

    lines.extend(
        f"Removed the leftover folder {folder}: every file in it is in the catalogue."
        for folder in result.leftovers_removed
    )
    lines.extend(
        f"Kept the folder {leftover.path}: {leftover.reason}. {leftover.advice}"
        for leftover in result.leftovers_kept
    )
    return lines


def _files(count: int) -> str:
    return f"{count} file" if count == 1 else f"{count} files"


def _count(label: str, count: int, detail: str = "") -> str:
    return f"  {label:<21}  {count}" + (f" ({detail})" if detail else "")


def _notify(settings: Settings, message: str) -> None:
    """Send a notification when a URL is set. A failure to send is a warning, never an error."""
    if settings.ntfy_url is None:
        return
    try:
        send(settings.ntfy_url, message)
    except NotificationError as error:
        print(f"warning: {error}", file=sys.stderr)
