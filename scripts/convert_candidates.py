# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = [
#     "numpy==2.5.5",
#     "pillow==13.0.0",
#     "torch==2.16.0",
#     "torchvision==0.29.2",
#     "onnx==1.23.2",
#     "onnxruntime==1.32.0",
#     "onnxslim==0.1.100",
#     "onnxscript==0.7.2",
#     "open_clip_torch==4.3.0",
#     "transformers==5.27.1",
#     "timm==1.0.32",
#     "pyiqa==0.1.17",
#     "ultralytics==8.4.246",
# ]
#
# [tool.uv]
# exclude-newer = "2026-12-18T23:59:59Z"
#
# [[tool.uv.index]]
# name = "pytorch-cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
#
# [tool.uv.sources]
# torch = [{ index = "pytorch-cpu", marker = "sys_platform == 'linux'" }]
# torchvision = [{ index = "pytorch-cpu", marker = "sys_platform == 'linux'" }]
# ///
"""Convert Phase 2's candidate models to ONNX and check each against its PyTorch original.

A tool for measuring (#81, W12), not part of the package. It declares its own dependencies
(PyTorch on the CPU, pyiqa, Ultralytics, open_clip, Transformers, ONNX) in the inline header
above, so ``uv run`` builds a throwaway environment for it and the project's lock is untouched::

    uv run scripts/convert_candidates.py list
    uv run scripts/convert_candidates.py convert --photos PHOTOS --out OUT [--downloads DL] \\
        [--candidate NAME ...]
    uv run scripts/convert_candidates.py verify --out OUT

``convert`` writes, into ``OUT``, one ONNX file per candidate and ``manifest.json``, as the
contract between this script and the measuring harness says (Phase 2's plan, §6). Each file has
one input, a float32 image ``[1, 3, edge, edge]``, prepared as its manifest entry's ``input``
says (:func:`prepare`). An aesthetic model's file outputs one float32 score, higher is better,
with its head fused and the mean of a predicted distribution folded into the graph. A
detector's file outputs ``[1, N, 6]`` (x1, y1, x2, y2, score, COCO class, in input pixels)
with non-maximum suppression in the graph.

Each export is checked against its PyTorch original on the photos in ``PHOTOS`` (about 20
public-domain photos; never anyone's own): both get the same prepared tensor, and the largest
difference in score is the entry's ``max_diff``. For an aesthetic model the check also runs the
model's own pipeline (its library's resizing and multi-scale input, on the frame as given) and
records in ``check.native_shift`` how far the fixed-size input moves the scores. A candidate
that will not export, will not load in ONNX Runtime 1.32 on the CPU, or differs by more than
:data:`TOLERANCE` goes under ``failed`` with the reason, and the run moves on.

The input's name is the graph's own (``image``, or ``images`` for the detectors): read it from
the session. ``laion-b32-linear-head.npz`` beside the files holds LAION's B/32 head alone
(``weight``, ``bias``), for an embedding analysis already makes; its entry's ``check`` names it.

Every file a candidate is built from is pinned by URL, size and SHA-256 in :data:`UPSTREAM` and
downloaded into ``DL`` (default: ``downloads`` beside ``OUT``); library caches (Torch, Hugging
Face, Ultralytics) are pointed there too. One exception: pyiqa builds NIMA's and TOPIQ's
backbones with ImageNet weights its libraries download unpinned, and the pinned checkpoint then
replaces every weight (a strict load). The network is used only to download: exporting and
checking run under a network watch whose result goes into each entry, ONNX Runtime's telemetry
is switched off before it loads, and Ultralytics runs offline. ``verify`` re-reads the
manifest and hashes every file in it.

The parts that need no PyTorch (the manifest, :func:`prepare`, mapping detections back to the
frame, matching detections, the pinned downloads) are tested in
``tests/scripts/test_convert_candidates.py``. Everything that imports PyTorch or a model
library does so inside a function.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import importlib
import importlib.metadata
import ipaddress
import itertools
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps

#: The largest difference in score between an export and its PyTorch original that passes.
TOLERANCE = 1e-3
#: The manifest's format. A change W1 must follow bumps it.
SCHEMA = 1
MANIFEST = "manifest.json"

type Kind = Literal["aesthetic", "detection"]
type Resize = Literal["squash", "shorter_then_centre_crop", "letterbox"]
type Resample = Literal["nearest", "bilinear", "bicubic"]

KINDS: tuple[str, ...] = ("aesthetic", "detection")
RESIZES: tuple[str, ...] = ("squash", "shorter_then_centre_crop", "letterbox")
_RESAMPLE: dict[str, Image.Resampling] = {
    "nearest": Image.Resampling.NEAREST,
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
}
#: A detector's output row with NMS in the graph.
DETECTION_LAYOUT: list[str] = ["x1", "y1", "x2", "y2", "score", "class"]


class ConversionError(Exception):
    """A step of the conversion failed: the message says which and why."""


class ManifestError(ConversionError):
    """A manifest, or one of the files it names, is not what the contract says."""


# --- the input a file takes ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InputSpec:
    """How a decoded RGB frame becomes a file's input, in this order.

    Resize to a square of ``edge`` pixels as ``resize`` says (with ``resample``), multiply by
    ``scale``, subtract ``mean`` and divide by ``std`` per RGB channel, then lay the result out
    as ``[1, 3, edge, edge]``. ``letterbox`` fills the margin with ``pad`` (0 to 255) before
    scaling.
    """

    edge: int
    resize: Resize
    scale: float
    mean: tuple[float, float, float]
    std: tuple[float, float, float]
    resample: Resample = "bicubic"
    pad: int = 0

    def to_json(self) -> dict[str, Any]:
        return {
            "edge": self.edge,
            "resize": self.resize,
            "scale": self.scale,
            "mean": list(self.mean),
            "std": list(self.std),
            "resample": self.resample,
            "pad": self.pad,
        }


def resized_size(size: tuple[int, int], edge: int) -> tuple[int, int]:
    """The size with its shorter side at ``edge``, the longer truncated as torchvision does."""
    width, height = size
    if width <= height:
        return edge, int(edge * height / width)
    return int(edge * width / height), edge


def centre_crop_box(size: tuple[int, int], edge: int) -> tuple[int, int, int, int]:
    """Left, top, right and bottom of the centre square, rounded as torchvision's crop is."""
    width, height = size
    left = round((width - edge) / 2.0)
    top = round((height - edge) / 2.0)
    return left, top, left + edge, top + edge


def letterbox_geometry(size: tuple[int, int], edge: int) -> tuple[float, int, int]:
    """The scale and the left and top margins of a frame letterboxed into ``edge``."""
    width, height = size
    scale = edge / max(width, height)
    left = (edge - round(width * scale)) // 2
    top = (edge - round(height * scale)) // 2
    return scale, left, top


