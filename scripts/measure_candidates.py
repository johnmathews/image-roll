"""Candidate models for Phase 1's and Phase 2's signals, one class each behind one protocol.

A tool for measuring, not part of the package. ``scripts/measure_models.py`` runs one candidate
per process over a roll's proxies. The picked candidates are lifted into ``image_roll.analysis``
afterwards. Each class loads its model in ``load``, turns a decoded 2048 px preview into model
input in ``prepare`` and runs the model in ``infer``, so the harness can time the two apart.
The runtimes (ONNX Runtime, MediaPipe) are imported inside ``load``; every ONNX Runtime session
is opened by :func:`onnx_session`, which turns the runtime's telemetry off first.

Every downloaded model file is pinned by URL and SHA-256 in :data:`MODEL_FILES`, with its size
and its licence as its model card states it. Licences do not filter Phase 2's candidates (John's
call D19 on #81), but each is recorded.

Phase 2 (#81) adds three kinds:

1. ``detection``: objects as :class:`Box` es in the preview's pixels with a COCO class and a
   score. D-FINE N and S and RT-DETRv2 S come from onnx-community's exports
   (:class:`DetrDetector`); Ultralytics YOLO11 comes from W12's conversions.
2. ``depth``: a map of how near each point is, larger nearer. Depth Anything V2 Small, Base and
   Large (:class:`DepthAnything`) and MiDaS v2.1 small (:class:`MidasSmall`).
3. ``aesthetic``: one score, higher better, from W12's conversions.

W12's converted files are not downloaded: they sit in the cache's ``converted/`` folder with a
``manifest.json`` (the plan's §6 contract), which :func:`read_converted` reads and checks, and
:func:`resolve` turns into candidates beside :data:`CANDIDATES`.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, Literal, Protocol, TypeGuard

import numpy as np
from numpy.typing import NDArray
from PIL import Image

type Kind = Literal["faces", "saliency", "embedding", "detection", "depth", "aesthetic"]


@dataclass(frozen=True, slots=True)
class ModelFile:
    """One pinned file: where it comes from, what it must hash to, and its licence."""

    #: The file's name in the cache folder.
    name: str
    url: str
    sha256: str
    size: int
    licence: str


_HF_BIREFNET = (
    "https://huggingface.co/onnx-community/BiRefNet_lite-ONNX/resolve/"
    "de15b22ba131738a16dff04aab8bdf8dc32e3ac1/"
)
_HF_DINOV2 = (
    "https://huggingface.co/onnx-community/dinov2-small-ONNX/resolve/"
    "08c606e3123472a388efa59181b677d428f69bbd/"
)
_HF_SIGLIP2 = (
    "https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/resolve/"
    "dedd1e35000301332db9d8d769b3c0f9d5af72ad/"
)
_HF_CLIP = (
    "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/"
    "6b7c523703ae26e39be4b03774966f8571c7f523/"
)
_HF_DFINE_N = (
    "https://huggingface.co/onnx-community/dfine_n_coco-ONNX/resolve/"
    "380d2839c327efaf65dd0fe0c2c10ab7fadd5473/"
)
_HF_DFINE_S = (
    "https://huggingface.co/onnx-community/dfine_s_coco-ONNX/resolve/"
    "a3cf03147a9b86c78475139115c8ac142577352d/"
)
_HF_RTDETR = (
    "https://huggingface.co/onnx-community/rtdetr_v2_r18vd-ONNX/resolve/"
    "936f90b6a476c6da4dfe053fc521af55285976ba/"
)
_HF_DA_SMALL = (
    "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/"
    "4472b7362082ad9968fee890ca0f1e5aca36b93d/"
)
_HF_DA_BASE = (
    "https://huggingface.co/onnx-community/depth-anything-v2-base/resolve/"
    "dd4557d492cd7b563738ac8d9ccff9094620983c/"
)
_HF_DA_LARGE = (
    "https://huggingface.co/onnx-community/depth-anything-v2-large/resolve/"
    "1fa1591c7b080e98da9655827c3a33a3972a4a83/"
)
_DFINE_LICENCE = (
    "Apache-2.0 (ustc-community/dfine-{size}-coco's card and D-FINE's repository; the "
    "onnx-community export's card states none of its own)"
)
_RTDETR_LICENCE = "Apache-2.0 (onnx-community/rtdetr_v2_r18vd-ONNX and PekingU/rtdetr_v2_r18vd)"
_DA_SMALL_LICENCE = (
    "Apache-2.0 (onnx-community/depth-anything-v2-small and depth-anything/Depth-Anything-V2-Small)"
)
_DA_NC_LICENCE = (
    "CC-BY-NC-4.0, non-commercial (onnx-community/depth-anything-v2-{size} and "
    "depth-anything/Depth-Anything-V2-{Size}); measured under D19"
)
#: The three detectors' preprocessor configs are the same file: squash to 640, scale to 0..1.
_DETR_CONFIG_SHA = "cd38cd59999e7a95d68e487fbe5132df3d4e5c32a0836add57e6126ba0c4eaf1"
#: Depth Anything V2's three sizes share one preprocessor config.
_DPT_CONFIG_SHA = "03576db3c13dd0471fdf5f5e1428befcb95de063fe699879150b293dc9e0a2c6"
_REMBG = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
_U2NET_LICENCE = (
    "Apache-2.0 (U-2-Net repository, xuebinqin/U-2-Net; the weights state no licence of "
    "their own). The ONNX export is rembg's release asset; rembg is MIT."
)

# MediaPipe Face Landmarker's three models (in face_landmarker.task) converted to ONNX by
# others. QtMeshEditor's repository card says "other: per model"; its mocap/NOTICE.txt and
# the dedicated repositories of its detector and landmarks model say Apache-2.0.
_QTMESH = (
    "https://huggingface.co/fernandotonon/QtMeshEditor-models/resolve/"
    "7cd04bae7aa3121f44f98b0fc710f483e3457aa9/mocap/face/"
)
_QTMESH_LICENCE = (
    "Apache-2.0 (Google MediaPipe Face Landmarker; ONNX conversion by QtMeshEditor, whose "
    "mocap/NOTICE.txt states Apache-2.0; the repository's card says 'other: per model')"
)
_T9749 = (
    "https://huggingface.co/t9749/mediapipe-face-landmarker-onnx/resolve/"
    "5c3cc92b90fee044d05504404ed52983b3fd8eab/"
)
_T9749_LICENCE = (
    "Apache-2.0 (Google MediaPipe Face Landmarker; tf2onnx conversion, the card of "
    "t9749/mediapipe-face-landmarker-onnx states Apache-2.0)"
)

#: Every file a candidate needs, by its name in the cache. Hugging Face URLs name a commit.
MODEL_FILES: dict[str, ModelFile] = {
    entry.name: entry
    for entry in (
        ModelFile(
            "face_landmarker.task",
            "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/"
            "float16/1/face_landmarker.task",
            "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
            3758596,
            "Apache-2.0 (MediaPipe Face Landmarker model card)",
        ),
        ModelFile(
            "mp_face_detector.qtmesh.onnx",
            _QTMESH + "face_detector.onnx",
            "02a04d5d37c3558dc4d5274f7f8f0f0f01ac94e46c5ffb2cee82395d47e23181",
            418437,
            _QTMESH_LICENCE,
        ),
        ModelFile(
            "mp_face_landmarks.qtmesh.onnx",
            _QTMESH + "face_landmarks.onnx",
            "d16e5a55e6a480284d468ee32469692464049518c311662ab3956681de31e3e9",
            4920979,
            _QTMESH_LICENCE,
        ),
        ModelFile(
            "mp_face_blendshapes.qtmesh.onnx",
            _QTMESH + "face_blendshapes.onnx",
            "37cf54d3ccf671f8936427437a1a0b627799e16f20439de3cc35aa189ad40c66",
            1094706,
            _QTMESH_LICENCE,
        ),
        ModelFile(
            "mp_face_detector.t9749.onnx",
            _T9749 + "face_detector.onnx",
            "c0a93c2f5bbe0fafeb24c0ae3443f9f941f0e3e9019e0ac69453a2e638cb3242",
            418475,
            _T9749_LICENCE,
        ),
        ModelFile(
            "mp_face_landmarks.t9749.onnx",
            _T9749 + "face_landmarks_detector.onnx",
            "3cdfb2d9d9b3cfea1420e399e4a580b020083f91440ca68d3682bd0f2626a2e3",
            4921016,
            _T9749_LICENCE,
        ),
        ModelFile(
            "mp_face_blendshapes.t9749.onnx",
            _T9749 + "face_blendshapes.onnx",
            "3f2e7be8748d33766f8078f7165ab1da72aad0c90956ad56b0046eca96134715",
            1883829,
            _T9749_LICENCE,
        ),
        ModelFile(
            "u2netp.onnx",
            _REMBG + "u2netp.onnx",
            "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8",
            4574861,
            _U2NET_LICENCE,
        ),
        ModelFile(
            "u2net.onnx",
            _REMBG + "u2net.onnx",
            "8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491",
            175997641,
            _U2NET_LICENCE,
        ),
        ModelFile(
            "birefnet_lite.onnx",
            _HF_BIREFNET + "onnx/model.onnx",
            "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333",
            224005088,
            "MIT (onnx-community/BiRefNet_lite-ONNX and ZhengPeng7/BiRefNet_lite)",
        ),
        ModelFile(
            "birefnet_lite.preprocessor_config.json",
            _HF_BIREFNET + "preprocessor_config.json",
            "447d9ccb2c4129ab0ca045fc293e7d79dbc45e293ac1e94818d865db77f65a54",
            391,
            "MIT (onnx-community/BiRefNet_lite-ONNX)",
        ),
        ModelFile(
            "dinov2_small.onnx",
            _HF_DINOV2 + "onnx/model.onnx",
            "6266c3cd72db6953cecdcbfeab9422a9f783d96f1a4e296ba70ffbac43b54a18",
            88513997,
            "Apache-2.0 (facebook/dinov2-small; the ONNX export states none of its own)",
        ),
        ModelFile(
            "dinov2_small.preprocessor_config.json",
            _HF_DINOV2 + "preprocessor_config.json",
            "14e780d86fa1861f8751f868d7f45425b5feb55c38ca26f152ca5097ab30f828",
            436,
            "Apache-2.0 (facebook/dinov2-small)",
        ),
        ModelFile(
            "siglip2_base_vision.onnx",
            _HF_SIGLIP2 + "onnx/vision_model.onnx",
            "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad",
            371807752,
            "Apache-2.0 (onnx-community/siglip2-base-patch16-224-ONNX, google/siglip2-base)",
        ),
        ModelFile(
            "siglip2_base.preprocessor_config.json",
            _HF_SIGLIP2 + "preprocessor_config.json",
            "9b36b57ebaf20f09bf4c22100ccc21877ea6bfe5aead0c00c59f8af8ccefacfc",
            394,
            "Apache-2.0 (onnx-community/siglip2-base-patch16-224-ONNX)",
        ),
        ModelFile(
            "clip_b32_vision.onnx",
            _HF_CLIP + "onnx/vision_model.onnx",
            "fd6e1402a588279d1723c7534d4bcba5bc0b14b47dfab0e46f8c47b8270d7d40",
            351685709,
            "MIT (Xenova/clip-vit-base-patch32's tag and OpenAI's CLIP repository; "
            "openai/clip-vit-base-patch32's own card states none)",
        ),
        ModelFile(
            "clip_b32.preprocessor_config.json",
            _HF_CLIP + "preprocessor_config.json",
            "6f638fb9401a6d6296feff533ee7efe657b787c49f954f82f5906b36ef2a1b1f",
            520,
            "MIT (Xenova/clip-vit-base-patch32)",
        ),
        # Phase 2: detectors.
        ModelFile(
            "dfine_n.onnx",
            _HF_DFINE_N + "onnx/model.onnx",
            "0f684f409618ee8a822410e754a29caa817d1aa16283ce89cad936d0a48e2f35",
            15258358,
            _DFINE_LICENCE.format(size="nano"),
        ),
        ModelFile(
            "dfine_n.preprocessor_config.json",
            _HF_DFINE_N + "preprocessor_config.json",
            _DETR_CONFIG_SHA,
            444,
            _DFINE_LICENCE.format(size="nano"),
        ),
        ModelFile(
            "dfine_s.onnx",
            _HF_DFINE_S + "onnx/model.onnx",
            "cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238",
            41535197,
            _DFINE_LICENCE.format(size="small"),
        ),
        ModelFile(
            "dfine_s.preprocessor_config.json",
            _HF_DFINE_S + "preprocessor_config.json",
            _DETR_CONFIG_SHA,
            444,
            _DFINE_LICENCE.format(size="small"),
        ),
        ModelFile(
            "rtdetr_v2_s.onnx",
            _HF_RTDETR + "onnx/model.onnx",
            "583a236ac21c95a7fd94f284fc21485e42355bfef82c27011ba78fbc09ee87e2",
            81057510,
            _RTDETR_LICENCE,
        ),
        ModelFile(
            "rtdetr_v2_s.preprocessor_config.json",
            _HF_RTDETR + "preprocessor_config.json",
            _DETR_CONFIG_SHA,
            444,
            _RTDETR_LICENCE,
        ),
        # Phase 2: depth.
        ModelFile(
            "depth_anything_v2_small.onnx",
            _HF_DA_SMALL + "onnx/model.onnx",
            "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c",
            99060839,
            _DA_SMALL_LICENCE,
        ),
        ModelFile(
            "depth_anything_v2_small_int8.onnx",
            _HF_DA_SMALL + "onnx/model_int8.onnx",
            "01aa7a23de3f4a0ee1a2bb9997e6918104c85a9f95dea46d27b9b3fb0c6b9001",
            27258801,
            _DA_SMALL_LICENCE,
        ),
        ModelFile(
            "depth_anything_v2_small.preprocessor_config.json",
            _HF_DA_SMALL + "preprocessor_config.json",
            _DPT_CONFIG_SHA,
            461,
            _DA_SMALL_LICENCE,
        ),
        ModelFile(
            "depth_anything_v2_base.onnx",
            _HF_DA_BASE + "onnx/model.onnx",
            "dab40f67d5ead5e0ed52acfae41a717a708b02bc57f6cb761c5de828f26a7289",
            388917010,
            _DA_NC_LICENCE.format(size="base", Size="Base"),
        ),
        ModelFile(
            "depth_anything_v2_base.preprocessor_config.json",
            _HF_DA_BASE + "preprocessor_config.json",
            _DPT_CONFIG_SHA,
            461,
            _DA_NC_LICENCE.format(size="base", Size="Base"),
        ),
        ModelFile(
            "depth_anything_v2_large.onnx",
            _HF_DA_LARGE + "onnx/model.onnx",
            "a93aa89b5e92e30e0afbe0f7c3ec692b35cfca791ae9004a190fb0ca2010e905",
            1336922232,
            _DA_NC_LICENCE.format(size="large", Size="Large"),
        ),
        ModelFile(
            "depth_anything_v2_large.preprocessor_config.json",
            _HF_DA_LARGE + "preprocessor_config.json",
            _DPT_CONFIG_SHA,
            461,
            _DA_NC_LICENCE.format(size="large", Size="Large"),
        ),
        ModelFile(
            "midas_v21_small.onnx",
            # A release asset: the tag is the pin a GitHub release gives, the SHA-256 the check.
            "https://github.com/isl-org/MiDaS/releases/download/v2_1/model-small.onnx",
            "2d8c6cb8f415229daf1eb041024208e2608c9f98e17c81cc7c6ecb449c56fd58",
            66764249,
            "MIT (isl-org/MiDaS repository; the v2_1 release's official ONNX export)",
        ),
    )
}

#: The 80 COCO classes in the order the detectors number them (the onnx-community exports'
#: ``config.json`` ``id2label``; Ultralytics uses the same order).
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


# --- what a candidate gives back -------------------------------------------------------------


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
    """One face: its box as fractions of the image, and how shut each eye is (0 to 1)."""

    #: Left, top, width and height, each a fraction of the image's width or height.
    box: tuple[float, float, float, float]
    blink_left: float
    blink_right: float
    #: The eyes' gaze blendshapes (:data:`GAZE_SHAPES`), 0 to 1, where the model gives them.
    gaze: dict[str, float] = field(default_factory=dict)
    #: The head's angles from the landmarks (:func:`head_pose_from_landmarks`), if any.
    head: HeadPose | None = None
    #: Anything else worth keeping, such as the angles from MediaPipe's own matrix.
    extra: dict[str, float] = field(default_factory=dict)

    @property
    def blink(self) -> float:
        return max(self.blink_left, self.blink_right)


@dataclass(frozen=True, slots=True)
class Box:
    """One object a detector found: its corners in the preview's pixels, score and class."""

    left: float
    top: float
    right: float
    bottom: float
    score: float
    #: The COCO class's index, 0 to 79 (:data:`COCO_NAMES`).
    label: int

    @property
    def name(self) -> str:
        return COCO_NAMES[self.label] if 0 <= self.label < len(COCO_NAMES) else str(self.label)

    @property
    def area(self) -> float:
        return max(0.0, self.right - self.left) * max(0.0, self.bottom - self.top)


