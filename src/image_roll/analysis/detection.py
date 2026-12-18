"""Detection: the objects around the frame's subject, from D-FINE-S, and whether they crowd it.

:class:`Detection` is a signal pass on D-FINE-S (``models.DFINE_S``, ADR-0027). It finds the
COCO objects in a shot's 2048 px preview (:func:`decode`), gives each box a role against the
subject's mask that subject sharpness hands on (``subject.SUBJECT_MASK``): the subject's own,
supporting it, competing with it or minor (:func:`role_of`), and from those roles gives one
reading, :data:`SUBJECT_PROMINENCE`: how much the subject has the frame to itself. A subject
among two competing objects or more carries the reason :data:`REASON_CLUTTERED`. The reading
never makes a shot a suggested skip: ``scoring._reject_reason`` does not read it.

The roles and the verdict mirror the measuring harness (``scripts/measure_models.py``,
``box_relations`` and ``detection_verdict``), whose D-FINE-S verdicts John marked right on 16
of 20 frames of a real roll at gate G1 (#81). Its numbers are kept as they were marked. Beside
its reading the pass hands each shot's boxes, as frame fractions with class and role, to the
passes after it as :data:`DETECTIONS` (:func:`pack`), for the shot view's overlay (W14).
``docs/analysis.md`` §4.6.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.composition import CELL_THRESHOLD
from image_roll.analysis.models import DFINE_EDGE, DFINE_S, ModelFile, OnnxSession
from image_roll.analysis.signals import Reading, Weighted
from image_roll.analysis.subject import SUBJECT_MASK

DETECTION = "detection"
SUBJECT_PROMINENCE = "subject_prominence"
#: The shared result the pass hands on: each box the detector kept, as :func:`pack` packs it.
DETECTIONS = "detections"
REASON_CLUTTERED = "Cluttered"

#: The export's outputs, by name: 300 queries of 80 COCO class logits, and a box per query as
#: ``[cx, cy, w, h]`` fractions of the input (ADR-0027, and the measuring harness's
#: ``DetrDetector``, which read the same export).
OUTPUTS = ("logits", "pred_boxes")
#: The 80 COCO classes in the order D-FINE-S numbers them: the export's ``config.json``
#: ``id2label``, as the measuring harness lists them (``measure_candidates.COCO_NAMES``).
COCO_NAMES: tuple[str, ...] = (
    "person", "bicycle", "car", "motorbike", "aeroplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich",
    "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "sofa",
    "pottedplant", "bed", "diningtable", "toilet", "tvmonitor", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)  # fmt: skip

# --- The detector's numbers. ADR-0027 and the harness's ``DetrDetector`` at G1 (#81). --------

#: A (query, class) pair scoring this or more is a box: the threshold of Transformers' object
#: detection pipeline, and the one the harness's boxes were counted at when John marked them.
MIN_SCORE = 0.5
#: At most this many (query, class) pairs are kept, best first: one per query of the export,
#: as Transformers' ``post_process_object_detection`` keeps them.
MAX_BOXES = 300

# --- The roles and the verdict: the harness's numbers, kept as they were when John marked its
# D-FINE-S verdicts right on 16 of 20 frames at gate G1 (#81). The next marks move them, here
# and nowhere else. ``docs/analysis.md`` §4.6.

#: A box this much subject, or holding this much of the subject, is the subject's own. The
#: harness's ``SUBJECT_OVERLAP``, validated at G1 (16 of 20).
SUBJECT_OVERLAP = 0.5
#: A box this near the subject, as a share of the frame's longer edge, is beside it: it
#: supports the subject. The harness's ``NEAR_SUBJECT``, validated at G1 (16 of 20).
NEAR_SUBJECT = 0.1
#: A box farther from the subject covering this share of the frame or more competes with it;
#: a smaller one is minor. The harness's ``LARGE_BOX``, validated at G1 (16 of 20).
LARGE_BOX = 0.05
#: A subject among this many competing boxes or more is cluttered, and carries
#: :data:`REASON_CLUTTERED`; with fewer, one competing box is "with competing". The harness's
#: ``detection_verdict`` draws its line between "with competing" and "cluttered" here,
#: validated at G1 (16 of 20). Minor boxes count toward no verdict: G1 marked no line for them.
CLUTTERED_FROM = 2

# --- The scores and the weight: a starting point. G1 marked verdicts, not scores or weights.

#: The prominence score of a subject with no box competing, alone or with boxes beside it.
LONE_SCORE = 1.0
#: The same for a subject with supporting boxes and none competing: a person and their dog
#: is a subject with company, not a crowded frame.
SUPPORTED_SCORE = 1.0
#: The prominence score of a subject with one competing box.
COMPETING_SCORE = 0.5
#: The prominence score of a cluttered subject: the lowest.
CLUTTERED_SCORE = 0.0
#: The reading's default weight: a minor signal, as exposure's and placement's 0.2. A starting
#: point: G1 marked verdicts, not weights (#81).
SUBJECT_PROMINENCE_WEIGHT = 0.2


class Role(StrEnum):
    """What a box is to the frame's subject, as the measuring harness names it."""

    SUBJECT = "subject"
    SUPPORTING = "supporting"
    COMPETING = "competing"
    MINOR = "minor"


