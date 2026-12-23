"""``image-roll lut``: write the chart, turn what an editor exports into ``.cube`` files, fit the
matching LUT and report how close it comes.

None of these needs the photos dataset, so they run on the computer the editor is on.
"""

from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING

from image_roll.lut.chart import Undo, change_from_chart, read_chart, undo_change, write_chart
from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.errors import CubeError, ExportError, LutError, MatchError
from image_roll.lut.matching import CHART_NAME as CHART_NAME
from image_roll.lut.matching import (
    UNTOUCHED,
    find_photos,
    fit_matching,
    is_untouched,
    matching_name,
    read_matching,
    record_path,
    untouched_folder,
    write_matching,
)
from image_roll.lut.profile import read_profile
from image_roll.lut.validate import PASS_MARK, PresetReport, make_report, write_report
from image_roll.render.recipe import RECIPE

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

#: The mean difference (CIEDE2000) under which a preset is taken to have done nothing.
_NO_EFFECT = 0.05


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "lut", help="Turn an editor's presets into LUTs (.cube files), by way of a colour chart."
    )
    actions = parser.add_subparsers(dest="action", metavar="<action>", required=True)

    chart = actions.add_parser(
        "chart", help=f"Write the colour chart, {CHART_NAME}, for the editor to export."
    )
    chart.add_argument("folder", type=Path, help="the folder to write it in")
    chart.set_defaults(plain_handler=run_chart)

    convert = actions.add_parser(
        "convert",
        help="Turn the exported charts into one .cube file per preset.",
        description=f"Each folder in <exports> holds the chart as {CHART_NAME}, exported with the "
        f"preset the folder is named for, or in {UNTOUCHED} with none.",
    )
    convert.add_argument("exports", type=Path, help="the folder that holds one folder per preset")
    convert.add_argument("--out", type=Path, required=True, help="the folder for the .cube files")
    altered = convert.add_mutually_exclusive_group()
    altered.add_argument(
        "--correct",
        action="store_true",
        help="when the editor changed the chart without a preset, take that change out of each LUT",
    )
    altered.add_argument(
        "--as-is",
        action="store_true",
        help="when the editor changed the chart without a preset, leave that change in each LUT",
    )
    _add_replace(convert)
    convert.set_defaults(plain_handler=run_convert)

    fit = actions.add_parser(
        "fit",
        help="Fit the matching LUT of a camera, from renders and an editor's exports.",
        description="Fit the LUT that turns image-roll's render of a RAW file into the editor's "
        f"export of it with no preset, in <exports>/{UNTOUCHED}. A third of the photos is kept "
        "out of the fit, for `image-roll lut report` to judge it on. Nothing in the three "
        "folders is changed.",
    )
    _add_folders(fit)
    fit.add_argument("--out", type=Path, required=True, help="the folder for the LUT")
    fit.add_argument(
        "--replace", action="store_true", help="write over this camera's LUT for this recipe"
    )
    fit.set_defaults(plain_handler=run_fit)

    report = actions.add_parser(
        "report",
        help="Measure how close the matching LUT and the presets come to the editor's exports.",
        description="Compare whole photos that were kept out of the fit with the editor's "
        "exports of them, with no preset and with each preset that was exported. Exits 1 when "
        "something could not be judged. A preset that fails with every photo judged is a "
        "result, and exits 0.",
    )
    _add_folders(report)
    report.add_argument(
        "--match", type=Path, required=True, help="the matching LUT, a .cube file from `lut fit`"
    )
    report.add_argument(
        "--presets", type=Path, help="the folder with the presets' .cube files from `lut convert`"
    )
    report.add_argument("--out", type=Path, required=True, help="the .json file to write")
    report.add_argument(
        "--replace", action="store_true", help="write over a report that is already there"
    )
    report.set_defaults(plain_handler=run_report)

    profile = actions.add_parser(
        "profile",
        help="Turn the colour table inside a creative profile (.xmp) into a .cube file.",
    )
    profile.add_argument("profiles", type=Path, nargs="+", help="the .xmp files")
    profile.add_argument("--out", type=Path, required=True, help="the folder for the .cube files")
    _add_replace(profile)
    profile.set_defaults(plain_handler=run_profile)