@dataclass(frozen=True, slots=True)
class Output:
    """What one candidate says about one image. Only the field of its kind is set."""

    faces: tuple[Face, ...] | None = None
    #: The subject's mask at the model's resolution, from 0 (background) to 1 (subject).
    mask: NDArray[np.float32] | None = None
    #: The image's embedding, L2-normalised.
    vector: NDArray[np.float32] | None = None
    #: Every object found at or over the candidate's floor, best first. ``extra["threshold"]``
    #: is the score a box needs to count.
    boxes: tuple[Box, ...] | None = None
    #: How near each point of the frame is, at the model's resolution: relative, larger nearer.
    depth: NDArray[np.float32] | None = None
    #: An aesthetic score, higher better, on the model's own scale.
    score: float | None = None
    #: Anything else worth keeping, such as the raw output's range before normalising.
    extra: dict[str, float] = field(default_factory=dict)


class Candidate(Protocol):
    """One model, run over one roll's previews in one process."""

    name: str
    kind: Kind
    #: The keys of :data:`MODEL_FILES` it needs.
    files: tuple[str, ...]
    #: How ``--threads`` reaches the runtime, in plain words, for the summary.
    threads_note: str

    def load(self, cache: Path, threads: int) -> None:
        """Load the model from the cache folder, using ``threads`` CPU threads."""

    def prepare(self, image: Image.Image) -> Any:
        """The model's input made from a decoded RGB preview."""

    def infer(self, prepared: Any) -> Output:
        """Run the model on what :meth:`prepare` made."""

    def close(self) -> None:
        """Release the model."""


