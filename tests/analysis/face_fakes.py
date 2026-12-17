"""Fake sessions for MediaPipe's three face models: faces made to order, with no model file.

:class:`FaceModels` is given a preview's size and the faces to put in it (:class:`Posed`). Its
three sessions answer as the real detector, landmarks and blendshapes models would for those
faces: the detector's raw tensors decode to a box at each face, the landmarks are MediaPipe's
canonical face turned by the face's pitch and sized to its width, and the blendshapes carry its
blink scores. So :class:`~image_roll.analysis.faces.FaceLandmarker` runs every step of its own
on them, and only the models are fake.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.analysis.faces import (
    BLENDSHAPE_NAMES,
    LANDMARKS,
    PROCRUSTES_BASIS,
    ROI_SCALE,
    FaceLandmarker,
    Letterbox,
    blazeface_anchors,
)
from image_roll.analysis.models import OnnxSession

#: The canonical face's width, in its own centimetres, across the basis landmarks.
_CANONICAL_WIDTH = 2 * max(abs(entry[2]) for entry in PROCRUSTES_BASIS)


def turned(yaw: float, pitch: float) -> NDArray[np.float64]:
    """A rotation in the image's frame (x right, y down, z away from the camera) that turns a
    face looking at the camera ``yaw`` degrees to the image's right, then ``pitch`` down."""
    a, b = np.radians(-yaw), np.radians(pitch)
    about_y = np.asarray([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    about_x = np.asarray([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    return about_y @ about_x


def canonical_points(yaw: float = 0.0, pitch: float = 0.0) -> NDArray[np.float64]:
    """478 landmarks: the canonical face's basis points turned, in the image's frame, in
    centimetres about the face's centre. Every other landmark sits at the centre."""
    ids = [entry[0] for entry in PROCRUSTES_BASIS]
    # The canonical face is y up and z towards the viewer; the image's frame is y down, z away.
    face = np.asarray([entry[2:] for entry in PROCRUSTES_BASIS], np.float64) * (1.0, -1.0, -1.0)
    points = np.zeros((LANDMARKS, 3))
    points[ids] = face @ turned(yaw, pitch).T
    return points


@dataclass(frozen=True, slots=True)
class Posed:
    """One face to put in a fake preview."""

    #: Its centre, in the preview's pixels.
    centre: tuple[float, float]
    #: Its width across the landmarks, in the preview's pixels.
    width: float
    #: Degrees, positive when the head tips down.
    pitch: float = 0.0
    #: The left eye's and the right eye's blink scores.
    blink: tuple[float, float] = (0.05, 0.05)
    #: The detector's score. Faces are measured from the best score down.
    score: float = 0.9
    #: The landmarks model's confidence that a face is there.
    presence: float = 0.99


def _logit(probability: float) -> float:
    return float(np.log(probability / (1.0 - probability)))


class _Session:
    def __init__(self, answer: Any) -> None:
        self._answer = answer
        #: The tensor of each run, in order.
        self.inputs: list[NDArray[Any]] = []

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        (tensor,) = input_feed.values()
        self.inputs.append(np.asarray(tensor))
        result: list[Any] = self._answer()
        return result

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input", shape=None, type="tensor(float)")]

    def get_outputs(self) -> list[Any]:
        return []


class FaceModels:
    """The three face models' sessions for one preview of ``size`` holding ``faces``."""

    def __init__(self, size: tuple[int, int], faces: Sequence[Posed] = ()) -> None:
        self.size = size
        self.faces = tuple(faces)
        # The landmarks and blendshapes models see the faces from the best score down.
        self._queue: list[Posed] = []
        self._current: Posed | None = None
        self.detector = _Session(self._detect)
        self.landmarks = _Session(self._landmark)
        self.blendshapes = _Session(self._shapes)

    @property
    def sessions(self) -> tuple[OnnxSession, OnnxSession, OnnxSession]:
        return self.detector, self.landmarks, self.blendshapes

    def landmarker(self) -> FaceLandmarker:
        return FaceLandmarker(*self.sessions)

    def _detect(self) -> list[NDArray[np.float32]]:
        edge = FaceLandmarker.DETECTOR_EDGE
        letterbox = Letterbox.of(self.size, edge)
        anchors = blazeface_anchors()
        regressors = np.zeros((1, len(anchors), 16), np.float32)
        logits = np.full((1, len(anchors), 1), -20.0, np.float32)
        used: set[int] = set()
        for face in self.faces:
            centre = np.asarray(face.centre) * letterbox.scale + (letterbox.pad_x, letterbox.pad_y)
            near = np.argsort(np.linalg.norm(anchors * edge - centre, axis=1))
            index = int(next(i for i in near if int(i) not in used))
            used.add(index)
            offset = centre - anchors[index] * edge
            size = face.width * letterbox.scale
            # The eyes level, either side of the centre; the other keypoints at it.
            keypoints = np.tile(offset, (6, 1))
            keypoints[0] += (-0.2 * size, -0.1 * size)
            keypoints[1] += (0.2 * size, -0.1 * size)
            regressors[0, index] = (*offset, size, size, *keypoints.reshape(-1))
            logits[0, index, 0] = _logit(face.score)
        self._queue = sorted(self.faces, key=lambda face: -face.score)
        return [regressors, logits]

    def _landmark(self) -> list[NDArray[np.float32]]:
        face = self._current = self._queue.pop(0)
        crop = FaceLandmarker.CROP
        # The crop is the detection box, as wide as the face, grown by ROI_SCALE.
        pixels_per_crop_pixel = ROI_SCALE * face.width / crop
        scale = face.width / pixels_per_crop_pixel / _CANONICAL_WIDTH
        points = canonical_points(pitch=face.pitch) * scale + (crop / 2, crop / 2, 0.0)
        presence = np.asarray([[_logit(face.presence)]], np.float32)
        return [points.reshape(1, -1).astype(np.float32), presence]

    def _shapes(self) -> list[NDArray[np.float32]]:
        assert self._current is not None
        shapes = np.zeros((1, len(BLENDSHAPE_NAMES)), np.float32)
        shapes[0, BLENDSHAPE_NAMES.index("eyeBlinkLeft")] = self._current.blink[0]
        shapes[0, BLENDSHAPE_NAMES.index("eyeBlinkRight")] = self._current.blink[1]
        return [shapes]
