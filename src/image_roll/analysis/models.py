"""The model files analysis runs: pinned, fetched once at install, opened on the CPU.

Each file is pinned by URL, SHA-256 and size in :data:`MODEL_FILES` (ADR-0026). ``image-roll
models fetch`` downloads them into ``Settings.models_dir`` and checks each one. Analysis never
downloads: :func:`open_session` refuses a file that is missing or the wrong size, and names the
command that fetches it. ``docs/analysis.md`` §11 describes the store.

ONNX Runtime is imported inside :func:`open_session` only, after its telemetry is switched off,
so importing this module (as the health check does) loads no runtime.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import re
import stat
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import IO, Any, Protocol

from image_roll import __version__
from image_roll.analysis.errors import ModelFileError
from image_roll.config import ENV_MODELS_DIR


@dataclass(frozen=True, slots=True)
class ModelFile:
    """One pinned file: where it comes from, what it must hash to, and its licence."""

    #: The file's name in ``Settings.models_dir``.
    name: str
    url: str
    sha256: str
    #: Its size in bytes, which opening a session checks.
    size: int
    licence: str

    def path(self, directory: Path) -> Path:
        return directory / self.name


#: The release of image-roll that holds the face models, with Google's LICENSE and NOTICE.
_RELEASE = "https://github.com/johnmathews/image-roll/releases/download/models-2026-12-17/"
#: The release that holds NIMA, with its LICENSE and NOTICE (it has no public ONNX file).
_RELEASE_COMPOSITION = (
    "https://github.com/johnmathews/image-roll/releases/download/models-2026-12-18/"
)
_FACE_LICENCE = (
    "Apache-2.0: Google MediaPipe Face Landmarker, copyright Google LLC, converted to ONNX by "
    "QtMeshEditor (fernandotonon/QtMeshEditor-models, commit 7cd04bae, mocap/face/). The "
    "release models-2026-12-17 carries Google's LICENSE and a NOTICE."
)

#: CLIP ViT-B/32's vision tower, Transformers.js's ONNX export at a fixed commit (look-alikes).
CLIP_VISION = ModelFile(
    name="clip_b32_vision.onnx",
    url="https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/"
    "6b7c523703ae26e39be4b03774966f8571c7f523/onnx/vision_model.onnx",
    sha256="fd6e1402a588279d1723c7534d4bcba5bc0b14b47dfab0e46f8c47b8270d7d40",
    size=351685709,
    licence="MIT: Xenova/clip-vit-base-patch32's tag and OpenAI's CLIP repository. "
    "openai/clip-vit-base-patch32's own card states none.",
)

#: U²-Net, rembg's release asset (the subject's mask).
U2NET = ModelFile(
    name="u2net.onnx",
    url="https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx",
    sha256="8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491",
    size=175997641,
    licence="Apache-2.0: the U-2-Net repository (xuebinqin/U-2-Net). The weights state no "
    "licence of their own. The ONNX export is rembg's release asset, and rembg is MIT.",
)

#: MediaPipe Face Landmarker's three models as ONNX (closed eyes): faces, then landmarks,
#: then blendshapes.
FACE_DETECTOR = ModelFile(
    name="mediapipe_face_detector.onnx",
    url=_RELEASE + "mediapipe_face_detector.onnx",
    sha256="02a04d5d37c3558dc4d5274f7f8f0f0f01ac94e46c5ffb2cee82395d47e23181",
    size=418437,
    licence=_FACE_LICENCE,
)
FACE_LANDMARKS = ModelFile(
    name="mediapipe_face_landmarks.onnx",
    url=_RELEASE + "mediapipe_face_landmarks.onnx",
    sha256="d16e5a55e6a480284d468ee32469692464049518c311662ab3956681de31e3e9",
    size=4920979,
    licence=_FACE_LICENCE,
)
FACE_BLENDSHAPES = ModelFile(
    name="mediapipe_face_blendshapes.onnx",
    url=_RELEASE + "mediapipe_face_blendshapes.onnx",
    sha256="37cf54d3ccf671f8936427437a1a0b627799e16f20439de3cc35aa189ad40c66",
    size=1094706,
    licence=_FACE_LICENCE,
)

#: D-FINE-S (COCO), the onnx-community export at a fixed commit: supporting subjects (#81, G1).
DFINE_S = ModelFile(
    name="dfine_s.onnx",
    url="https://huggingface.co/onnx-community/dfine_s_coco-ONNX/resolve/"
    "a3cf03147a9b86c78475139115c8ac142577352d/onnx/model.onnx",
    sha256="cd8a49a945feda6d28c6304ae8ae85c2759ba1d78a5a83a22c5ce8db82ef7238",
    size=41535197,
    licence="Apache-2.0: ustc-community/dfine-small-coco's card and D-FINE's repository "
    "(Peterande/D-FINE). The onnx-community export's card states none of its own.",
)

#: MiDaS v2.1 small, the official ONNX export in the isl-org/MiDaS release ``v2_1`` (depth).
MIDAS_SMALL = ModelFile(
    name="midas_v21_small.onnx",
    url="https://github.com/isl-org/MiDaS/releases/download/v2_1/model-small.onnx",
    sha256="2d8c6cb8f415229daf1eb041024208e2608c9f98e17c81cc7c6ecb449c56fd58",
    size=66764249,
    licence="MIT: the isl-org/MiDaS repository, whose v2_1 release holds this ONNX export.",
)

#: NIMA (Inception-ResNet-v2, trained on AVA) as ONNX: the aesthetic score. No public ONNX
#: file exists, so ``scripts/convert_candidates.py`` exported pyiqa's model and image-roll
#: hosts the result. Its input is 299 px, and its output ``score`` is 1 to 10.
NIMA = ModelFile(
    name="nima.onnx",
    url=_RELEASE_COMPOSITION + "nima.onnx",
    sha256="84a654c9c16b223013761b2a6a527bb3496f594dd0a9850e4d25ddfb1ffbf6bc",
    size=217349881,
    licence="CC-BY-NC-SA-4.0 for the weights (chaofengc/IQA-PyTorch-Weights at commit "
    "f480f1d8, NIMA_InceptionV2_ava-b0c77c00.pth), PolyForm-Noncommercial-1.0.0 for the "
    "pyiqa 0.1.17 code that built the graph. The release models-2026-12-18 carries both "
    "licences and a NOTICE. Non-commercial use only; John chose it knowing so (D19).",
)

#: Every file analysis needs, in the order ``models fetch`` and ``models check`` list them.
MODEL_FILES: tuple[ModelFile, ...] = (
    CLIP_VISION,
    U2NET,
    FACE_DETECTOR,
    FACE_LANDMARKS,
    FACE_BLENDSHAPES,
    DFINE_S,
    MIDAS_SMALL,
    NIMA,
)

# CLIP's input, from the export's preprocessor_config.json at the commit above. The values are
# all it holds, so they live here and the JSON is not fetched: resize the shorter edge to
# 224 px (bicubic), crop the centre 224 by 224, scale to 0..1, then normalise per channel.
CLIP_EDGE = 224
CLIP_MEAN: tuple[float, float, float] = (0.48145466, 0.4578275, 0.40821073)
CLIP_STD: tuple[float, float, float] = (0.26862954, 0.26130258, 0.27577711)

# D-FINE-S's input, from the export's preprocessor_config.json at the commit above (444 bytes,
# SHA-256 cd38cd59999e7a95d68e487fbe5132df3d4e5c32a0836add57e6126ba0c4eaf1), which is not
# fetched: squash the whole frame to 640 by 640 (bilinear), scale to 0..1, no normalising
# (``do_normalize`` is false). The outputs are ``logits`` and ``pred_boxes``.
DFINE_EDGE = 640

# MiDaS small's input, from MiDaS's own run_onnx.py as the measuring harness used it: squash the
# frame to 256 by 256 (bicubic), scale to 0..1, then normalise with ImageNet's mean and spread.
# The output is relative inverse depth: larger is nearer.
MIDAS_EDGE = 256
MIDAS_MEAN: tuple[float, float, float] = (0.485, 0.456, 0.406)
MIDAS_STD: tuple[float, float, float] = (0.229, 0.224, 0.225)

# NIMA's input, from the conversion's manifest: resize the shorter edge to 299 px (bilinear),
# crop the centre 299 by 299, scale to 0..1, then mean and spread of 0.5 per channel. The
# output ``score``, shape [1], is 1 to 10, higher better, the AVA ten-bin mean folded in.
NIMA_EDGE = 299
NIMA_MEAN: tuple[float, float, float] = (0.5, 0.5, 0.5)
NIMA_STD: tuple[float, float, float] = (0.5, 0.5, 0.5)

#: How long a fetch waits on the server for each read before it gives up, in seconds.
FETCH_TIMEOUT = 60.0
_CHUNK = 1 << 20
#: The command that puts every file right, for each hint.
FETCH_COMMAND = "image-roll models fetch"


# --- checking --------------------------------------------------------------------------------


class ModelState(StrEnum):
    PRESENT = "present"
    MISSING = "missing"
    WRONG = "wrong"


@dataclass(frozen=True, slots=True)
class ModelCheck:
    """What one look at a model file found."""

    file: ModelFile
    state: ModelState
    #: What is wrong, in words, for a file that is wrong. Empty otherwise.
    detail: str = ""


def check_size(file: ModelFile, directory: Path) -> ModelCheck:
    """Whether the file is there with its pinned size. Reads no byte of it, and never raises."""
    try:
        found = file.path(directory).stat()
    except (FileNotFoundError, NotADirectoryError):
        return ModelCheck(file, ModelState.MISSING)
    except OSError as error:
        return ModelCheck(file, ModelState.WRONG, _unreadable(error))
    if not stat.S_ISREG(found.st_mode):
        return ModelCheck(file, ModelState.WRONG, "not a file")
    if found.st_size != file.size:
        return ModelCheck(file, ModelState.WRONG, f"{found.st_size} bytes, expected {file.size}")
    return ModelCheck(file, ModelState.PRESENT)


def check_file(file: ModelFile, directory: Path) -> ModelCheck:
    """Whether the file is there and right: its size first, then its SHA-256."""
    sized = check_size(file, directory)
    if sized.state is not ModelState.PRESENT:
        return sized
    digest = hashlib.sha256()
    try:
        with file.path(directory).open("rb") as source:
            while chunk := source.read(_CHUNK):
                digest.update(chunk)
    except OSError as error:
        return ModelCheck(file, ModelState.WRONG, _unreadable(error))
    got = digest.hexdigest()
    if got != file.sha256:
        return ModelCheck(file, ModelState.WRONG, f"SHA-256 {got}, expected {file.sha256}")
    return sized


def _unreadable(error: OSError) -> str:
    return f"cannot be read: {error.strerror or error}"


def not_ready(directory: Path, files: Sequence[ModelFile] = MODEL_FILES) -> list[str]:
    """The names of the files that are missing or the wrong size. Hashes nothing."""
    return [
        file.name for file in files if check_size(file, directory).state is not ModelState.PRESENT
    ]


# --- fetching --------------------------------------------------------------------------------


def fetch_file(
    file: ModelFile, directory: Path, *, force: bool = False, timeout: float = FETCH_TIMEOUT
) -> bool:
    """Download the file unless it is present and right. True when it was downloaded.

    The download goes to a temporary name in ``directory`` and is renamed into place only
    once its size and SHA-256 match. A file at the final name that fails its check is removed
    first, so a failed fetch leaves nothing there for a session to open. With ``force`` a
    present file is downloaded again, and it stays until the new copy has passed.
    """
    target = file.path(directory)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        _remove_stale_parts(file, directory)
        found = check_file(file, directory)
        if found.state is ModelState.PRESENT and not force:
            return False
        if found.state is ModelState.WRONG and not target.is_dir():
            target.unlink()
        handle, temporary = tempfile.mkstemp(dir=directory, prefix=_part_prefix(file))
        part = Path(temporary)
        try:
            with os.fdopen(handle, "wb") as out:
                size, got = _download(file, out, timeout)
                _verify(file, size, got)
                out.flush()
                os.fsync(out.fileno())
            part.chmod(0o644)
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
    except OSError as error:
        raise ModelFileError(
            f"Couldn't write {file.name} in {directory}: {error.strerror or error}.",
            hint=f"Check that the folder can be made and written to by the user running "
            f"image-roll, or set {ENV_MODELS_DIR} to one that can.",
        ) from error
    return True


def _part_prefix(file: ModelFile) -> str:
    """The start of a download's temporary name, as ``mkstemp`` is given it."""
    return f".{file.name}."