# --- ONNX Runtime ----------------------------------------------------------------------------

_ORT_THREADS = (
    "ONNX Runtime intra_op_num_threads = --threads, inter_op_num_threads = 1, sequential "
    "execution, spinning off"
)


def onnx_session(path: Path, threads: int) -> Any:
    """An ONNX Runtime session on the CPU with ``threads`` threads, spinning off.

    ONNX Runtime 1.32 sends usage telemetry to Microsoft by default (seen on macOS). The
    environment variable is read when the library loads, so it is set before the import, and
    the runtime call covers a library another module imported first.
    """
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
    import onnxruntime as ort

    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    options.add_session_config_entry("session.inter_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


#: Pillow's resampling filter for each number a ``preprocessor_config.json`` uses.
_RESAMPLE: dict[int, Image.Resampling] = {
    0: Image.Resampling.NEAREST,
    1: Image.Resampling.LANCZOS,
    2: Image.Resampling.BILINEAR,
    3: Image.Resampling.BICUBIC,
}


@dataclass(frozen=True, slots=True)
class Preprocessing:
    """The part of a Hugging Face image processor's config these exports use."""

    #: ``(width, height)`` to resize to exactly, or ``None``.
    size: tuple[int, int] | None
    #: Resize so the shorter edge is this long, keeping the aspect ratio, or ``None``.
    shortest_edge: int | None
    #: ``(width, height)`` of a centre crop after the resize, or ``None``.
    crop: tuple[int, int] | None
    resample: Image.Resampling
    rescale: float | None
    mean: tuple[float, float, float] | None
    std: tuple[float, float, float] | None

    @classmethod
    def from_config(cls, path: Path, *, size: tuple[int, int] | None = None) -> Preprocessing:
        """Read ``preprocessor_config.json``. ``size`` overrides an exact resize."""
        config = json.loads(path.read_text())
        exact: tuple[int, int] | None = None
        shortest: int | None = None
        if config.get("do_resize", False):
            wanted = config["size"]
            if "shortest_edge" in wanted:
                shortest = int(wanted["shortest_edge"])
            else:
                exact = (int(wanted["width"]), int(wanted["height"]))
        if size is not None:
            exact, shortest = size, None
        crop = None
        if config.get("do_center_crop", False):
            crop = (int(config["crop_size"]["width"]), int(config["crop_size"]["height"]))
        normalise = bool(config.get("do_normalize", False))
        return cls(
            size=exact,
            shortest_edge=shortest,
            crop=crop,
            resample=_RESAMPLE[int(config.get("resample", 2))],
            rescale=float(config["rescale_factor"]) if config.get("do_rescale", False) else None,
            mean=_triple(config["image_mean"]) if normalise else None,
            std=_triple(config["image_std"]) if normalise else None,
        )

    def __call__(self, image: Image.Image) -> NDArray[np.float32]:
        """A batch of one image, channels first, as float32."""
        image = image.convert("RGB")
        if self.size is not None:
            image = image.resize(self.size, self.resample)
        elif self.shortest_edge is not None:
            short, long = sorted(image.size)
            scaled = (self.shortest_edge, int(self.shortest_edge * long / short))
            width, height = scaled if image.width <= image.height else scaled[::-1]
            image = image.resize((width, height), self.resample)
        if self.crop is not None:
            width, height = self.crop
            left = (image.width - width) // 2
            top = (image.height - height) // 2
            image = image.crop((left, top, left + width, top + height))
        pixels: NDArray[np.float32] = np.asarray(image, dtype=np.float32)
        if self.rescale is not None:
            pixels = np.multiply(pixels, self.rescale, dtype=np.float32)
        if self.mean is not None and self.std is not None:
            mean = np.asarray(self.mean, dtype=np.float32)
            std = np.asarray(self.std, dtype=np.float32)
            pixels = np.divide(pixels - mean, std, dtype=np.float32)
        return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


def _triple(values: list[float]) -> tuple[float, float, float]:
    first, second, third = (float(value) for value in values)
    return first, second, third


class _OnnxCandidate:
    """What every ONNX Runtime candidate shares: one session, one image input."""

    name: str
    kind: Kind
    files: tuple[str, ...]
    threads_note: str = _ORT_THREADS

    def __init__(self) -> None:
        self._session: Any = None
        self._input = ""

    def _open(self, path: Path, threads: int) -> None:
        self._session = onnx_session(path, threads)
        self._input = str(self._session.get_inputs()[0].name)

    def _run(self, prepared: NDArray[np.float32], output: str | None = None) -> NDArray[Any]:
        names = None if output is None else [output]
        result = self._session.run(names, {self._input: prepared})
        return np.asarray(result[0])

    def close(self) -> None:
        self._session = None


# --- saliency --------------------------------------------------------------------------------


class U2Net(_OnnxCandidate):
    """U²-Net or U²-Net-P from rembg's releases, at 320 by 320, with rembg's own steps."""

    kind: Kind = "saliency"
    EDGE = 320
    MEAN = np.asarray((0.485, 0.456, 0.406), np.float32)
    STD = np.asarray((0.229, 0.224, 0.225), np.float32)

    def __init__(self, name: str, file: str) -> None:
        super().__init__()
        self.name = name
        self.files = (file,)

    def load(self, cache: Path, threads: int) -> None:
        self._open(cache / self.files[0], threads)

    def prepare(self, image: Image.Image) -> NDArray[np.float32]:
        # rembg: resize with LANCZOS, divide by the image's maximum, then normalise.
        small = image.convert("RGB").resize((self.EDGE, self.EDGE), Image.Resampling.LANCZOS)
        pixels = np.asarray(small, dtype=np.float32)
        pixels = pixels / max(float(pixels.max()), 1e-6)
        pixels = (pixels - self.MEAN) / self.STD
        return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)

    def infer(self, prepared: Any) -> Output:
        raw = self._run(prepared)[0, 0].astype(np.float32)
        low, high = float(raw.min()), float(raw.max())
        # rembg stretches the output to 0..1. The raw range says whether anything stood out.
        mask = (raw - low) / max(high - low, 1e-6)
        return Output(mask=mask.astype(np.float32), extra={"raw_min": low, "raw_max": high})


