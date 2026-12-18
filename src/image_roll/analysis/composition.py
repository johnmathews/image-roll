"""Composition: where the subject sits in the frame, how large it is and whether it is cut off.

:class:`Composition` is a signal pass with no model of its own. It reads the subject's mask that
subject sharpness hands on (``subject.SUBJECT_MASK``: at most 64 px on its longer edge, the
frame's aspect kept, each cell the subject's share of the pixels it covers from 0 to 255) and
gives two readings: :data:`PLACEMENT`, whether the subject sits on a third, in the centre,
elsewhere or cut off by the frame's edge, and :data:`SUBJECT_SIZE`, the subject's share of the
frame. A subject cut off by the frame's edge carries the reason :data:`REASON_CUT_OFF`. Neither
reading ever makes a shot a suggested skip: ``scoring._reject_reason`` reads neither.

The geometry is pure functions of the mask (:func:`geometry`), mirroring the measuring harness's
placement verdict (``scripts/measure_models.py``, ``placement_verdict``), with the thresholds John's
marks of its verdicts set at gate G1 (#81, D28). Every threshold, score and weight is a module
constant below, in one place, and stays provisional. ``docs/analysis.md`` §4.4.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.models import ModelFile, OnnxSession
from image_roll.analysis.signals import Reading, Weighted
from image_roll.analysis.subject import SUBJECT_MASK

COMPOSITION = "composition"
PLACEMENT = "placement"
SUBJECT_SIZE = "subject_size"
REASON_CUT_OFF = "Subject cut off"

# --- Every number below was set from John's 20 marks of the harness's placement verdicts at
# gate G1 (#81, D28), or is a starting point the marks did not reach. All are provisional: the
# next marks move them, here and nowhere else. ``docs/analysis.md`` §4.4.

#: The rule of thirds' four points, as fractions of the frame's width and height.
THIRDS_POINTS = ((1 / 3, 1 / 3), (2 / 3, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2 / 3))
#: A centroid this near the centre, in fractions of the frame's width and height, is centred.
#: Set from G1's 20 marks (#81, D28): centred was right at 0.047 and 0.049 from the centre and
#: wrong at 0.072 twice. It is checked before a third, so it keeps a tie.
CENTRE_NEAR = 0.06
#: A centroid this near a thirds point is on a third. Set from G1's 20 marks (#81, D28): widened
#: from the harness's 0.08 to take in a frame John marked wrong as elsewhere.
THIRDS_NEAR = 0.09
#: A subject whose weighted border share on the frame's edge (:func:`cut_off_share`) is this or
#: more is cut off. Set from G1's 20 marks (#81, D28): right at 0.295 and 0.384 and wrong at
#: 0.247 and 0.264 on the harness's frame.
CUT_OFF = 0.28
#: What a border cell on the bottom edge alone counts for in the cut-off share, where one on
#: the top, left or right edge counts 1: a person cropped at the waist or chest is framed, not
#: cut off (#81, D28). Half, the start D28 suggested, took both frames John marked cut off
#: below :data:`CUT_OFF`; three quarters is the round weight nearest half that keeps them.
BOTTOM_EDGE_WEIGHT = 0.75
#: A subject covering less of the frame than this is no subject here, and gives no reading.
#: Set from G1's 20 marks (#81, D28): John put it at about 1%. Frames he marked wrong as
#: elsewhere had subjects of 0.8% and 3%, and one he marked right as centred 0.5%, so no floor
#: keeps both; 1% is his figure, and the smallest at which the 64-cell mask holds a subject of
#: some 27 cells, enough for its centroid and border to mean something. Subject sharpness keeps
#: its own floor of 0.2% (``subject.MIN_SUBJECT_AREA``).
MIN_PLACEMENT_AREA = 0.01
#: A mask cell at or above this (of 255) is the subject's when the border is traced: half the
#: cell's pixels, as U²-Net's mask is cut at half (``subject.MASK_THRESHOLD``). Not marked.
CELL_THRESHOLD = 128
#: The placement score of a subject on a third or in the centre. A starting point: G1 marked
#: verdicts, not scores (#81, D28).
PLACED_SCORE = 1.0
#: The placement score of a whole subject that is neither on a third nor in the centre. A
#: starting point: G1 marked verdicts, not scores (#81, D28).
ELSEWHERE_SCORE = 0.5
#: The placement score of a subject cut off by the frame's edge: the lowest. A starting point:
#: G1 marked verdicts, not scores (#81, D28).
CUT_OFF_SCORE = 0.0
#: A subject covering this share of the frame or more scores 1 for its size, and a smaller one
#: in proportion. A starting point: G1 marked no size verdict (#81, D28).
SIZE_FULL = 0.1
#: The placement reading's default weight: a minor signal, as exposure's 0.2. A starting point:
#: G1 marked verdicts, not weights (#81, D28).
PLACEMENT_WEIGHT = 0.2
#: The size reading's default weight: 0, so it is stored and shown with a slider but counts
#: toward no score until marks say how it should. A starting point (#81, D28).
SUBJECT_SIZE_WEIGHT = 0.0


class Placement(StrEnum):
    """The word on the subject's placement, as the measuring harness gives it for John to mark."""

    NO_SUBJECT = "no subject"
    CUT_OFF = "cut off"
    ON_A_THIRD = "on a third"
    CENTRED = "centred"
    ELSEWHERE = "elsewhere"