def prepare(image: Image.Image, spec: InputSpec) -> NDArray[np.float32]:
    """The input of a file whose entry has ``spec``, made from a decoded frame."""
    image = image.convert("RGB")
    resample = _RESAMPLE[spec.resample]
    edge = spec.edge
    if spec.resize == "squash":
        image = image.resize((edge, edge), resample)
    elif spec.resize == "shorter_then_centre_crop":
        image = image.resize(resized_size(image.size, edge), resample)
        image = image.crop(centre_crop_box(image.size, edge))
    else:
        scale, left, top = letterbox_geometry(image.size, edge)
        inner = (round(image.width * scale), round(image.height * scale))
        canvas = Image.new("RGB", (edge, edge), (spec.pad, spec.pad, spec.pad))
        canvas.paste(image.resize(inner, resample), (left, top))
        image = canvas
    pixels = np.multiply(np.asarray(image, np.float32), spec.scale, dtype=np.float32)
    mean = np.asarray(spec.mean, np.float32)
    std = np.asarray(spec.std, np.float32)
    pixels = np.divide(pixels - mean, std, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


# --- detections ------------------------------------------------------------------------------


def _rows(detections: NDArray[Any]) -> NDArray[np.float64]:
    """A detector's ``[1, N, 6]`` or ``[N, 6]`` output without its zero padding rows."""
    rows = np.asarray(detections, np.float64).reshape(-1, 6)
    return rows[rows[:, 4] > 0]


def boxes_to_image(detections: NDArray[Any], size: tuple[int, int], edge: int) -> NDArray[Any]:
    """Detections in a letterboxed input's pixels as ``[N, 6]`` in the frame's pixels.

    The padding rows (score 0) are dropped and each box is clipped to the frame.
    """
    rows = _rows(detections).copy()
    scale, left, top = letterbox_geometry(size, edge)
    rows[:, [0, 2]] = np.clip((rows[:, [0, 2]] - left) / scale, 0, size[0])
    rows[:, [1, 3]] = np.clip((rows[:, [1, 3]] - top) / scale, 0, size[1])
    return rows


@dataclass(frozen=True, slots=True)
class DetectionDiff:
    """How two detectors' outputs for one input differ, box by matched box."""

    matched: int
    #: Boxes of either output with no box of the same class over the IoU floor in the other.
    unmatched: int
    max_score_diff: float
    #: In input pixels.
    max_box_diff: float


def _iou(a: NDArray[np.float64], b: NDArray[np.float64]) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    both = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both
    return float(both / union) if union > 0 else 0.0


def match_detections(
    reference: NDArray[Any], exported: NDArray[Any], *, min_iou: float = 0.5
) -> DetectionDiff:
    """Pair each reference box, best score first, with the exported box of its class it
    overlaps most, and measure the pairs."""
    want = _rows(reference)
    got = _rows(exported)
    want = want[np.argsort(-want[:, 4], kind="stable")]
    free = list(range(len(got)))
    score_diff = box_diff = 0.0
    matched = 0
    for row in want:
        best, best_iou = -1, min_iou
        for index in free:
            if got[index, 5] != row[5]:
                continue
            overlap = _iou(row, got[index])
            if overlap >= best_iou:
                best, best_iou = index, overlap
        if best < 0:
            continue
        free.remove(best)
        matched += 1
        score_diff = max(score_diff, abs(float(got[best, 4] - row[4])))
        box_diff = max(box_diff, float(np.max(np.abs(got[best, :4] - row[:4]))))
    unmatched = (len(want) - matched) + len(free)
    return DetectionDiff(matched, unmatched, score_diff, box_diff)


# --- comparing scores ------------------------------------------------------------------------


def _ranks(values: Sequence[float]) -> NDArray[np.float64]:
    data = np.asarray(values, np.float64)
    order = np.argsort(data, kind="stable")
    ranks = np.empty(len(data), np.float64)
    ranks[order] = np.arange(len(data), dtype=np.float64)
    for value in np.unique(data):
        tied = data == value
        ranks[tied] = ranks[tied].mean()
    return ranks


def rank_correlation(a: Sequence[float], b: Sequence[float]) -> float:
    """Spearman's rank correlation, ties at their average rank; NaN if either is constant."""
    ra, rb = _ranks(a), _ranks(b)
    if np.std(ra) == 0 or np.std(rb) == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def shift(fixed: Sequence[float], native: Sequence[float]) -> dict[str, float]:
    """How far scores moved from one pipeline to another: largest and mean absolute change,
    and whether the order held (Spearman)."""
    a, b = np.asarray(fixed, np.float64), np.asarray(native, np.float64)
    moved = np.abs(a - b)
    return {
        "max_abs": float(moved.max()),
        "mean_abs": float(moved.mean()),
        "spearman": rank_correlation(list(a), list(b)),
    }


# --- the manifest ----------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def make_entry(
    *,
    name: str,
    kind: Kind,
    file: Path,
    licence: str,
    source: str,
    input: InputSpec,
    output: dict[str, Any],
    max_diff: float,
    check: dict[str, Any],
) -> dict[str, Any]:
    """A manifest entry for a converted file, with the file's size and hash."""
    return {
        "name": name,
        "kind": kind,
        "file": file.name,
        "size": file.stat().st_size,
        "sha256": sha256_file(file),
        "licence": licence,
        "source": source,
        "input": input.to_json(),
        "output": output,
        "max_diff": max_diff,
        "check": check,
    }


