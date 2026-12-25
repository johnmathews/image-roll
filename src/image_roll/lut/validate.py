"""How close our pictures come to the editor's, on whole photos the fit has not seen.

A photo is judged with the matching LUT, and a preset's LUT after it, on every pixel of the
render. Both pictures are then averaged to about 1,000 pixels on the long side, laid on one
another and compared with CIEDE2000. Inside the outer frame every pixel that both pictures have
counts, at edges and where something is clipped too. ``docs/matching.md`` §5 says so for whoever
reads a figure.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.colour import delta_e, srgb_to_lab
from image_roll.lut.cube import Lut, read_cube
from image_roll.lut.errors import LutError, MatchError, PairError
from image_roll.lut.files import write_whole
from image_roll.lut.fit import Coverage
from image_roll.lut.matching import (
    UNTOUCHED,
    MatchingLut,
    Photo,
    check_same_photo,
    find_exports,
    find_strays,
    near_in_time,
    preset_folders,
    record_path,
    untouched_folder,
)
from image_roll.lut.pair import FRAME, Colours, Mask, align, box, halve, reduce_picture
from image_roll.lut.tiff import read_rgb16
from image_roll.lut.words import KINDS, direction, kinds


@dataclass(frozen=True, slots=True)
class PassMark:
    """The largest differences (CIEDE2000) at which a photo passes."""

    median: float
    p95: float


#: The pass mark, and the one place that sets it. A photo is judged on the one decimal shown.
PASS_MARK = PassMark(median=2.0, p95=5.0)

#: A pass is still worth a look when one place in the photo, or one kind of colour in it, is off
#: by this much on average: more than a person overlooks.
SEEN_AT_ONCE = 5.0
#: The side of such a place, as a share of the long side, and the share of the photo from which
#: a kind of colour is named.
_SPOT = 1 / 16
_NAMED = 0.01
#: The share of a photo's colours that the fit must have shown before the rest is remarked on.
_WELL_COVERED = 0.95
#: The share of a photo inside the frame that the export may lack. Real pairs lack nothing: they
#: move by less than the frame is wide.
_MOST_LACKING = 0.01
#: How many averages a side go into one for the figure of broad areas.
_BROAD = 8
_CELLS = 32
_SAME_SCENE = timedelta(minutes=5)

_FORMAT = 1
_PASSES, _FAILS, _UNDECIDED = "passes", "fails", "undecided"


@dataclass(frozen=True, slots=True)
class Score:
    """The difference between two pictures: half of the pixels are off by no more than
    ``median``, and 95 in 100 by no more than ``p95``."""

    median: float
    p95: float

    @classmethod
    def of(cls, off: NDArray[np.floating]) -> Score:
        median, p95 = np.percentile(off, [50, 95])
        return cls(round(float(median), 2), round(float(p95), 2))

    @property
    def passes(self) -> bool:
        shown = round(self.median, 1), round(self.p95, 1)
        return shown[0] <= PASS_MARK.median and shown[1] <= PASS_MARK.p95


@dataclass(frozen=True, slots=True)
class Kind:
    """One kind of colour in a photo, and how far off it is."""

    name: str
    share: float
    median: float
    #: Which way image-roll differs from the editor, such as "darker and bluer".
    direction: str


@dataclass(frozen=True, slots=True)
class Spot:
    """The place that is furthest off: a square round a middle, as shares of the photo."""

    across: float
    down: float
    #: Its side, as a share of the photo's long side.
    side: float
    mean: float


@dataclass(frozen=True, slots=True)
class PhotoReport:
    """One photo beside the editor's export of it."""

    name: str
    sha256: str
    passes: bool
    #: A pass with something in it that a person would see at once.
    look: bool
    score: Score
    #: The same without the matching LUT, so the gain shows.
    without_matching: Score
    #: What would be left if every colour had the best answer a LUT can give in this photo.
    best_lut: Score
    #: The score of areas eight times as wide, where noise and fine detail are gone.
    broad: Score
    #: The share of the photo whose colours the fit had seen.
    covered: float
    kinds: tuple[Kind, ...]
    worst_spot: Spot
    reasons: tuple[str, ...]
    #: The share of the whole photo that was compared: all but the frame and what the export
    #: lacks beside it.
    judged: float