def _add_folders(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("raws", type=Path, help="the folder with the RAW files")
    parser.add_argument("renders", type=Path, help="the folder with image-roll's renders of them")
    parser.add_argument(
        "exports", type=Path, help="the folder that holds one folder of exports per preset"
    )


def _add_replace(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--replace", action="store_true", help="write over a .cube file that is already there"
    )


def run_chart(args: argparse.Namespace) -> int:
    path = args.folder / CHART_NAME
    write_chart(path)
    print(f"Wrote {path}.\nNext: develop and export it as docs/presets.md §2 says.")
    return 0


def run_convert(args: argparse.Namespace) -> int:
    """Convert every preset's chart. One that is wrong is named, and the rest still convert."""
    exports: Path = args.exports
    if not exports.is_dir():
        raise ExportError(f"{exports} is not a folder.", hint="Name the folder of exports.")
    _check_outside(args.out, exports)
    untouched_path = untouched_folder(exports) / CHART_NAME
    if not untouched_path.is_file():
        raise ExportError(
            f"{untouched_path} is missing: the chart exported with no preset.",
            hint="Every preset is compared with it. Export it as docs/presets.md §2 says.",
        )
    _check_one_chart(untouched_path)
    untouched = read_chart(untouched_path)
    undo = _decide(untouched, args)

    presets = []
    for folder in sorted(path for path in exports.iterdir() if path.is_dir()):
        if is_untouched(folder) or folder.name.startswith("."):
            continue
        if (folder / CHART_NAME).is_file():
            presets.append(folder)
        else:
            print(f"{folder.name}: skipped, for it holds no {CHART_NAME}.")
    if not presets:
        raise ExportError(
            f"{exports} holds no preset's chart.",
            hint=f"Export the chart once per preset, to <preset's name>/{CHART_NAME}.",
        )

    _check_names([(folder.name, folder) for folder in presets])

    failed = 0
    for folder in presets:
        try:
            _check_one_chart(folder / CHART_NAME)
            preset = read_chart(folder / CHART_NAME, title=folder.name)
            effect = float(delta_e(untouched.table, preset.table).mean())
            lut, left = undo.correct(preset) if undo else (preset, 0.0)
            _write(args, folder.name, lut)
        except LutError as error:
            print(f"error: {error}", file=sys.stderr)
            failed += 1
            continue
        if effect < _NO_EFFECT:
            print(f"  {folder.name} changes no colour. Check that the preset was applied.")
        else:
            print(f"  It changes colours by {effect:.1f} on average (dE00).")
        if undo:
            print(f"  With the correction checked, it is off by {left:.2f} at most.")
    return 1 if failed else 0


def _check_one_chart(chart: Path) -> None:
    """Refuse a chart with a numbered one beside it, as the editor names a second export."""
    others = sorted(chart.parent.glob(f"{chart.stem}-*{chart.suffix}"))
    if others:
        raise ExportError(
            f"{chart} has another chart beside it, {others[-1]}, which is probably newer.",
            hint="Empty the folder and export into it again, or keep only the right chart, "
            f"named {CHART_NAME}.",
        )


def _check_names(sources: list[tuple[str, Path]]) -> None:
    """Refuse two sources that would write one file, also where letter case does not count."""
    seen: dict[str, Path] = {}
    for name, source in sources:
        key = unicodedata.normalize("NFC", name).casefold()
        if key in seen:
            raise CubeError(
                f"{seen[key]} and {source} would both become {name}.cube.",
                hint="Rename one, or convert them into different folders.",
            )
        seen[key] = source


def _decide(untouched: Lut, args: argparse.Namespace) -> Undo | None:
    """Say what the editor did to the untouched chart, and stop until it is decided on.

    The answer is how to take the change out, or ``None`` when nothing is to be taken out.
    """
    change = change_from_chart(untouched)
    if not change.visible:
        print("The chart exported with no preset came back unchanged.")
        return None
    measured = (
        "The editor changed the chart exported with no preset, by "
        f"{change.mean:.2f} on average and {change.largest:.2f} at most (dE00)"
    )
    if not args.correct and not args.as_is:
        raise ExportError(
            f"{measured}. It changes every export the same way, presets included.",
            hint="Reset that chart's settings and export every chart again. Or run this again "
            "with --correct to take the change out of each LUT, or --as-is to leave it in.",
        )
    if args.as_is:
        print(f"{measured}. Left in each LUT.")
        return None
    undo = undo_change(untouched)
    print(
        f"{measured}. Taken out of each LUT: {undo.missed:.1%} of the colours were missed, and "
        f"the worst is off by {undo.worst:.2f}."
    )
    return undo


def run_fit(args: argparse.Namespace) -> int:
    """Fit and write a matching LUT. A photo that cannot be used is named, and the rest are."""
    _check_outside(args.out, args.raws, args.renders, args.exports)
    photos = find_photos(args.raws, args.renders, RECIPE.identity)
    out = _folder(args.out)
    _check_free(out / matching_name(photos[0].render), args)
    fitted = fit_matching(photos, args.exports, say=print)
    match = fitted.match
    path = write_matching(out, match)
    print(f"Wrote {path}, for the {match.camera} and this recipe, from {len(match.fitted)} photos.")
    print(f"  They showed {match.coverage.share:.0%} of the colour space.")
    for note in fitted.notes:
        print(f"  {note}")
    for error in fitted.refused:
        print(f"error: left out of the fit: {error}", file=sys.stderr)
    for problem in fitted.problems:
        print(f"error: not used: {problem}", file=sys.stderr)
    print("Next: image-roll lut report. Only that says how good the LUT is.")
    return 1 if fitted.refused or fitted.problems else 0


def run_report(args: argparse.Namespace) -> int:
    """Judge a matching LUT and the presets. A verdict is a result, whichever it is."""
    out: Path = args.out
    if out.suffix.lower() != ".json" or out.is_dir():
        raise MatchError(f"{out} is not the name of a .json file.", hint="End it in .json.")
    _check_outside(out.parent, args.raws, args.renders, args.exports)
    record = record_path(args.match)
    if out.name.lower().endswith(".cube.json") or _same(out, record):
        raise MatchError(
            f"{out} is the name of a matching LUT's record, and the LUT is of no use without it.",
            hint="Give the report another name, such as report.json.",
        )
    _check_free(out, args)
    match = read_matching(args.match)
    photos = find_photos(args.raws, args.renders, match.recipe)
    report = make_report(match, photos, args.exports, args.presets, say=print)
    _folder(out.parent)
    write_report(out, report)
    print(
        f"\nThe difference from the editor (dE00): typical, then what 1 pixel in 20 exceeds. The "
        f"pass mark is {PASS_MARK.median:g} and {PASS_MARK.p95:g}."
    )
    for preset in report.presets:
        _print_preset(preset)
    for problem in report.problems:
        print(f"error: not judged: {problem}", file=sys.stderr)
    print(f"Wrote {out}.")
    unjudged = any(preset.unjudged for preset in report.presets)
    return 1 if report.problems or unjudged else 0


def _print_preset(preset: PresetReport) -> None:
    print(f"\n{preset.preset or 'No preset, the matching LUT alone'}: {preset.verdict}")
    for reason in preset.reasons:
        print(f"  {reason}")
    for photo in preset.photos:
        score, before = photo.score, photo.without_matching
        print(
            f"  {photo.name}: {score.median:.1f} and {score.p95:.1f}. Without the matching LUT "
            f"{before.median:.1f} and {before.p95:.1f}."
        )
        for reason in photo.reasons:
            print(f"    - {reason}")


def run_profile(args: argparse.Namespace) -> int:
    _check_names([(path.stem, path) for path in args.profiles])
    failed = 0
    for path in args.profiles:
        try:
            profile = read_profile(path)
            _write(args, path.stem, profile.to_lut())
        except LutError as error:
            print(f"error: {error}", file=sys.stderr)
            failed += 1
            continue
        print(
            f"  From a table of {profile.table.size} steps a side in {profile.primaries}. It has "
            "not been compared with the editor's own result."
        )
        if profile.left_out:
            print(f"  Not in the LUT: {', '.join(profile.left_out)}. Use the chart for those.")
    return 1 if failed else 0


def _write(args: argparse.Namespace, name: str, lut: Lut) -> None:
    out: Path = args.out
    path = out / f"{name}.cube"
    _check_free(path, args)
    _folder(out)
    write_cube(path, lut)
    print(f"Wrote {path}.")


def _check_outside(out: Path, *inputs: Path) -> None:
    """Refuse to write into a folder that is only read, by whatever link or letter case."""
    whole = out.resolve()
    for folder in inputs:
        if any(_same(place, folder) for place in (whole, *whole.parents)):
            raise MatchError(
                f"{out} is in {folder}, which this command only reads.",
                hint="Name a folder outside it with --out.",
            )


def _same(one: Path, other: Path) -> bool:
    try:
        return one.samefile(other)
    except OSError:
        return False


def _check_free(path: Path, args: argparse.Namespace) -> None:
    if path.exists() and not args.replace:
        raise CubeError(
            f"{path} already exists, and is not replaced.",
            hint="Add --replace to write over it, or give another place with --out.",
        )


def _folder(path: Path) -> Path:
    """Make a folder for the output, when it is not there."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise CubeError(
            f"{path} cannot be made: {error.strerror}.", hint="Name another folder with --out."
        ) from error
    return path
