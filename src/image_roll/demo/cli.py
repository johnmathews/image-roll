"""``image-roll demo-roll``, ``demo-card``, ``demo-raws``, ``demo-upload`` and ``demo-finished``: a
roll, a card copy, prepared RAW files, an upload with files not in Immich and the finished photos of
edits, for development.

They write only into the dataset the settings name.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from image_roll.config import Settings
from image_roll.demo import card
from image_roll.demo.build import DEFAULT_SEED, build_demo_roll
from image_roll.demo.finished import HOW as FINISHED
from image_roll.demo.finished import show_demo_finished
from image_roll.demo.login import DEMO_PASSWORD, DEMO_USER
from image_roll.demo.presets import build_demo_presets
from image_roll.demo.raws import HOW, prepare_demo_kept, prepare_demo_raws, watch_demo_raws
from image_roll.demo.upload import LEFT_OUT, upload_demo_roll
from image_roll.progress.writer import utc_now

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


#: Longer than this nobody waits for a stand-in.
_MOST_SECONDS = 600


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "demo-roll",
        help="Build a synthetic roll for development: drawn pictures through the real ingest "
        "and analysis, and a made-up preset check. Needs no camera file, exiftool or darktable.",
    )
    parser.add_argument(
        "--seed",
        type=_seed,
        default=DEFAULT_SEED,
        metavar="N",
        help=f"Draw the card with this seed, a whole number of 0 or more (default {DEFAULT_SEED}). "
        "The same seed gives the same files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Add the demo roll to a dataset that already holds rolls from a real source.",
    )
    parser.set_defaults(handler=run_demo_roll)

    card_parser = subparsers.add_parser(
        "demo-card",
        help="Write progress records of a made-up card copy, so the app's band shows one "
        "without a card (docs/api.md section 2.1).",
    )
    card_parser.add_argument(
        "state",
        choices=card.STATES,
        help="live plays a whole card copy in about two minutes. A running state "
        f"({', '.join(card.RUNNING_STATES)}) is written again each second until Ctrl+C. "
        "clear removes the demo's records.",
    )
    card_parser.add_argument(
        "--once",
        action="store_true",
        help="Write a running state once and exit. It reads as stalled 60 seconds later.",
    )
    card_parser.set_defaults(handler=run_demo_card)

    raws_parser = subparsers.add_parser(
        "demo-raws",
        help="Prepare the RAW files of the demo roll that the Edit view asked for, with drawn "
        "pictures in place of darktable's (docs/api.md section 2.3).",
    )
    raws_parser.add_argument(
        "how",
        choices=HOW,
        help="ready prepares each. unplaced does too, and nobody can tell where it lies beside "
        "its JPG. failed says that no picture could be made. program says that darktable is "
        "missing.",
    )
    raws_parser.add_argument(
        "--kept",
        action="store_true",
        help="Prepare the kept photos too, one after another, before anyone opens them.",
    )
    raws_parser.add_argument(
        "--watch", action="store_true", help="Go on with each new request until Ctrl+C."
    )
    raws_parser.add_argument(
        "--seconds",
        type=_seconds,
        default=0.0,
        metavar="N",
        help="Take this long over each, so the app's wait can be seen (default 0).",
    )
    raws_parser.set_defaults(handler=run_demo_raws)

    upload_parser = subparsers.add_parser(
        "demo-upload",
        help="Keep, approve, upload, archive and close the demo roll with a stand-in for "
        "immich-go that contacts no server, so the app shows files not in Immich "
        "(docs/api.md section 2.2).",
    )
    upload_parser.add_argument(
        "left_out",
        choices=LEFT_OUT,
        help="How many files the stand-in leaves out of the upload: none, one (the file of "
        "an unknown type) or many (every kept file that is not a JPEG or a HEIC).",
    )
    upload_parser.set_defaults(handler=run_demo_upload)

    finished_parser = subparsers.add_parser(
        "demo-finished",
        help="Edit four kept photos of the demo roll and bring their finished photos to a state, "
        "so the app shows it with no darktable and no Immich (docs/frontend.md section 12.1).",
    )
    finished_parser.add_argument(
        "how",
        choices=FINISHED,
        help="preset-gone and preset-damaged leave the roll under review, with a preset that can't "
        "be used. The others approve, upload and close it. Then the last photo is being made, "
        "failed, is stuck without its preset, or is done, in Immich.",
    )
    finished_parser.add_argument(
        "--seconds",
        type=_seconds,
        metavar="N",
        help="With making: be on the last photo this long, and then it is done. Without it, "
        "until Ctrl+C.",
    )
    finished_parser.set_defaults(handler=run_demo_finished)


def _seed(text: str) -> int:
    try:
        seed = int(text)
    except ValueError:
        seed = -1
    if seed < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 0 or more")
    return seed


def _seconds(text: str) -> float:
    try:
        seconds = float(text)
    except ValueError:
        seconds = -1.0
    if not 0 <= seconds <= _MOST_SECONDS:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number from 0 to {_MOST_SECONDS}")
    return seconds


def run_demo_roll(args: argparse.Namespace, settings: Settings) -> int:
    """Build the roll, or say that it is already there. Both exit 0."""
    result = build_demo_roll(settings, seed=args.seed, force=args.force)
    summary = result.summary
    if summary is None:
        print(
            f"The demo roll {result.roll_name} is already in {settings.photos_root}. "
            "Nothing was added."
        )
    else:
        shapes = ", ".join(f"{count} {shape}" for shape, count in result.shots_by_shape.items())
        print(
            f"Built the demo roll {result.roll_name} in {settings.photos_root}: "
            f"{result.shots} shots ({shapes})."
        )
        print(
            f"Analysed {summary.shots} shots into {summary.groups} groups. "
            f"{summary.no_preview} have no preview. {summary.videos} videos are not scored "
            f"({summary.videos_no_poster} with no poster)."
        )
    # --force is for a dataset with real rolls. Its presets are a person's own.
    checked = None if args.force else build_demo_presets(settings)
    if checked is not None:
        print(
            f"Checked {len(checked.check.presets) - 1} made-up presets for the Presets page, from "
            f"the photos drawn in {settings.presets}."
        )
    print("Start the API with: image-roll serve")
    print(
        f"To have it ask for the demo login ({DEMO_USER} / {DEMO_PASSWORD}): "
        "image-roll serve --demo-login"
    )
    return 0


def run_demo_card(args: argparse.Namespace, settings: Settings) -> int:
    """Write one state of the demo card, hold a running one, or play the live copy."""
    folder = settings.progress_dir
    state: str = args.state
    try:
        if state == "live":
            print(f"Playing a card copy into {folder}. It takes about two minutes.")
            card.play_live(folder)
            print("The card copy and its analysis have finished.")
        elif state in card.RUNNING_STATES and not args.once:
            print(f"Holding the demo card at {state} in {folder}. Ctrl+C stops it.")
            card.hold(folder, state)
        else:
            card.write_state(folder, state, utc_now())
            print(f"Wrote the demo card's {state} records to {folder}.")
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


def run_demo_raws(args: argparse.Namespace, settings: Settings) -> int:
    """Work off the queue once, or go on with each new request."""
    if not args.watch:
        answered = prepare_demo_raws(settings, args.how, seconds=args.seconds, say=print)
        print(f"Answered {answered} request{'' if answered == 1 else 's'} for a RAW file.")
        if args.kept:
            while prepare_demo_kept(settings, args.how, seconds=args.seconds, say=print) > 1:
                if args.how == "program":  # It stops all of them.
                    break
        return 0
    try:
        watch_demo_raws(settings, args.how, seconds=args.seconds, say=print, kept=args.kept)
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


def run_demo_upload(args: argparse.Namespace, settings: Settings) -> int:
    """Take the demo roll past review and print the upload's own summary."""
    result = upload_demo_roll(settings, args.left_out)
    print(
        f"Kept the best shot of each burst and every single of the demo roll {result.roll_name}, "
        "approved it and uploaded it with a stand-in for immich-go that contacts no server."
    )
    print(result.message)
    return 0


def run_demo_finished(args: argparse.Namespace, settings: Settings) -> int:
    """Bring the finished photos of the demo roll to one state."""
    try:
        show_demo_finished(settings, args.how, seconds=args.seconds, say=print)
    except KeyboardInterrupt:
        print("Stopped.")
    return 0