def make_failure(
    name: str,
    kind: str,
    licence: str,
    source: str,
    reason: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A manifest record of a candidate that did not convert, and why."""
    return {
        "name": name,
        "kind": kind,
        "licence": licence,
        "source": source,
        "reason": reason,
        "details": details or {},
    }


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _triple(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(_number(v) for v in value)


def validate_input(data: Any, name: str) -> None:
    """Refuse an entry's ``input`` that :func:`prepare` could not follow."""
    problems = []
    if not isinstance(data, dict):
        raise ManifestError(f"{name}: input is not an object")
    edge = data.get("edge")
    if not isinstance(edge, int) or isinstance(edge, bool) or edge <= 0:
        problems.append("edge must be a positive whole number of pixels")
    if data.get("resize") not in RESIZES:
        problems.append(f"resize must be one of {', '.join(RESIZES)}")
    if not _number(data.get("scale")) or data.get("scale", 0) <= 0:
        problems.append("scale must be a positive number")
    if not _triple(data.get("mean")):
        problems.append("mean must be three numbers, R, G and B")
    std = data.get("std")
    if not _triple(std) or any(v <= 0 for v in cast(list[float], std)):
        problems.append("std must be three positive numbers, R, G and B")
    if data.get("resample") not in _RESAMPLE:
        problems.append(f"resample must be one of {', '.join(_RESAMPLE)}")
    pad = data.get("pad")
    if not isinstance(pad, int) or isinstance(pad, bool) or not 0 <= pad <= 255:
        problems.append("pad must be a whole number from 0 to 255")
    if problems:
        raise ManifestError(f"{name}: input: " + "; ".join(problems))


def validate_output(kind: str, output: Any, name: str) -> None:
    """Refuse an entry's ``output`` that does not say what §6 asks of its kind."""
    if not isinstance(output, dict):
        raise ManifestError(f"{name}: output is not an object")
    problems = []
    if not isinstance(output.get("name"), str) or not output["name"]:
        problems.append("name must name the graph's output")
    shape = output.get("shape")
    if kind == "aesthetic":
        if shape != [1]:
            problems.append("shape must be [1]: one score")
        span = output.get("range")
        if not (isinstance(span, list) and len(span) == 2 and all(_number(v) for v in span)):
            problems.append("range must be [low, high]")
        elif span[0] >= span[1]:
            problems.append("range must be [low, high] with low below high")
        if output.get("higher_is_better") is not True:
            problems.append("higher_is_better must be true")
    else:
        nms = output.get("nms")
        if not isinstance(nms, bool):
            problems.append("nms must say whether NMS is in the graph")
        elif nms:
            if not (isinstance(shape, list) and len(shape) == 3 and shape[::2] == [1, 6]):
                problems.append("shape must be [1, N, 6] with NMS in the graph")
            if output.get("layout") != DETECTION_LAYOUT:
                problems.append(f"layout must be {DETECTION_LAYOUT} with NMS in the graph")
        elif not (isinstance(shape, list) and shape and isinstance(output.get("layout"), str)):
            problems.append("a raw output needs its shape and a layout in words")
        if output.get("units") != "input pixels":
            problems.append("units must be 'input pixels'")
        classes = output.get("classes")
        if isinstance(classes, bool) or not isinstance(classes, int) or classes <= 0:
            problems.append("classes must be the number of COCO classes, a whole number over 0")
    if problems:
        raise ManifestError(f"{name}: output: " + "; ".join(problems))


_ENTRY_KEYS = ("name", "kind", "file", "size", "sha256", "licence", "source", "input", "output")


def validate_entry(entry: Any, tolerance: float) -> None:
    """Refuse a candidate entry that breaks §6 of the plan."""
    if not isinstance(entry, dict):
        raise ManifestError("a candidate entry is not an object")
    name = str(entry.get("name") or "an entry")
    missing = [key for key in (*_ENTRY_KEYS, "max_diff") if key not in entry]
    if missing:
        raise ManifestError(f"{name}: missing {', '.join(missing)}")
    if entry["kind"] not in KINDS:
        raise ManifestError(f"{name}: kind must be one of {', '.join(KINDS)}")
    for key in ("name", "licence", "source"):
        if not isinstance(entry[key], str) or not entry[key].strip():
            raise ManifestError(f"{name}: {key} must be said")
    file = entry["file"]
    if not isinstance(file, str) or Path(file).name != file or not file.endswith(".onnx"):
        raise ManifestError(f"{name}: file must be an .onnx file's name in the folder")
    if not isinstance(entry["size"], int) or entry["size"] <= 0:
        raise ManifestError(f"{name}: size must be the file's size in bytes")
    sha = entry["sha256"]
    if not (isinstance(sha, str) and len(sha) == 64 and set(sha) <= set("0123456789abcdef")):
        raise ManifestError(f"{name}: sha256 must be 64 lower-case hex digits")
    validate_input(entry["input"], name)
    validate_output(entry["kind"], entry["output"], name)
    if not _number(entry["max_diff"]) or entry["max_diff"] < 0:
        raise ManifestError(f"{name}: max_diff must be a number, zero or more")
    if entry["max_diff"] > tolerance:
        raise ManifestError(
            f"{name}: max_diff {entry['max_diff']} is over the tolerance {tolerance}: "
            "it belongs under failed"
        )


def validate_failure(failure: Any) -> None:
    if not isinstance(failure, dict):
        raise ManifestError("a failure record is not an object")
    name = str(failure.get("name") or "a failure")
    for key in ("name", "kind", "licence", "source", "reason"):
        if not isinstance(failure.get(key), str) or not failure[key].strip():
            raise ManifestError(f"{name}: a failure must say its {key}")


def validate_manifest(manifest: Any, folder: Path | None = None, *, hashes: bool = True) -> None:
    """Refuse a manifest that breaks §6. With ``folder``, each file must be there, of its size,
    and (with ``hashes``) of its SHA-256."""
    if not isinstance(manifest, dict):
        raise ManifestError("the manifest is not an object")
    if manifest.get("schema") != SCHEMA:
        raise ManifestError(f"schema must be {SCHEMA}")
    tolerance = manifest.get("tolerance")
    if not isinstance(tolerance, int | float) or not _number(tolerance):
        raise ManifestError("tolerance must be a number")
    candidates, failed = manifest.get("candidates"), manifest.get("failed")
    if not isinstance(candidates, list) or not isinstance(failed, list):
        raise ManifestError("candidates and failed must be lists")
    seen: set[str] = set()
    for entry in candidates:
        validate_entry(entry, float(tolerance))
    for failure in failed:
        validate_failure(failure)
    for record in [*candidates, *failed]:
        if record["name"] in seen:
            raise ManifestError(f"{record['name']}: named twice")
        seen.add(record["name"])
    if folder is None:
        return
    for entry in candidates:
        path = folder / entry["file"]
        if not path.is_file():
            raise ManifestError(f"{entry['name']}: {entry['file']} is missing")
        if path.stat().st_size != entry["size"]:
            raise ManifestError(
                f"{entry['name']}: {entry['file']} is {path.stat().st_size} bytes, "
                f"the manifest says {entry['size']}"
            )
        if hashes and sha256_file(path) != entry["sha256"]:
            raise ManifestError(f"{entry['name']}: {entry['file']} does not match its SHA-256")


def _order(name: str) -> tuple[int, str]:
    names = list(CANDIDATES)
    return (names.index(name) if name in names else len(names), name)


def merge(
    existing: dict[str, Any] | None,
    entries: Sequence[dict[str, Any]],
    failures: Sequence[dict[str, Any]],
    environment: dict[str, Any],
) -> dict[str, Any]:
    """The manifest after a run: what the run made replaces any record of the same name."""
    base = existing or {}
    names = {record["name"] for record in [*entries, *failures]}
    candidates = [e for e in base.get("candidates", []) if e["name"] not in names]
    failed = [f for f in base.get("failed", []) if f["name"] not in names]
    candidates = sorted([*candidates, *entries], key=lambda e: _order(e["name"]))
    failed = sorted([*failed, *failures], key=lambda f: _order(f["name"]))
    return {
        "schema": SCHEMA,
        "tolerance": TOLERANCE,
        "updated": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": environment,
        "candidates": candidates,
        "failed": failed,
    }


def write_manifest(folder: Path, manifest: dict[str, Any]) -> Path:
    """Check ``manifest`` against the files in ``folder``, then replace ``manifest.json``."""
    validate_manifest(manifest, folder, hashes=False)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / MANIFEST
    partial = path.with_name(MANIFEST + ".part")
    partial.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    partial.replace(path)
    return path


def read_manifest(folder: Path, *, verify_files: bool = True) -> dict[str, Any]:
    """``manifest.json`` from ``folder``, checked, with every file hashed if ``verify_files``."""
    try:
        manifest = json.loads((folder / MANIFEST).read_text())
    except (OSError, ValueError) as error:
        raise ManifestError(f"{folder / MANIFEST} cannot be read: {error}") from error
    validate_manifest(manifest, folder if verify_files else None)
    return cast(dict[str, Any], manifest)


# --- pinned upstream files -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Upstream:
    """One file a candidate is built from: where it comes from and what it must hash to."""

    #: Its path under the downloads folder.
    name: str
    url: str
    sha256: str
    size: int
    licence: str


def fetch(upstream: Upstream, folder: Path) -> Path:
    """``upstream`` in ``folder``, downloaded unless a copy that matches its pin is there.

    A download is kept only when its size and SHA-256 match the pin.
    """
    path = folder / upstream.name
    path.parent.mkdir(parents=True, exist_ok=True)
    if (
        path.is_file()
        and path.stat().st_size == upstream.size
        and sha256_file(path) == upstream.sha256
    ):
        return path
    partial = path.with_name(path.name + ".part")
    request = urllib.request.Request(upstream.url, headers={"User-Agent": "convert-candidates"})
    try:
        print(f"downloading {upstream.name} ({upstream.size / 1e6:.1f} MB)", flush=True)
        with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
        size = partial.stat().st_size
        if size != upstream.size:
            raise ConversionError(
                f"{upstream.name}: downloaded {size} bytes, the pin says {upstream.size}"
            )
        digest = sha256_file(partial)
        if digest != upstream.sha256:
            raise ConversionError(
                f"{upstream.name}: SHA-256 {digest} does not match the pin {upstream.sha256}"
            )
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    return path


_HF_CLIP_B32 = (
    "https://huggingface.co/timm/vit_base_patch32_clip_224.openai/resolve/"
    "a6f597a30f7b82c51704746581f9a4e41421e878/"
)
_HF_CLIP_L14 = (
    "https://huggingface.co/timm/vit_large_patch14_clip_224.openai/resolve/"
    "18d0535469bb561bf468d76c1d73aa35156c922b/"
)
_HF_SIGLIP = (
    "https://huggingface.co/google/siglip-so400m-patch14-384/resolve/"
    "9fdffc58afc957d1a03a25b10dba0329ab15c2a3/"
)
_HF_PYIQA = (
    "https://huggingface.co/chaofengc/IQA-PyTorch-Weights/resolve/"
    "f480f1d8f73dfa374670097cb4098d4a13704165/"
)
_LAION = (
    "https://raw.githubusercontent.com/LAION-AI/aesthetic-predictor/"
    "6d122adad522ab246644d9dc1c6d7a3810ee255f/"
)
_IMPROVED = (
    "https://raw.githubusercontent.com/christophschuhmann/improved-aesthetic-predictor/"
    "6934dd81792f086e613a121dbce43082cb8be85e/"
)
_V2_5 = (
    "https://raw.githubusercontent.com/discus0434/aesthetic-predictor-v2-5/"
    "c0e15567fa61252cbff43d70c49a8bd27202ca9a/"
)
_ULTRALYTICS = "https://github.com/ultralytics/assets/releases/download/v8.3.0/"
_CLIP_LICENCE = "MIT (OpenAI CLIP); the timm/open_clip copy's card states Apache-2.0"
_PYIQA_LICENCE = "CC-BY-NC-SA-4.0 (chaofengc/IQA-PyTorch-Weights)"
_SIGLIP_LICENCE = "Apache-2.0 (google/siglip-so400m-patch14-384)"
_YOLO_LICENCE = "AGPL-3.0 (Ultralytics)"

#: Every file the candidates are built from, by its path under the downloads folder.
UPSTREAM: dict[str, Upstream] = {
    entry.name: entry
    for entry in (
        Upstream(
            "clip-b32/open_clip_model.safetensors",
            _HF_CLIP_B32 + "open_clip_model.safetensors",
            "e6d1bd7789aa45192b3bf90570a789b478bae1b74ebcce7eddd908e83a2b7c31",
            605143284,
            _CLIP_LICENCE,
        ),
        Upstream(
            "clip-l14/open_clip_model.safetensors",
            _HF_CLIP_L14 + "open_clip_model.safetensors",
            "9ce2e8a8ebfff3793d7d375ad6d3c35cb9aebf3de7ace0fc7308accab7cd207e",
            1710517724,
            _CLIP_LICENCE,
        ),
        Upstream(
            "laion/sa_0_4_vit_b_32_linear.pth",
            _LAION + "sa_0_4_vit_b_32_linear.pth",
            "c7b14cead230694acc7b9447974d3cad78003c72da032e402a303b6c2429e85f",
            3047,
            "MIT (LAION-AI/aesthetic-predictor)",
        ),
        Upstream(
            "laion/sac+logos+ava1-l14-linearMSE.pth",
            _IMPROVED + "sac+logos+ava1-l14-linearMSE.pth",
            "21dd590f3ccdc646f0d53120778b296013b096a035a2718c9cb0d511bff0f1e0",
            3714759,
            "Apache-2.0 (christophschuhmann/improved-aesthetic-predictor)",
        ),
        Upstream(
            "siglip-so400m/config.json",
            _HF_SIGLIP + "config.json",
            "adc04928d8fd19a61822584fe0cf2e813e5ebac17f3e49fb1ea096860ae6457b",
            576,
            _SIGLIP_LICENCE,
        ),
        Upstream(
            "siglip-so400m/preprocessor_config.json",
            _HF_SIGLIP + "preprocessor_config.json",
            "f59da2f87c3cd079bd4f8f3037e81b277c60c498e279a8020331f67a5a3157e8",
            368,
            _SIGLIP_LICENCE,
        ),
        Upstream(
            "siglip-so400m/model.safetensors",
            _HF_SIGLIP + "model.safetensors",
            "ea2abad2b7f8a9c1aa5e49a244d5d57ffa71c56f720c94bc5d240ef4d6e1d94a",
            3511950624,
            _SIGLIP_LICENCE,
        ),
        Upstream(
            "v2_5/aesthetic_predictor_v2_5.pth",
            _V2_5 + "models/aesthetic_predictor_v2_5.pth",
            "a6caf256b3dc434273c98dcb12f6bf17c5d4fc647d8df11f038386923dd06220",
            2644834,
            "AGPL-3.0 (discus0434/aesthetic-predictor-v2-5)",
        ),
        Upstream(
            "pyiqa/cfanet_iaa_ava_swin-393b41b4.pth",
            _HF_PYIQA + "cfanet_iaa_ava_swin-393b41b4.pth",
            "393b41b49c41bf0ffa43ab7e13b26f374e211085f5fe2eba3408e89c8b67f935",
            507630813,
            _PYIQA_LICENCE,
        ),
        Upstream(
            "pyiqa/musiq_ava_ckpt-e8d3f067.pth",
            _HF_PYIQA + "musiq_ava_ckpt-e8d3f067.pth",
            "e8d3f0671965dfe4301a1f7a4aedc8f49be8fed33b82dd5d116a9eb3ce2bd16b",
            108624935,
            _PYIQA_LICENCE,
        ),
        Upstream(
            "pyiqa/NIMA_InceptionV2_ava-b0c77c00.pth",
            _HF_PYIQA + "NIMA_InceptionV2_ava-b0c77c00.pth",
            "b0c77c00c789565be8e6af96c1641bbad716c1592bff1cdc749c6006b95bd34e",
            218027161,
            _PYIQA_LICENCE,
        ),
        Upstream(
            "ultralytics/yolo11n.pt",
            _ULTRALYTICS + "yolo11n.pt",
            "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1",
            5613764,
            _YOLO_LICENCE,
        ),
        Upstream(
            "ultralytics/yolo11s.pt",
            _ULTRALYTICS + "yolo11s.pt",
            "85a76fe86dd8afe384648546b56a7a78580c7cb7b404fc595f97969322d502d5",
            19313732,
            _YOLO_LICENCE,
        ),
    )
}


# --- the candidates --------------------------------------------------------------------------

_CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073)
_CLIP_STD = (0.26862954, 0.26130258, 0.27577711)
_IMAGENET_MEAN = (0.485, 0.456, 0.406)
_IMAGENET_STD = (0.229, 0.224, 0.225)
_HALF = (0.5, 0.5, 0.5)
_ONES = (1.0, 1.0, 1.0)
_ZEROS = (0.0, 0.0, 0.0)
_CLIP_INPUT = InputSpec(224, "shorter_then_centre_crop", 1 / 255, _CLIP_MEAN, _CLIP_STD)

