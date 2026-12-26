"""``image-roll render``: the RAW files of a roll, or of a folder outside the pipeline.

``image-roll render-queue``: those the app asked for, the finished photos of closed
rolls, and the kept photos ahead of time. systemd starts it (``deploy/systemd``).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.progress.record import RunKind
from image_roll.progress.stop import recorded_stop
from image_roll.progress.writer import ProgressWriter
from image_roll.render.errors import RenderError
from image_roll.render.run import (
    FileResult,
    NotRendered,
    RenderSummary,
    render_folder,
    render_roll,
)
from image_roll.render.worker import work_off

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


def register(subparsers: Subparsers) -> None:
    _register_render(subparsers)
    queue = subparsers.add_parser(
        "render-queue",
        help="Prepare the RAW files the app asked for, the last one first, then make the finished "
        "photos and prepare the kept ones. systemd starts it.",
        description="Render each RAW file the app asked for and make the reduced picture its "
        "Edit view works on, until the queue is empty. Then make the finished photos of closed "
        "rolls, and prepare the kept photos that nobody opened yet, both outside the quiet hours. "
        "Gives way to an analysis between two photos. A file that "
        "could not be prepared is told in the app and is no error here, nor is a finished photo "
        "that could not be made: image-roll finish.",
    )
    queue.set_defaults(handler=run_queue)


def run_queue(args: argparse.Namespace, settings: Settings) -> int:
    """Run the command. Always 0: what went wrong with a file is told to whoever asked for it."""
    work_off(settings, lambda line: print(line, flush=True))
    return 0


def _register_render(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "render",
        help="Turn a roll's RAW files into 16-bit TIFFs with darktable, one at a time.",
        description="Render the RAW files of a roll, or with --from those in a folder outside "
        "the rolls. A file that has its render is skipped, so a stopped run goes on when the "
        "command is run again. The originals are only read. Never runs beside an analysis.",
        usage="image-roll render <roll> [<name> ...]\n"
        "       image-roll render --from <folder> [<name> ...]",
    )
    parser.add_argument(
        "names",
        nargs="*",
        metavar="<name>",
        help="the roll, then the shots or files to render. Without any, every RAW file "
        "whose shot was not set aside",
    )
    parser.add_argument(
        "--from",
        dest="folder",
        type=Path,
        metavar="<folder>",
        help="render the RAW files directly in this folder instead of a roll's",
    )
    parser.set_defaults(handler=run_render)


def run_render(args: argparse.Namespace, settings: Settings) -> int:
    """Run the command. Returns 1 when a file got no render."""
    folder: Path | None = args.folder
    names: list[str] = args.names
    if folder is None and not names:
        raise RenderError(
            "Couldn't render: neither a roll nor a folder was named.",
            hint="Run: image-roll render <roll>, or: image-roll render --from <folder>",
        )
    progress = ProgressWriter(
        settings.progress_dir,
        RunKind.RENDER,
        source_path=folder,
        roll=names[0] if folder is None else None,
    )
    try:
        with recorded_stop(progress):
            if folder is not None:
                summary = render_folder(settings, folder, names, progress=progress, on_file=_say)
            else:
                with Catalogue.open(settings.catalogue_db) as catalogue:
                    summary = render_roll(
                        settings, catalogue, names[0], names[1:], progress=progress, on_file=_say
                    )
    finally:
        if progress.warning is not None:
            _written(f"warning: {progress.warning}", sys.stderr)
    _written(_summed(summary), sys.stdout)
    return 1 if summary.failed else 0


def _say(result: FileResult) -> None:
    """One line per file as it is done: a roll takes hours.

    When the line has nowhere to go, because the SSH session ended or the program that read it
    did, nobody is watching and the run stops, as Ctrl-C stops it.
    """
    if isinstance(result, NotRendered):
        heard = _written(f"error: {result.name}: {result.reason}.", sys.stderr)
    else:
        seconds = result.seconds
        how = "already rendered" if seconds is None else f"rendered in {seconds:.0f} s"
        heard = _written(f"{result.name}: {how}: {result.path}", sys.stdout)
    if not heard:
        # Tried now, so that the message to come does not fail either.
        _written("warning: the output of this command was closed.", sys.stderr)
        raise RenderError(
            f"Stopped the render after {result.name}: nobody can read its output any more. "
            "The files that are done stay.",
            hint="Run the same command again: it goes on where it was.",
        )


def _written(text: str, stream: TextIO) -> bool:
    """Print a line at once. When that fails, whatever is printed there later goes nowhere."""
    try:
        print(text, file=stream, flush=True)
    except OSError:
        nowhere = os.open(os.devnull, os.O_WRONLY)
        os.dup2(nowhere, stream.fileno())
        os.close(nowhere)
        return False
    return True


def _summed(summary: RenderSummary) -> str:
    if not summary.files:
        text = "No RAW file to render."
    else:
        text = (
            f"{_count(summary.made, 'file')} rendered, {summary.reused} already rendered, "
            f"{len(summary.failed)} failed. The renders are in {summary.folder}."
        )
    if summary.not_kept:
        text += f" Left out {_count(summary.not_kept, 'RAW file')} of shots that were not kept."
    return text


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