#: The roles in the order :func:`pack` numbers them.
ROLES: tuple[Role, ...] = tuple(Role)


class Verdict(StrEnum):
    """The frame's word from its boxes' roles, as the measuring harness gives it."""

    NO_SUBJECT = "no subject"
    LONE = "lone subject"
    WITH_SUPPORTING = "with supporting"
    WITH_COMPETING = "with competing"
    CLUTTERED = "cluttered"


#: Each verdict's prominence score, from 0 to 1 where 1 is best.
VERDICT_SCORES: Mapping[Verdict, float] = {
    Verdict.LONE: LONE_SCORE,
    Verdict.WITH_SUPPORTING: SUPPORTED_SCORE,
    Verdict.WITH_COMPETING: COMPETING_SCORE,
    Verdict.CLUTTERED: CLUTTERED_SCORE,
}


@dataclass(frozen=True, slots=True)
class Box:
    """One object the detector found: its corners as fractions of the frame, score and class.

    Fractions, not pixels, so a box lays on the frame, the shared mask or the shot view at any
    size by scaling alone. Each corner is between 0 and 1 (:func:`decode` clips it).
    """

    left: float
    top: float
    right: float
    bottom: float
    score: float
    #: The COCO class's index, 0 to 79 (:data:`COCO_NAMES`).
    label: int

    @property
    def name(self) -> str:
        """The class's name, or its index for a class outside COCO's 80."""
        return COCO_NAMES[self.label] if 0 <= self.label < len(COCO_NAMES) else str(self.label)

    @property
    def area(self) -> float:
        """The box's share of the frame."""
        return max(0.0, self.right - self.left) * max(0.0, self.bottom - self.top)


@dataclass(frozen=True, slots=True)
class Detected:
    """A box and its role to the subject: what the shot view's overlay draws (W14).

    ``role`` is ``None`` when the frame has no subject to relate the box to.
    """

    box: Box
    role: Role | None

    def as_json(self) -> dict[str, Any]:
        """The box as an API would send it: corners as frame fractions, class and role."""
        box = self.box
        return {
            "left": box.left,
            "top": box.top,
            "right": box.right,
            "bottom": box.bottom,
            "score": box.score,
            "label": box.label,
            "name": box.name,
            "role": None if self.role is None else self.role.value,
        }


# --- decoding --------------------------------------------------------------------------------


def dfine_input(preview: Image.Image) -> NDArray[np.float32]:
    """The preview as D-FINE-S takes it: squashed to 640 by 640 (bilinear), scaled to 0..1.

    No normalising: the export's ``do_normalize`` is false (``models.DFINE_EDGE``). A batch of
    one, channels first.
    """
    small = preview.convert("RGB").resize((DFINE_EDGE, DFINE_EDGE), Image.Resampling.BILINEAR)
    pixels = np.asarray(small, dtype=np.float32) / np.float32(255.0)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


def _sigmoid(values: NDArray[Any]) -> NDArray[np.float64]:
    clipped = np.clip(np.asarray(values, dtype=np.float64), -88.0, 88.0)
    result: NDArray[np.float64] = 1.0 / (1.0 + np.exp(-clipped))
    return result


