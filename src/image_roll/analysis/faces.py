"""Faces in a preview: MediaPipe Face Landmarker's three models, wired as its graph wires them.

:class:`FaceLandmarker` runs the three ONNX models pinned in ``models.py`` (``FACE_DETECTOR``,
``FACE_LANDMARKS``, ``FACE_BLENDSHAPES``) on one RGB preview. The short-range detector reads
the whole frame letterboxed to 128 px, as MediaPipe Tasks does in image mode. Each face it
finds is cut out as a turned square at 256 px for the landmarks model, and 146 of the 478
landmarks go to the blendshapes model, which gives each eye's blink score. The head's angles
come from a fit of the landmarks to MediaPipe's canonical face. There is no tracking: one pass
per frame. The closed-eyes signal (:mod:`image_roll.analysis.eyes`) reads the result.

The wiring was measured against MediaPipe Tasks on a real roll before it was moved here from
``scripts/measure_candidates.py``: its blink scores correlate 0.96 with Tasks' over 129 faces
(journal 261217-model-measurements §4). ``docs/analysis.md`` §4.2.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.models import OnnxSession

type Box = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class HeadPose:
    """Which way a face points, in degrees, in the image's frame.

    ``yaw`` is positive when the face turns towards the image's right, ``pitch`` when it tips
    down (chin towards the chest), ``roll`` when its eye line tilts down to the image's right.
    """

    yaw: float
    pitch: float
    roll: float


@dataclass(frozen=True, slots=True)
class Face:
    """One face in a preview."""

    #: Left, top, width and height of its landmarks, in the preview's pixels.
    box: Box
    #: How shut each eye is, from 0 (open) to 1 (shut): MediaPipe's ``eyeBlinkLeft`` and
    #: ``eyeBlinkRight`` blendshapes.
    blink_left: float
    blink_right: float
    head: HeadPose

    @property
    def blink(self) -> float:
        """The more shut of the two eyes."""
        return max(self.blink_left, self.blink_right)

    @property
    def width(self) -> float:
        """The face's width in the preview's pixels."""
        return self.box[2]


# --- the models' fixed tables ------------------------------------------------------------------

#: The blendshapes model's 52 outputs in order (MediaPipe ``face_blendshapes_graph.cc``).
BLENDSHAPE_NAMES: tuple[str, ...] = (
    "_neutral", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft",
    "browOuterUpRight", "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft",
    "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight",
    "eyeLookOutLeft", "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft",
    "eyeSquintRight", "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen",
    "jawRight", "mouthClose", "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthFunnel", "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight",
    "mouthPressLeft", "mouthPressRight", "mouthPucker", "mouthRight", "mouthRollLower",
    "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight",
    "mouthStretchLeft", "mouthStretchRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "noseSneerLeft", "noseSneerRight",
)  # fmt: skip
_BLINK_LEFT = BLENDSHAPE_NAMES.index("eyeBlinkLeft")
_BLINK_RIGHT = BLENDSHAPE_NAMES.index("eyeBlinkRight")

#: The 146 of the 478 landmarks the blendshapes model reads, in its order (the same file).
BLENDSHAPE_LANDMARKS: tuple[int, ...] = (
    0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65,
    66, 67, 70, 78, 80, 81, 82, 84, 87, 88, 91, 93, 95, 103, 105, 107, 109, 127, 132, 133, 136,
    144, 145, 146, 148, 149, 150, 152, 153, 154, 155, 157, 158, 159, 160, 161, 162, 163, 168,
    172, 173, 176, 178, 181, 185, 191, 195, 197, 234, 246, 249, 251, 263, 267, 269, 270, 276,
    282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311, 312, 314, 317, 318,
    321, 323, 324, 332, 334, 336, 338, 356, 361, 362, 365, 373, 374, 375, 377, 378, 379, 380,
    381, 382, 384, 385, 386, 387, 388, 389, 390, 397, 398, 400, 402, 405, 409, 415, 454, 466,
    468, 469, 470, 471, 472, 473, 474, 475, 476, 477,
)  # fmt: skip

#: How many landmarks the landmarks model gives for one face.
LANDMARKS = 478

#: MediaPipe's Procrustes basis for the face's pose: landmark, weight, and the landmark's
#: place on the canonical face (x right, y up, z towards the viewer, in centimetres). Copied
#: from MediaPipe, ``mediapipe/modules/face_geometry/data/``
#: (``geometry_pipeline_metadata_landmarks.pbtxt`` and ``canonical_face_model.obj``, v0.10.21),
#: copyright Google LLC, Apache-2.0.
PROCRUSTES_BASIS: tuple[tuple[int, float, float, float, float], ...] = (
    (4, 0.070910, 0.000000, -0.463170, 7.586580),
    (6, 0.032100, 0.000000, 2.473255, 5.788627),
    (10, 0.008447, 0.000000, 8.261778, 4.481535),
    (33, 0.058724, -4.445859, 2.663991, 3.173422),
    (54, 0.007667, -6.279331, 6.615427, 1.425850),
    (67, 0.009078, -3.523964, 8.005976, 3.729163),
    (117, 0.009792, -5.258659, 0.945811, 2.974312),
    (119, 0.014565, -3.300681, 0.861641, 3.872784),
    (121, 0.018591, -1.820731, 1.467954, 4.224124),
    (127, 0.005198, -7.743095, 2.364999, -2.005167),
    (129, 0.120625, -1.785794, -0.978284, 4.850470),
    (132, 0.005560, -7.270895, -2.890917, -2.252455),
    (133, 0.053286, -1.856432, 2.585245, 3.757904),
    (136, 0.066890, -5.085276, -7.178590, 0.714711),
    (143, 0.014817, -6.407571, 2.236021, 1.560843),
    (147, 0.014263, -6.234883, -1.944430, 1.663542),
    (198, 0.025462, -1.246815, 0.230297, 5.681036),
    (205, 0.047252, -3.832928, -1.537326, 4.137731),
    (263, 0.058724, 4.445859, 2.663991, 3.173422),
    (284, 0.007667, 6.279331, 6.615427, 1.425850),
    (297, 0.009078, 3.523964, 8.005976, 3.729163),
    (346, 0.009792, 5.258659, 0.945811, 2.974312),
    (348, 0.014565, 3.300681, 0.861641, 3.872784),
    (350, 0.018591, 1.820731, 1.467954, 4.224124),
    (356, 0.005198, 7.743095, 2.364999, -2.005167),
    (358, 0.120625, 1.785794, -0.978284, 4.850470),
    (361, 0.005560, 7.270895, -2.890917, -2.252455),
    (362, 0.053286, 1.856432, 2.585245, 3.757904),
    (365, 0.066890, 5.085276, -7.178590, 0.714711),
    (372, 0.014817, 6.407571, 2.236021, 1.560843),
    (376, 0.014263, 6.234883, -1.944430, 1.663542),
    (420, 0.025462, 1.246815, 0.230297, 5.681036),
    (425, 0.047252, 3.832928, -1.537326, 4.137731),
)

#: The canonical face's y-up, z-towards-the-viewer frame to the image's y-down, z-away one.
_TO_IMAGE = np.diag([1.0, -1.0, -1.0])


# --- the detector ----------------------------------------------------------------------------


def blazeface_anchors() -> NDArray[np.float64]:
    """The 896 anchor centres of BlazeFace short range, as fractions of its 128 px input.

    MediaPipe's ``SsdAnchorsCalculator`` with four layers of strides 8, 16, 16 and 16, one
    aspect ratio plus the interpolated one, and fixed-size anchors: two anchors per cell of
    the 16 by 16 grid, then six per cell of the 8 by 8 one, row by row.
    """
    centres: list[tuple[float, float]] = []
    for grid, per_cell in ((16, 2), (8, 6)):
        for row in range(grid):
            for column in range(grid):
                centres.extend([((column + 0.5) / grid, (row + 0.5) / grid)] * per_cell)
    return np.asarray(centres, np.float64)


@dataclass(frozen=True, slots=True)
class Letterbox:
    """How a frame sits in a square model input, its aspect kept and the rest padded black."""

    edge: int
    scale: float
    pad_x: float
    pad_y: float

    @classmethod
    def of(cls, size: tuple[int, int], edge: int) -> Letterbox:
        width, height = size
        scale = edge / max(width, height)
        return cls(edge, scale, (edge - width * scale) / 2, (edge - height * scale) / 2)

    def to_image(self, points: NDArray[np.float64]) -> NDArray[np.float64]:
        """Points as fractions of the square input, in the frame's pixels."""
        pad = np.asarray([self.pad_x, self.pad_y])
        result: NDArray[np.float64] = (np.asarray(points) * self.edge - pad) / self.scale
        return result

    def affine(self) -> tuple[float, float, float, float, float, float]:
        """Pillow's AFFINE data: an input pixel to the frame pixel it is read from."""
        inverse = 1.0 / self.scale
        return inverse, 0.0, -self.pad_x * inverse, 0.0, inverse, -self.pad_y * inverse