class BiRefNetLite(_OnnxCandidate):
    """BiRefNet_lite from onnx-community, at the size given. Its output is logits."""

    kind: Kind = "saliency"
    files: tuple[str, ...] = ("birefnet_lite.onnx", "birefnet_lite.preprocessor_config.json")

    def __init__(self, edge: int) -> None:
        super().__init__()
        self.name = f"birefnet-lite-{edge}"
        self.edge = edge
        self._prepare: Preprocessing | None = None

    def load(self, cache: Path, threads: int) -> None:
        self._prepare = Preprocessing.from_config(
            cache / self.files[1], size=(self.edge, self.edge)
        )
        self._open(cache / self.files[0], threads)

    def prepare(self, image: Image.Image) -> NDArray[np.float32]:
        assert self._prepare is not None, "load the model first"
        return self._prepare(image)

    def infer(self, prepared: Any) -> Output:
        logits = self._run(prepared)[0, 0].astype(np.float32)
        mask = 1.0 / (1.0 + np.exp(-logits))
        return Output(
            mask=mask.astype(np.float32),
            extra={"raw_min": float(mask.min()), "raw_max": float(mask.max())},
        )


# --- embeddings ------------------------------------------------------------------------------


class Embedder(_OnnxCandidate):
    """A vision encoder from a Transformers.js export, preprocessed as its config says.

    The vector is the export's projected embedding (CLIP), else its pooled output (SigLIP 2),
    else the class token of its last hidden state. DINOv2's export has only the last; in
    Transformers its pooled output is that same token, after the final layer norm.
    """

    kind: Kind = "embedding"
    #: The output to read, in order of preference.
    OUTPUTS = ("image_embeds", "pooler_output", "last_hidden_state")

    def __init__(self, name: str, model: str, config: str) -> None:
        super().__init__()
        self.name = name
        self.files = (model, config)
        self._prepare: Preprocessing | None = None
        self._output = ""

    def load(self, cache: Path, threads: int) -> None:
        self._prepare = Preprocessing.from_config(cache / self.files[1])
        self._open(cache / self.files[0], threads)
        names = [str(output.name) for output in self._session.get_outputs()]
        self._output = next(name for name in self.OUTPUTS if name in names)

    def prepare(self, image: Image.Image) -> NDArray[np.float32]:
        assert self._prepare is not None, "load the model first"
        return self._prepare(image)

    def infer(self, prepared: Any) -> Output:
        result = self._run(prepared, self._output)
        if self._output == "last_hidden_state":
            result = result[:, 0]
        vector = result.reshape(-1).astype(np.float32)
        norm = float(np.linalg.norm(vector))
        return Output(vector=vector / max(norm, 1e-12), extra={"norm": norm})


# --- faces -----------------------------------------------------------------------------------

#: The eyes' gaze blendshapes kept beside the two blink scores.
GAZE_SHAPES: tuple[str, ...] = (
    "eyeLookDownLeft",
    "eyeLookDownRight",
    "eyeLookUpLeft",
    "eyeLookUpRight",
    "eyeLookInLeft",
    "eyeLookInRight",
    "eyeLookOutLeft",
    "eyeLookOutRight",
)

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

#: MediaPipe's Procrustes basis for the face's pose: landmark, weight, and the landmark's
#: place on the canonical face (x right, y up, z towards the viewer, in centimetres). From
#: ``mediapipe/modules/face_geometry/data/`` (``geometry_pipeline_metadata_landmarks.pbtxt``
#: and ``canonical_face_model.obj``, v0.10.21, Apache-2.0).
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


def head_pose_from_landmarks(points: NDArray[np.float64]) -> HeadPose:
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


def head_pose_from_matrix(matrix: NDArray[np.float64]) -> HeadPose:
    """The head's angles from MediaPipe's facial transformation matrix (camera frame: y up)."""
    rotation = np.asarray(matrix, np.float64)[:3, :3]
    rotation = rotation / np.cbrt(np.linalg.det(rotation))
    return _angles(_TO_IMAGE @ rotation @ _TO_IMAGE)


def face_from_mediapipe(
    landmarks: Sequence[Any],
    shapes: Sequence[Any],
    matrix: NDArray[np.float64] | None,
    size: tuple[int, int],
) -> Face:
    """A :class:`Face` from one face of MediaPipe Tasks' result on an image of ``size``."""
    width, height = size
    pixels = np.asarray(
        [(float(p.x) * width, float(p.y) * height, float(p.z) * width) for p in landmarks]
    )
    scores = {str(shape.category_name): float(shape.score) for shape in shapes}
    extra: dict[str, float] = {}
    if matrix is not None:
        pose = head_pose_from_matrix(np.asarray(matrix, np.float64))
        extra = {"matrix_yaw": pose.yaw, "matrix_pitch": pose.pitch, "matrix_roll": pose.roll}
    return Face(
        box=_landmark_box(pixels, size),
        blink_left=scores.get("eyeBlinkLeft", 0.0),
        blink_right=scores.get("eyeBlinkRight", 0.0),
        gaze={name: scores.get(name, 0.0) for name in GAZE_SHAPES},
        head=head_pose_from_landmarks(pixels),
        extra=extra,
    )


def _landmark_box(
    pixels: NDArray[np.float64], size: tuple[int, int]
) -> tuple[float, float, float, float]:
    width, height = size
    left, top = max(0.0, pixels[:, 0].min() / width), max(0.0, pixels[:, 1].min() / height)
    right = min(1.0, pixels[:, 0].max() / width)
    bottom = min(1.0, pixels[:, 1].max() / height)
    return float(left), float(top), float(right - left), float(bottom - top)


