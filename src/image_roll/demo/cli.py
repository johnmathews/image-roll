"""``image-roll demo-roll``: one analysed roll of drawn pictures, for development."""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

from image_roll.config import Settings
from image_roll.demo.build import DEFAULT_SEED, build_demo_roll
from image_roll.demo.login import DEMO_PASSWORD, DEMO_USER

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