def _remove_stale_parts(file: ModelFile, directory: Path) -> None:
    """Remove the temporary files a fetch of ``file`` killed part way left in ``directory``.

    Only names of ``mkstemp``'s shape for this file's prefix are touched: the prefix, then
    eight of its characters, lower-case letters, digits and the underscore.
    """
    shape = re.compile(re.escape(_part_prefix(file)) + r"[a-z0-9_]{8}")
    for path in directory.iterdir():
        if shape.fullmatch(path.name) and path.is_file() and not path.is_symlink():
            path.unlink(missing_ok=True)


def _download(file: ModelFile, out: IO[bytes], timeout: float) -> tuple[int, str]:
    """Stream the file into ``out``. Its size and SHA-256 as downloaded."""
    request = urllib.request.Request(file.url, headers={"User-Agent": f"image-roll/{__version__}"})
    digest = hashlib.sha256()
    size = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            while chunk := _read(file, response):
                size += len(chunk)
                if size > file.size:
                    raise ModelFileError(
                        f"Couldn't fetch {file.name}: the download from {file.url} is larger "
                        f"than the {file.size} bytes expected. The download was not kept.",
                        hint=_changed_hint(),
                    )
                digest.update(chunk)
                out.write(chunk)
    except urllib.error.HTTPError as error:
        with error:  # It holds the connection.
            why = f"the server answered HTTP {error.code} {error.reason}"
            raise _unreachable(file, why) from error
    except urllib.error.URLError as error:
        raise _unreachable(file, str(error.reason)) from error
    except (TimeoutError, ConnectionError, http.client.HTTPException) as error:
        raise _unreachable(file, str(error) or type(error).__name__) from error
    return size, digest.hexdigest()


