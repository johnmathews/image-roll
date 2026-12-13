"""``image-roll demo-roll`` and ``image-roll demo-card``: a roll and a card copy, for development.

Both write only into the dataset the settings name.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from image_roll.config import Settings
from image_roll.demo import card
from image_roll.demo.build import DEFAULT_SEED, build_demo_roll
from image_roll.demo.login import DEMO_PASSWORD, DEMO_USER
from image_roll.progress.writer import utc_now

if TYPE_CHECKING:
    from image_roll.cli import Subparsers


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "demo-roll",
        help="Build a synthetic roll for development: drawn pictures through the real ingest "
        "and analysis. Needs no camera file and no exiftool.",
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


def _seed(text: str) -> int:
    try:
        seed = int(text)
    except ValueError:
        seed = -1
    if seed < 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 0 or more")
    return seed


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
            f"{summary.no_preview} have no preview and {summary.videos_skipped} videos "
            "were left out."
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