@dataclass(frozen=True, slots=True)
class PresetReport:
    """The verdict on one preset, or on the matching LUT alone when ``preset`` is ``None``."""

    preset: str | None
    verdict: str
    reasons: tuple[str, ...]
    photos: tuple[PhotoReport, ...]
    #: Photos of it that could not be judged, and why. Whatever the verdict, it does not speak
    #: for these.
    unjudged: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Report:
    """What :func:`make_report` found, ready for :func:`write_report`."""

    match: MatchingLut
    presets: tuple[PresetReport, ...]
    #: What was not judged, and why.
    problems: tuple[str, ...]


def compare(
    ours: Colours,
    without: Colours,
    plain: Colours,
    theirs: Colours,
    inside: Mask,
    cover: Coverage,
    *,
    with_preset: bool = False,
    plain_passes: bool | None = None,
) -> PhotoReport:
    """Compare a photo's pictures, all at the size of :func:`~image_roll.lut.pair.halve`.

    ``ours`` is the judged result, ``without`` the same with no matching LUT, ``plain`` the
    render with no LUT at all, and ``theirs`` the editor's, brought onto them.

    ``with_preset`` says that ``ours`` has a preset's LUT in it, and ``plain_passes`` whether the
    same photo passes with no preset, or ``None`` when that is not known. They decide which LUT
    the reasons point to.
    """
    theirs_lab, ours_lab = srgb_to_lab(theirs[inside]), srgb_to_lab(ours[inside])
    off = np.zeros(inside.shape)
    off[inside] = delta_e(ours[inside], theirs[inside])
    score = Score.of(off[inside])
    named = _by_kind(ours_lab, theirs_lab, off[inside])
    spot = _worst_spot(off, inside)
    covered = float(cover.covers(plain[inside]).mean())
    report = PhotoReport(
        name="",
        sha256="",
        passes=score.passes,
        look=score.passes
        and (spot.mean > SEEN_AT_ONCE or any(kind.median > SEEN_AT_ONCE for kind in named)),
        score=score,
        without_matching=Score.of(delta_e(without[inside], theirs[inside])),
        best_lut=Score.of(delta_e(_best(ours, plain, theirs, inside), theirs[inside])),
        broad=_broad(ours, theirs, inside),
        covered=round(covered, 3),
        kinds=named,
        worst_spot=spot,
        reasons=(),
        judged=round(float(inside.mean()), 3),
    )
    return replace(report, reasons=_reasons(report, with_preset, plain_passes))


def _by_kind(
    ours: NDArray[np.float64], theirs: NDArray[np.float64], off: NDArray[np.float64]
) -> tuple[Kind, ...]:
    """The kinds of colour that take up enough of the photo, the furthest off first."""
    kind = kinds(theirs)
    found = []
    for place, name in enumerate(KINDS):
        here = kind == place
        share = float(here.mean())
        if share < _NAMED:
            continue
        way = direction((ours[here] - theirs[here]).mean(axis=0), theirs[here].mean(axis=0))
        median = round(float(np.median(off[here])), 2)
        found.append(Kind(name, round(share, 3), median, way))
    return tuple(sorted(found, key=lambda each: -each.median))


def _worst_spot(off: NDArray[np.float64], inside: Mask) -> Spot:
    height, width = off.shape
    side = max(3, round(max(height, width) * _SPOT)) | 1
    mean = box(off, side)
    mean[box(inside.astype(np.float64), side) < 1 - 1e-6] = 0
    row, column = np.unravel_index(int(mean.argmax()), mean.shape)
    return Spot(
        across=round((int(column) + 0.5) / width, 3),
        down=round((int(row) + 0.5) / height, 3),
        side=round(side / max(height, width), 3),
        mean=round(float(mean.max()), 2),
    )


