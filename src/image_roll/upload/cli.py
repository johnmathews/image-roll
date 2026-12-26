"""``image-roll upload``, ``image-roll archive`` and ``image-roll close``.

``upload`` sends one approved roll, or every ready roll, to Immich, archives its
kept files into the library and closes the roll. ``archive`` does the second
step alone, for a roll whose upload is recorded. ``close`` does the third alone,
for a roll whose archive is finished or that has nothing kept.
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import TYPE_CHECKING

from image_roll.catalogue.models import CLOSABLE_ROLL_STATES, RollState, Stage
from image_roll.catalogue.store import Catalogue, UnknownRollError
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.send import follow_up
from image_roll.render.ahead import wake_if_due
from image_roll.upload.archive import archive_roll
from image_roll.upload.close import close_roll
from image_roll.upload.immich_go import (
    FAILED_MARKER,
    OutboxScan,
    UploadError,
    UploadResult,
    fail_ready_rolls,
    scan_outbox,
    upload_roll,
)

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

_logger = logging.getLogger("image_roll.upload")

_USAGE = (
    "Use: image-roll upload <roll> [--retry] [--dry-run], "
    "or: image-roll upload --all-ready [--dry-run]"
)


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "upload",
        help="Upload an approved roll to Immich with immich-go, archive its kept files into "
        "library/YYYY/MM/DD, then close the roll: remove the kept files' inbox copies and "
        "set the files of the shots not kept aside in _rejected/<roll>.",
    )
    parser.add_argument("roll", nargs="?", help="the roll's name")
    parser.add_argument(
        "--all-ready",
        action="store_true",
        help="upload every roll in the outbox that holds a READY marker, finish the record "
        "and the archive of every roll an earlier run uploaded cleanly, and close every "
        "roll that is ready to be closed",
    )
    parser.add_argument(
        "--retry",
        action="store_true",
        help="upload the roll although an earlier upload failed or did not finish",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run immich-go with --dry-run and change nothing",
    )
    parser.set_defaults(handler=run_upload)
    archive = subparsers.add_parser(
        "archive",
        help="Move an uploaded roll's kept files from 30_done into library/YYYY/MM/DD, or "
        "finish an archive that stopped. It never runs immich-go.",
    )
    archive.add_argument("roll", help="the roll's name, for example 2026-12-01_x100vi_01")
    archive.set_defaults(handler=run_archive)
    close = subparsers.add_parser(
        "close",
        help="Close an archived roll, or finish a close that stopped: read every kept file "
        "back from library/, remove the kept files' inbox copies and move the other "
        "files to _rejected/<roll>. It never runs immich-go.",
    )
    close.add_argument("roll", help="the roll's name, for example 2026-12-01_x100vi_01")
    close.set_defaults(handler=run_close)


def run_archive(args: argparse.Namespace, settings: Settings) -> int:
    """Archive one uploaded roll and say what happened. Archiving twice changes nothing."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        result = archive_roll(catalogue, settings, args.roll)
    print(result.message)
    return 0


