"""How close our pictures come to the editor's, on whole photos the LUT has not seen.

A photo is judged with a LUT that was fitted without it and without its scene. The LUT is
applied to the render reduced to about 1,900 pixels on the long side. Both pictures are then
averaged to half of that, laid on one another and compared with CIEDE2000. Inside the outer
frame every pixel that both pictures have counts, at edges and where something is clipped too.
``docs/matching.md`` §5 says so for whoever reads a figure.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.apply import apply_lut
from image_roll.lut.colour import delta_e, srgb_to_lab
from image_roll.lut.cube import Lut
from image_roll.lut.fit import Coverage
from image_roll.lut.own_change import NO_CHANGE, Change
from image_roll.lut.pair import Colours, Mask, box, halve
from image_roll.lut.pairs import Laid, Pixels
from image_roll.lut.words import KINDS, direction, kinds


@dataclass(frozen=True, slots=True)
class Limit:
    """Two differences (CIEDE2000) that a photo stays within, or not."""

    median: float
    p95: float

    def holds(self, median: float, p95: float) -> bool:
        return median <= self.median and p95 <= self.p95


# The limits, and the one place that sets them. Every stored result names the ones it was judged
# by (:func:`limits`), so a change here is enough: no older result is taken for one of now.
#: A photo passes within this.
PASS_MARK = Limit(median=3.0, p95=8.0)
#: A photo fails badly beyond this, and no preset passes with one that does.
BADLY = Limit(median=6.0, p95=16.0)
#: A preset passes when at most one photo in this many does not.
ONE_IN = 5


def limits() -> dict[str, Any]:
    """The limits as a file or a page names them."""
    return {
        "typical": PASS_MARK.median,
        "worst": PASS_MARK.p95,
        "badly": {"typical": BADLY.median, "worst": BADLY.p95},
        "one_in": ONE_IN,
    }


#: A pass is still worth a look when one place in the photo, or one kind of colour in it, is off
#: by this much on average: more than a person overlooks.
SEEN_AT_ONCE = 5.0
#: The side of such a place, as a share of the long side, and the share of the photo from which
#: a kind of colour is named.
_SPOT = 1 / 16
_NAMED = 0.01
#: The share of a photo's colours that the fit must have shown before the rest is remarked on.
_WELL_COVERED = 0.95
#: How many averages a side go into one for the figure of broad areas.
_BROAD = 8
_CELLS = 32
_WHITE = np.float32(65535)


# --- the verdict on a preset -----------------------------------------------------------------


class Verdict(StrEnum):
    PASSES = "passes"
    FAILS = "fails"


@dataclass(frozen=True, slots=True)
class Tally:
    """How a preset's photos did. Every photo it should have counts in one of the four."""

    passing: int = 0
    failing: int = 0
    #: Those that could not be compared, or have no export.
    uncompared: int = 0
    #: Those that are still to be judged.
    waiting: int = 0
    #: Whether one of the failing photos fails badly.
    badly: bool = False

    @property
    def photos(self) -> int:
        return self.passing + self.failing + self.uncompared + self.waiting

    @property
    def not_passing(self) -> int:
        return self.failing + self.uncompared

    @property
    def may_fail(self) -> int:
        """How many photos may do so in a preset that passes."""
        return self.photos // ONE_IN

    @property
    def verdict(self) -> Verdict | None:
        """``None`` while nothing was compared, and while a photo to come can change it."""
        if not self.passing + self.failing:
            return None
        if self.badly or self.not_passing > self.may_fail:
            return Verdict.FAILS
        return None if self.waiting else Verdict.PASSES


# --- one photo -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Score:
    """The difference between two pictures: half of the pixels are off by no more than
    ``median``, and 95 in 100 by no more than ``p95``.

    Both have one decimal. So the figure that is judged is the one that is shown.
    """

    median: float
    p95: float

    @classmethod
    def of(cls, off: NDArray[np.floating]) -> Score:
        median, p95 = np.percentile(off, [50, 95])
        # Once, from the raw figure: 5.0549 is 5.1, and by way of 5.05 it would be 5.0.
        return cls(round(float(median), 1), round(float(p95), 1))

    @property
    def passes(self) -> bool:
        return PASS_MARK.holds(self.median, self.p95)

    @property
    def badly(self) -> bool:
        return not BADLY.holds(self.median, self.p95)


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
    #: A fail beyond :data:`BADLY`.
    badly: bool
    #: A pass with something in it that a person would see at once.
    look: bool
    score: Score
    #: The same with the preset's chart alone, or with no LUT where there is no preset, so that
    #: what the fit adds shows.
    chart_alone: Score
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
    #: The photo's own change, which came before the LUT.
    change: Change = NO_CHANGE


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


