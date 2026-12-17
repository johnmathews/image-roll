"""Signals: one measurement each of a decoded proxy.

A signal turns a :class:`Frame` into a :class:`Reading`: the raw value, a score
from 0 to 1 where 1 is best, and short reasons in plain words. The store keeps
every reading, so a re-rank needs no image. ``docs/analysis.md`` §4 and §10.

The two cheap signals here are plain numpy on the greyscale frame, measured in the run's
single pass over the roll. A signal that needs a model is a model signal
(:mod:`image_roll.analysis.model_passes`), which runs in a pass of its own. Both kinds are
:class:`Weighted`: the tuning file weighs them alike.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.catalogue.analysis_models import SignalValue

#: The longest edge of the frame signals measure, in pixels.
FRAME_EDGE = 1024

SHARPNESS = "sharpness"
EXPOSURE = "exposure"

REASON_SOFT = "Soft"
REASON_HIGHLIGHTS = "Highlights clipped"
REASON_SHADOWS = "Shadows crushed"


class Frame:
    """A decoded proxy, shared by every signal so each conversion happens once."""

    def __init__(self, image: Image.Image) -> None:
        #: RGB, at most :data:`FRAME_EDGE` on its longest edge.
        self.image = image if image.mode == "RGB" else image.convert("RGB")

    @cached_property
    def grey(self) -> NDArray[np.float32]:
        """Luminance from 0 to 255, as rows by columns."""
        return np.asarray(self.image.convert("L"), dtype=np.float32)


def load_frame(path: Path) -> Frame:
    """Open a cached preview, reduce it to the frame size and close the file."""
    with Image.open(path) as image:
        image.thumbnail((FRAME_EDGE, FRAME_EDGE), Image.Resampling.LANCZOS)
        return Frame(image.convert("RGB"))


def frame_of(preview: Image.Image) -> Frame:
    """A preview already decoded, reduced to the frame size as :func:`load_frame` reduces it.

    A model signal gets the 2048 px preview and measures detail on this frame, so its numbers
    and the cheap signals' read the same pixels. ``preview`` is left as it is.
    """
    frame = preview.copy()
    frame.thumbnail((FRAME_EDGE, FRAME_EDGE), Image.Resampling.LANCZOS)
    return Frame(frame.convert("RGB"))


def laplacian(grey: NDArray[np.float32]) -> NDArray[np.float64]:
    """The 4-neighbour Laplacian of a greyscale frame, over its inner pixels.

    Its variance is how much fine detail the frame holds: the whole frame's for
    :class:`Sharpness`, the subject's for subject sharpness. The frame must be at least 3 by 3.
    """
    return (
        grey[:-2, 1:-1] + grey[2:, 1:-1] + grey[1:-1, :-2] + grey[1:-1, 2:] - 4.0 * grey[1:-1, 1:-1]
    ).astype(np.float64)


@dataclass(frozen=True, slots=True)
class Reading:
    """What a signal says about one frame."""

    #: The measurement in the signal's own unit.
    value: float
    #: From 0 to 1, where 1 is best.
    score: float
    #: Short reasons in plain words. Most frames have none.
    reasons: tuple[str, ...] = ()

    def named(self, name: str) -> SignalValue:
        """The reading as the catalogue stores it."""
        return SignalValue(name=name, value=self.value, score=self.score, reasons=self.reasons)


class Weighted(Protocol):
    """What the tuning file knows of a signal, cheap or model: its name and default weight."""

    @property
    def name(self) -> str:
        """The key of the signal in the tuning file and in the catalogue."""

    @property
    def default_weight(self) -> float:
        """The weight a tuning file gets when it does not name the signal."""


class Signal(Weighted, Protocol):
    """One thing measured on a frame, in the run's single pass over the roll."""

    def measure(self, frame: Frame) -> Reading:
        """Measure one frame."""


class Sharpness:
    """How much fine detail the frame holds: the variance of its Laplacian.

    A blur removes fine detail, so the variance falls. The measure covers the
    whole frame. The subject's own is a model signal (``subject.SubjectSharpness``).
    """

    name = SHARPNESS
    default_weight = 0.8

    #: The variance at which the score is 0.5.
    HALF = 100.0
    #: Below this score the frame is reported as soft. A shot below the tuned blur floor shows
    #: "Blurry" instead: see ``scoring.displayed_reasons``.
    SOFT_BELOW = 0.15

    def measure(self, frame: Frame) -> Reading:
        grey = frame.grey
        if grey.shape[0] < 3 or grey.shape[1] < 3:
            return Reading(0.0, 0.0, (REASON_SOFT,))
        value = float(laplacian(grey).var())
        score = value / (value + self.HALF)
        return Reading(value, score, (REASON_SOFT,) if score < self.SOFT_BELOW else ())


class Exposure:
    """How much of the frame is clipped to pure white or pure black."""

    name = EXPOSURE
    default_weight = 0.2

    #: Luminance at or above this is a blown highlight, at or below ``BLACK`` a crushed shadow.
    WHITE = 250.0
    BLACK = 5.0
    #: The clipped fraction at which the score reaches 0.
    WORST = 0.5
    #: The fractions at which each end is named as a reason.
    HIGHLIGHTS_FROM = 0.05
    SHADOWS_FROM = 0.25

    def measure(self, frame: Frame) -> Reading:
        grey = frame.grey
        highlights = float((grey >= self.WHITE).mean())
        shadows = float((grey <= self.BLACK).mean())
        value = highlights + shadows
        reasons = tuple(
            reason
            for reason, fraction, limit in (
                (REASON_HIGHLIGHTS, highlights, self.HIGHLIGHTS_FROM),
                (REASON_SHADOWS, shadows, self.SHADOWS_FROM),
            )
            if fraction >= limit
        )
        return Reading(value, max(0.0, 1.0 - value / self.WORST), reasons)


#: The cheap signals an analysis run measures, in the order their readings are stored. The
#: model signals' readings follow them (``model_passes.DEFAULT_MODEL_SIGNALS``).
DEFAULT_SIGNALS: tuple[Signal, ...] = (Sharpness(), Exposure())