class MediaPipeFaces:
    """MediaPipe Tasks' FaceLandmarker with blendshapes and the facial transformation matrix:
    a box, two blink scores, the gaze blendshapes and the head's angles per face."""

    name: str = "mediapipe-tasks"
    kind: Kind = "faces"
    files: tuple[str, ...] = ("face_landmarker.task",)
    threads_note: str = (
        "MediaPipe BaseOptions.cpu_num_threads = --threads (its docstring says some tasks "
        "ignore it)"
    )
    #: The most faces one frame is searched for.
    MAX_FACES = 20

    def __init__(self) -> None:
        self._landmarker: Any = None
        self._image: Callable[[NDArray[np.uint8]], Any] | None = None

    def load(self, cache: Path, threads: int) -> None:
        import mediapipe
        from mediapipe.tasks.python.core.base_options import BaseOptions
        from mediapipe.tasks.python.vision import face_landmarker

        options = face_landmarker.FaceLandmarkerOptions(
            base_options=BaseOptions(
                model_asset_path=str(cache / self.files[0]), cpu_num_threads=threads
            ),
            num_faces=self.MAX_FACES,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self._landmarker = face_landmarker.FaceLandmarker.create_from_options(options)

        def to_image(pixels: NDArray[np.uint8]) -> Any:
            return mediapipe.Image(image_format=mediapipe.ImageFormat.SRGB, data=pixels)

        self._image = to_image

    def prepare(self, image: Image.Image) -> Any:
        assert self._image is not None, "load the model first"
        return self._image(np.ascontiguousarray(np.asarray(image.convert("RGB"), np.uint8)))

    def infer(self, prepared: Any) -> Output:
        result = self._landmarker.detect(prepared)
        size = (int(prepared.width), int(prepared.height))
        matrices = list(result.facial_transformation_matrixes or ())
        faces = tuple(
            face_from_mediapipe(
                landmarks, shapes, matrices[index] if index < len(matrices) else None, size
            )
            for index, (landmarks, shapes) in enumerate(
                zip(result.face_landmarks, result.face_blendshapes or (), strict=False)
            )
        )
        return Output(faces=faces)

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


# --- faces: the same three models under ONNX Runtime -----------------------------------------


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

    #: Left, top, width and height.
    box: tuple[float, float, float, float]
    #: Six (x, y) keypoints: the eye on the image's left, the other eye, nose, mouth, ears.
    keypoints: NDArray[np.float64]
    score: float


def decode_detections(
    regressors: NDArray[np.float32],
    logits: NDArray[np.float32],
    anchors: NDArray[np.float64],
    letterbox: Letterbox,
    *,
    min_score: float,
) -> list[Detection]:
    """BlazeFace's raw output as detections, as MediaPipe's ``TensorsToDetections`` reads it.

    Scores are the sigmoid of the logits clipped to ±100. Each box is its centre's offset from
    its anchor and its size, in input pixels (x first), and each keypoint an offset likewise.
    """
    scores = 1.0 / (1.0 + np.exp(-np.clip(logits.astype(np.float64), -100.0, 100.0)))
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


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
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


def blendshape_input(points: NDArray[np.float64]) -> NDArray[np.float32]:
    """The blendshapes model's input: the x and y in pixels of :data:`BLENDSHAPE_LANDMARKS`."""
    subset = np.asarray(points, np.float64)[list(BLENDSHAPE_LANDMARKS), :2]
    return np.ascontiguousarray(subset[np.newaxis], dtype=np.float32)


@dataclass(frozen=True, slots=True)
class FaceInput:
    """What :meth:`OnnxFaceLandmarker.prepare` makes: the frame and the detector's input."""

    image: Image.Image
    letterbox: Letterbox
    tensor: NDArray[np.float32]


class OnnxFaceLandmarker:
    """MediaPipe Face Landmarker's three models under ONNX Runtime, wired as its graph is.

    The short-range detector reads the whole frame letterboxed to 128 px, as MediaPipe Tasks
    does in image mode; each face's turned crop goes to the landmarks model at 256 px, and
    146 of its 478 landmarks to the blendshapes model. No tracking: one pass per frame.
    """

    kind: Kind = "faces"
    threads_note: str = _ORT_THREADS
    MAX_FACES = 20
    DETECTOR_EDGE = 128
    CROP = 256
    #: MediaPipe Tasks' defaults: min_face_detection_confidence, min_face_presence_confidence,
    #: and the detector's min_suppression_threshold.
    MIN_SCORE = 0.5
    MIN_PRESENCE = 0.5
    NMS_THRESHOLD = 0.3

    def __init__(self, name: str, detector: str, landmarks: str, blendshapes: str) -> None:
        self.name = name
        self.files: tuple[str, ...] = (detector, landmarks, blendshapes)
        self._sessions: list[Any] = []
        self._anchors = blazeface_anchors()

    def load(self, cache: Path, threads: int) -> None:
        self._sessions = [onnx_session(cache / file, threads) for file in self.files]

    def prepare(self, image: Image.Image) -> FaceInput:
        image = image.convert("RGB")
        letterbox = Letterbox.of(image.size, self.DETECTOR_EDGE)
        square = image.transform(
            (self.DETECTOR_EDGE, self.DETECTOR_EDGE),
            Image.Transform.AFFINE,
            letterbox.affine(),
            resample=Image.Resampling.BILINEAR,
            fillcolor=(0, 0, 0),
        )
        pixels = np.asarray(square, np.float32) / 127.5 - 1.0
        return FaceInput(image, letterbox, np.ascontiguousarray(pixels[np.newaxis]))

    def _run(self, index: int, tensor: NDArray[np.float32]) -> list[NDArray[Any]]:
        session = self._sessions[index]
        name = str(session.get_inputs()[0].name)
        return [np.asarray(out) for out in session.run(None, {name: tensor})]

    def infer(self, prepared: Any) -> Output:
        assert self._sessions, "load the model first"
        frame: FaceInput = prepared
        regressors, logits = self._run(0, frame.tensor)
        found = decode_detections(
            regressors[0], logits[0, :, 0], self._anchors, frame.letterbox, min_score=self.MIN_SCORE
        )
        detections = weighted_nms(found, self.NMS_THRESHOLD)[: self.MAX_FACES]
        faces: list[Face] = []
        for detection in detections:
            roi = face_roi(detection)
            crop = frame.image.transform(
                (self.CROP, self.CROP),
                Image.Transform.AFFINE,
                roi.affine(self.CROP),
                resample=Image.Resampling.BILINEAR,
            )
            tensor = (np.asarray(crop, np.float32) / 255.0)[np.newaxis]
            landmarks, presence_logit, *_ = self._run(1, np.ascontiguousarray(tensor))
            presence = float(1.0 / (1.0 + np.exp(-float(presence_logit.reshape(-1)[0]))))
            if presence < self.MIN_PRESENCE:
                continue
            points = project_landmarks(landmarks.reshape(-1, 3), roi, self.CROP)
            (shapes,) = self._run(2, blendshape_input(points))
            values = (float(value) for value in shapes.reshape(-1))
            scores = dict(zip(BLENDSHAPE_NAMES, values, strict=True))
            faces.append(
                Face(
                    box=_landmark_box(points, frame.image.size),
                    blink_left=scores["eyeBlinkLeft"],
                    blink_right=scores["eyeBlinkRight"],
                    gaze={name: scores[name] for name in GAZE_SHAPES},
                    head=head_pose_from_landmarks(points),
                    extra={"detection": detection.score, "presence": presence},
                )
            )
        return Output(faces=tuple(faces))

    def close(self) -> None:
        self._sessions = []


# --- Phase 2: where a frame sits in a model's input ------------------------------------------


@dataclass(frozen=True, slots=True)
class Geometry:
    """How a frame becomes a model's input, and how the input's pixels map back.

    The frame is resized to ``resized``, then placed at ``offset`` on an input of ``size``: a
    positive offset pads (letterbox), a negative one crops (centre crop). An input pixel ``p``
    is frame pixel ``(p - offset) / scale``.
    """

    frame: tuple[int, int]
    resized: tuple[int, int]
    offset: tuple[int, int]
    size: tuple[int, int]

    @property
    def scale(self) -> tuple[float, float]:
        return self.resized[0] / self.frame[0], self.resized[1] / self.frame[1]

    @classmethod
    def squash(cls, frame: tuple[int, int], size: tuple[int, int]) -> Geometry:
        """The whole frame stretched to ``size``, its aspect not kept."""
        return cls(frame, size, (0, 0), size)

    @classmethod
    def letterbox(cls, frame: tuple[int, int], edge: int) -> Geometry:
        """The longer side to ``edge``, the aspect kept, padded evenly to a square.

        Ultralytics' ``LetterBox``: the new size rounds, and each pad is ``round(half - 0.1)``.
        """
        width, height = frame
        ratio = edge / max(width, height)
        resized = (round(width * ratio), round(height * ratio))
        offset = (round((edge - resized[0]) / 2 - 0.1), round((edge - resized[1]) / 2 - 0.1))
        return cls(frame, resized, offset, (edge, edge))

    @classmethod
    def centre_crop(cls, frame: tuple[int, int], edge: int) -> Geometry:
        """The shorter side to ``edge``, the aspect kept, then the middle square of it.

        As torchvision does it, so as the converter checked it: the longer side truncates and
        the crop's offset rounds (``convert_candidates.resized_size`` and ``centre_crop_box``).
        """
        width, height = frame
        if width <= height:
            resized = (edge, int(edge * height / width))
        else:
            resized = (int(edge * width / height), edge)
        offset = (-round((resized[0] - edge) / 2), -round((resized[1] - edge) / 2))
        return cls(frame, resized, offset, (edge, edge))

    def to_frame(self, points: NDArray[Any]) -> NDArray[np.float64]:
        """Points ``(x, y)`` in input pixels as frame pixels."""
        scale = np.asarray(self.scale, np.float64)
        offset = np.asarray(self.offset, np.float64)
        result: NDArray[np.float64] = (np.asarray(points, np.float64) - offset) / scale
        return result

    def image(
        self,
        image: Image.Image,
        resample: Image.Resampling = Image.Resampling.BILINEAR,
        fill: int = 114,
    ) -> Image.Image:
        """The model's input image: resized, then padded with ``fill`` grey or cropped."""
        resized = image.convert("RGB").resize(self.resized, resample)
        if self.resized == self.size and self.offset == (0, 0):
            return resized
        canvas = Image.new("RGB", self.size, (fill, fill, fill))
        canvas.paste(resized, self.offset)
        return canvas

    def box(self, x1: float, y1: float, x2: float, y2: float, score: float, label: int) -> Box:
        """A box in input pixels as a :class:`Box` in frame pixels, clipped to the frame."""
        (left, top), (right, bottom) = self.to_frame(np.asarray([[x1, y1], [x2, y2]]))
        width, height = self.frame
        return Box(
            float(np.clip(left, 0, width)),
            float(np.clip(top, 0, height)),
            float(np.clip(right, 0, width)),
            float(np.clip(bottom, 0, height)),
            float(score),
            int(label),
        )


@dataclass(frozen=True, slots=True)
class Prepared:
    """A model's input tensor and how the frame was laid on it."""

    tensor: NDArray[np.float32]
    geometry: Geometry


# --- Phase 2: detection ----------------------------------------------------------------------

#: A box scoring under this is not kept at all, whatever a candidate's threshold.
DETECTION_FLOOR = 0.25


def _sigmoid(values: NDArray[Any]) -> NDArray[np.float64]:
    result: NDArray[np.float64] = 1.0 / (1.0 + np.exp(-np.clip(values.astype(np.float64), -88, 88)))
    return result


def decode_detr(
    logits: NDArray[Any], boxes: NDArray[Any], size: tuple[int, int], *, min_score: float
) -> list[Box]:
    """D-FINE's or RT-DETR's answer for one image as boxes in the frame's pixels, best first.

    As Transformers' ``post_process_object_detection`` reads it with a focal loss: the sigmoid
    of every query's class logits, the best ``queries`` (query, class) pairs over all of them,
    each with its query's box, kept at ``min_score`` or more. A box is its centre and size as
    fractions of the input, which is the whole frame squashed, so the frame's ``size`` scales
    it. Boxes are clipped to the frame.
    """
    scores = _sigmoid(np.asarray(logits))
    queries, classes = scores.shape
    flat = scores.reshape(-1)
    width, height = size
    found: list[Box] = []
    for index in np.argsort(-flat, kind="stable")[:queries]:
        score = float(flat[index])
        if score < min_score:
            break
        query, label = divmod(int(index), classes)
        cx, cy, w, h = (float(value) for value in np.asarray(boxes)[query])
        found.append(
            Box(
                float(np.clip((cx - w / 2) * width, 0, width)),
                float(np.clip((cy - h / 2) * height, 0, height)),
                float(np.clip((cx + w / 2) * width, 0, width)),
                float(np.clip((cy + h / 2) * height, 0, height)),
                score,
                label,
            )
        )
    return found


def iou(a: Box, b: Box) -> float:
    """Intersection over union of two boxes."""
    width = min(a.right, b.right) - max(a.left, b.left)
    height = min(a.bottom, b.bottom) - max(a.top, b.top)
    if width <= 0 or height <= 0:
        return 0.0
    both = width * height
    return both / (a.area + b.area - both)


def class_nms(boxes: Sequence[Box], threshold: float) -> list[Box]:
    """Greedy non-maximum suppression within each class, best first.

    A box is dropped when it overlaps a better box of its own class by more than ``threshold``
    IoU, as Ultralytics' ``non_max_suppression`` does (not agnostic).
    """
    kept: list[Box] = []
    for box in sorted(boxes, key=lambda b: -b.score):
        if all(other.label != box.label or iou(other, box) <= threshold for other in kept):
            kept.append(box)
    return kept


def decode_yolo(
    output: NDArray[Any],
    geometry: Geometry,
    *,
    nms: bool,
    min_score: float,
    iou_threshold: float = 0.7,
    classes: int = 80,
) -> list[Box]:
    """Ultralytics YOLO's answer for one image as boxes in the frame's pixels, best first.

    With the NMS in the graph (``nms``), each row is x1, y1, x2, y2, score and class in input
    pixels, and empty rows score 0. Raw, each of the anchors (either axis) is a box's centre and
    size in input pixels then ``classes`` class scores; an anchor's class is its best, and
    :func:`class_nms` at Ultralytics' default IoU of 0.7 follows.
    """
    rows = np.asarray(output, np.float64)
    if rows.ndim == 3:
        rows = rows[0]
    found: list[Box] = []
    if nms:
        for x1, y1, x2, y2, score, label in rows[:, :6]:
            if score >= min_score:
                found.append(geometry.box(x1, y1, x2, y2, score, int(label)))
        return sorted(found, key=lambda b: -b.score)
    if rows.shape[0] == 4 + classes and rows.shape[1] != 4 + classes:
        rows = rows.T
    scores = rows[:, 4 : 4 + classes]
    labels = scores.argmax(axis=1)
    best = scores[np.arange(len(rows)), labels]
    for index in np.flatnonzero(best >= min_score):
        cx, cy, w, h = rows[index, :4]
        found.append(
            geometry.box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, best[index], labels[index])
        )
    return class_nms(found, iou_threshold)