def _best(ours: Colours, plain: Colours, theirs: Colours, inside: Mask) -> Colours:
    """Ours, with the average difference of each colour taken out. A LUT can do no more.

    It gives one answer per colour, wherever the colour is. What is left differs from place to
    place in the photo.
    """
    cell = np.minimum((plain[inside] * _CELLS).astype(np.int64), _CELLS - 1)
    place = cell @ np.array([1, _CELLS, _CELLS**2])
    count = np.maximum(np.bincount(place, minlength=_CELLS**3), 1)
    result = ours[inside].copy()
    for channel in range(3):
        gap = theirs[inside][:, channel] - result[:, channel]
        result[:, channel] += (np.bincount(place, gap, _CELLS**3) / count)[place]
    return np.clip(result, 0, 1)


def _broad(ours: Colours, theirs: Colours, inside: Mask) -> Score:
    rows, columns = (length // _BROAD for length in inside.shape)

    def averaged(image: Colours) -> NDArray[np.float64]:
        part = image[: rows * _BROAD, : columns * _BROAD]
        blocks = part.reshape(rows, _BROAD, columns, _BROAD, -1)
        return np.asarray(blocks.mean(axis=(1, 3), dtype=np.float64))

    whole = averaged(inside[..., None].astype(np.float32))[..., 0] == 1
    return Score.of(delta_e(averaged(ours)[whole], averaged(theirs)[whole]))


def _reasons(report: PhotoReport, with_preset: bool, plain_passes: bool | None) -> tuple[str, ...]:
    """Why a photo fails, or what to look at in one that passes. Empty for a plain pass."""
    if report.passes and not report.look:
        return ()
    score, spot, reasons = report.score, report.worst_spot, []
    if round(score.median, 1) > PASS_MARK.median:
        reasons.append(
            f"The typical difference is {score.median:.1f}, and at most {PASS_MARK.median:g} "
            "passes."
        )
    if round(score.p95, 1) > PASS_MARK.p95:
        reasons.append(
            f"One pixel in 20 is off by more than {score.p95:.1f}, and at most {PASS_MARK.p95:g} "
            "passes."
        )
    if report.passes:
        reasons.append("It passes, and a person would still see the difference.")
    if report.kinds:
        worst = report.kinds[0]
        reasons.append(
            f"Furthest off are the {worst.name}, by {worst.median:.1f} on {worst.share:.0%} of the "
            f"photo: image-roll is {worst.direction} there."
        )
    reasons.append(
        f"The worst place is {spot.across:.0%} from the left and {spot.down:.0%} from the top, off "
        f"by {spot.mean:.1f} on average."
    )
    presets_own = with_preset and plain_passes is True
    if report.covered < _WELL_COVERED and not presets_own:
        reasons.append(
            f"No photo of the fit showed the colours of {1 - report.covered:.0%} of this photo."
        )
    if report.passes:
        return tuple(reasons)
    if report.best_lut.passes and presets_own:
        reasons.append(
            "With no preset this photo passes, so it is the preset's own LUT that is off. Export "
            "its chart and convert it again. If that changes nothing, the preset sets something "
            "the chart cannot show, such as a camera profile or a white balance."
        )
    elif report.best_lut.passes and with_preset and plain_passes is None:
        reasons.append(
            "A LUT could do better on these colours. This photo was not judged with no preset, so "
            "it is not known whether the matching LUT or the preset's own is off."
        )
    elif report.best_lut.passes and report.covered < _WELL_COVERED:
        reasons.append("A LUT could do better on these colours: more photos with them would help.")
    elif report.best_lut.passes:
        reasons.append(
            "A LUT could do better on these colours, and the photos of the fit show them: they "
            "ask for something else. `image-roll lut fit` names photos that do not agree."
        )
    elif report.broad.passes:
        reasons.append(
            "Broad areas pass. What is left is noise or fine detail, which no LUT holds."
        )
    else:
        reasons.append(
            "No LUT could make this photo pass: one colour is off differently in different places, "
            "as with darker corners, a local adjustment or noise."
        )
    return tuple(reasons)


# --- a folder of exports ---------------------------------------------------------------------


@dataclass(slots=True)
class _Group:
    """The exports of one folder, and what became of them."""

    preset: str | None
    lut: Lut | None
    exports: dict[str, Path]
    photos: list[PhotoReport] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    #: What is worth saying and leaves the verdict alone.
    notes: list[str] = field(default_factory=list)


def make_report(
    match: MatchingLut,
    photos: Sequence[Photo],
    exports: Path,
    presets: Path | None = None,
    *,
    say: Callable[[str], None] = lambda text: None,
) -> Report:
    """Judge the matching LUT, and every preset's LUT after it, on the photos held out.

    Whether a photo was held out is what the LUT's own record says. ``presets`` is the folder
    of the presets' ``.cube`` files, each named for its folder of exports.
    """
    held, fitted = {each.sha256 for each in match.held_out}, {e.sha256 for e in match.fitted}
    for photo in photos:
        match.check(photo.render)
    judged = [photo for photo in photos if photo.render.sha256 in held]
    if not judged:
        raise MatchError(
            "None of these photos was held out of the fit, so there is nothing to judge the LUT "
            "on.",
            hint="Use the folder of RAW files the LUT was fitted with.",
        )
    groups, problems = _groups(exports, photos, presets, match)
    untouched = groups[0]
    for photo in photos:
        if photo.render.sha256 in held:
            continue
        if photo.render.sha256 not in fitted:
            untouched.notes.append(
                f"{photo.name} is not judged: the fit neither used it nor held it out."
            )
        for group in groups[1:]:
            if photo.name in group.exports:
                known = "was in the fit" if photo.render.sha256 in fitted else "is new to it"
                group.problems.append(
                    f"{photo.name} {known}, so it is not judged. Fit the LUT again: it then holds "
                    "out every photo that was exported with a preset."
                )
    for gone in [each for each in match.held_out if each.sha256 not in _shas(judged)]:
        for group in groups if gone.with_preset else [untouched]:
            group.problems.append(
                f"{gone.name} was held out of the fit, and its RAW file is missing."
            )
    for photo in judged:
        if photo.name not in untouched.exports:
            untouched.problems.append(f"{photo.name} has no export in {UNTOUCHED}.")
        _judge(photo, [group for group in groups if photo.name in group.exports], match)
        say(f"{photo.name}: compared.")
    return Report(match, tuple(_verdict(group, untouched) for group in groups), tuple(problems))


def _shas(photos: Sequence[Photo]) -> set[str]:
    return {photo.render.sha256 for photo in photos}


def _groups(
    exports: Path, photos: Sequence[Photo], presets: Path | None, match: MatchingLut
) -> tuple[list[_Group], list[str]]:
    """The folders to judge, no preset first, with what is missing from each or unknown in it.

    Every preset is expected to have the photos that any preset has, or had when the LUT was
    fitted. A photo that no preset ever had cannot be known here.
    """
    names = [photo.name for photo in photos]
    folder = untouched_folder(exports)
    untouched = _Group(None, None, find_exports(folder, names))
    # Which photos belong here is in the LUT's record, so a file too many hides nothing.
    untouched.notes += [
        f"{path.name} in {UNTOUCHED} matches no RAW file." for path in find_strays(folder, names)
    ]
    groups = [untouched]
    problems = [f"{path}: it is in no preset's folder." for path in find_strays(exports, ())]
    folders = {folder: find_exports(folder, names) for folder in preset_folders(exports)}
    once = {each.sha256 for each in match.held_out if each.with_preset}
    exported = set().union(*folders.values())
    expected = exported | {photo.name for photo in photos if photo.render.sha256 in once}
    for folder, found in folders.items():
        strays = [
            f"{path.name} matches no RAW file, so it is not judged."
            for path in find_strays(folder, names)
        ]
        if not found:
            problems.append(" ".join([f"{folder.name}: it holds no export of a photo.", *strays]))
            continue
        if presets is None:
            problems.append(f"{folder.name}: no folder with the presets' LUTs was named.")
            continue
        try:
            group = _Group(folder.name, read_cube(presets / f"{folder.name}.cube"), found)
        except LutError as error:
            problems.append(f"{folder.name}: {error.message}")
            continue
        group.problems += [
            f"{name} has no export with this preset, and "
            + ("has one with another." if name in exported else "had one when the LUT was fitted.")
            for name in sorted(expected - found.keys())
        ]
        group.problems += strays
        groups.append(group)
    problems += _without_folder(presets, folders)
    return groups, problems


def _without_folder(presets: Path | None, folders: Collection[Path]) -> list[str]:
    """The presets' LUTs that no folder of exports is named for."""
    if presets is None:
        return []
    known = {folder.name.casefold() for folder in folders}
    return [
        f"{path.stem}: no folder of exports has this name, so its LUT is not judged."
        for path in sorted(presets.glob("*.cube"))
        if not path.name.startswith(".")
        and path.stem.casefold() not in known
        and not record_path(path).exists()
    ]


def _judge(photo: Photo, groups: Sequence[_Group], match: MatchingLut) -> None:
    compared = compare_exports(photo, [(g.exports[photo.name], g.lut) for g in groups], match)
    for group, found in zip(groups, compared, strict=True):
        if isinstance(found, LutError):
            group.problems.append(found.message)
        else:
            group.photos.append(found.report)


@dataclass(frozen=True, slots=True, eq=False)
class Compared:
    """One photo beside one export of it: the figures, and what a page needs to show them."""

    report: PhotoReport
    #: Ours and the editor's in 8 bits, sRGB-encoded, at the fine size and one on the other.
    ours: NDArray[np.uint8]
    theirs: NDArray[np.uint8]
    #: The difference (CIEDE2000) at the size that is judged, and where it was judged.
    off: NDArray[np.float64]
    inside: Mask


def compare_exports(
    photo: Photo, exports: Sequence[tuple[Path, Lut | None]], match: MatchingLut
) -> Iterator[Compared | LutError]:
    """Compare one held-out photo with exports of it, each with its preset's LUT, in order.

    An export that cannot be judged gives the reason in its place. One full picture is in
    memory at a time.
    """
    if not exports:
        return
    base, plain, developed = _developed(photo, [lut for _, lut in exports], match)
    plain_passes: bool | None = None
    for (export, lut), (fine, result, without) in zip(exports, developed, strict=True):
        try:
            check_same_photo(photo, export)
            picture = reduce_picture(read_rgb16(export), step=base.step)
            brought, inside = align(base, picture, photo.name).bring(
                picture.colours, base.colours.shape
            )
            _check_whole(photo.name, inside)
        except LutError as error:
            yield error
            continue
        whole = halve(inside[..., None].astype(np.float32))[..., 0] == 1
        theirs = halve(brought)
        found = compare(
            result,
            without,
            plain,
            theirs,
            whole,
            match.coverage,
            with_preset=lut is not None,
            plain_passes=plain_passes,
        )
        if lut is None:
            plain_passes = found.passes
        reasons = found.reasons
        seen = next(each for each in match.held_out if each.sha256 == photo.render.sha256)
        if near := near_in_time(seen, match.fitted, _SAME_SCENE):
            reasons += (
                f"It was taken within minutes of {near.name}, which was in the fit. If they show "
                "one scene, these figures flatter.",
            )
        yield Compared(
            replace(found, name=photo.name, sha256=photo.render.sha256, reasons=reasons),
            fine,
            _in_8_bits(brought),
            delta_e(result, theirs),
            whole,
        )


def _check_whole(name: str, inside: Mask) -> None:
    """Refuse an export that lacks too much of the photo for the figures to speak for it."""
    height, width = inside.shape
    frame = round(max(height, width) * FRAME)
    lacking = 1 - float(inside[frame : height - frame, frame : width - frame].mean())
    if lacking > _MOST_LACKING:
        raise PairError(
            f"{name}: the export lacks {lacking:.1%} of the photo at its borders, and at most "
            f"{_MOST_LACKING:.0%} may be missing.",
            hint="Undo any crop and export the photo again.",
        )


def _in_8_bits(colours: Colours) -> NDArray[np.uint8]:
    return np.rint(np.clip(colours, 0, 1) * 255).astype(np.uint8)


def _developed(photo: Photo, luts: Sequence[Lut | None], match: MatchingLut) -> Any:
    """The render at the fine size and at the size compared at, then with each preset's LUT.

    For each: with the matching LUT, in 8 bits and at the size compared at, and without it.
    """
    pixels = read_rgb16(photo.render.path)
    base = reduce_picture(pixels)
    ours = []
    for lut in luts:
        after = [] if lut is None else [lut]
        fine = reduce_picture(pixels, luts=[match.lut, *after]).colours
        without = halve(reduce_picture(pixels, luts=after).colours)
        ours.append((_in_8_bits(fine), halve(fine), without))
    return base, halve(base.colours), ours


def _verdict(group: _Group, untouched: _Group) -> PresetReport:
    """One photo that fails fails the preset. With one missing, nothing else can pass it."""
    photos = tuple(group.photos)
    unjudged = tuple(group.problems) or (() if photos else ("No photo was judged.",))
    failed = [photo for photo in photos if not photo.passes]
    reasons = []
    if failed:
        verdict = _FAILS
        reasons.append(f"{_names(failed)} of {len(photos)} judged: the pass mark is not met.")
    elif unjudged:
        verdict = _UNDECIDED
    else:
        verdict = _PASSES
        # The names are for a person to check: a photo that was never exported leaves no trace.
        reasons.append(f"Every photo judged meets the pass mark: {_names(photos)}.")
        if len(photos) == 1:
            reasons.append("That is one photo, which is little to judge by.")
    if group.preset is not None and failed:
        plain = {photo.name for photo in untouched.photos if photo.passes}
        alone = [photo for photo in failed if photo.name in plain]
        if alone:
            reasons.append(
                f"With no preset these pass: {_names(alone)}. So what differs is the preset's own "
                "LUT."
            )
    if looks := [photo for photo in photos if photo.look]:
        reasons.append(f"Look at {_names(looks)}: the figures pass, and the eye may not.")
    return PresetReport(
        group.preset, verdict, (*reasons, *unjudged, *group.notes), photos, unjudged
    )


def _names(photos: Sequence[PhotoReport]) -> str:
    return ", ".join(photo.name for photo in photos)


def write_report(path: Path, report: Report) -> None:
    """Write the report as JSON, in one step. ``docs/matching.md`` §6 has its fields."""
    match = report.match
    content = {
        "format": _FORMAT,
        "camera": asdict(match.camera),
        "recipe": match.recipe,
        "engine_version": match.engine_version,
        "pass_mark": asdict(PASS_MARK),
        "frame_left_out": FRAME,
        "colours_covered": round(match.coverage.share, 4),
        "fitted": [each.name for each in match.fitted],
        "held_out": [each.name for each in match.held_out],
        "presets": [asdict(each) for each in report.presets],
        "not_judged": list(report.problems),
    }
    write_whole(path, [json.dumps(content, indent=2, ensure_ascii=False), "\n"])
