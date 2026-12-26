"""``image-roll lut``: write the chart, and turn what an editor exports into ``.cube`` files that
are judged on photos they have not seen.

None of these needs the photos dataset, so they run on the computer the editor is on.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from image_roll.lut.chart import write_chart
from image_roll.lut.charts import ChartChange, Charts
from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.errors import CubeError, ExportError, LutError, MatchError
from image_roll.lut.exports import read_all_exports
from image_roll.lut.folder import PresetReport, judge_folder, make_report, write_report
from image_roll.lut.groups import groups_of
from image_roll.lut.matching import (
    CHART_NAME,
    UNTOUCHED,
    find_photos,
    find_strays,
    lut_name,
    one_kind,
    record_path,
    write_fitted,
)
from image_roll.lut.pairs import Pairs
from image_roll.lut.profile import read_profile
from image_roll.lut.validate import BADLY, ONE_IN, PASS_MARK
from image_roll.presets.record import shown
from image_roll.render.recipe import RECIPE

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

REPORT_NAME = "report.json"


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

    fit = actions.add_parser(
        "fit",
        help="Fit the LUT of every preset, and judge each on photos it has not seen.",
        description="Fit one LUT per folder in <exports>, from image-roll's renders to what the "
        f"editor exported. A folder is named for its preset, or {UNTOUCHED}. Each photo is "
        "judged by a LUT that was fitted without it and without its scene. The LUT that is "
        f"written is fitted to all photos. {REPORT_NAME} has the verdicts. Nothing in the three "
        "folders is changed. Exits 1 when something could not be judged. A preset that fails "
        "is a result, and exits 0.",
    )
    fit.add_argument("raws", type=Path, help="the folder with the RAW files")
    fit.add_argument("renders", type=Path, help="the folder with image-roll's renders of them")
    fit.add_argument(
        "exports", type=Path, help="the folder that holds one folder of exports per preset"
    )
    fit.add_argument(
        "--out", type=Path, required=True, help="the folder for the LUTs and the report"
    )
    add_chart_change(fit)
    fit.add_argument(
        "--replace", action="store_true", help="write over LUTs and a report already there"
    )
    fit.set_defaults(plain_handler=run_fit)

    profile = actions.add_parser(
        "profile",
        help="Turn the colour table inside a creative profile (.xmp) into a .cube file.",
    )
    profile.add_argument("profiles", type=Path, nargs="+", help="the .xmp files")
    profile.add_argument("--out", type=Path, required=True, help="the folder for the .cube files")
    _add_replace(profile)
    profile.set_defaults(plain_handler=run_profile)


def add_chart_change(parser: argparse.ArgumentParser) -> None:
    """``--correct`` and ``--as-is``, which also ``image-roll presets check`` takes."""
    changed = parser.add_mutually_exclusive_group()
    for choice, does in (
        (ChartChange.CORRECT, "take that change out of each preset's chart"),
        (ChartChange.AS_IS, "leave that change in each preset's chart"),
    ):
        changed.add_argument(
            f"--{choice.value}",
            dest="chart_change",
            action="store_const",
            const=choice,
            help=f"when the editor changed the chart without a preset, {does}",
        )


def _print(text: str, *, to: TextIO | None = None) -> None:
    """Print lines that may hold a file's or folder's name.

    Linux allows a name that is no text, and printing one as it is stops the command.
    """
    print("\n".join(shown(line) for line in text.split("\n")), file=to, flush=True)


def _add_replace(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--replace", action="store_true", help="write over a .cube file that is already there"
    )


def run_chart(args: argparse.Namespace) -> int:
    path = args.folder / CHART_NAME
    write_chart(path)
    _print(f"Wrote {path}.\nNext: develop and export it as docs/presets.md §2 says.")
    return 0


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


def run_fit(args: argparse.Namespace) -> int:
    """Fit and judge every folder. What cannot be judged is named, and the rest goes on."""
    exports: Path = args.exports
    if not exports.is_dir():
        raise ExportError(f"{exports} is not a folder.", hint="Name the folder of exports.")
    _check_outside(args.out, args.raws, args.renders, exports)
    photos = find_photos(args.raws, args.renders, RECIPE.identity)
    one_kind(photos)
    groups = groups_of(photos)
    folders = read_all_exports(exports, [photo.name for photo in photos])
    _check_names([(each.folder.name, each.folder) for each in folders])
    out = _folder(args.out)
    paths = {each.id: out / lut_name(each.name, photos[0].render) for each in folders}
    for path in (*paths.values(), out / REPORT_NAME):
        _check_free(path, args)

    _print("Each group of photos is judged by LUTs fitted to the other groups:")
    for group in groups:
        _print(f"  {', '.join(photo.name for photo in group.photos)}")
    charts = Charts(folders[0].folder, args.chart_change)
    reports, has_rule = [], []
    with tempfile.TemporaryDirectory(prefix=".image-roll-", dir=out) as scratch:
        pairs = Pairs(Path(scratch))
        for folder in folders:
            _print(f"\n{folder.label}")
            report, fitted = judge_folder(
                folder, groups, charts, pairs, say=lambda text: _print(f"  {text}")
            )
            pairs.forget()
            reports.append(report)
            path = paths[folder.id]
            if fitted is None:
                # One from an earlier run is of other files.
                path.unlink(missing_ok=True)
                record_path(path).unlink(missing_ok=True)
            else:
                write_fitted(path, fitted)
                has_rule.append(fitted.rule is not None)
                _print(f"  Wrote {path}, from {sum(map(len, fitted.groups))} photos.")
    strays = [f"{path}: it is in no preset's folder." for path in find_strays(exports, ())]
    write_report(out / REPORT_NAME, make_report(photos, groups, reports, strays))

    _print(
        f"\nThe difference from the editor (dE00): typical, then what 1 pixel in 20 exceeds. A "
        f"photo passes at {PASS_MARK.median:g} and {PASS_MARK.p95:g}, and fails badly over "
        f"{BADLY.median:g} or {BADLY.p95:g}.\nA preset passes when at most one photo in {ONE_IN} "
        "does not, and none fails badly."
    )
    for report in reports:
        _print_preset(report)
    for stray in strays:
        _print(f"error: not judged: {stray}", to=sys.stderr)
    if any(has_rule):
        _print(
            "\nA .cube file here holds only a part of the preset: image-roll first changes the "
            "exposure and the contrast of each photo, by the rule in the record beside it."
        )
    _print(f"\nWrote {out / REPORT_NAME}.")
    return 1 if strays or any(report.unjudged for report in reports) else 0


def _print_preset(preset: PresetReport) -> None:
    verdict = "not judged" if preset.verdict is None else preset.verdict.value
    _print(
        f"\n{preset.preset or 'No preset'}: {verdict}. {preset.not_passing} of {preset.count} "
        f"photos do not pass, and {preset.may_fail} may."
    )
    for remark in preset.remarks:
        _print(f"  Remark: {remark}")
    for photo in preset.photos:
        score, before = photo.score, photo.chart_alone
        does = "fails badly" if photo.badly else "passes" if photo.passes else "fails"
        _print(
            f"  {photo.name}: {does}, {score.median:.1f} and {score.p95:.1f}. Before the fit "
            f"{before.median:.1f} and {before.p95:.1f}. Its own change first: {photo.change}."
        )
        for reason in photo.reasons:
            _print(f"    - {reason}")
    for each in preset.unjudged:
        _print(f"  {each.name}: not judged. {each.reason}")


def run_profile(args: argparse.Namespace) -> int:
    _check_names([(path.stem, path) for path in args.profiles])
    failed = 0
    for path in args.profiles:
        try:
            profile = read_profile(path)
            _write(args, path.stem, profile.to_lut())
        except LutError as error:
            _print(f"error: {error}", to=sys.stderr)
            failed += 1
            continue
        _print(
            f"  From a table of {profile.table.size} steps a side in {profile.primaries}. It has "
            "not been compared with the editor's own result."
        )
        if profile.left_out:
            _print(f"  Not in the LUT: {', '.join(profile.left_out)}. Use the chart for those.")
    return 1 if failed else 0


def _write(args: argparse.Namespace, name: str, lut: Lut) -> None:
    out: Path = args.out
    path = out / f"{name}.cube"
    _check_free(path, args)
    _folder(out)
    write_cube(path, lut)
    _print(f"Wrote {path}.")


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