@dataclass(frozen=True, slots=True)
class Detection:
    """One face the detector found, in the frame's pixels."""

    box: Box
    #: Six (x, y) keypoints: the eye on the image's left, the other eye, nose, mouth, ears.
    keypoints: NDArray[np.float64]
    score: float


def _sigmoid(logits: NDArray[np.float64]) -> NDArray[np.float64]:
    """MediaPipe's score: the sigmoid of the logit clipped to ±100."""
    result: NDArray[np.float64] = 1.0 / (1.0 + np.exp(-np.clip(logits, -100.0, 100.0)))
    return result


def decode_detections(
    regressors: NDArray[np.float32],
    logits: NDArray[np.float32],
    anchors: NDArray[np.float64],
    letterbox: Letterbox,
    *,
    min_score: float,
) -> list[Detection]:
    """BlazeFace's raw output as detections, as MediaPipe's ``TensorsToDetections`` reads it.

    Each box is its centre's offset from its anchor and its size, in input pixels (x first),
    and each keypoint an offset from the anchor likewise.
    """
    scores = _sigmoid(np.asarray(logits, np.float64))
    found: list[Detection] = []
    edge = float(letterbox.edge)
    for index in np.flatnonzero(scores >= min_score):
        raw = regressors[index].astype(np.float64) / edge
        centre = anchors[index] + raw[:2]
        corners = np.asarray([centre - raw[2:4] / 2, centre + raw[2:4] / 2])
        (left, top), (right, bottom) = letterbox.to_image(corners)
        keypoints = letterbox.to_image(anchors[index] + raw[4:16].reshape(6, 2))
        found.append(
            Detection(
                box=(float(left), float(top), float(right - left), float(bottom - top)),
                keypoints=keypoints,
                score=float(scores[index]),
            )
        )
    return found