class DetrDetector(_OnnxCandidate):
    """D-FINE or RT-DETRv2 from an onnx-community export, preprocessed as its config says.

    The config squashes the preview to 640 by 640 and scales it to 0..1. The export answers
    300 queries of 80 class logits and a box each (``logits``, ``pred_boxes``), read by
    :func:`decode_detr`. A box counts at 0.5, the threshold of Transformers' object detection
    pipeline; boxes down to :data:`DETECTION_FLOOR` are kept for a later choice.
    """

    kind: Kind = "detection"
    threshold = 0.5

    def __init__(self, name: str, model: str, config: str) -> None:
        super().__init__()
        self.name = name
        self.files = (model, config)
        self._prepare: Preprocessing | None = None

    def load(self, cache: Path, threads: int) -> None:
        self._prepare = Preprocessing.from_config(cache / self.files[1])
        self._open(cache / self.files[0], threads)

    def prepare(self, image: Image.Image) -> Prepared:
        assert self._prepare is not None and self._prepare.size is not None, "load the model first"
        return Prepared(self._prepare(image), Geometry.squash(image.size, self._prepare.size))

    def infer(self, prepared: Any) -> Output:
        frame: Prepared = prepared
        logits, boxes = self._session.run(["logits", "pred_boxes"], {self._input: frame.tensor})
        found = decode_detr(
            np.asarray(logits)[0],
            np.asarray(boxes)[0],
            frame.geometry.frame,
            min_score=min(DETECTION_FLOOR, self.threshold),
        )
        return Output(boxes=tuple(found), extra={"threshold": self.threshold})


# --- Phase 2: depth --------------------------------------------------------------------------


def _to_multiple(value: float, multiple: int) -> int:
    """Transformers' ``constrain_to_multiple_of`` with no bounds: the nearest multiple."""
    return int(round(value / multiple) * multiple)


def dpt_size(size: tuple[int, int], edge: int, multiple: int) -> tuple[int, int]:
    """The ``(width, height)`` Transformers' DPT processor resizes a frame of ``size`` to.

    With ``keep_aspect_ratio``, both sides take whichever of the two scales to ``edge`` is
    nearer 1: on a downscale the shorter side becomes ``edge``. Each side then rounds to a
    multiple of ``multiple``, as Python rounds.
    """
    width, height = size
    scale_width, scale_height = edge / width, edge / height
    if abs(1 - scale_width) < abs(1 - scale_height):
        scale_height = scale_width
    else:
        scale_width = scale_height
    return _to_multiple(scale_width * width, multiple), _to_multiple(
        scale_height * height, multiple
    )


class DepthAnything(_OnnxCandidate):
    """Depth Anything V2 from an onnx-community export, preprocessed as its config says.

    The config keeps the aspect, puts the shorter side at ``edge`` (518 in the config; 364 is
    measured too), each side a multiple of 14, bicubic, then scales to 0..1 and takes off
    ImageNet's mean and spread. Its ``predicted_depth`` is relative inverse depth: larger is
    nearer, which is what :attr:`Output.depth` holds.
    """

    kind: Kind = "depth"

    def __init__(self, name: str, model: str, config: str, edge: int) -> None:
        super().__init__()
        self.name = name
        self.files = (model, config)
        self.edge = edge
        self._prepare: Preprocessing | None = None
        self._multiple = 14

    def load(self, cache: Path, threads: int) -> None:
        config = json.loads((cache / self.files[1]).read_text())
        self._multiple = int(config.get("ensure_multiple_of") or 1)
        self._prepare = Preprocessing.from_config(cache / self.files[1])
        self._open(cache / self.files[0], threads)

    def prepare(self, image: Image.Image) -> NDArray[np.float32]:
        assert self._prepare is not None, "load the model first"
        size = dpt_size(image.size, self.edge, self._multiple)
        return replace(self._prepare, size=size, shortest_edge=None)(image)

    def infer(self, prepared: Any) -> Output:
        depth = self._run(prepared)[0].astype(np.float32)
        return Output(
            depth=depth, extra={"raw_min": float(depth.min()), "raw_max": float(depth.max())}
        )


class MidasSmall(_OnnxCandidate):
    """MiDaS v2.1 small, the official ONNX export, with MiDaS's own ``run_onnx.py`` steps.

    The preview squashed to 256 by 256, bicubic, scaled to 0..1 and normalised by ImageNet's
    mean and spread. Its output is relative inverse depth: larger is nearer.
    """

    name = "midas-v21-small-256"
    kind: Kind = "depth"
    files: tuple[str, ...] = ("midas_v21_small.onnx",)
    EDGE = 256

    def __init__(self) -> None:
        super().__init__()
        self._prepare = Preprocessing(
            size=(self.EDGE, self.EDGE),
            shortest_edge=None,
            crop=None,
            resample=Image.Resampling.BICUBIC,
            rescale=1 / 255,
            mean=(0.485, 0.456, 0.406),
            std=(0.229, 0.224, 0.225),
        )

    def load(self, cache: Path, threads: int) -> None:
        self._open(cache / self.files[0], threads)

    def prepare(self, image: Image.Image) -> NDArray[np.float32]:
        return self._prepare(image)

    def infer(self, prepared: Any) -> Output:
        depth = self._run(prepared)[0].astype(np.float32)
        return Output(
            depth=depth, extra={"raw_min": float(depth.min()), "raw_max": float(depth.max())}
        )