def run_close(args: argparse.Namespace, settings: Settings) -> int:
    """Close one roll and say what happened. Closing twice changes nothing."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        result = close_roll(catalogue, settings, args.roll)
    _warn(result.warnings)
    print(result.message)
    return 0


def _warn(warnings: tuple[str, ...]) -> None:
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr, flush=True)


def _said(result: UploadResult) -> None:
    """Print what an upload did, with what its close warned about."""
    _warn(result.close_warnings)
    print(result.message, flush=True)


def run_upload(args: argparse.Namespace, settings: Settings) -> int:
    """Upload one roll, or every ready roll, and then send the finished photos that are made.

    A finished photo that fails is no failed upload: its reason is in the catalogue
    (``docs/promote-upload.md`` §17), and the exit code is that of the rolls.
    """
    exit_code = _upload(args, settings)
    if not args.dry_run:
        _wake_ahead(settings)
        _follow_up(settings)
    return exit_code


def _wake_ahead(settings: Settings) -> None:
    """Have the kept photos prepared that wait for it. The timer of this command is the only one
    that runs when the quiet hours end."""
    try:
        wake_if_due(settings)
    except (ImageRollError, OSError) as error:
        print(f"warning: The kept photos are not prepared yet: {error}", file=sys.stderr)
    except Exception:  # The rolls are done: nothing here may count against them.
        _logger.exception("An unexpected error while looking for kept photos to prepare")


def _follow_up(settings: Settings) -> None:
    try:
        follow_up(settings, lambda line: print(line, flush=True))
    except ImageRollError as error:
        print(f"error: {error}", file=sys.stderr, flush=True)
    except Exception:  # The rolls are done: nothing here may count against them.
        _logger.exception("An unexpected error while sending the finished photos")


def _upload(args: argparse.Namespace, settings: Settings) -> int:
    """Upload one roll, or every ready roll. Exits non-zero when any upload failed.

    A real run that stops before it has dealt with every roll it was due to
    upload (the catalogue cannot be opened, the outbox cannot be read, the output
    closes) marks each of those rolls that still holds ``READY`` as ``FAILED``,
    so the systemd path unit does not start the run again at once. A dry run
    never renames a marker.
    """
    if args.roll is None and not args.all_ready:
        raise ImageRollError(
            "Couldn't start an upload: it needs a roll name or --all-ready.", hint=_USAGE
        )
    if args.roll is not None and args.all_ready:
        raise ImageRollError(
            f"Couldn't start an upload: it got the roll name {args.roll!r} and --all-ready. "
            "Give one of them, not both.",
            hint=_USAGE,
        )
    if args.all_ready and args.retry:
        raise ImageRollError(
            "Couldn't start an upload: --retry needs a roll name. --all-ready uploads only "
            "rolls marked READY and leaves failed ones for a person.",
            hint=_USAGE,
        )
    due: tuple[str, ...] = () if args.all_ready else (args.roll,)
    try:
        if args.all_ready:
            scan = scan_outbox(settings)
            due = (*scan.unrecorded, *scan.ready)
            with Catalogue.open(settings.catalogue_db) as catalogue:
                return _upload_all_ready(catalogue, settings, scan, dry_run=args.dry_run)
        with Catalogue.open(settings.catalogue_db) as catalogue:
            result = upload_roll(
                catalogue, settings, args.roll, retry=args.retry, dry_run=args.dry_run
            )
        _said(result)
        return 0
    except Exception as error:
        # Every way out but a clean one clears READY, a fault in this code included: a marker
        # left behind makes the systemd path unit start the run again at once.
        stopped: ImageRollError
        if isinstance(error, ImageRollError):
            stopped = error
        elif isinstance(error, OSError):
            stopped = _stopped(error, settings)
        else:
            stopped = _fault(error)
        if not args.dry_run:
            marked = fail_ready_rolls(settings, due, stopped)
            if marked:
                print(
                    f"Marked {FAILED_MARKER} without an upload attempt: {', '.join(marked)}. "
                    "Once the cause is fixed, run for each: image-roll upload <roll> --retry",
                    file=sys.stderr,
                )
        if stopped is error or not isinstance(error, OSError):
            raise  # an expected error as it is, a fault with its traceback
        raise stopped from error


def _stopped(error: OSError, settings: Settings) -> UploadError:
    """An operating-system error outside any one roll's upload, as an error a person can act on."""
    return UploadError(
        f"Couldn't finish the upload run: a file operation failed ({error}).",
        hint=f"Check that this user can read and write {settings.outbox} and {settings.done}, "
        "and that the command's output is not closed.",
    )


def _fault(error: Exception) -> UploadError:
    """A fault in image-roll itself, worded for the ``FAILED`` marker of a roll it stopped."""
    return UploadError(
        f"Couldn't finish the upload run: image-roll stopped on an unexpected error "
        f"({type(error).__name__}: {error}).",
        hint="This is a fault in image-roll. Read the traceback with: "
        "journalctl -u image-roll-upload -e",
    )