def _iou(a: Box, b: Box) -> float:
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    both = width * height
    return both / (a[2] * a[3] + b[2] * b[3] - both)


def weighted_nms(detections: Sequence[Detection], threshold: float) -> list[Detection]:
    """MediaPipe's weighted non-maximum suppression, best first.

    The best detection left takes every other one whose IoU with it is over ``threshold``.
    Its box and keypoints become their score-weighted mean, and its score stays its own.
    """
    left = sorted(detections, key=lambda d: d.score, reverse=True)
    kept: list[Detection] = []
    while left:
        best = left[0]
        group = [d for d in left if d is best or _iou(best.box, d.box) > threshold]
        left = [d for d in left if not any(d is g for g in group)]
        weights = np.asarray([d.score for d in group])
        box = np.asarray([d.box for d in group]).T @ weights / weights.sum()
        keypoints = np.tensordot(weights, np.asarray([d.keypoints for d in group]), 1)
        kept.append(
            Detection(
                box=(float(box[0]), float(box[1]), float(box[2]), float(box[3])),
                keypoints=keypoints / weights.sum(),
                score=best.score,
            )
        )
    return kept


# --- the landmarks ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Roi:
    """The square, turned crop the landmarks model reads, in the frame's pixels."""

    cx: float
    cy: float
    side: float
    #: Radians, positive when the crop's x axis points down to the image's right.
    angle: float

    def affine(self, crop: int) -> tuple[float, float, float, float, float, float]:
        """Pillow's AFFINE data: a crop pixel to the frame pixel it is read from."""
        k = self.side / crop
        cos, sin = np.cos(self.angle), np.sin(self.angle)
        half = self.side / 2
        return (
            float(cos * k),
            float(-sin * k),
            float(self.cx - cos * half + sin * half),
            float(sin * k),
            float(cos * k),
            float(self.cy - sin * half - cos * half),
        )