# --- Phase 2: W12's converted files (the plan's §6 contract) ---------------------------------

#: The folder of the cache W12 writes its files and manifest to.
CONVERTED = "converted"
CONVERTED_MANIFEST = "manifest.json"
RESIZES = ("squash", "shorter_then_centre_crop", "letterbox")
_RESAMPLE_NAMES: dict[str, Image.Resampling] = {
    "nearest": Image.Resampling.NEAREST,
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
    "lanczos": Image.Resampling.LANCZOS,
}
_SHA256 = re.compile(r"[0-9a-f]{64}")


class ManifestError(ValueError):
    """W12's manifest breaks the contract. The message lists every problem found."""


@dataclass(frozen=True, slots=True)
class InputSpec:
    """How a converted model takes its image (§6 item 4's ``input``).

    ``resample`` and ``pad`` are not in the contract: a manifest may give them, and else the
    letterbox resizes bilinear with Ultralytics' grey 114, the others bicubic.
    """

    edge: int
    resize: str
    #: Multiplied in first, such as 1/255.
    scale: float
    mean: tuple[float, float, float]
    std: tuple[float, float, float]
    resample: Image.Resampling
    pad: int = 114

    def geometry(self, size: tuple[int, int]) -> Geometry:
        if self.resize == "letterbox":
            return Geometry.letterbox(size, self.edge)
        if self.resize == "shorter_then_centre_crop":
            return Geometry.centre_crop(size, self.edge)
        return Geometry.squash(size, (self.edge, self.edge))

    def __call__(self, image: Image.Image) -> Prepared:
        geometry = self.geometry(image.size)
        pixels = np.asarray(geometry.image(image, self.resample, self.pad), dtype=np.float32)
        pixels = np.multiply(pixels, self.scale, dtype=np.float32)
        mean = np.asarray(self.mean, dtype=np.float32)
        std = np.asarray(self.std, dtype=np.float32)
        pixels = np.divide(pixels - mean, std, dtype=np.float32)
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)
        return Prepared(tensor, geometry)


@dataclass(frozen=True, slots=True)
class Converted:
    """One entry of W12's manifest, checked."""

    name: str
    kind: Literal["aesthetic", "detection"]
    #: The file's path inside ``converted/``.
    file: str
    size: int
    sha256: str
    licence: str
    source: str
    input: InputSpec
    #: Aesthetic: ``name`` and ``range``. Detection: ``nms``, and ``classes`` or ``threshold``
    #: where given.
    output: dict[str, Any]
    #: The largest score difference W12 measured against the PyTorch original.
    max_diff: float | None

    def pin(self) -> ModelFile:
        return ModelFile(
            f"{CONVERTED}/{self.file}",
            f"converted by W12 from {self.source}",
            self.sha256,
            self.size,
            self.licence,
        )


def _number(value: Any) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _triple_of(value: Any) -> tuple[float, float, float] | None:
    if isinstance(value, list | tuple) and len(value) == 3 and all(_number(v) for v in value):
        return float(value[0]), float(value[1]), float(value[2])
    return None


def _check_input(raw: Any, problems: list[str]) -> InputSpec | None:
    if not isinstance(raw, dict):
        problems.append("input is not an object")
        return None
    before = len(problems)
    edge, resize, scale = raw.get("edge"), raw.get("resize"), raw.get("scale")
    edge_value = edge if isinstance(edge, int) and not isinstance(edge, bool) else 0
    scale_value = float(scale) if _number(scale) else 0.0
    if edge_value <= 0:
        problems.append(f"input edge must be a whole number of pixels over 0, not {edge!r}")
    if resize not in RESIZES:
        problems.append(f"input resize must be one of {', '.join(RESIZES)}, not {resize!r}")
    if scale_value <= 0:
        problems.append(f"input scale must be a number over 0, not {scale!r}")
    mean, std = _triple_of(raw.get("mean")), _triple_of(raw.get("std"))
    if mean is None:
        problems.append(f"input mean must be three numbers, not {raw.get('mean')!r}")
    if std is None or min(std) <= 0:
        problems.append(f"input std must be three numbers over 0, not {raw.get('std')!r}")
    resample_name = raw.get("resample", "bilinear" if resize == "letterbox" else "bicubic")
    if resample_name not in _RESAMPLE_NAMES:
        problems.append(f"input resample must be one of {', '.join(_RESAMPLE_NAMES)}")
    pad = raw.get("pad", 114)
    if not isinstance(pad, int) or isinstance(pad, bool) or not 0 <= pad <= 255:
        problems.append(f"input pad must be a grey level from 0 to 255, not {pad!r}")
    if len(problems) > before or mean is None or std is None:
        return None
    return InputSpec(
        edge_value,
        str(resize),
        scale_value,
        mean,
        std,
        _RESAMPLE_NAMES[resample_name],
        int(pad),
    )