#: The output of every aesthetic file: one score; ``range`` is the scale it was trained on.
_SCORE: dict[str, Any] = {
    "name": "score",
    "shape": [1],
    "range": [1.0, 10.0],
    "higher_is_better": True,
}
#: The square side MUSIQ's whole-frame scale is fixed at (its other scales are 224 and 384).
#: MUSIQ reads the frame at its own resolution, so its score moves with the size it is given.
#: Against pyiqa on 20 previews of 2048 px (2026-12-18), a squashed square of 1024 px kept the
#: order best: Spearman 0.90, mean change 0.35 on the 1 to 10 scale (512 px: 0.69 and 0.48;
#: 384 px: 0.49 and 0.37; a letterbox did worse at every size). pyiqa itself on the same
#: frames cut to 1024 px gives 0.86 and 0.30.
MUSIQ_EDGE = 1024
#: The detectors' NMS settings, fixed in the graph.
YOLO_CONF = 0.1
YOLO_IOU = 0.7
YOLO_MAX_DET = 300


def _detections(nms: bool) -> dict[str, Any]:
    if nms:
        return {
            "name": "output0",
            "shape": [1, YOLO_MAX_DET, 6],
            "nms": True,
            "layout": DETECTION_LAYOUT,
            "units": "input pixels",
            "classes": 80,
            "conf": YOLO_CONF,
            "iou": YOLO_IOU,
            "max_det": YOLO_MAX_DET,
        }
    return {
        "name": "output0",
        "shape": [1, 84, 8400],
        "nms": False,
        "layout": "cx, cy, w, h, then 80 class scores, per anchor",
        "units": "input pixels",
        "classes": 80,
    }


@dataclass(frozen=True, slots=True)
class Candidate:
    """One model to convert: what it is, where it comes from, and how its file is used."""

    name: str
    kind: Kind
    licence: str
    source: str
    input: InputSpec
    output: dict[str, Any]
    #: The keys of :data:`UPSTREAM` it is built from.
    upstream: tuple[str, ...]
    #: The name of its builder in this module (each needs PyTorch).
    builder: str
    notes: tuple[str, ...] = ()
    #: PyTorch's ONNX exporter for it: ``torchscript`` (the tracer) or ``dynamo``
    #: (``torch.export``, which keeps a fixed input's shapes as numbers).
    exporter: Literal["torchscript", "dynamo"] = "torchscript"

    @property
    def file(self) -> str:
        return f"{self.name}.onnx"