@dataclass(frozen=True, slots=True)
class Edges:
    """The share of each edge of the frame that the subject covers, from 0 to 1."""

    top: float
    bottom: float
    left: float
    right: float


@dataclass(frozen=True, slots=True)
class Geometry:
    """Where the subject sits in the frame and how whole it is, read from its mask.

    Positions are fractions of the frame's width and height, so a distance of 0.1 is a tenth of
    the frame along each axis whatever its aspect.
    """

    #: The subject's share of the frame, from 0 to 1.
    area: float
    #: The subject's centre of mass as ``(x, y)``, or ``None`` for an empty mask.
    centroid: tuple[float, float] | None
    #: From the centroid to the nearest rule-of-thirds point, or ``None`` for an empty mask.
    thirds_distance: float | None
    #: From the centroid to the frame's centre, or ``None`` for an empty mask.
    centre_distance: float | None
    #: How much of each frame edge the subject covers.
    edges: Edges
    #: The share of the subject's border that lies on the frame's edge, from 0 to 1.
    cut_off: float


def subject_share(mask: NDArray[np.uint8]) -> float:
    """The subject's share of the frame: the mask's mean over 255."""
    return float(np.asarray(mask, dtype=np.float64).mean()) / 255.0 if mask.size else 0.0


def centroid(mask: NDArray[np.uint8]) -> tuple[float, float] | None:
    """The subject's centre of mass as ``(x, y)`` fractions of the frame, or ``None`` if empty.

    Each cell weighs its share of subject, and stands at its own centre: a 4-cell-wide mask
    marked in its first column has its centroid at x = 0.125.
    """
    weights = np.asarray(mask, dtype=np.float64)
    total = float(weights.sum())
    if total <= 0.0:
        return None
    height, width = weights.shape
    x = float((weights.sum(axis=0) * (np.arange(width) + 0.5)).sum()) / total / width
    y = float((weights.sum(axis=1) * (np.arange(height) + 0.5)).sum()) / total / height
    return (x, y)


def thirds_distance(point: tuple[float, float]) -> float:
    """From ``point`` to the nearest of the rule of thirds' four points."""
    x, y = point
    return min(math.hypot(x - tx, y - ty) for tx, ty in THIRDS_POINTS)


def centre_distance(point: tuple[float, float]) -> float:
    """From ``point`` to the frame's centre."""
    x, y = point
    return math.hypot(x - 0.5, y - 0.5)


def edge_shares(mask: NDArray[np.uint8]) -> Edges:
    """How much of each edge row and column of the frame the subject covers."""
    share = np.asarray(mask, dtype=np.float64) / 255.0
    return Edges(
        top=float(share[0].mean()),
        bottom=float(share[-1].mean()),
        left=float(share[:, 0].mean()),
        right=float(share[:, -1].mean()),
    )


def cut_off_share(mask: NDArray[np.uint8]) -> float:
    """The weighted share of the subject's border that lies on the frame's edge, from 0 to 1.

    The subject is the cells at or above :data:`CELL_THRESHOLD`. Its border is the subject's
    cells with a side neighbour outside it, outside the frame included, as the harness traces
    it. A border cell on the top, left or right edge counts 1, and one on the bottom edge alone
    :data:`BOTTOM_EDGE_WEIGHT`: a subject cropped at the bottom is often framed so. A subject
    with no border cell has no border, and is not cut off.
    """
    subject = np.asarray(mask) >= CELL_THRESHOLD
    padded = np.pad(subject, 1, constant_values=False)
    inner = padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:]
    border = subject & ~inner
    count = int(border.sum())
    if count == 0:
        return 0.0
    sides = np.zeros_like(subject)
    sides[0, :] = sides[:, 0] = sides[:, -1] = True
    bottom = np.zeros_like(subject)
    bottom[-1, :] = True
    bottom &= ~sides
    on_edge = int((border & sides).sum()) + BOTTOM_EDGE_WEIGHT * int((border & bottom).sum())
    return on_edge / count


