"""Closed eyes: a model signal that says when a face in the frame has its eyes shut.

:class:`ClosedEyes` finds the faces in a shot's 2048 px preview with MediaPipe's Face
Landmarker (:mod:`image_roll.analysis.faces`) and judges the faces it can trust: those at least
:data:`MIN_FACE_WIDTH` pixels wide whose head tips down less than :data:`PITCH_CUTOFF`. A face
looking down lowers its eyelids, and the blink score reads that as shut (John's call D14 (a)
on #76). A judged face whose blink score is :data:`BLINK_THRESHOLD` or more has its eyes shut,
and the shot is a suggested skip (D2 (a), ``scoring.rank_group``). A suggestion is a hint: the
reviewer decides.

The thresholds are constants, not tuning-file keys: the catalogue stores one reading per signal
and shot, not each face, so a change to one of them takes effect on the next ``analyse``.
``docs/analysis.md`` §4.2.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PIL import Image

from image_roll.analysis.faces import Face, FaceLandmarker
from image_roll.analysis.models import (
    FACE_BLENDSHAPES,
    FACE_DETECTOR,
    FACE_LANDMARKS,
    ModelFile,
    OnnxSession,
)
from image_roll.analysis.signals import Reading

CLOSED_EYES = "closed_eyes"
REASON_EYES_CLOSED = "Eyes closed"

#: A judged face whose blink score (its more shut eye) is this or more has its eyes shut.
BLINK_THRESHOLD = 0.5
#: A face is judged only when its head tips down less than this many degrees. A face tipped
#: up is judged.
PITCH_CUTOFF = 10.0
#: A face narrower than this, in the preview's pixels, is not judged. The smallest face the
#: detector found on the measured roll was 182 px wide.
MIN_FACE_WIDTH = 160.0


def is_judged(face: Face) -> bool:
    """Whether the face is large enough and level enough for its blink score to count."""
    return face.width >= MIN_FACE_WIDTH and face.head.pitch < PITCH_CUTOFF


def read_eyes(faces: Sequence[Face]) -> Reading | None:
    """What the faces say about the frame, or ``None`` when no face is judged.

    The value is the worst blink score among the judged faces, and the score is 1 minus it, so
    open eyes score high. The reason names how many judged faces have their eyes shut when
    there are several.
    """
    judged = [face for face in faces if is_judged(face)]
    if not judged:
        return None
    worst = max(face.blink for face in judged)
    shut = sum(1 for face in judged if face.blink >= BLINK_THRESHOLD)
    reasons: tuple[str, ...] = ()
    if shut and len(judged) == 1:
        reasons = (REASON_EYES_CLOSED,)
    elif shut:
        reasons = (f"{REASON_EYES_CLOSED} ({shut} of {len(judged)} faces)",)
    return Reading(value=worst, score=min(1.0, max(0.0, 1.0 - worst)), reasons=reasons)


class ClosedEyes:
    """Whether the people in the frame have their eyes shut, from MediaPipe's three face models."""

    name = CLOSED_EYES
    default_weight = 0.1
    files: tuple[ModelFile, ...] = (FACE_DETECTOR, FACE_LANDMARKS, FACE_BLENDSHAPES)

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], Reading | None]:
        detector, landmarks, blendshapes = sessions
        landmarker = FaceLandmarker(detector, landmarks, blendshapes)

        def measure(preview: Image.Image) -> Reading | None:
            return read_eyes(landmarker(preview))

        return measure