def decode(
    logits: NDArray[Any],
    boxes: NDArray[Any],
    *,
    min_score: float = MIN_SCORE,
    most: int = MAX_BOXES,
) -> list[Box]:
    """D-FINE-S's answer for one image as boxes in frame fractions, best first.

    ``logits`` is queries by classes and ``boxes`` queries by ``[cx, cy, w, h]``, fractions of
    the input. As the harness's ``decode_detr`` and Transformers' focal-loss post-processing
    read it: the sigmoid of every (query, class) pair, the best ``most`` pairs over all of them
    (a stable sort, so a tie keeps the lower index), each with its query's box, kept at
    ``min_score`` or more. The input is the whole frame squashed, so a fraction of the input is
    one of the frame. Each corner is clipped to the frame. One query may give boxes of two
    classes.
    """
    scores = _sigmoid(logits)
    if scores.ndim != 2 or scores.size == 0:
        return []
    classes = scores.shape[1]
    flat = scores.reshape(-1)
    order = np.argsort(-flat, kind="stable")[:most]
    order = order[flat[order] >= min_score]
    corners = np.asarray(boxes, dtype=np.float64)
    found: list[Box] = []
    for index in order.tolist():
        query, label = divmod(int(index), classes)
        cx, cy, w, h = (float(value) for value in corners[query])
        found.append(
            Box(
                left=float(np.clip(cx - w / 2, 0.0, 1.0)),
                top=float(np.clip(cy - h / 2, 0.0, 1.0)),
                right=float(np.clip(cx + w / 2, 0.0, 1.0)),
                bottom=float(np.clip(cy + h / 2, 0.0, 1.0)),
                score=float(flat[index]),
                label=label,
            )
        )
    return found


# --- roles -----------------------------------------------------------------------------------


def subject_cells(mask: NDArray[np.uint8] | None) -> NDArray[np.bool_] | None:
    """The shared mask's subject cells: those at least half subject (``CELL_THRESHOLD``).

    ``None`` when there is no mask, or no cell of it is the subject's: the frame has no
    subject to relate a box to, as the harness reads a mask with no subject pixel.
    """
    if mask is None:
        return None
    cells = np.asarray(mask) >= CELL_THRESHOLD
    return cells if cells.ndim == 2 and cells.any() else None


def role_of(box: Box, subject: NDArray[np.bool_]) -> Role:
    """The box's role to the subject's cells, as the harness's ``box_relations`` gives it.

    Each subject cell stands at its centre. A box's overlap is the share of it that is subject
    cells, and what it holds the share of the subject's cells inside it. It is the subject's own
    when either is :data:`SUBJECT_OVERLAP` or more; supporting when its gap to the nearest
    subject cell is :data:`NEAR_SUBJECT` of the mask's longer edge or less (0 when they meet);
    competing when farther and :data:`LARGE_BOX` of the frame or more; else minor.
    """
    height, width = subject.shape
    rows, columns = np.nonzero(subject)
    cx, cy = columns + 0.5, rows + 0.5
    x1, x2 = box.left * width, box.right * width
    y1, y2 = box.top * height, box.bottom * height
    inside = (cx >= x1) & (cx <= x2) & (cy >= y1) & (cy <= y2)
    count = int(inside.sum())
    overlap = min(1.0, count / max((x2 - x1) * (y2 - y1), 1e-9))
    holds = count / len(cx)
    if overlap >= SUBJECT_OVERLAP or holds >= SUBJECT_OVERLAP:
        return Role.SUBJECT
    if count:
        distance = 0.0
    else:
        dx = np.maximum(np.maximum(x1 - cx, 0.0), cx - x2)
        dy = np.maximum(np.maximum(y1 - cy, 0.0), cy - y2)
        distance = float(np.sqrt(dx * dx + dy * dy).min()) / float(max(width, height))
    if distance <= NEAR_SUBJECT:
        return Role.SUPPORTING
    if box.area >= LARGE_BOX:
        return Role.COMPETING
    return Role.MINOR


def overlay(boxes: Iterable[Box], mask: NDArray[np.uint8] | None) -> tuple[Detected, ...]:
    """A shot's boxes with their roles to the subject in its shared ``mask``, in their order.

    A pure function of the decoded boxes and the mask subject sharpness hands on: what the shot
    view's overlay draws (W14). With no mask, or no subject in it, every role is ``None``.
    """
    subject = subject_cells(mask)
    return tuple(Detected(box, None if subject is None else role_of(box, subject)) for box in boxes)


def verdict(detected: Sequence[Detected], *, has_subject: bool) -> Verdict:
    """The frame's word from its boxes' roles, as the harness's ``detection_verdict``.

    "no subject" when the frame has none; "cluttered" with :data:`CLUTTERED_FROM` competing
    boxes or more; "with competing" with fewer but one; "with supporting" with none competing
    and one beside the subject; else "lone subject", no box at all included.

    Boxes are counted by their corners: one query scored in two classes (car and truck, cat
    and dog) gives two boxes with the same corners, and that is one object, not two.
    """
    if not has_subject:
        return Verdict.NO_SUBJECT
    objects = {
        (found.box.left, found.box.top, found.box.right, found.box.bottom): found.role
        for found in detected
    }
    roles = list(objects.values())
    competing = roles.count(Role.COMPETING)
    if competing >= CLUTTERED_FROM:
        return Verdict.CLUTTERED
    if competing:
        return Verdict.WITH_COMPETING
    if Role.SUPPORTING in roles:
        return Verdict.WITH_SUPPORTING
    return Verdict.LONE


