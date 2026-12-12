"""``image-roll upload``: send one approved roll, or every ready roll, to Immich."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.upload.immich_go import (
    FAILED_MARKER,
    OutboxScan,
    UploadError,
    fail_ready_rolls,
    scan_outbox,
    upload_roll,
)

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

_USAGE = (
    "Use: image-roll upload <roll> [--retry] [--dry-run], "
    "or: image-roll upload --all-ready [--dry-run]"
)


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "upload",
        help="Upload an approved roll to Immich with immich-go and move it to 30_done.",
    )
    parser.add_argument("roll", nargs="?", help="the roll's name")
    parser.add_argument(
        "--all-ready",
        action="store_true",
        help="upload every roll in the outbox that holds a READY marker, and finish the "
        "record of every roll an earlier run uploaded cleanly",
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


def run_upload(args: argparse.Namespace, settings: Settings) -> int:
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
        print(result.message)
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
    its folder) is finished first, without running immich-go.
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
    if not scan.ready:
        print("No roll is ready for upload.")
        return 1 if unfinished else 0
    failed = sum(not _upload_one(catalogue, settings, name, dry_run=dry_run) for name in scan.ready)
    if failed:
        print(
            f"{failed} of {len(scan.ready)} ready rolls did not upload. Each is marked FAILED "
            "with its reason.",
            file=sys.stderr,
        )
    return 1 if failed or unfinished else 0


def _upload_one(catalogue: Catalogue, settings: Settings, name: str, *, dry_run: bool) -> bool:
    """Upload one roll of an ``--all-ready`` run and print what happened. False when it failed."""
    try:
        result = upload_roll(catalogue, settings, name, dry_run=dry_run)
    except ImageRollError as error:
        print(f"error: {error}", file=sys.stderr, flush=True)
        return False
    print(result.message, flush=True)
    return True
