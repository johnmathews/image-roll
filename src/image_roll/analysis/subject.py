"""Subject sharpness: a model signal that measures the detail of the frame's subject.

:class:`SubjectSharpness` asks U²-Net which part of a shot's 2048 px preview is its subject,
then measures the Laplacian variance inside that part, on the same 1024 px frame and with the
same Laplacian as the whole-frame :class:`~image_roll.analysis.signals.Sharpness`. So the two
read the same kind of number, and a frame with a sharp subject before a soft background
(shallow depth of field) is no longer taken for a soft one (John's call D3 (a) on #76).

A mask covering less than :data:`MIN_SUBJECT_AREA` of the frame is no subject (D9 (a)): the
signal has no reading for that shot, and the shot ranks on its other signals. With a subject,
"Blurry" and "Soft" read the subject, not the whole frame (``scoring._reject_reason`` and
:func:`soft_on_subject`).

It is a signal pass (``model_passes.SignalPass``): beside its reading it hands the subject's
mask, reduced to :data:`MASK_EDGE` px, to the passes after it as :data:`SUBJECT_MASK`, in memory
for the run alone (:func:`shared_mask`). ``docs/analysis.md`` §4.1 and §4.3.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import replace
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.models import U2NET, ModelFile, OnnxSession
from image_roll.analysis.signals import (
    REASON_SOFT,
    SHARPNESS,
    Reading,
    Sharpness,
    Weighted,
    frame_of,
    laplacian,
)
from image_roll.catalogue.analysis_models import SignalValue

SUBJECT_SHARPNESS = "subject_sharpness"
#: The shared result subject sharpness hands to the passes after it: the subject's mask, as
#: :func:`shared_mask` reduces it. A pass that reads it names this in its ``reads``.
SUBJECT_MASK = "subject_mask"
#: The longer edge of the mask handed on, in cells: at most 64 by 64, 4 KiB a shot.
MASK_EDGE = 64

#: A mask covering less than this share of the frame is no subject (John's call D9 (a)). Masks
#: of 0.2% to 0.7% were marked right on the measured roll.
MIN_SUBJECT_AREA = 0.002
#: A mask pixel above this, from 0 (background) to 1 (subject), is the subject's.
MASK_THRESHOLD = 0.5

#: U²-Net's input: the preview squashed to this square, as rembg feeds it.
U2NET_EDGE = 320
#: rembg's normalisation, per RGB channel, after the image is divided by its brightest value.
U2NET_MEAN = np.asarray((0.485, 0.456, 0.406), np.float32)
U2NET_STD = np.asarray((0.229, 0.224, 0.225), np.float32)


def u2net_input(preview: Image.Image) -> NDArray[np.float32]:
    """The preview as U²-Net takes it: 320 by 320, LANCZOS, scaled and normalised as rembg."""
    small = preview.convert("RGB").resize((U2NET_EDGE, U2NET_EDGE), Image.Resampling.LANCZOS)
    pixels = np.asarray(small, dtype=np.float32)
    pixels = pixels / max(float(pixels.max()), 1e-6)
    pixels = (pixels - U2NET_MEAN) / U2NET_STD
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


def subject_mask(answer: NDArray[np.floating], size: tuple[int, int]) -> NDArray[np.bool_]:
    """Which pixels of a frame of ``size`` (width, height) are the subject, from U²-Net's answer.

    The answer is stretched to 0..1 as rembg stretches it, laid on the frame bilinearly, and cut
    at :data:`MASK_THRESHOLD`. An answer with no spread at all has no subject.
    """
    raw = np.asarray(answer, dtype=np.float32)
    low, high = float(raw.min()), float(raw.max())
    stretched = (raw - low) / max(high - low, 1e-6)
    grey = Image.fromarray(np.clip(stretched * 255.0, 0, 255).astype(np.uint8))
    on_frame = np.asarray(grey.resize(size, Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    return on_frame > MASK_THRESHOLD


def shared_mask(subject: NDArray[np.bool_]) -> NDArray[np.uint8]:
    """The subject's mask as subject sharpness hands it on, :data:`MASK_EDGE` px on its longer edge.

    ``subject`` marks the subject's pixels of the frame, rows by columns. The frame's aspect is
    kept, and each cell holds the subject's share of the frame pixels it covers, averaged by
    Pillow's ``BOX`` filter, from 0 (none) to 255 (all), so the mask's mean is the subject's
    share of the frame. A frame no larger than :data:`MASK_EDGE` keeps its size.
    """
    height, width = subject.shape
    scale = min(1.0, MASK_EDGE / max(height, width))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    marked = Image.fromarray(np.where(subject, 255, 0).astype(np.uint8))
    return np.asarray(marked.resize(size, Image.Resampling.BOX), dtype=np.uint8)


def read_subject(subject: NDArray[np.bool_], grey: NDArray[np.float32]) -> Reading | None:
    """The subject's sharpness, or ``None`` when the frame has no subject to measure.

    ``subject`` marks the subject's pixels of the greyscale frame ``grey``. The value is the
    Laplacian variance inside it, over the inner pixels the whole-frame measure reads, and the
    score and "Soft" follow :class:`~image_roll.analysis.signals.Sharpness`. A subject covering
    less than :data:`MIN_SUBJECT_AREA` of those pixels is none.
    """
    if grey.shape[0] < 3 or grey.shape[1] < 3:
        return None
    inside = subject[1:-1, 1:-1]
    if not inside.any() or float(inside.mean()) < MIN_SUBJECT_AREA:
        return None
    value = float(laplacian(grey)[inside].var())
    score = value / (value + Sharpness.HALF)
    return Reading(value, score, (REASON_SOFT,) if score < Sharpness.SOFT_BELOW else ())


def soft_on_subject(signals: Sequence[SignalValue]) -> tuple[SignalValue, ...]:
    """A shot's readings with "Soft" on its subject alone, when it has one.

    With a subject reading, the whole-frame sharpness reading loses its "Soft": a sharp subject
    before a soft background is not soft, and a soft subject says so in its own reading. With
    none, the whole frame keeps its word. The values and scores are left as they are.
    """
    if not any(signal.name == SUBJECT_SHARPNESS for signal in signals):
        return tuple(signals)
    return tuple(
        replace(signal, reasons=tuple(r for r in signal.reasons if r != REASON_SOFT))
        if signal.name == SHARPNESS
        else signal
        for signal in signals
    )


class SubjectSharpness:
    """How much fine detail the frame's subject holds, with U²-Net to find the subject.

    A signal pass of one reading, under its own name and weight, that hands the subject's mask
    on to the passes after it (:data:`SUBJECT_MASK`), whether or not the mask is a subject.
    """

    name = SUBJECT_SHARPNESS
    #: Three times the whole frame's 0.8: on the measured roll, the smallest weight that picked
    #: the frame John marked better in 16 of 20 groups (``docs/analysis.md`` §4.3).
    default_weight = 2.4
    files: tuple[ModelFile, ...] = (U2NET,)
    reads: tuple[str, ...] = ()
    gives: tuple[str, ...] = (SUBJECT_MASK,)
    #: U²-Net reads the preview.
    reads_preview = True

    @property
    def readings(self) -> tuple[Weighted, ...]:
        """Its one reading: the tuning file weighs it under the signal's name."""
        return (self,)

    def load(
        self, sessions: Sequence[OnnxSession]
    ) -> Callable[[Image.Image, MutableMapping[str, NDArray[Any]]], Mapping[str, Reading]]:
        (session,) = sessions
        feed = str(session.get_inputs()[0].name)

        def measure(
            preview: Image.Image, shared: MutableMapping[str, NDArray[Any]]
        ) -> Mapping[str, Reading]:
            # The first output is U²-Net's finest mask, one batch of one channel.
            answer = np.asarray(session.run(None, {feed: u2net_input(preview)})[0])[0, 0]
            frame = frame_of(preview)
            subject = subject_mask(answer, frame.image.size)
            shared[SUBJECT_MASK] = shared_mask(subject)
            reading = read_subject(subject, frame.grey)
            return {} if reading is None else {SUBJECT_SHARPNESS: reading}

        return measure
