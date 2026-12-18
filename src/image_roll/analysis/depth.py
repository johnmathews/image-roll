"""Depth: the frame split into foreground, middle and background, and where its detail sits.

:class:`Depth` is a signal pass on MiDaS v2.1 small (ADR-0028). MiDaS reads the 2048 px preview
squashed to 256 by 256 and answers with relative inverse depth, larger nearer, comparable only
within one frame. The map is laid on the 1024 px frame the cheap pass reads (``signals.frame_of``)
and split into three bands by :func:`depth_bands`, the measuring harness's one-dimensional
k-means (``scripts/measure_models.py``, ``depth_bands``), on which John's marks were taken (#81).

Each band's detail is the Laplacian variance of its pixels on the frame's grey, the measure of
whole-frame and subject sharpness (``signals.laplacian``). The subject's band is the band under
the centroid of the mask subject sharpness hands on (``subject.SUBJECT_MASK``), as the harness
reads it. The pass gives one reading, :data:`DEPTH`: a frame with clear layers whose subject
sits in its sharpest band scores high, a flat one low. It carries :data:`REASON_FLAT` for a
flat map and :data:`REASON_SOFTER_LAYER` for a subject in a band with far less detail than the
sharpest. Neither ever makes a shot a suggested skip: ``scoring._reject_reason`` reads neither.

The pass hands the band map on, reduced to 64 px on its longer edge, as :data:`DEPTH_BANDS`
(:func:`band_map`), for the overlay (#81, W14) to keep in the preview cache (D24). Every
threshold, score and weight is a module constant below. ``docs/analysis.md`` §4.7.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.composition import centroid, subject_share
from image_roll.analysis.models import (
    MIDAS_EDGE,
    MIDAS_MEAN,
    MIDAS_SMALL,
    MIDAS_STD,
    ModelFile,
    OnnxSession,
)
from image_roll.analysis.signals import Reading, Weighted, frame_of, laplacian
from image_roll.analysis.subject import MASK_EDGE, MIN_SUBJECT_AREA, SUBJECT_MASK

DEPTH = "depth"
#: The shared result the depth pass hands on: the band map, as :func:`band_map` reduces it.
DEPTH_BANDS = "depth_bands"
REASON_FLAT = "Flat depth"
REASON_SOFTER_LAYER = "Subject in a softer layer"

#: The bands' labels, nearest first, as the harness numbers them.
FOREGROUND, MIDDLE, BACKGROUND = 0, 1, 2
BAND_NAMES = ("foreground", "middle", "background")

# --- The split, as the harness made it for John's marks (#81, G1). -------------------------

#: The percentiles between which the map is stretched to 0..1 before the split: the models'
#: depth is relative and has stray extremes.
STRETCH_PERCENTILES = (2.0, 98.0)
#: The histogram the k-means steps on, and the centres it starts from, far to near.
HISTOGRAM_BINS = 256
START_CENTRES = (1 / 6, 1 / 2, 5 / 6)
#: Lloyd's steps stop when no centre moves more than this, or after :data:`MAX_STEPS`.
SETTLED = 1e-7
MAX_STEPS = 200
#: A band with fewer pixels than this has no sharpness, as the harness's ``MIN_PIXELS``.
BAND_MIN_PIXELS = 64

# --- The reading. John marked bands, not scores or reasons, so every number below is a
# starting point, chosen on generated maps and the measured roll's saved harness readings
# (908 frames, ``docs/analysis.md`` §4.7). The next marks move them, here and nowhere else.

#: A split whose separation is below this is flat. The split stretches every map to 0..1, so
#: separation reads the shape of the map's values, not their range: pure Gaussian noise
#: stretched so separates at 0.83, an even ramp at 0.89 and clean planes at 0.99 or more. This
#: is just above the noise. On the measured roll separation ran from 0.79 to 0.99.
FLAT_SEPARATION = 0.84
#: A split whose separation reaches this has clear layers, and its layering scores 1. Clean
#: planes with a little noise reach it; on the measured roll one frame in ten did.
FULL_SEPARATION = 0.95
#: A split with one band holding this share of the frame or more is flat: nearly everything
#: sits at one depth. On the measured roll the largest band held at most 89%, and 6 of its
#: 908 frames had one at 85% or more. With :data:`FLAT_SEPARATION`, 43 frames (5%) are flat.
FLAT_SHARE = 0.85
#: A subject whose band holds a quarter of the sharpest band's Laplacian variance or less is
#: in a softer layer. Variance goes with the square of fine contrast, so this is half the
#: sharpest band's fine detail: a gap that a band's own texture (skin against foliage) less
#: often explains alone. On the measured roll it fires on 100 of 908 frames (11%), against
#: 262 at half the variance. Pending John's D29 on #81, where 4 is the recommendation.
SHARPER_BY = 4.0
#: The reading's default weight: low, as John chose, since every depth model agreed with only
#: about half of his 20 marked frames (#81, D27). Half of placement's 0.2, as closed eyes is.
DEPTH_WEIGHT = 0.1

_MEAN = np.asarray(MIDAS_MEAN, dtype=np.float32)
_STD = np.asarray(MIDAS_STD, dtype=np.float32)


def midas_input(preview: Image.Image) -> NDArray[np.float32]:
    """The preview as MiDaS small takes it, a batch of one, channels first.

    Squashed to 256 by 256 (bicubic), scaled to 0..1 and normalised per channel by ImageNet's
    mean and spread: MiDaS's own ``run_onnx.py``, each step in float32 as the harness did it.
    """
    image = preview.convert("RGB").resize((MIDAS_EDGE, MIDAS_EDGE), Image.Resampling.BICUBIC)
    pixels = np.multiply(np.asarray(image, dtype=np.float32), 1 / 255, dtype=np.float32)
    pixels = np.divide(pixels - _MEAN, _STD, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


def nearness_on_frame(answer: NDArray[Any], size: tuple[int, int]) -> NDArray[np.float32]:
    """MiDaS's answer laid on a frame of ``size`` (width, height), bilinearly.

    The answer is one map, batch and channel dimensions aside, of the squashed preview, so
    stretching it to the frame puts each value back where its pixels were.
    """
    raw = np.asarray(answer, dtype=np.float32)
    depth = raw.reshape(raw.shape[-2:])
    if depth.shape == (size[1], size[0]):
        return depth
    image = Image.fromarray(np.ascontiguousarray(depth))
    return np.asarray(image.resize(size, Image.Resampling.BILINEAR), dtype=np.float32)


@dataclass(frozen=True, slots=True, eq=False)
class Bands:
    """A nearness map split into foreground (0), middle (1) and background (2)."""

    #: One label per pixel of the map, rows by columns.
    labels: NDArray[np.uint8]
    #: Each band's share of the map, nearest first. They sum to 1.
    shares: tuple[float, float, float]
    #: The share of the values' variance between the bands, from 0 (flat) to 1 (clean layers).
    separation: float


def depth_bands(nearness: NDArray[Any]) -> Bands:
    """Split a nearness map (larger nearer) into foreground, middle and background.

    The harness's split (``depth_bands`` in ``scripts/measure_models.py``): the values are
    stretched between their 2nd and 98th percentiles and clipped to 0..1; three centres start
    at 1/6, 1/2 and 5/6 and move by Lloyd's steps on a 256-bin histogram until they settle; each
    pixel then takes its nearest centre. A k-means, not thirds by quantile, so a band can be
    small, large or empty. ``separation`` is Otsu's measure, the share of the variance between
    the bands. A map with no spread is all middle, with no separation.
    """
    values = np.asarray(nearness, dtype=np.float64)
    low, high = (float(v) for v in np.percentile(values, STRETCH_PERCENTILES))
    if high - low <= 1e-9 * max(1.0, abs(high)):
        return Bands(np.full(values.shape, MIDDLE, np.uint8), (0.0, 1.0, 0.0), 0.0)
    stretched = np.clip((values - low) / (high - low), 0.0, 1.0)
    counts, edges = np.histogram(stretched, bins=HISTOGRAM_BINS, range=(0.0, 1.0))
    middles = (edges[:-1] + edges[1:]) / 2
    centres = np.asarray(START_CENTRES)
    for _ in range(MAX_STEPS):
        which = np.searchsorted((centres[:-1] + centres[1:]) / 2, middles)
        moved = centres.copy()
        for band in range(3):
            weight = counts[which == band]
            if weight.sum():
                moved[band] = float((middles[which == band] * weight).sum() / weight.sum())
        if np.allclose(moved, centres, atol=SETTLED):
            break
        centres = moved
    cuts = (centres[:-1] + centres[1:]) / 2
    # The clusters run far (0) to near (2); the labels run near (0) to far (2).
    labels = (2 - np.searchsorted(cuts, stretched)).astype(np.uint8)
    near, middle, far = (float((labels == band).mean()) for band in range(3))
    overall = float(stretched.mean())
    between = sum(
        share * (float(stretched[labels == band].mean()) - overall) ** 2
        for band, share in enumerate((near, middle, far))
        if share > 0
    )
    total = float(stretched.var())
    return Bands(labels, (near, middle, far), between / total if total > 0 else 0.0)


def band_sharpness(
    labels: NDArray[np.uint8], grey: NDArray[np.float32]
) -> tuple[float | None, float | None, float | None]:
    """Each band's Laplacian variance on the grey frame, nearest first.

    The Laplacian is the sharpness signal's, over the frame's inner pixels, and ``labels`` is
    laid on the same frame. A band with fewer than :data:`BAND_MIN_PIXELS` inner pixels, and
    every band of a frame under 3 by 3, has none.
    """
    if grey.shape[0] < 3 or grey.shape[1] < 3:
        return (None, None, None)
    detail = laplacian(grey)
    inner = labels[1:-1, 1:-1]
    found: list[float | None] = []
    for band in range(3):
        values = detail[inner == band]
        found.append(float(values.var()) if values.size >= BAND_MIN_PIXELS else None)
    return (found[0], found[1], found[2])


def sharpest_band(sharpness: Sequence[float | None]) -> int | None:
    """The band with the most detail, the nearer on a tie, or ``None`` when none is measured."""
    measured = [(value, band) for band, value in enumerate(sharpness) if value is not None]
    if not measured:
        return None
    return max(measured, key=lambda found: (found[0], -found[1]))[1]


def subject_band(labels: NDArray[np.uint8], mask: NDArray[np.uint8]) -> int | None:
    """The band holding most of the subject, or ``None`` with no subject.

    ``mask`` is the shared subject mask (``subject.SUBJECT_MASK``); ``labels`` any band map of
    the same frame, the frame's own or :func:`band_map`'s, as both keep its aspect. Each mask
    cell votes for the band at its centre, weighted by its subject share; a tie goes to the
    nearer band. The majority, not the band under the centroid: the centroid of two people
    standing apart, or of a ring-shaped subject, lies on whatever is between them. A mask
    covering less than ``subject.MIN_SUBJECT_AREA`` of the frame is no subject, as for subject
    sharpness.
    """
    if centroid(mask) is None or labels.size == 0 or subject_share(mask) < MIN_SUBJECT_AREA:
        return None
    rows, columns = labels.shape
    mask_rows, mask_columns = mask.shape
    row_at = np.minimum(rows - 1, ((np.arange(mask_rows) + 0.5) * rows / mask_rows).astype(int))
    column_at = np.minimum(
        columns - 1, ((np.arange(mask_columns) + 0.5) * columns / mask_columns).astype(int)
    )
    under = labels[np.ix_(row_at, column_at)]
    weight = np.asarray(mask, dtype=np.float64)
    votes = [float(weight[under == band].sum()) for band in range(3)]
    return int(np.argmax(votes))


def band_map(labels: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """The band map handed on, :data:`~image_roll.analysis.subject.MASK_EDGE` px on its longer edge.

    Each cell holds the label of the frame pixel nearest its centre (nearest-neighbour, as the
    harness drew its overlay), 0, 1 or 2. The size is the subject mask's for the same frame
    (``subject.shared_mask``), so the two lie cell on cell. A frame no larger keeps its size.
    """
    height, width = labels.shape
    scale = min(1.0, MASK_EDGE / max(height, width))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = Image.fromarray(np.asarray(labels, dtype=np.uint8)).resize(
        size, Image.Resampling.NEAREST
    )
    return np.asarray(small, dtype=np.uint8)


def is_flat(bands: Bands) -> bool:
    """Whether the split shows no layers: separation under :data:`FLAT_SEPARATION`, or one band
    holding :data:`FLAT_SHARE` of the frame or more."""
    return bands.separation < FLAT_SEPARATION or max(bands.shares) >= FLAT_SHARE


def layering(bands: Bands) -> float:
    """How clearly the frame parts into layers, from 0 (flat) to 1.

    0 for a flat split (:func:`is_flat`); otherwise the separation's place on a straight line
    from :data:`FLAT_SEPARATION` (0) to :data:`FULL_SEPARATION` (1), at most 1.
    """
    if is_flat(bands):
        return 0.0
    position = (bands.separation - FLAT_SEPARATION) / (FULL_SEPARATION - FLAT_SEPARATION)
    return float(min(1.0, max(0.0, position)))


def read_depth(bands: Bands, sharpness: Sequence[float | None], subject: int | None) -> Reading:
    """The shot's depth reading, from its split, each band's detail and the subject's band.

    The value is the split's separation. The score is the mean of :func:`layering` and, when
    the subject's band is judged, its focus: the subject band's variance over the sharpest
    band's, at most 1, so 1 when the subject sits in the sharpest band. The subject's band is
    judged only when the frame has a subject, its band has a sharpness and the split is not
    flat: on a flat map the bands say little of where the focus lies.

    A flat split carries :data:`REASON_FLAT`. A judged subject whose band holds
    1/:data:`SHARPER_BY` of the sharpest band's variance or less carries
    :data:`REASON_SOFTER_LAYER`.
    """
    if is_flat(bands):
        return Reading(bands.separation, 0.0, (REASON_FLAT,))
    parts = [layering(bands)]
    reasons: tuple[str, ...] = ()
    own = None if subject is None else sharpness[subject]
    sharpest = sharpest_band(sharpness)
    most = None if sharpest is None else sharpness[sharpest]
    if own is not None and most is not None:
        # A frame with no detail in any band has no band softer than another.
        parts.append(1.0 if most <= 0.0 else min(1.0, own / most))
        if most > 0.0 and own * SHARPER_BY <= most:
            reasons = (REASON_SOFTER_LAYER,)
    return Reading(bands.separation, sum(parts) / len(parts), reasons)


class Depth:
    """Where the frame's layers lie and whether its subject sits in the sharpest, with MiDaS.

    A signal pass of one reading, under its own name and weight, that reads the subject's mask
    (so it runs after subject sharpness) and hands the band map on (:data:`DEPTH_BANDS`).
    """

    name = DEPTH
    default_weight = DEPTH_WEIGHT
    files: tuple[ModelFile, ...] = (MIDAS_SMALL,)
    reads: tuple[str, ...] = (SUBJECT_MASK,)
    gives: tuple[str, ...] = (DEPTH_BANDS,)
    #: MiDaS reads the preview, and the band detail its frame.
    reads_preview = True

    @property
    def readings(self) -> tuple[Weighted, ...]:
        """Its one reading: the tuning file weighs it under the pass's name."""
        return (self,)

    def load(
        self, sessions: Sequence[OnnxSession]
    ) -> Callable[[Image.Image, MutableMapping[str, NDArray[Any]]], Mapping[str, Reading]]:
        (session,) = sessions
        feed = str(session.get_inputs()[0].name)

        def measure(
            preview: Image.Image, shared: MutableMapping[str, NDArray[Any]]
        ) -> Mapping[str, Reading]:
            # MiDaS has one output: a batch of one map.
            answer = np.asarray(session.run(None, {feed: midas_input(preview)})[0])
            if answer.ndim < 2 or not np.isfinite(answer).all():
                return {}
            frame = frame_of(preview)
            bands = depth_bands(nearness_on_frame(answer, frame.image.size))
            shared[DEPTH_BANDS] = band_map(bands.labels)
            mask = shared.get(SUBJECT_MASK)
            subject = None if mask is None else subject_band(bands.labels, np.asarray(mask))
            sharpness = band_sharpness(bands.labels, frame.grey)
            return {DEPTH: read_depth(bands, sharpness, subject)}

        return measure