CANDIDATES: dict[str, Candidate] = {
    c.name: c
    for c in (
        Candidate(
            name="laion-b32-linear",
            kind="aesthetic",
            licence="MIT (LAION-AI/aesthetic-predictor head; OpenAI CLIP ViT-B/32)",
            source=(
                "LAION-AI/aesthetic-predictor@6d122adad522ab246644d9dc1c6d7a3810ee255f "
                "sa_0_4_vit_b_32_linear.pth on OpenAI CLIP ViT-B/32 "
                "(timm/vit_base_patch32_clip_224.openai@a6f597a3, open_clip_torch 4.3.0)"
            ),
            input=_CLIP_INPUT,
            output=_SCORE,
            upstream=("clip-b32/open_clip_model.safetensors", "laion/sa_0_4_vit_b_32_linear.pth"),
            builder="_build_laion_b32",
            notes=(
                "Linear(512, 1) on the L2-normalised projected CLIP embedding, fused. "
                "laion-b32-linear-head.npz holds the head alone (weight, bias), to apply "
                "to an embedding analysis already makes.",
            ),
        ),
        Candidate(
            name="laion-improved-l14",
            kind="aesthetic",
            licence="Apache-2.0 (improved-aesthetic-predictor MLP); MIT (OpenAI CLIP ViT-L/14)",
            source=(
                "christophschuhmann/improved-aesthetic-predictor@"
                "6934dd81792f086e613a121dbce43082cb8be85e sac+logos+ava1-l14-linearMSE.pth on "
                "OpenAI CLIP ViT-L/14 (timm/vit_large_patch14_clip_224.openai@18d05354, "
                "open_clip_torch 4.3.0)"
            ),
            input=_CLIP_INPUT,
            output=_SCORE,
            upstream=(
                "clip-l14/open_clip_model.safetensors",
                "laion/sac+logos+ava1-l14-linearMSE.pth",
            ),
            builder="_build_laion_l14",
            notes=("MLP on the L2-normalised projected CLIP embedding, fused.",),
        ),
        Candidate(
            name="topiq-iaa",
            kind="aesthetic",
            licence="PolyForm-Noncommercial-1.0.0 (pyiqa code); CC-BY-NC-SA-4.0 (weights)",
            source=(
                "pyiqa 0.1.17 topiq_iaa (CFANet, Swin-B 384), "
                "chaofengc/IQA-PyTorch-Weights@f480f1d8 cfanet_iaa_ava_swin-393b41b4.pth"
            ),
            input=InputSpec(384, "squash", 1 / 255, _IMAGENET_MEAN, _IMAGENET_STD, "bilinear"),
            output=_SCORE,
            upstream=("pyiqa/cfanet_iaa_ava_swin-393b41b4.pth",),
            builder="_build_topiq_iaa",
            notes=("AVA's 10-bin distribution, its mean folded into the graph.",),
        ),
        Candidate(
            name="musiq-ava",
            kind="aesthetic",
            licence="PolyForm-Noncommercial-1.0.0 (pyiqa code); CC-BY-NC-SA-4.0 (weights)",
            source=(
                "pyiqa 0.1.17 musiq-ava, "
                "chaofengc/IQA-PyTorch-Weights@f480f1d8 musiq_ava_ckpt-e8d3f067.pth"
            ),
            input=InputSpec(MUSIQ_EDGE, "squash", 1 / 255, _ZEROS, _ONES, "bicubic"),
            output=_SCORE,
            upstream=("pyiqa/musiq_ava_ckpt-e8d3f067.pth",),
            builder="_build_musiq_ava",
            # The tracer turns MUSIQ's shape arithmetic (round(h * ratio)) into tensors and
            # fails; torch.export keeps the fixed input's sizes as numbers.
            exporter="dynamo",
            notes=(
                f"Fixed input: the frame squashed to {MUSIQ_EDGE} px stands for MUSIQ's "
                "full-resolution scale; the 224 and 384 px scales and the patching are in the "
                "graph. check.native_shift compares with pyiqa on the 2048 px preview as given "
                "(all three scales at the frame's own size and aspect).",
                "AVA's 10-bin distribution, its mean folded into the graph.",
            ),
        ),
        Candidate(
            name="nima",
            kind="aesthetic",
            licence="PolyForm-Noncommercial-1.0.0 (pyiqa code); CC-BY-NC-SA-4.0 (weights)",
            source=(
                "pyiqa 0.1.17 nima (Inception-ResNet-v2, AVA), "
                "chaofengc/IQA-PyTorch-Weights@f480f1d8 NIMA_InceptionV2_ava-b0c77c00.pth"
            ),
            input=InputSpec(299, "shorter_then_centre_crop", 1 / 255, _HALF, _HALF, "bilinear"),
            output=_SCORE,
            upstream=("pyiqa/NIMA_InceptionV2_ava-b0c77c00.pth",),
            builder="_build_nima",
            notes=("AVA's 10-bin distribution, its mean folded into the graph.",),
        ),
        Candidate(
            name="aesthetic-v2-5",
            kind="aesthetic",
            licence="AGPL-3.0 (aesthetic-predictor-v2-5 head); Apache-2.0 (SigLIP so400m)",
            source=(
                "discus0434/aesthetic-predictor-v2-5@c0e15567fa61252cbff43d70c49a8bd27202ca9a "
                "aesthetic_predictor_v2_5.pth on google/siglip-so400m-patch14-384@9fdffc58 "
                "(transformers 5.27.1)"
            ),
            input=InputSpec(384, "squash", 1 / 255, _HALF, _HALF, "bicubic"),
            output=_SCORE,
            upstream=(
                "siglip-so400m/config.json",
                "siglip-so400m/preprocessor_config.json",
                "siglip-so400m/model.safetensors",
                "v2_5/aesthetic_predictor_v2_5.pth",
            ),
            builder="_build_aesthetic_v2_5",
            notes=("MLP on the L2-normalised SigLIP pooled embedding, fused.",),
        ),
        *(
            Candidate(
                name=f"yolo11{size}",
                kind="detection",
                licence="AGPL-3.0 (Ultralytics code and weights)",
                source=f"ultralytics 8.4.246 export; ultralytics/assets v8.3.0 yolo11{size}.pt",
                input=InputSpec(640, "letterbox", 1 / 255, _ZEROS, _ONES, "bilinear", 114),
                output=_detections(nms=True),
                upstream=(f"ultralytics/yolo11{size}.pt",),
                builder="_build_yolo",
                notes=(
                    f"NMS in the graph: class-wise, conf {YOLO_CONF}, IoU {YOLO_IOU}, at most "
                    f"{YOLO_MAX_DET} boxes, padded with zero rows.",
                ),
            )
            for size in ("n", "s")
        ),
    )
}


# --- ONNX Runtime ----------------------------------------------------------------------------


def onnx_session(path: Path, threads: int = 0) -> Any:
    """An ONNX Runtime session on the CPU, telemetry off before the library loads."""
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
    import onnxruntime as ort

    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


# --- watching the network --------------------------------------------------------------------


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]").split("%")[0]).is_loopback
    except ValueError:
        return False


def _lsof_sockets() -> set[str]:
    result = subprocess.run(
        ["lsof", "-nP", "-a", "-p", str(os.getpid()), "-i", "-F", "n"],
        capture_output=True,
        text=True,
        check=False,
    )
    found: set[str] = set()
    for line in result.stdout.splitlines():
        if line.startswith("n") and "->" in line:
            remote = line[1:].split("->", 1)[1]
            if not _is_loopback(remote.rsplit(":", 1)[0]):
                found.add(remote)
    return found


def _proc_sockets() -> set[str]:
    """Remote ends of this process's TCP sockets from ``/proc`` (Linux)."""
    inodes = set()
    for fd in Path("/proc/self/fd").iterdir():
        try:
            link = str(fd.readlink())
        except OSError:
            continue
        if link.startswith("socket:["):
            inodes.add(link[8:-1])
    found: set[str] = set()
    for table in ("tcp", "tcp6"):
        path = Path("/proc/self/net") / table
        if not path.is_file():
            continue
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if len(fields) > 9 and fields[9] in inodes and not fields[2].endswith(":0000"):
                found.add(f"{table} {fields[2]}")
    return found