def _read(file: ModelFile, response: IO[bytes]) -> bytes:
    """The next chunk of the body. A broken link while it comes is a failed download.

    Only the read is guarded, so an error writing the chunk stays a write error.
    """
    try:
        return response.read(_CHUNK)
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "strerror", None) or str(error) or type(error).__name__
        raise ModelFileError(
            f"Couldn't download {file.name} from {file.url}: {reason}. The download was not kept.",
            hint=f"Check the network, then run {FETCH_COMMAND} again.",
        ) from error


def _verify(file: ModelFile, size: int, got: str) -> None:
    if size != file.size:
        raise ModelFileError(
            f"Couldn't fetch {file.name}: the download was {size} bytes, and {file.size} were "
            "expected. The download was not kept.",
            hint=_changed_hint(),
        )
    if got != file.sha256:
        raise ModelFileError(
            f"Couldn't fetch {file.name}: the download's SHA-256 is {got}, and {file.sha256} "
            "was expected. The download was not kept.",
            hint=_changed_hint(),
        )


def _unreachable(file: ModelFile, reason: str) -> ModelFileError:
    host = urllib.parse.urlsplit(file.url).hostname or file.url
    return ModelFileError(
        f"Couldn't fetch {file.name} from {file.url}: {reason}.",
        hint=f"Check that this machine can reach {host}, then run {FETCH_COMMAND} again.",
    )