def read_detection(
    detected: Sequence[Detected], mask: NDArray[np.uint8] | None
) -> dict[str, Reading]:
    """The shot's prominence reading by name, or none when its mask holds no subject.

    ``detected`` are the shot's boxes with their roles to ``mask`` (:func:`overlay`). The value
    is the number of competing boxes, the score the verdict's (:data:`VERDICT_SCORES`), and a
    cluttered subject carries :data:`REASON_CLUTTERED`.
    """
    found = verdict(detected, has_subject=subject_cells(mask) is not None)
    if found is Verdict.NO_SUBJECT:
        return {}
    competing = sum(1 for each in detected if each.role is Role.COMPETING)
    reasons = (REASON_CLUTTERED,) if found is Verdict.CLUTTERED else ()
    return {
        SUBJECT_PROMINENCE: Reading(
            value=float(competing), score=VERDICT_SCORES[found], reasons=reasons
        )
    }


# --- the shared result -----------------------------------------------------------------------

#: The columns of a packed box: its corners, score, class and role (:data:`ROLES`' index, or
#: -1 for none).
PACKED_COLUMNS = ("left", "top", "right", "bottom", "score", "label", "role")


def pack(detected: Sequence[Detected]) -> NDArray[np.float32]:
    """The boxes as one float32 array, a row per box in :data:`PACKED_COLUMNS`' order.

    At most :data:`MAX_BOXES` rows of 7 float32: 8,400 bytes, under the shared-results limit
    (``model_passes.SHARED_LIMIT``). A class index is exact in float32.
    """
    rows = [
        (
            found.box.left,
            found.box.top,
            found.box.right,
            found.box.bottom,
            found.box.score,
            float(found.box.label),
            -1.0 if found.role is None else float(ROLES.index(found.role)),
        )
        for found in detected
    ]
    return np.asarray(rows, dtype=np.float32).reshape(len(rows), len(PACKED_COLUMNS))


def unpack(packed: NDArray[Any]) -> tuple[Detected, ...]:
    """The boxes :func:`pack` packed, in their order, with float32's precision."""
    rows = np.asarray(packed, dtype=np.float64).reshape(-1, len(PACKED_COLUMNS))
    return tuple(
        Detected(
            Box(
                left=float(left),
                top=float(top),
                right=float(right),
                bottom=float(bottom),
                score=float(score),
                label=round(label),
            ),
            None if role < 0 else ROLES[round(role)],
        )
        for left, top, right, bottom, score, label, role in rows
    )


# --- the pass --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Tuned:
    """A reading the pass declares: its name and default weight, a ``Weighted``."""

    name: str
    default_weight: float


class Detection:
    """The objects around the subject, from D-FINE-S, read against the subject's mask.

    A signal pass on one model file that reads :data:`~image_roll.analysis.subject.SUBJECT_MASK`,
    so it runs after subject sharpness, and hands each shot's boxes on as :data:`DETECTIONS`. A
    shot with no mask, or no subject in it, gets no reading and ranks on its other signals.
    """

    name = DETECTION
    files: tuple[ModelFile, ...] = (DFINE_S,)
    reads: tuple[str, ...] = (SUBJECT_MASK,)
    gives: tuple[str, ...] = (DETECTIONS,)
    #: D-FINE-S reads the preview.
    reads_preview = True

    @property
    def readings(self) -> tuple[Weighted, ...]:
        """Its one reading, the subject's prominence, under its own name and weight."""
        return (_Tuned(SUBJECT_PROMINENCE, SUBJECT_PROMINENCE_WEIGHT),)

    def load(
        self, sessions: Sequence[OnnxSession]
    ) -> Callable[[Image.Image, MutableMapping[str, NDArray[Any]]], Mapping[str, Reading]]:
        (session,) = sessions
        feed = str(session.get_inputs()[0].name)

        def measure(
            preview: Image.Image, shared: MutableMapping[str, NDArray[Any]]
        ) -> Mapping[str, Reading]:
            logits, boxes = session.run(list(OUTPUTS), {feed: dfine_input(preview)})
            found = decode(np.asarray(logits)[0], np.asarray(boxes)[0])
            given = shared.get(SUBJECT_MASK)
            mask = None if given is None else np.asarray(given, dtype=np.uint8)
            detected = overlay(found, mask)
            shared[DETECTIONS] = pack(detected)
            return read_detection(detected, mask)

        return measure