class NetworkWatch:
    """Records connections this process opens that leave the machine.

    Every ``connect`` made through Python's ``socket`` module, and the process's open
    internet sockets sampled (``lsof`` on macOS, ``/proc`` on Linux) every ``interval``
    seconds, which also sees sockets a native library opens. A native connection opened and
    closed between two samples is missed. The same two views as ``measure_models.py``'s.

    Sockets already open when the watch starts (a download's pooled connection, say) are
    listed apart as ``open_before`` and do not count against a clean run; the run closes the
    pools it knows of before it starts watching.
    """

    def __init__(
        self, interval: float = 0.25, sampler: Callable[[], set[str]] | None = None
    ) -> None:
        self.interval = interval
        self.python_connects: list[str] = []
        self.native: set[str] = set()
        self.before: set[str] = set()
        self.samples = 0
        if sampler is not None:
            self.method = "python socket.connect patched; given sampler"
            self._sampler = sampler
        elif sys.platform.startswith("linux") and Path("/proc/self/net/tcp").exists():
            self.method = "python socket.connect patched; /proc sampled"
            self._sampler = _proc_sockets
        elif shutil.which("lsof"):
            self.method = "python socket.connect patched; lsof sampled"
            self._sampler = _lsof_sockets
        else:
            self.method = "python socket.connect patched; no sampler"
            self._sampler = set
        self._stop = threading.Event()

    def record(self, address: Any) -> None:
        if isinstance(address, tuple) and len(address) >= 2:
            host = str(address[0])
            if not _is_loopback(host):
                self.python_connects.append(f"{host}:{address[1]}")

    def sample(self) -> None:
        self.native |= self._sampler() - self.before
        self.samples += 1

    def _run(self) -> None:
        while not self._stop.is_set():
            self.sample()
            self._stop.wait(self.interval)

    @contextmanager
    def watching(self) -> Iterator[NetworkWatch]:
        real_connect = socket.socket.connect
        real_connect_ex = socket.socket.connect_ex
        watch = self

        def connect(sock: socket.socket, address: Any) -> None:
            watch.record(address)
            real_connect(sock, address)

        def connect_ex(sock: socket.socket, address: Any) -> int:
            watch.record(address)
            return real_connect_ex(sock, address)

        socket.socket.connect = connect  # type: ignore[method-assign,assignment]
        socket.socket.connect_ex = connect_ex  # type: ignore[method-assign,assignment]
        self._stop.clear()
        self.before = self._sampler()
        thread = threading.Thread(target=self._run, name="network-watch", daemon=True)
        thread.start()
        try:
            yield self
        finally:
            self._stop.set()
            thread.join()
            self.sample()
            socket.socket.connect = real_connect  # type: ignore[method-assign]
            socket.socket.connect_ex = real_connect_ex  # type: ignore[method-assign]

    def result(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "samples": self.samples,
            "python_connects": list(self.python_connects),
            "native_sockets": sorted(self.native),
            "open_before": sorted(self.before),
            "clean": not self.python_connects and not self.native,
        }


# --- building each candidate in PyTorch (needs the script's own environment) -----------------


def _import(name: str) -> Any:
    """A module of the script's own environment, imported when first needed."""
    return importlib.import_module(name)


def _fused(forward: Callable[[Any, Any], Any], **parts: Any) -> Any:
    """A ``torch.nn.Module`` holding ``parts`` whose forward is ``forward(module, x)``."""
    torch = _import("torch")
    fused_type = type("Fused", (torch.nn.Module,), {"forward": lambda self, x: forward(self, x)})
    module = fused_type()
    for key, part in parts.items():
        setattr(module, key, part)
    return module.eval()


@contextmanager
def _replaced(owner: Any, attribute: str, value: Any) -> Iterator[None]:
    old = getattr(owner, attribute)
    setattr(owner, attribute, value)
    try:
        yield
    finally:
        setattr(owner, attribute, old)


@dataclass
class Built:
    """A candidate in PyTorch, ready to export and check."""

    #: Takes the prepared input, gives what the ONNX file gives.
    module: Any
    #: The model's own pipeline on a frame, for an aesthetic model: its score.
    native: Callable[[Image.Image], float] | None = None
    #: Patches in force while exporting and running ``module`` (pyiqa's resizing, for one).
    graph: Callable[[], AbstractContextManager[Any]] = nullcontext
    #: Writes the ONNX file, when the model's library exports it itself.
    export: Callable[[Path], None] | None = None
    #: More files written beside the ONNX file: name to path.
    extra_files: dict[str, Path] = field(default_factory=dict)


def _l2(x: Any) -> Any:
    return x / x.norm(dim=-1, keepdim=True)


def _state(path: Path, prefix: str = "") -> dict[str, Any]:
    torch = _import("torch")
    state = torch.load(str(path), map_location="cpu", weights_only=True)
    return {key.removeprefix(prefix): value for key, value in state.items()}


def _mlp(widths: Sequence[int], dropouts: Sequence[float | None]) -> Any:
    """Linear layers of ``widths``, each but the last followed by its dropout, if any."""
    torch = _import("torch")
    layers: list[Any] = []
    for index, (width_in, width_out) in enumerate(itertools.pairwise(widths)):
        layers.append(torch.nn.Linear(width_in, width_out))
        rate = dropouts[index] if index < len(dropouts) else None
        if rate is not None:
            layers.append(torch.nn.Dropout(rate))
    return torch.nn.Sequential(*layers).eval()


def _clip(model_name: str, weights: Path) -> tuple[Any, Callable[[Image.Image], Any]]:
    """OpenAI CLIP's vision tower from open_clip, and open_clip's own preprocessing."""
    open_clip = _import("open_clip")
    # OpenAI's weights need QuickGELU; open_clip picks it from the name for a file.
    model, _, preprocess = open_clip.create_model_and_transforms(
        f"{model_name}-quickgelu", pretrained=str(weights)
    )
    return model.visual.eval(), preprocess


def _clip_head(visual: Any, preprocess: Callable[[Image.Image], Any], head: Any) -> Built:
    module = _fused(lambda m, x: m.head(_l2(m.visual(x))).reshape(-1), visual=visual, head=head)

    def native(image: Image.Image) -> float:
        return float(module(preprocess(image.convert("RGB")).unsqueeze(0))[0])

    return Built(module=module, native=native)