#: MediaPipe grows the detector's box by this much each way before reading the landmarks.
ROI_SCALE = 1.5


def face_roi(detection: Detection) -> Roi:
    """The crop for one detection, as MediaPipe's face detector graph makes it.

    ``DetectionsToRects`` turns the box so the line from keypoint 0 to keypoint 1 (the eyes)
    is level, ``RectTransformation`` grows it 1.5 times, and the landmarks graph's
    aspect-keeping input makes it a square of the longer side.
    """
    left, top, width, height = detection.box
    (x0, y0), (x1, y1) = detection.keypoints[0], detection.keypoints[1]
    angle = -float(np.arctan2(-(y1 - y0), x1 - x0))
    angle = float((angle + np.pi) % (2 * np.pi) - np.pi)
    side = ROI_SCALE * max(width, height)
    return Roi(cx=left + width / 2, cy=top + height / 2, side=side, angle=angle)


def project_landmarks(points: NDArray[np.float64], roi: Roi, crop: int) -> NDArray[np.float64]:
    """Landmarks in crop pixels (x, y, z) to frame pixels. z is scaled as x."""
    a, b, c, d, e, f = roi.affine(crop)
    u, v, z = (np.asarray(points, np.float64)[:, i] for i in range(3))
    return np.stack([a * u + b * v + c, d * u + e * v + f, z * roi.side / crop], axis=1)


def landmark_box(points: NDArray[np.float64], size: tuple[int, int]) -> Box:
    """The box around the landmarks, kept inside a frame of ``size``, in its pixels."""
    width, height = size
    left, top = max(0.0, float(points[:, 0].min())), max(0.0, float(points[:, 1].min()))
    right = min(float(width), float(points[:, 0].max()))
    bottom = min(float(height), float(points[:, 1].max()))
    return left, top, max(0.0, right - left), max(0.0, bottom - top)


def blendshape_input(points: NDArray[np.float64]) -> NDArray[np.float32]:
    """The blendshapes model's input: the x and y in pixels of :data:`BLENDSHAPE_LANDMARKS`."""
    subset = np.asarray(points, np.float64)[list(BLENDSHAPE_LANDMARKS), :2]
    return np.ascontiguousarray(subset[np.newaxis], dtype=np.float32)


# --- the head's angles -----------------------------------------------------------------------


def _angles(rotation: NDArray[np.float64]) -> HeadPose:
    """The angles of a rotation of the canonical face, given in the image's frame.

    The face looks along -z (at the camera) before the rotation and along ``rotation @ (0, 0,
    -1)`` after it. Yaw and pitch are read off that direction, roll off the turned x axis.
    """
    x, y, z = rotation @ np.asarray([0.0, 0.0, -1.0])
    across = rotation @ np.asarray([1.0, 0.0, 0.0])
    return HeadPose(
        yaw=float(np.degrees(np.arctan2(x, -z))),
        pitch=float(np.degrees(np.arctan2(y, np.hypot(x, z)))),
        roll=float(np.degrees(np.arctan2(across[1], across[0]))),
    )