def _changed_hint() -> str:
    return (
        f"Run {FETCH_COMMAND} again. If it fails the same way, the file at that address is no "
        "longer the one image-roll pins, and the pin needs a reviewed change."
    )


# --- opening ---------------------------------------------------------------------------------


class OnnxSession(Protocol):
    """The part of ``onnxruntime.InferenceSession`` analysis uses."""

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        """Run the model. One array per output asked for, or per output when ``None``."""

    def get_inputs(self) -> list[Any]:
        """The model's inputs, each with a ``name``, ``shape`` and ``type``."""

    def get_outputs(self) -> list[Any]:
        """The model's outputs, as :meth:`get_inputs` describes them."""


def open_session(file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
    """An ONNX Runtime session on the CPU for ``file``, with ONNX Runtime's telemetry off.

    It refuses a file that is missing or the wrong size. It reads the size only: hashing a
    model of hundreds of MB at every open is too slow, so ``image-roll models check`` hashes.
    A file of the right size that ONNX Runtime cannot parse is damaged, and is refused with the
    hint to fetch it again. Any other load error is refused with ONNX Runtime's own message and
    a hint about memory and the runtime's version (:func:`_is_damage` tells them apart).

    ``threads`` is the session's intra-op thread count. Everything else is fixed as it was
    measured (journal 261217-model-measurements): one inter-op thread, sequential execution,
    no spinning while idle, the CPU provider alone.
    """
    if threads < 1:
        raise ValueError(f"a session needs at least one thread, not {threads}")
    found = check_size(file, directory)
    if found.state is not ModelState.PRESENT:
        detail = f": {found.detail}" if found.detail else ""
        raise ModelFileError(
            f"Couldn't open the model {file.name}: it is {found.state} in {directory}{detail}.",
            hint=f"Fetch the model files, then analyse again: {FETCH_COMMAND}",
        )
    # ONNX Runtime reads the variable when it loads, so it is set before the first import.
    # The call covers a runtime that something else imported first.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    import onnxruntime as ort

    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    options.add_session_config_entry("session.inter_op.allow_spinning", "0")
    try:
        session: OnnxSession = ort.InferenceSession(
            str(file.path(directory)), sess_options=options, providers=["CPUExecutionProvider"]
        )
    except Exception as error:
        said = str(error) or type(error).__name__
        if _is_damage(error):
            raise ModelFileError(
                f"Couldn't open the model {file.name} in {directory}: it is the right size but "
                f"could not be loaded, so it is damaged. ONNX Runtime said: {said}",
                hint=f"Fetch it again, then analyse again: {FETCH_COMMAND} --force",
            ) from error
        # Out of memory, an opset or IR version this runtime lacks, ...: fetching the file
        # again would not help.
        raise ModelFileError(
            f"Couldn't open the model {file.name} in {directory}: ONNX Runtime "
            f"{ort.__version__} could not load it. It said: {said}",
            hint="Check that the machine has memory free for the model, and that the "
            "installed ONNX Runtime is the version ADR-0026 pins, then analyse again.",
        ) from error
    return session


def _is_damage(error: Exception) -> bool:
    """Whether ONNX Runtime's error means the file's bytes are wrong, not the machine.

    Measured on ONNX Runtime 1.32 with files of a model's own size whose bytes were cut
    short, zeroed or flipped: the protobuf does not parse (``InvalidProtobuf``), the graph
    it holds is invalid (``InvalidGraph``, or ``InvalidArgument`` while loading the model),
    or a name in it is not UTF-8 (``UnicodeDecodeError``). Any other error, out of memory
    or an opset the runtime lacks (``Fail``), is not the file's fault.
    """
    from onnxruntime.capi import onnxruntime_pybind11_state as state

    if isinstance(error, (state.InvalidProtobuf, state.InvalidGraph, UnicodeDecodeError)):
        return True
    return isinstance(error, state.InvalidArgument) and "Load model from" in str(error)