def _build_laion_b32(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    torch = _import("torch")
    visual, preprocess = _clip("ViT-B-32", files["clip-b32/open_clip_model.safetensors"])
    head = torch.nn.Linear(512, 1)
    head.load_state_dict(_state(files["laion/sa_0_4_vit_b_32_linear.pth"]))
    built = _clip_head(visual, preprocess, head.eval())
    numbers = out / "laion-b32-linear-head.npz"
    np.savez(
        numbers,
        weight=head.weight.detach().numpy().reshape(-1).astype(np.float32),
        bias=head.bias.detach().numpy().astype(np.float32),
    )
    built.extra_files["head"] = numbers
    return built


def _build_laion_l14(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    visual, preprocess = _clip("ViT-L-14", files["clip-l14/open_clip_model.safetensors"])
    head = _mlp((768, 1024, 128, 64, 16, 1), (0.2, 0.2, 0.1, None))
    head.load_state_dict(_state(files["laion/sac+logos+ava1-l14-linearMSE.pth"], "layers."))
    return _clip_head(visual, preprocess, head)


def _build_aesthetic_v2_5(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    transformers = _import("transformers")
    folder = files["siglip-so400m/model.safetensors"].parent
    # The checkpoint holds SigLIP's text tower too, which the vision model leaves aside; a
    # vision weight it lacks is a failure, not a warning.
    vision, loading = transformers.SiglipVisionModel.from_pretrained(
        str(folder), attn_implementation="eager", output_loading_info=True
    )
    if loading.get("missing_keys"):
        missing = sorted(loading["missing_keys"])
        raise ConversionError(f"SigLIP's checkpoint lacks {len(missing)} weights: {missing[:5]}")
    vision = vision.eval()
    head = _mlp((1152, 1024, 128, 64, 16, 1), (0.5, 0.5, 0.5, 0.2))
    head.load_state_dict(_state(files["v2_5/aesthetic_predictor_v2_5.pth"], "scoring_head."))
    module = _fused(
        lambda m, x: m.head(_l2(m.vision(pixel_values=x).pooler_output)).reshape(-1),
        vision=vision,
        head=head,
    )
    processor = transformers.SiglipImageProcessor.from_pretrained(str(folder))

    def native(image: Image.Image) -> float:
        pixels = processor(images=image.convert("RGB"), return_tensors="pt")["pixel_values"]
        return float(module(pixels)[0])

    return Built(module=module, native=native)


def _pyiqa_metric(name: str, weights: Path, keys: str | None = "params", **options: Any) -> Any:
    """A pyiqa metric with its own download off and the pinned weights loaded strictly.

    ``keys`` is the entry of the weights file that holds the state, as pyiqa's own loader
    for the model names it.
    """
    pyiqa = _import("pyiqa")
    arch_util = _import("pyiqa.archs.arch_util")
    metric = pyiqa.create_metric(name, device="cpu", pretrained=False, **options)
    arch_util.load_pretrained_network(metric.net, str(weights), True, weight_keys=keys)
    metric.eval()
    return metric


def _pyiqa_native(metric: Any) -> Callable[[Image.Image], float]:
    torchvision = _import("torchvision")

    def native(image: Image.Image) -> float:
        tensor = torchvision.transforms.functional.to_tensor(image.convert("RGB")).unsqueeze(0)
        return float(metric(tensor).reshape(-1)[0])

    return native


def _check_normalisation(net: Any, candidate: Candidate) -> None:
    mean = [float(v) for v in net.default_mean.reshape(-1)]
    std = [float(v) for v in net.default_std.reshape(-1)]
    if not (np.allclose(mean, candidate.input.mean) and np.allclose(std, candidate.input.std)):
        raise ConversionError(
            f"{candidate.name}: pyiqa normalises with mean {mean} and std {std}, the "
            f"candidate's input says {candidate.input.mean} and {candidate.input.std}"
        )


def _build_topiq_iaa(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    topiq = _import("pyiqa.archs.topiq_arch")
    metric = _pyiqa_metric("topiq_iaa", files["pyiqa/cfanet_iaa_ava_swin-393b41b4.pth"])
    net = metric.net
    _check_normalisation(net, candidate)

    @contextmanager
    def graph() -> Iterator[None]:
        # The file takes the frame already squashed to 384 and normalised (InputSpec), so
        # pyiqa's own resize and normalisation step aside.
        identity = SimpleNamespace(resize=lambda x, *args, **kwargs: x)
        with _replaced(topiq, "TF", identity), _replaced(net, "preprocess", lambda x: x):
            yield

    module = _fused(lambda m, x: m.net(x).reshape(-1), net=net)
    return Built(module=module, native=_pyiqa_native(metric), graph=graph)


def _build_musiq_ava(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    metric = _pyiqa_metric(
        "musiq-ava", files["pyiqa/musiq_ava_ckpt-e8d3f067.pth"], keys=None, num_class=10
    )
    # Everything after the fixed-size input is MUSIQ's own: scaling to [-1, 1], the 224 and
    # 384 px scales, patching, and the distribution's mean.
    module = _fused(lambda m, x: m.net(x).reshape(-1), net=metric.net)
    return Built(module=module, native=_pyiqa_native(metric))


def _build_nima(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    metric = _pyiqa_metric("nima", files["pyiqa/NIMA_InceptionV2_ava-b0c77c00.pth"])
    net = metric.net
    _check_normalisation(net, candidate)
    edge = int(net.base_model.default_cfg["input_size"][-1])
    if edge != candidate.input.edge:
        raise ConversionError(f"nima: pyiqa crops to {edge} px, the input says otherwise")

    def graph() -> AbstractContextManager[None]:
        return _replaced(net, "preprocess", lambda x: x)

    module = _fused(lambda m, x: m.net(x).reshape(-1), net=net)
    return Built(module=module, native=_pyiqa_native(metric), graph=graph)


def _build_yolo(candidate: Candidate, files: dict[str, Path], out: Path) -> Built:
    """YOLO11 exported by Ultralytics itself, NMS in the graph.

    The reference is the very module the exporter traces: Ultralytics prepares a copy of the
    model for export (boxes as corners, the head's export switches) and wraps it in its
    ``NMSModel``; that wrapper is caught as it is made and run in PyTorch for the check.
    """
    ultralytics = _import("ultralytics")
    exporter = _import("ultralytics.engine.exporter")
    yolo = ultralytics.YOLO(str(files[candidate.upstream[0]]), task="detect")
    built = Built(module=None)
    made: list[Any] = []

    def catching(model: Any, args: Any) -> Any:
        wrapper = nms_model(model, args)
        made.append(wrapper)
        return wrapper

    nms_model = exporter.NMSModel

    def export(path: Path) -> None:
        with _replaced(exporter, "NMSModel", catching):
            written = yolo.export(
                format="onnx",
                imgsz=candidate.input.edge,
                nms=True,
                conf=YOLO_CONF,
                iou=YOLO_IOU,
                max_det=YOLO_MAX_DET,
                batch=1,
                dynamic=False,
                simplify=True,
                device="cpu",
            )
        if not made:
            raise ConversionError("the exporter made no NMSModel to check against")
        built.module = made[-1].eval()
        shutil.move(str(written), path)

    built.export = export
    return built


def _torch_export(built: Built, path: Path, candidate: Candidate) -> None:
    """Export ``built.module`` at the candidate's fixed input size, as one file."""
    torch = _import("torch")
    dummy = torch.zeros(1, 3, candidate.input.edge, candidate.input.edge)
    options: dict[str, Any] = {
        "input_names": ["image"],
        "output_names": [candidate.output["name"]],
    }
    if candidate.exporter == "dynamo":
        options |= {"dynamo": True, "external_data": False}
    else:
        options |= {"dynamo": False, "opset_version": 17, "do_constant_folding": True}
    with torch.no_grad(), built.graph():
        torch.onnx.export(built.module, (dummy,), str(path), **options)


# --- the run ---------------------------------------------------------------------------------


def _quiet_environment(downloads: Path) -> None:
    """Point the libraries' caches at ``downloads`` and switch off their telemetry and online
    checks, before any of them loads."""
    settings = {
        "ORT_DISABLE_TELEMETRY": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "DO_NOT_TRACK": "1",
        "YOLO_OFFLINE": "1",
        "YOLO_VERBOSE": "False",
        "TORCH_HOME": str(downloads / "torch"),
        "HF_HOME": str(downloads / "huggingface"),
        "YOLO_CONFIG_DIR": str(downloads / "ultralytics-config"),
    }
    for key, value in settings.items():
        os.environ.setdefault(key, value)


def _environment() -> dict[str, Any]:
    versions: dict[str, Any] = {"python": platform.python_version(), "machine": platform.machine()}
    for package in (
        "torch",
        "torchvision",
        "onnx",
        "onnxruntime",
        "open_clip_torch",
        "transformers",
        "timm",
        "pyiqa",
        "ultralytics",
        "numpy",
        "pillow",
    ):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return versions


def _close_download_pools() -> None:
    """Close the Hugging Face client's pooled connections left open by downloads."""
    with suppress(ImportError, AttributeError):
        _import("huggingface_hub.utils").close_session()


def load_photos(folder: Path, edge: int) -> list[tuple[str, str, Image.Image]]:
    """Each JPEG or PNG in ``folder``: its name, SHA-256 and the frame, upright, its longer
    side cut to ``edge`` as a preview's is."""
    photos = []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
        image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        photos.append((path.name, sha256_file(path), image))
    if not photos:
        raise ConversionError(f"no JPEG or PNG photos in {folder}")
    return photos


def _check_aesthetic(
    built: Built, session: Any, candidate: Candidate, photos: Sequence[Any]
) -> dict[str, Any]:
    torch = _import("torch")
    name = str(session.get_inputs()[0].name)
    exported, original, native, seconds = [], [], [], []
    for _, _, image in photos:
        tensor = prepare(image, candidate.input)
        start = time.perf_counter()
        score = float(np.asarray(session.run(None, {name: tensor})[0]).reshape(-1)[0])
        seconds.append(time.perf_counter() - start)
        with torch.no_grad(), built.graph():
            original.append(float(built.module(torch.from_numpy(tensor)).reshape(-1)[0]))
        exported.append(score)
        if built.native is not None:
            with torch.no_grad():
                native.append(built.native(image))
    diffs = [abs(a - b) for a, b in zip(exported, original, strict=True)]
    return {
        "max_diff": max(diffs),
        "score_range": [min(exported), max(exported)],
        "scores": {photo[0]: round(s, 5) for photo, s in zip(photos, exported, strict=True)},
        "native_shift": shift(exported, native) if native else None,
        "native_range": [min(native), max(native)] if native else None,
        "onnx_seconds_median": float(np.median(seconds)),
    }


#: The share of boxes that may go unmatched between the export and PyTorch: a box near the
#: graph's 0.1 confidence can fall either side of it.
UNMATCHED_SHARE = 0.02


def detection_mismatch(check: dict[str, Any]) -> str | None:
    """Why a detector's export fails its check on matching boxes, or ``None`` when it passes.

    The score difference covers matched boxes alone, so an export whose boxes match none of
    PyTorch's (all zeros, a shifted class) would pass on it. A check with no ``matched`` count
    is not a detector's and passes here.
    """
    if "matched" not in check:
        return None
    matched, unmatched = int(check["matched"]), int(check["unmatched"])
    total = matched + unmatched
    if total and matched == 0:
        return f"none of the {total} boxes match between the export and PyTorch"
    if unmatched > max(2, UNMATCHED_SHARE * total):
        return f"{unmatched} of {total} boxes do not match between the export and PyTorch"
    return None


def _check_detection(
    built: Built, session: Any, candidate: Candidate, photos: Sequence[Any]
) -> dict[str, Any]:
    torch = _import("torch")
    name = str(session.get_inputs()[0].name)
    score_diff = box_diff = 0.0
    unmatched = matched = 0
    counts, seconds = [], []
    for _, _, image in photos:
        tensor = prepare(image, candidate.input)
        start = time.perf_counter()
        got = np.asarray(session.run(None, {name: tensor})[0])
        seconds.append(time.perf_counter() - start)
        with torch.no_grad():
            want = built.module(torch.from_numpy(tensor))
        want = np.asarray((want[0] if isinstance(want, tuple | list) else want).numpy())
        if got.shape != want.shape:
            raise ConversionError(f"output shape {got.shape}, PyTorch gives {want.shape}")
        diff = match_detections(want, got)
        score_diff = max(score_diff, diff.max_score_diff)
        box_diff = max(box_diff, diff.max_box_diff)
        matched += diff.matched
        unmatched += diff.unmatched
        counts.append(len(_rows(got)))
    return {
        "max_diff": score_diff,
        "max_box_diff_pixels": box_diff,
        "matched": matched,
        "unmatched": unmatched,
        "boxes_per_photo": [min(counts), max(counts)],
        "score_range": None,
        "onnx_seconds_median": float(np.median(seconds)),
    }


def convert_one(
    candidate: Candidate, photos: Sequence[Any], out: Path, downloads: Path
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Convert and check one candidate: its manifest entry, or its failure record."""

    def failed(reason: str, **details: Any) -> tuple[None, dict[str, Any]]:
        print(f"{candidate.name}: FAILED: {reason}", flush=True)
        record = make_failure(
            candidate.name, candidate.kind, candidate.licence, candidate.source, reason, details
        )
        return None, record

    try:
        files = {key: fetch(UPSTREAM[key], downloads) for key in candidate.upstream}
    except Exception as error:
        return failed(f"download: {error}")
    try:
        built: Built = globals()[candidate.builder](candidate, files, out)
    except Exception as error:
        return failed(f"build in PyTorch: {error}", traceback=traceback.format_exc(limit=4))

    path = out / candidate.file
    _close_download_pools()
    watch = NetworkWatch()
    timings: dict[str, float] = {}
    with watch.watching():
        start = time.perf_counter()
        try:
            if built.export is not None:
                built.export(path)
            else:
                _torch_export(built, path, candidate)
            _import("onnx").checker.check_model(str(path))
        except Exception as error:
            return failed(f"export: {error}", traceback=traceback.format_exc(limit=4))
        timings["export_seconds"] = round(time.perf_counter() - start, 1)
        try:
            session = onnx_session(path)
        except Exception as error:
            return failed(f"ONNX Runtime 1.32 on the CPU would not load it: {error}")
        start = time.perf_counter()
        try:
            checking = _check_aesthetic if candidate.kind == "aesthetic" else _check_detection
            check = checking(built, session, candidate, photos)
        except Exception as error:
            return failed(f"check: {error}", traceback=traceback.format_exc(limit=4))
        timings["check_seconds"] = round(time.perf_counter() - start, 1)
    check.update(timings)
    check["network"] = watch.result()
    check["photos"] = [{"file": name, "sha256": digest} for name, digest, _ in photos]
    check["notes"] = list(candidate.notes)
    check["exporter"] = "ultralytics" if built.export is not None else candidate.exporter
    check["environment"] = _environment()
    for key, extra in built.extra_files.items():
        check[f"{key}_file"] = {
            "file": extra.name,
            "size": extra.stat().st_size,
            "sha256": sha256_file(extra),
        }
    max_diff = float(check.pop("max_diff"))
    if not watch.result()["clean"]:
        print(f"{candidate.name}: the network watch saw a connection: {watch.result()}")
    if max_diff > TOLERANCE:
        return failed(
            f"the export differs from PyTorch by {max_diff:.3g}, over the tolerance {TOLERANCE}",
            max_diff=max_diff,
            file=candidate.file,
            check=check,
        )
    if (unmatched := detection_mismatch(check)) is not None:
        return failed(unmatched, max_diff=max_diff, file=candidate.file, check=check)
    entry = make_entry(
        name=candidate.name,
        kind=candidate.kind,
        file=path,
        licence=candidate.licence,
        source=candidate.source,
        input=candidate.input,
        output=candidate.output,
        max_diff=max_diff,
        check=check,
    )
    print(
        f"{candidate.name}: ok, {entry['size'] / 1e6:.1f} MB, max_diff {max_diff:.2e}, "
        f"scores {check.get('score_range')}",
        flush=True,
    )
    return entry, None


def convert(
    names: Sequence[str], photos_folder: Path, out: Path, downloads: Path, edge: int
) -> int:
    _quiet_environment(downloads)
    torch = _import("torch")
    torch.set_grad_enabled(False)
    out.mkdir(parents=True, exist_ok=True)
    photos = load_photos(photos_folder, edge)
    print(f"{len(photos)} photos from {photos_folder}", flush=True)
    status = 0
    for name in names:
        candidate = CANDIDATES[name]
        print(f"--- {name}", flush=True)
        entry, failure = convert_one(candidate, photos, out, downloads)
        existing = read_manifest(out, verify_files=False) if (out / MANIFEST).exists() else None
        manifest = merge(
            existing, [entry] if entry else [], [failure] if failure else [], _environment()
        )
        write_manifest(out, manifest)
        status = status or (1 if failure else 0)
        gc.collect()
    return status


def _default_out() -> Path:
    return Path.home() / ".cache" / "image-roll-convert" / "converted"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list the candidates")
    converting = commands.add_parser("convert", help="convert and check candidates")
    converting.add_argument("--photos", type=Path, required=True)
    converting.add_argument("--out", type=Path, default=_default_out())
    converting.add_argument("--downloads", type=Path, default=None)
    converting.add_argument("--candidate", action="append", choices=list(CANDIDATES), default=None)
    converting.add_argument("--preview-edge", type=int, default=2048)
    verifying = commands.add_parser("verify", help="check the manifest and hash every file")
    verifying.add_argument("--out", type=Path, default=_default_out())
    args = parser.parse_args(argv)

    if args.command == "list":
        for candidate in CANDIDATES.values():
            print(f"{candidate.name:20} {candidate.kind:10} {candidate.licence}")
            print(f"{'':31} {candidate.source}")
        return 0
    if args.command == "verify":
        try:
            manifest = read_manifest(args.out)
        except ManifestError as error:
            print(f"manifest: {error}", file=sys.stderr)
            return 1
        for entry in manifest["candidates"]:
            print(
                f"{entry['name']:20} {entry['kind']:10} {entry['size'] / 1e6:9.1f} MB "
                f"max_diff {entry['max_diff']:.2e}"
            )
        for failure in manifest["failed"]:
            print(f"{failure['name']:20} FAILED: {failure['reason']}")
        return 0
    downloads = args.downloads or args.out.parent / "downloads"
    return convert(
        args.candidate or list(CANDIDATES), args.photos, args.out, downloads, args.preview_edge
    )


if __name__ == "__main__":
    sys.exit(main())
