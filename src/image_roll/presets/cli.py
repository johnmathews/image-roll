"""``image-roll presets check``: judge the presets and write what the app's page shows."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from image_roll.config import Settings
from image_roll.lut.validate import PASS_MARK
from image_roll.presets.check import ChartChange, check_presets
from image_roll.presets.record import PresetCheck, State

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

_WORDS = {
    State.PASSES: "passes",
    State.FAILS: "fails",
    State.WAITING: "not finished",
    State.PHOTO_MISSING: "export missing",
    State.CHART_MISSING: "chart missing",
    State.NOT_JUDGED: "not judged",
}


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "presets", help="Compare the editor's exports with image-roll's own version of them."
    )
    actions = parser.add_subparsers(dest="action", metavar="<action>", required=True)
    check = actions.add_parser(
        "check",
        help="Judge every preset, for the app's Presets page.",
        description="Render the RAW copies, fit the matching LUT, turn each preset's chart into "
        "a LUT and compare the photos. The app's Presets page shows the result. What is done "
        "already is used again, so a stopped run goes on when the command is run again. The "
        "exports and the RAW copies are only read. Never runs beside an analysis or a render. "
        "Exits 1 when a photo could not be judged or a preset has none. A preset that fails is a "
        "result, and exits 0.",
    )
    changed = check.add_mutually_exclusive_group()
    for choice, does in (
        (ChartChange.CORRECT, "take that change out of each preset's LUT"),
        (ChartChange.AS_IS, "leave that change in each preset's LUT"),
    ):
        changed.add_argument(
            f"--{choice.value}",
            dest="chart_change",
            action="store_const",
            const=choice,
            help=f"when the editor changed the chart without a preset, {does}",
        )
    check.set_defaults(handler=run_check)


def run_check(args: argparse.Namespace, settings: Settings) -> int:
    done = check_presets(
        settings, chart_change=args.chart_change, say=lambda text: print(text, flush=True)
    )
    for note in done.notes:
        print(f"note: {note}")
    print(
        f"\nThe pass mark is {PASS_MARK.median:g} for the typical score and {PASS_MARK.p95:g} for "
        "the worst spots (dE00)."
    )
    for preset in done.check.presets:
        _print_preset(preset)
    print("\nThe Presets page of the app shows the photos.")
    unjudged = any(not each.photos or each.unjudged for each in done.check.presets)
    if unjudged:
        print("error: not everything could be judged. The reasons are above.", file=sys.stderr)
    return 1 if unjudged else 0


def _print_preset(preset: PresetCheck) -> None:
    why = f": {preset.reason}" if preset.reason else ""
    print(f"{preset.name or 'No preset, the matching LUT alone'}: {_WORDS[preset.state]}{why}")
    for photo in preset.photos:
        if photo.result is not None:
            scores = f", {photo.result.typical:.1f} and {photo.result.worst:.1f}"
        else:
            scores = f": {photo.reason}" if photo.reason else ""
        print(f"  {photo.name}: {_WORDS[photo.state]}{scores}")
