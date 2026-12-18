"""Aesthetic: a model signal that reads NIMA's aesthetic score of the whole frame.

:class:`Aesthetic` runs NIMA (Inception-ResNet-v2, trained on AVA, ADR-0029) on a shot's
2048 px preview, taken as torchvision took it for the conversion: the shorter side resized to
299 px (bilinear), the centre 299 by 299 cropped, scaled to 0..1 and normalised with a mean
and spread of 0.5 (:func:`nima_input`). Its output ``score``, from 1 to 10 with higher better,
is the reading's value as it is.

The reading's score maps that value from 0 to 1 on the spread of John's real roll: 0 at its
5th percentile (:data:`AESTHETIC_LOW`) and 1 at its 95th (:data:`AESTHETIC_HIGH`), on a
straight line between them, clipped at both ends (:func:`aesthetic_score`). It carries no
reason, and it never makes a shot a suggested skip: ``scoring._reject_reason`` does not read
it. It only moves a frame up or down its group, at a modest weight. ``docs/analysis.md`` §4.5.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.models import (
    NIMA,
    NIMA_EDGE,
    NIMA_MEAN,
    NIMA_STD,
    ModelFile,
    OnnxSession,
)
from image_roll.analysis.signals import Reading

AESTHETIC = "aesthetic"
#: The name of NIMA's output in ``nima.onnx``: the score, shape [1], from 1 to 10.
NIMA_OUTPUT = "score"

#: NIMA's raw score that maps to 0, and the one that maps to 1. Set from the S1 roll, 908 real
#: shots measured on 2026-12-18 (#81, G1): its 5th percentile is 4.006 and its 95th 5.243 (the
#: whole roll ran from 2.922 to 5.945, median 4.645). So the middle 90% of a roll like it spreads
#: over the whole score, and the frames beyond score 0 or 1.
AESTHETIC_LOW = 4.006
AESTHETIC_HIGH = 5.243
#: The default weight: modest, half of exposure's 0.2. At G1 NIMA agreed with 8 of John's 10
#: decisive pairs (#81, ADR-0029), the best of the candidates, but 10 pairs is a thin sample.
AESTHETIC_WEIGHT = 0.1


def nima_input(preview: Image.Image) -> NDArray[np.float32]:
    """The preview as NIMA takes it: 1 by 3 by 299 by 299 float32, as torchvision prepared it.

    The shorter side goes to :data:`~image_roll.analysis.models.NIMA_EDGE` and the longer to
    ``int(edge * longer / shorter)``, bilinear. The crop's offset on each side is
    ``round((resized - edge) / 2)``. The pixels are scaled by 1/255, then less the mean and
    over the spread, per channel.
    """
    image = preview.convert("RGB")
    width, height = image.size
    if width <= height:
        resized = (NIMA_EDGE, int(NIMA_EDGE * height / width))
    else:
        resized = (int(NIMA_EDGE * width / height), NIMA_EDGE)
    left = round((resized[0] - NIMA_EDGE) / 2)
    top = round((resized[1] - NIMA_EDGE) / 2)
    square = image.resize(resized, Image.Resampling.BILINEAR).crop(
        (left, top, left + NIMA_EDGE, top + NIMA_EDGE)
    )
    pixels = np.multiply(np.asarray(square, dtype=np.float32), 1.0 / 255.0, dtype=np.float32)
    mean = np.asarray(NIMA_MEAN, dtype=np.float32)
    std = np.asarray(NIMA_STD, dtype=np.float32)
    pixels = np.divide(pixels - mean, std, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


def aesthetic_score(value: float) -> float:
    """NIMA's raw score as a score from 0 to 1: a straight line from :data:`AESTHETIC_LOW` to
    :data:`AESTHETIC_HIGH`, clipped. It never falls as the raw score rises."""
    return min(1.0, max(0.0, (value - AESTHETIC_LOW) / (AESTHETIC_HIGH - AESTHETIC_LOW)))


def read_aesthetic(value: float) -> Reading:
    """The reading for NIMA's raw score: the score itself, mapped, and no reason.

    A score that is not a finite number is a fault in the model, raised as ``ValueError``: it
    stops the run, as any pass's fault does.
    """
    if not math.isfinite(value):
        raise ValueError(f"NIMA gave the score {value!r}, which is not a finite number")
    return Reading(value=value, score=aesthetic_score(value))


class Aesthetic:
    """How pleasing the whole frame looks, as NIMA scores it from 1 to 10."""

    name = AESTHETIC
    default_weight = AESTHETIC_WEIGHT
    files: tuple[ModelFile, ...] = (NIMA,)

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], Reading | None]:
        (session,) = sessions
        feed = str(session.get_inputs()[0].name)

        def measure(preview: Image.Image) -> Reading | None:
            (answer,) = session.run([NIMA_OUTPUT], {feed: nima_input(preview)})
            return read_aesthetic(float(np.asarray(answer).reshape(-1)[0]))

        return measure