def compare_pair(
    render: Pixels, change: Change, laid: Laid, lut: Lut, chart: Lut | None, cover: Coverage
) -> Compared:
    """Compare a reduced render, with ``change`` and then ``lut`` on it, with the editor's export.

    ``chart`` is the preset's chart, for the figure of what it does alone, to the render as it is.
    ``cover`` is what the photos of the fit showed after their own changes.
    """
    changed = change.on_pixels(render)
    fine = apply_lut(changed, lut)
    given, ours, theirs = (_halved(each) for each in (changed, fine, laid.export))
    inside = halve(laid.inside[..., None].astype(np.float32))[..., 0] == 1
    alone = _halved(render if chart is None else apply_lut(render, chart))
    report, off = compare(ours, alone, given, theirs, inside, cover)
    report = replace(report, change=change.shown)
    return Compared(report, _in_8_bits(fine), _in_8_bits(laid.export), off, inside)


def _halved(pixels: Pixels) -> Colours:
    return halve(np.asarray(pixels / _WHITE, dtype=np.float32))


def _in_8_bits(pixels: Pixels) -> NDArray[np.uint8]:
    return np.rint(pixels / np.float32(257)).astype(np.uint8)


def compare(
    ours: Colours,
    chart_alone: Colours,
    given: Colours,
    theirs: Colours,
    inside: Mask,
    cover: Coverage,
) -> tuple[PhotoReport, NDArray[np.float64]]:
    """Compare a photo's pictures, all at the size of :func:`~image_roll.lut.pair.halve`.

    ``ours`` is the judged result, ``chart_alone`` the same without what the fit added, ``given``
    the picture the LUT was given, and ``theirs`` the editor's, laid on them. Beside the report
    is the difference of every pixel that was compared, and 0 for the others.
    """
    theirs_lab, ours_lab = srgb_to_lab(theirs[inside]), srgb_to_lab(ours[inside])
    off = np.zeros(inside.shape)
    off[inside] = delta_e(ours[inside], theirs[inside])
    score = Score.of(off[inside])
    named = _by_kind(ours_lab, theirs_lab, off[inside])
    spot = _worst_spot(off, inside)
    covered = float(cover.covers(given[inside]).mean())
    report = PhotoReport(
        name="",
        sha256="",
        passes=score.passes,
        badly=score.badly,
        look=score.passes
        and (spot.mean > SEEN_AT_ONCE or any(kind.median > SEEN_AT_ONCE for kind in named)),
        score=score,
        chart_alone=Score.of(delta_e(chart_alone[inside], theirs[inside])),
        best_lut=Score.of(delta_e(_best(ours, given, theirs, inside), theirs[inside])),
        broad=_broad(ours, theirs, inside),
        covered=round(covered, 3),
        kinds=named,
        worst_spot=spot,
        reasons=(),
        judged=round(float(inside.mean()), 3),
    )
    return replace(report, reasons=_reasons(report)), off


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
        median = round(float(np.median(off[here])), 1)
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


def _best(ours: Colours, given: Colours, theirs: Colours, inside: Mask) -> Colours:
    """Ours, with the average difference of each colour taken out. A LUT can do no more.

    It gives one answer per colour, wherever the colour is. What is left differs from place to
    place in the photo.
    """
    cell = np.minimum((given[inside] * _CELLS).astype(np.int64), _CELLS - 1)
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


def _reasons(report: PhotoReport) -> tuple[str, ...]:
    """Why a photo fails, or what to look at in one that passes. Empty for a plain pass."""
    if report.passes and not report.look:
        return ()
    score, spot, reasons = report.score, report.worst_spot, []
    if score.median > PASS_MARK.median:
        reasons.append(
            f"The typical difference is {score.median:.1f}, and at most {PASS_MARK.median:g} "
            "passes."
        )
    if score.p95 > PASS_MARK.p95:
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
    if report.covered < _WELL_COVERED:
        reasons.append(
            f"No photo of the fit showed the colours of {1 - report.covered:.0%} of this photo."
        )
    if report.passes:
        return tuple(reasons)
    if report.best_lut.passes and report.covered < _WELL_COVERED:
        reasons.append("A LUT could do better on these colours: more photos with them would help.")
    elif report.best_lut.passes:
        reasons.append(
            "A LUT could do better on these colours, and the other photos show them: they ask for "
            "something else. The preset may treat a colour by what lies round it, or this photo "
            "was exposed or developed in another way."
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
