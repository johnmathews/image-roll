"""``image-roll presets check``: judge the presets and write what the app's page shows."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from image_roll.config import Settings
from image_roll.lut.cli import add_chart_change
from image_roll.lut.validate import BADLY, ONE_IN, PASS_MARK
from image_roll.presets.check import check_presets
from image_roll.presets.record import PhotoCheck, PresetCheck, State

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
        description="Render the RAW copies, fit the LUT of each preset and compare the photos. "
        "Each photo is judged by a LUT that was fitted without it. The app's Presets page shows "
        "the result. What is done already is used again, so a stopped run goes on when the "
        "command is run again. The exports and the RAW copies are only read. Never runs beside "
        "an analysis or a render. Exits 1 when a photo could not be judged. A preset that fails "
        "is a result, and exits 0.",
    )
    add_chart_change(check)
    check.set_defaults(handler=run_check)


def run_check(args: argparse.Namespace, settings: Settings) -> int:
    done = check_presets(
        settings, chart_change=args.chart_change, say=lambda text: print(text, flush=True)
    )
    for note in done.notes:
        print(f"note: {note}")
    print(
        f"\nA photo passes at {PASS_MARK.median:g} for the typical score and {PASS_MARK.p95:g} for "
        f"the worst spots (dE00), and fails badly over {BADLY.median:g} or {BADLY.p95:g}.\n"
        f"A preset passes when at most one photo in {ONE_IN} does not, and none fails badly."
    )
    for preset in done.check.presets:
        _print_preset(preset)
    print("\nThe Presets page of the app shows the photos.")
    unjudged = any(each.unjudged for each in done.check.presets)
    if unjudged:
        print("error: not everything could be judged. The reasons are above.", file=sys.stderr)
    return 1 if unjudged else 0


def _print_preset(preset: PresetCheck) -> None:
    tally = preset.tally
    print(
        f"{preset.name or 'No preset'}: {_WORDS[preset.state]}. {tally.not_passing} of "
        f"{tally.photos} photos do not pass, and {tally.may_fail} may."
    )
    for remark in (preset.reason, *preset.remarks):
        if remark:
            print(f"  Remark: {remark}")
    for photo in preset.photos:
        print(f"  {photo.name}: {_does(photo)}")


def _does(photo: PhotoCheck) -> str:
    if photo.result is None:
        return _WORDS[photo.state] + (f": {photo.reason}" if photo.reason else "")
    does = "fails badly" if photo.badly else _WORDS[photo.state]
    return f"{does}, {photo.result.typical:.1f} and {photo.result.worst:.1f}"