def _upload_all_ready(
    catalogue: Catalogue, settings: Settings, scan: OutboxScan, *, dry_run: bool
) -> int:
    """Upload every ready roll in name order. One failure does not stop the others.

    A roll an earlier run uploaded cleanly and did not record (``UPLOADED`` in
    its folder) is finished first, without running immich-go. Then the archive
    of every uploaded roll that still has a folder in ``30_done`` is finished,
    and every roll that is ready to be closed is closed.
    """
    for name, why in scan.skipped:
        print(f"Skipped {name}: {why}", flush=True)
    unfinished = 0
    for name in scan.unrecorded:
        if dry_run:
            print(
                f"Skipped {name}: an earlier run uploaded it cleanly and did not record it. "
                "A run without --dry-run finishes the record.",
                flush=True,
            )
        elif not _upload_one(catalogue, settings, name, dry_run=False):
            unfinished += 1
    if unfinished:
        print(
            f"{unfinished} of {len(scan.unrecorded)} uploads that finished earlier could not "
            "be recorded. Each error is above.",
            file=sys.stderr,
        )
    unarchived = 0 if dry_run else _finish_archives(catalogue, settings, scan)
    unclosed = 0 if dry_run else _finish_closes(catalogue, settings)
    if not scan.ready:
        print("No roll is ready for upload.")
        return 1 if unfinished or unarchived or unclosed else 0
    failed = sum(not _upload_one(catalogue, settings, name, dry_run=dry_run) for name in scan.ready)
    if failed:
        print(
            f"{failed} of {len(scan.ready)} ready rolls did not upload. Each is marked FAILED "
            "with its reason.",
            file=sys.stderr,
        )
    return 1 if failed or unfinished or unarchived or unclosed else 0


def _finish_archives(catalogue: Catalogue, settings: Settings, scan: OutboxScan) -> int:
    """Finish the archive of each uploaded roll left in ``30_done``. Returns how many stopped.

    A folder there whose roll is not ``uploaded``, or is no roll at all, is left
    alone: ``image-roll upload <roll>`` is what explains it.
    """
    stopped = 0
    for name in scan.in_done:
        try:
            if catalogue.get_roll(name).state is not RollState.UPLOADED:
                continue
            result = archive_roll(catalogue, settings, name)
        except UnknownRollError:
            continue
        except ImageRollError as error:
            print(f"error: {error}", file=sys.stderr, flush=True)
            stopped += 1
            continue
        print(result.message, flush=True)
    if stopped:
        print(
            f"{stopped} {'archive' if stopped == 1 else 'archives'} could not be finished. "
            "Each error is above. Once the cause is fixed, run for each: "
            "image-roll archive <roll>",
            file=sys.stderr,
        )
    return stopped


def _finish_closes(catalogue: Catalogue, settings: Settings) -> int:
    """Close each roll that is ready to be closed. Returns how many closes stopped.

    These rolls are found by their state in the catalogue, because none has a
    folder in ``30_done``: a roll that is ``uploaded`` or ``nothing_kept`` and
    whose every file is ``archived`` or ``rejected``. That is a close that
    stopped, a roll confirmed as all rejected, and a roll archived by a release
    that had no close. A roll whose archive has not finished is left to
    :func:`_finish_archives` and its error.
    """
    stopped = 0
    for roll in reversed(catalogue.list_rolls()):
        if roll.state not in CLOSABLE_ROLL_STATES:
            continue
        files = catalogue.list_files(roll_id=roll.id)
        if any(record.stage not in (Stage.ARCHIVED, Stage.REJECTED) for record in files):
            continue
        try:
            result = close_roll(catalogue, settings, roll.name)
        except ImageRollError as error:
            print(f"error: {error}", file=sys.stderr, flush=True)
            stopped += 1
            continue
        _warn(result.warnings)
        print(result.message, flush=True)
    if stopped:
        print(
            f"{stopped} {'roll' if stopped == 1 else 'rolls'} could not be closed. Each error "
            "is above. Once the cause is fixed, run for each: image-roll close <roll>",
            file=sys.stderr,
        )
    return stopped


def _upload_one(catalogue: Catalogue, settings: Settings, name: str, *, dry_run: bool) -> bool:
    """Upload one roll of an ``--all-ready`` run and print what happened. False when it failed."""
    try:
        result = upload_roll(catalogue, settings, name, dry_run=dry_run)
    except ImageRollError as error:
        print(f"error: {error}", file=sys.stderr, flush=True)
        return False
    _said(result)
    return True