def head_pose(points: NDArray[np.float64]) -> HeadPose:
    """The head's angles from its 478 landmarks in image pixels (x, y and z, z scaled as x).

    A weighted orthogonal Procrustes fit of :data:`PROCRUSTES_BASIS` to the landmarks, as
    MediaPipe's geometry pipeline does, but orthographic: MediaPipe's own matrix also allows
    for the camera's perspective, which turns a face far from the centre by a few degrees.
    """
    ids = [entry[0] for entry in PROCRUSTES_BASIS]
    weights = np.asarray([entry[1] for entry in PROCRUSTES_BASIS])
    canonical = np.asarray([entry[2:] for entry in PROCRUSTES_BASIS]) @ _TO_IMAGE
    seen = np.asarray(points, np.float64)[ids]
    source = canonical - weights @ canonical / weights.sum()
    target = seen - weights @ seen / weights.sum()
    u, _, vt = np.linalg.svd((target * weights[:, None]).T @ source)
    turn = np.diag([1.0, 1.0, float(np.sign(np.linalg.det(u @ vt)))])
    return _angles(u @ turn @ vt)


# --- the three models together ---------------------------------------------------------------


class FaceLandmarker:
    """Finds the faces in one RGB preview with the three face models' open sessions.

    The sessions are the detector's, the landmarks model's and the blendshapes model's, in
    that order, and the landmarker holds them for as long as it lives.
    """

    #: The most faces one frame is searched for.
    MAX_FACES = 20
    DETECTOR_EDGE = 128
    CROP = 256
    #: MediaPipe Tasks' defaults: ``min_face_detection_confidence``,
    #: ``min_face_presence_confidence`` and the detector's ``min_suppression_threshold``.
    MIN_SCORE = 0.5
    MIN_PRESENCE = 0.5
    NMS_THRESHOLD = 0.3

    def __init__(
        self, detector: OnnxSession, landmarks: OnnxSession, blendshapes: OnnxSession
    ) -> None:
        self._sessions = (detector, landmarks, blendshapes)
        self._inputs = tuple(str(session.get_inputs()[0].name) for session in self._sessions)
        self._anchors = blazeface_anchors()

    def _run(self, index: int, tensor: NDArray[np.float32]) -> list[NDArray[np.float32]]:
        outputs = self._sessions[index].run(None, {self._inputs[index]: tensor})
        return [np.asarray(output, np.float32) for output in outputs]

    def __call__(self, image: Image.Image) -> tuple[Face, ...]:
        """Every face found in ``image``, best detection first."""
        image = image if image.mode == "RGB" else image.convert("RGB")
        letterbox = Letterbox.of(image.size, self.DETECTOR_EDGE)
        square = image.transform(
            (self.DETECTOR_EDGE, self.DETECTOR_EDGE),
            Image.Transform.AFFINE,
            letterbox.affine(),
            resample=Image.Resampling.BILINEAR,
            fillcolor=(0, 0, 0),
        )
        pixels = np.asarray(square, np.float32) / 127.5 - 1.0
        regressors, logits = self._run(0, np.ascontiguousarray(pixels[np.newaxis]))[:2]
        found = decode_detections(
            regressors[0], logits[0, :, 0], self._anchors, letterbox, min_score=self.MIN_SCORE
        )
        detections = weighted_nms(found, self.NMS_THRESHOLD)[: self.MAX_FACES]
        faces = (self._face(image, detection) for detection in detections)
        return tuple(face for face in faces if face is not None)

    def _face(self, image: Image.Image, detection: Detection) -> Face | None:
        """The face in one detection, or ``None`` when the landmarks model sees none there."""
        roi = face_roi(detection)
        crop = image.transform(
            (self.CROP, self.CROP),
            Image.Transform.AFFINE,
            roi.affine(self.CROP),
            resample=Image.Resampling.BILINEAR,
        )
        tensor = (np.asarray(crop, np.float32) / 255.0)[np.newaxis]
        landmarks, presence_logit = self._run(1, np.ascontiguousarray(tensor))[:2]
        presence = float(_sigmoid(np.asarray(presence_logit, np.float64).reshape(-1))[0])
        if presence < self.MIN_PRESENCE:
            return None
        points = project_landmarks(landmarks.reshape(-1, 3).astype(np.float64), roi, self.CROP)
        (shapes,) = self._run(2, blendshape_input(points))[:1]
        scores = shapes.reshape(-1)
        return Face(
            box=landmark_box(points, image.size),
            blink_left=float(scores[_BLINK_LEFT]),
            blink_right=float(scores[_BLINK_RIGHT]),
            head=head_pose(points),
        )