def geometry(mask: NDArray[np.uint8]) -> Geometry:
    """Every measure of the subject's place in the frame, from its shared mask."""
    point = centroid(mask)
    return Geometry(
        area=subject_share(mask),
        centroid=point,
        thirds_distance=None if point is None else thirds_distance(point),
        centre_distance=None if point is None else centre_distance(point),
        edges=edge_shares(mask),
        cut_off=cut_off_share(mask),
    )


def placement(found: Geometry) -> Placement:
    """The word on the subject's placement: the harness's ``placement_verdict``, tuned at G1.

    "no subject" under :data:`MIN_PLACEMENT_AREA` of the frame; "cut off" when the weighted
    share of its border on the frame's edge is :data:`CUT_OFF` or more; "centred" when its
    centroid is within :data:`CENTRE_NEAR` of the centre; "on a third" when it is within
    :data:`THIRDS_NEAR` of a thirds point; else "elsewhere". Centred is checked first, so it
    keeps a tie.
    """
    if found.thirds_distance is None or found.centre_distance is None:
        return Placement.NO_SUBJECT
    if found.area < MIN_PLACEMENT_AREA:
        return Placement.NO_SUBJECT
    if found.cut_off >= CUT_OFF:
        return Placement.CUT_OFF
    if found.centre_distance <= CENTRE_NEAR:
        return Placement.CENTRED
    if found.thirds_distance <= THIRDS_NEAR:
        return Placement.ON_A_THIRD
    return Placement.ELSEWHERE


#: Each placement's score, from 0 to 1 where 1 is best.
PLACEMENT_SCORES: Mapping[Placement, float] = {
    Placement.ON_A_THIRD: PLACED_SCORE,
    Placement.CENTRED: PLACED_SCORE,
    Placement.ELSEWHERE: ELSEWHERE_SCORE,
    Placement.CUT_OFF: CUT_OFF_SCORE,
}


def read_composition(mask: NDArray[np.uint8]) -> dict[str, Reading]:
    """The shot's composition readings by name, or none when its mask holds no subject.

    :data:`PLACEMENT`'s value is the centroid's distance to the nearer of a thirds point and
    the centre, its score the placement's (:data:`PLACEMENT_SCORES`), and a subject cut off
    carries :data:`REASON_CUT_OFF`. :data:`SUBJECT_SIZE`'s value is the subject's share of the
    frame, and its score that share over :data:`SIZE_FULL`, at most 1.
    """
    found = geometry(mask)
    verdict = placement(found)
    if (
        verdict is Placement.NO_SUBJECT
        or found.thirds_distance is None
        or found.centre_distance is None
    ):
        return {}
    reasons = (REASON_CUT_OFF,) if verdict is Placement.CUT_OFF else ()
    return {
        PLACEMENT: Reading(
            value=min(found.thirds_distance, found.centre_distance),
            score=PLACEMENT_SCORES[verdict],
            reasons=reasons,
        ),
        SUBJECT_SIZE: Reading(value=found.area, score=min(1.0, found.area / SIZE_FULL)),
    }


@dataclass(frozen=True, slots=True)
class _Tuned:
    """A reading the pass declares: its name and default weight, a ``Weighted``."""

    name: str
    default_weight: float


class Composition:
    """Where the subject sits and how large it is, from the mask subject sharpness hands on.

    A signal pass with no model file and no look at the preview: it reads
    :data:`~image_roll.analysis.subject.SUBJECT_MASK` and so runs after subject sharpness. A
    shot with no mask, or a subject under its floor, gets no reading and ranks on its other
    signals.
    """

    name = COMPOSITION
    files: tuple[ModelFile, ...] = ()
    reads: tuple[str, ...] = (SUBJECT_MASK,)
    gives: tuple[str, ...] = ()
    #: It reads the mask alone, so the run opens no preview for it.
    reads_preview = False

    @property
    def readings(self) -> tuple[Weighted, ...]:
        """Placement, then the subject's size, each under its own name and weight."""
        return (
            _Tuned(PLACEMENT, PLACEMENT_WEIGHT),
            _Tuned(SUBJECT_SIZE, SUBJECT_SIZE_WEIGHT),
        )

    def load(
        self, sessions: Sequence[OnnxSession]
    ) -> Callable[[Image.Image, MutableMapping[str, NDArray[Any]]], Mapping[str, Reading]]:
        # No model file, so no session: the run hands it none. Nor does it read the preview: the
        # run hands it an empty image (``reads_preview``).
        def measure(
            _preview: Image.Image, shared: MutableMapping[str, NDArray[Any]]
        ) -> Mapping[str, Reading]:
            mask = shared.get(SUBJECT_MASK)
            if mask is None:
                return {}
            return read_composition(np.asarray(mask, dtype=np.uint8))

        return measure