def _check_output(kind: Any, raw: Any, problems: list[str]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        problems.append("output is not an object")
        return None
    before = len(problems)
    if kind == "aesthetic":
        if not isinstance(raw.get("name"), str) or not raw["name"]:
            problems.append("output has no name: the aesthetic score's output must be named")
        span = raw.get("range")
        if (
            not isinstance(span, list | tuple)
            or len(span) != 2
            or not all(_number(v) for v in span)
            or not span[0] < span[1]
        ):
            problems.append(f"output range must be [low, high] with low under high, not {span!r}")
    elif kind == "detection":
        nms = raw.get("nms")
        if not isinstance(nms, bool):
            fmt = raw.get("format")
            nms = {"nms": True, "raw": False}.get(fmt) if isinstance(fmt, str) else None
        if nms is None:
            problems.append("output says neither nms true nor nms false (NMS in the graph or raw)")
        else:
            raw = {**raw, "nms": nms}
        classes = raw.get("classes", 80)
        if not isinstance(classes, int) or isinstance(classes, bool) or classes <= 0:
            problems.append(f"output classes must be a whole number over 0, not {classes!r}")
        threshold = raw.get("threshold", 0.25)
        if not _number(threshold) or not 0 < threshold < 1:
            problems.append(f"output threshold must be between 0 and 1, not {threshold!r}")
    return dict(raw) if len(problems) == before else None


def _check_entry(raw: dict[str, Any], problems: list[str]) -> Converted | None:
    before = len(problems)
    for key in ("name", "kind", "file", "size", "sha256", "licence", "source", "input", "output"):
        if key not in raw:
            problems.append(f"no {key}")
    if "max_diff" not in raw:
        problems.append("no max_diff (null when it could not be measured)")
    name, kind, file = raw.get("name"), raw.get("kind"), raw.get("file")
    if "name" in raw and (not isinstance(name, str) or not name.strip()):
        problems.append("name must be a word")
    if "kind" in raw and kind not in ("aesthetic", "detection"):
        problems.append(f"kind must be aesthetic or detection, not {kind!r}")
    if "file" in raw:
        path = PurePosixPath(file) if isinstance(file, str) and file else None
        if path is None or path.is_absolute() or ".." in path.parts or "\\" in str(file):
            problems.append(f"file must be a path inside {CONVERTED}/, not {file!r}")
    size = raw.get("size")
    size_value = size if isinstance(size, int) and not isinstance(size, bool) else 0
    if "size" in raw and size_value <= 0:
        problems.append(f"size must be a number of bytes over 0, not {size!r}")
    sha256 = raw.get("sha256")
    if "sha256" in raw and (not isinstance(sha256, str) or not _SHA256.fullmatch(sha256)):
        problems.append(f"sha256 must be 64 lowercase hex digits, not {sha256!r}")
    licence = raw.get("licence")
    if "licence" in raw and (not isinstance(licence, str) or not licence.strip()):
        problems.append("licence must be stated")
    source = raw.get("source")
    if (
        "source" in raw
        and not (isinstance(source, str) and source.strip())
        and not (isinstance(source, dict) and source)
    ):
        problems.append("source must name the repository and commit or version")
    max_diff = raw.get("max_diff")
    if max_diff is not None and (not _number(max_diff) or max_diff < 0):
        problems.append(f"max_diff must be a number of 0 or more, or null, not {max_diff!r}")
    spec = _check_input(raw["input"], problems) if "input" in raw else None
    output = _check_output(kind, raw["output"], problems) if "output" in raw else None
    if len(problems) > before or spec is None or output is None:
        return None
    return Converted(
        name=str(name),
        kind="aesthetic" if kind == "aesthetic" else "detection",
        file=str(file),
        size=size_value,
        sha256=str(sha256),
        licence=str(licence),
        source=source if isinstance(source, str) else json.dumps(source, sort_keys=True),
        input=spec,
        output=output,
        max_diff=None if max_diff is None else float(max_diff),
    )


def parse_converted(data: Any) -> dict[str, Converted]:
    """W12's manifest, checked against the contract, by candidate name.

    The manifest is a list of entries, or an object holding that list under ``candidates`` (or
    ``models``). Raises :class:`ManifestError` naming every problem of every entry.
    """
    entries = data.get("candidates", data.get("models")) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ManifestError(
            "The manifest must be a list of entries, or an object with a `candidates` list."
        )
    found: dict[str, Converted] = {}
    problems: list[str] = []
    for index, raw in enumerate(entries):
        label = f"entry {index + 1}"
        if isinstance(raw, dict) and isinstance(raw.get("name"), str) and raw["name"]:
            label = f"{raw['name']} (entry {index + 1})"
        if not isinstance(raw, dict):
            problems.append(f"{label}: not an object")
            continue
        own: list[str] = []
        entry = _check_entry(raw, own)
        problems.extend(f"{label}: {problem}" for problem in own)
        if entry is None:
            continue
        if entry.name in found or entry.name in CANDIDATES:
            problems.append(f"{label}: the name {entry.name} is used twice")
            continue
        found[entry.name] = entry
    if problems:
        raise ManifestError(
            "The converted models' manifest breaks the contract:\n- " + "\n- ".join(problems)
        )
    return found


def read_converted(cache: Path) -> dict[str, Converted]:
    """The converted candidates in ``cache/converted/manifest.json``; none when it is absent."""
    path = cache / CONVERTED / CONVERTED_MANIFEST
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise ManifestError(f"{path} is not JSON: {error}") from error
    return parse_converted(data)


class _ConvertedCandidate(_OnnxCandidate):
    """A converted model: one ONNX file with one image input, pinned by the manifest."""

    def __init__(self, entry: Converted) -> None:
        super().__init__()
        self.entry = entry
        self.name = entry.name
        self.pins: tuple[ModelFile, ...] = (entry.pin(),)
        self.files = (self.pins[0].name,)

    def load(self, cache: Path, threads: int) -> None:
        self._open(cache / self.files[0], threads)

    def prepare(self, image: Image.Image) -> Prepared:
        return self.entry.input(image)


class ConvertedAesthetic(_ConvertedCandidate):
    """An aesthetic model from W12: its one output is the score, higher better."""

    kind: Kind = "aesthetic"

    def infer(self, prepared: Any) -> Output:
        frame: Prepared = prepared
        names = [str(output.name) for output in self._session.get_outputs()]
        wanted = self.entry.output["name"]
        if wanted not in names:
            raise ManifestError(
                f"{self.name}: the manifest names the output {wanted!r}, the graph has {names}"
            )
        answer = self._run(frame.tensor, wanted)
        low, high = self.entry.output["range"]
        return Output(
            score=float(answer.reshape(-1)[0]), extra={"low": float(low), "high": float(high)}
        )


class ConvertedDetector(_ConvertedCandidate):
    """Ultralytics YOLO from W12, with the NMS in its graph or raw as the manifest says.

    A box counts at the manifest's ``threshold``, else 0.25, Ultralytics' default confidence.
    """

    kind: Kind = "detection"

    def infer(self, prepared: Any) -> Output:
        frame: Prepared = prepared
        threshold = float(self.entry.output.get("threshold", 0.25))
        found = decode_yolo(
            self._run(frame.tensor),
            frame.geometry,
            nms=bool(self.entry.output["nms"]),
            min_score=min(DETECTION_FLOOR, threshold),
            classes=int(self.entry.output.get("classes", 80)),
        )
        return Output(boxes=tuple(found), extra={"threshold": threshold})


#: Every candidate by name. Each call makes a fresh, unloaded candidate.
CANDIDATES: dict[str, Callable[[], Candidate]] = {
    "mediapipe-tasks": MediaPipeFaces,
    "mediapipe-onnx-qtmesh": lambda: OnnxFaceLandmarker(
        "mediapipe-onnx-qtmesh",
        "mp_face_detector.qtmesh.onnx",
        "mp_face_landmarks.qtmesh.onnx",
        "mp_face_blendshapes.qtmesh.onnx",
    ),
    "mediapipe-onnx-t9749": lambda: OnnxFaceLandmarker(
        "mediapipe-onnx-t9749",
        "mp_face_detector.t9749.onnx",
        "mp_face_landmarks.t9749.onnx",
        "mp_face_blendshapes.t9749.onnx",
    ),
    "u2netp": lambda: U2Net("u2netp", "u2netp.onnx"),
    "u2net": lambda: U2Net("u2net", "u2net.onnx"),
    "birefnet-lite-512": lambda: BiRefNetLite(512),
    "birefnet-lite-1024": lambda: BiRefNetLite(1024),
    "dinov2-small": lambda: Embedder(
        "dinov2-small", "dinov2_small.onnx", "dinov2_small.preprocessor_config.json"
    ),
    "siglip2-base": lambda: Embedder(
        "siglip2-base", "siglip2_base_vision.onnx", "siglip2_base.preprocessor_config.json"
    ),
    "clip-b32": lambda: Embedder(
        "clip-b32", "clip_b32_vision.onnx", "clip_b32.preprocessor_config.json"
    ),
    "dfine-n": lambda: DetrDetector("dfine-n", "dfine_n.onnx", "dfine_n.preprocessor_config.json"),
    "dfine-s": lambda: DetrDetector("dfine-s", "dfine_s.onnx", "dfine_s.preprocessor_config.json"),
    "rtdetr-v2-s": lambda: DetrDetector(
        "rtdetr-v2-s", "rtdetr_v2_s.onnx", "rtdetr_v2_s.preprocessor_config.json"
    ),
    "depth-anything-v2-small-518": lambda: DepthAnything(
        "depth-anything-v2-small-518",
        "depth_anything_v2_small.onnx",
        "depth_anything_v2_small.preprocessor_config.json",
        518,
    ),
    "depth-anything-v2-small-364": lambda: DepthAnything(
        "depth-anything-v2-small-364",
        "depth_anything_v2_small.onnx",
        "depth_anything_v2_small.preprocessor_config.json",
        364,
    ),
    "depth-anything-v2-small-int8-518": lambda: DepthAnything(
        "depth-anything-v2-small-int8-518",
        "depth_anything_v2_small_int8.onnx",
        "depth_anything_v2_small.preprocessor_config.json",
        518,
    ),
    "depth-anything-v2-base-518": lambda: DepthAnything(
        "depth-anything-v2-base-518",
        "depth_anything_v2_base.onnx",
        "depth_anything_v2_base.preprocessor_config.json",
        518,
    ),
    "depth-anything-v2-large-518": lambda: DepthAnything(
        "depth-anything-v2-large-518",
        "depth_anything_v2_large.onnx",
        "depth_anything_v2_large.preprocessor_config.json",
        518,
    ),
    "midas-v21-small-256": MidasSmall,
}


def resolve(name: str, cache: Path) -> Candidate:
    """A fresh candidate by name: one of :data:`CANDIDATES`, else one of W12's in ``cache``.

    Raises :class:`KeyError` naming the candidates there are, and :class:`ManifestError` when
    the manifest is there but breaks the contract.
    """
    if name in CANDIDATES:
        return CANDIDATES[name]()
    converted = read_converted(cache)
    if name in converted:
        entry = converted[name]
        if entry.kind == "aesthetic":
            return ConvertedAesthetic(entry)
        return ConvertedDetector(entry)
    known = ", ".join([*sorted(CANDIDATES), *sorted(converted)])
    raise KeyError(f"{name} is not a candidate. There are: {known}")


def pinned_files(candidate: Candidate) -> list[ModelFile]:
    """The pinned files a candidate needs: a converted one's from the manifest, else
    :data:`MODEL_FILES`'."""
    own: Sequence[ModelFile] | None = getattr(candidate, "pins", None)
    if own is not None:
        return list(own)
    return [MODEL_FILES[file] for file in candidate.files]
