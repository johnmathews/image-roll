"""Model files and sessions for the analysis tests: tiny real ONNX models, and fakes.

The ``onnx`` package is not a dependency, so :func:`identity_model` and :func:`mean_model` write
the protobuf by hand. The fakes stand in for ONNX Runtime and for real model files:
:class:`FakeOpener` opens a :class:`FakeSession` for any pinned file and notes when each one is
freed, so a test can see that a run holds one model signal's sessions at a time.
:class:`FakeSignalPass` is a signal pass whose readings and shared results are made to order,
and :class:`FakeLookAlikes` a look-alike pass whose embeddings are. No fake reads a model file.
"""

from __future__ import annotations

import hashlib
import struct
import weakref
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.model_passes import Measure, Shared
from image_roll.analysis.models import ModelFile, OnnxSession
from image_roll.analysis.signals import Reading, Weighted

# --- a tiny ONNX model, written by hand ------------------------------------------------------
#
# One Identity node passes a float[1] input ``x`` through to its output ``y``.


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        if not value:
            out.append(byte)
            return bytes(out)
        out.append(byte | 0x80)


def _field(number: int, value: int | bytes) -> bytes:
    """One protobuf field: a varint for an int, length-delimited for bytes."""
    if isinstance(value, int):
        return _varint(number << 3) + _varint(value)
    return _varint(number << 3 | 2) + _varint(len(value)) + value


def identity_model(opset: int = 13) -> bytes:
    """The model, importing the default domain at ``opset``."""
    float_1 = _field(1, _field(1, 1) + _field(2, _field(1, _field(1, 1))))  # TypeProto
    x = _field(1, b"x") + _field(2, float_1)  # ValueInfoProto
    y = _field(1, b"y") + _field(2, float_1)
    node = _field(1, b"x") + _field(2, b"y") + _field(4, b"Identity")  # NodeProto
    graph = _field(1, node) + _field(2, b"tiny") + _field(11, x) + _field(12, y)  # GraphProto
    return _field(1, 8) + _field(7, graph) + _field(8, _field(2, opset))  # IR 8


TINY = identity_model()


def _float_tensor(name: str, dims: Sequence[int]) -> bytes:
    """A ValueInfoProto of a float tensor ``name`` of shape ``dims``."""
    shape = b"".join(_field(1, _field(1, dim)) for dim in dims)  # TensorShapeProto
    return _field(1, name.encode()) + _field(2, _field(1, _field(1, 1) + _field(2, shape)))


def mean_model(
    *, feed: str = "image", shape: Sequence[int] = (1, 3, 299, 299), output: str, offset: float
) -> bytes:
    """A model whose float[1] ``output`` is the mean of its float input ``feed``, plus ``offset``.

    Three nodes at opset 13: ReduceMean over every axis but the first, keeping none of them, a
    Constant holding ``offset``, and an Add of the two.
    """
    axes = b"".join(_field(8, axis) for axis in range(1, len(shape)))
    reduce = (
        _field(1, feed.encode())
        + _field(2, b"mean")
        + _field(4, b"ReduceMean")
        + _field(5, _field(1, b"axes") + axes + _field(20, 7))  # INTS
        + _field(5, _field(1, b"keepdims") + _field(3, 0) + _field(20, 2))  # INT
    )
    tensor = _field(1, 1) + _field(2, 1) + _field(9, struct.pack("<f", offset))  # TensorProto
    constant = (
        _field(2, b"offset")
        + _field(4, b"Constant")
        + _field(5, _field(1, b"value") + _field(5, tensor) + _field(20, 4))  # TENSOR
    )
    add = _field(1, b"mean") + _field(1, b"offset") + _field(2, output.encode()) + _field(4, b"Add")
    graph = (
        _field(1, reduce)
        + _field(1, constant)
        + _field(1, add)
        + _field(2, b"mean")
        + _field(11, _float_tensor(feed, shape))
        + _field(12, _float_tensor(output, (1,)))
    )
    return _field(1, 8) + _field(7, graph) + _field(8, _field(2, 13))


def constant_model(
    input_name: str, input_shape: Sequence[int], outputs: Mapping[str, NDArray[np.float32]]
) -> bytes:
    """A model of one float input it ignores, answering each of ``outputs`` with its array.

    Each output is an initializer passed through an Identity node, so ONNX Runtime answers it
    by name as a real model's output, whatever the input holds.
    """
    nodes = b""
    initializers = b""
    declared = b""
    for name, value in outputs.items():
        array = np.ascontiguousarray(value, dtype="<f4")
        stored = f"{name}_value".encode()
        dims = b"".join(_field(1, size) for size in array.shape)
        initializers += _field(
            5, dims + _field(2, 1) + _field(8, stored) + _field(9, array.tobytes())
        )
        nodes += _field(1, _field(1, stored) + _field(2, name.encode()) + _field(4, b"Identity"))
        declared += _field(12, _float_tensor(name, array.shape))
    feed = _field(11, _float_tensor(input_name, input_shape))
    graph = nodes + _field(2, b"constant") + initializers + feed + declared
    return _field(1, 8) + _field(7, graph) + _field(8, _field(2, 13))  # IR 8, opset 13


def pinned(name: str, data: bytes, url: str = "http://unused.invalid/") -> ModelFile:
    """A pinned file for ``data``: its size and SHA-256, under ``name``."""
    return ModelFile(
        name=name,
        url=url,
        sha256=hashlib.sha256(data).hexdigest(),
        size=len(data),
        licence="test data",
    )


def fake_file(name: str, size: int = 64) -> ModelFile:
    """A pinned file no session ever reads: only its name and size matter."""
    return pinned(name, bytes(size))


def place(directory: Path, *files: ModelFile) -> None:
    """Write each file at its pinned size, which is all a run checks before it opens one."""
    directory.mkdir(parents=True, exist_ok=True)
    for file in files:
        file.path(directory).write_bytes(bytes(file.size))


# --- fakes -----------------------------------------------------------------------------------


class FakeSession:
    """Stands in for an ONNX Runtime session of one file. It runs nothing."""

    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        return []

    def get_inputs(self) -> list[Any]:
        return []

    def get_outputs(self) -> list[Any]:
        return []


class FakeOpener:
    """Opens a :class:`FakeSession` for each file, and notes each load and each release.

    A release is noted when the session is freed, once nothing refers to it any longer: the
    same moment ONNX Runtime would give its memory back.
    """

    def __init__(self) -> None:
        #: ``("load", name)`` and ``("release", name)``, in order.
        self.events: list[tuple[str, str]] = []
        #: The file's name, the folder and the thread count of each open.
        self.calls: list[tuple[str, Path, int]] = []
        #: The names of the sessions open now.
        self.live: set[str] = set()

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        self.calls.append((file.name, directory, threads))
        self.events.append(("load", file.name))
        self.live.add(file.name)
        session = FakeSession(file.name)
        weakref.finalize(session, self._released, file.name)
        return session

    def _released(self, name: str) -> None:
        self.events.append(("release", name))
        self.live.discard(name)


type Scorer = Callable[[Image.Image], float | None]


class FakeModelSignal:
    """A model signal over fake sessions.

    ``score`` turns each preview into a score, or ``None`` for no reading. Below 0.5 the
    reading carries the reason ``"<name> low"``. The signal notes what each load was given,
    the size of each preview it measured and which sessions were open while it did.
    """

    def __init__(
        self,
        name: str,
        files: tuple[ModelFile, ...],
        *,
        opener: FakeOpener,
        default_weight: float = 0.0,
        score: Scorer = lambda _preview: 0.5,
    ) -> None:
        self.name = name
        self.files = files
        self.default_weight = default_weight
        self._opener = opener
        self._score = score
        #: The names of the sessions each load was given, in order.
        self.loads: list[list[str]] = []
        #: The size of each preview measured, in order.
        self.sizes: list[tuple[int, int]] = []
        #: The sessions open while each preview was measured.
        self.live: list[frozenset[str]] = []

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], Reading | None]:
        self.loads.append(
            [session.name for session in sessions if isinstance(session, FakeSession)]
        )

        def measure(preview: Image.Image) -> Reading | None:
            # The sessions stay with the measure, as a real model signal's do.
            assert len(sessions) == len(self.files)
            assert preview.mode == "RGB"
            self.sizes.append(preview.size)
            self.live.append(frozenset(self._opener.live))
            score = self._score(preview)
            if score is None:
                return None
            reasons = (f"{self.name} low",) if score < 0.5 else ()
            return Reading(value=10.0 * score, score=score, reasons=reasons)

        return measure


def in_turn(*scores: float | None) -> Scorer:
    """A scorer that gives ``scores`` to the previews in the order it sees them."""
    left = list(scores)
    return lambda _preview: left.pop(0)


@dataclass(frozen=True, slots=True)
class Weight:
    """A reading a signal pass declares: its name and default weight, a ``Weighted``."""

    name: str
    default_weight: float = 0.0


#: What a :class:`FakeSignalPass` makes of one preview and its shot's shared results.
type Look = Measure


def says_nothing(_preview: Image.Image, _shared: Shared) -> Mapping[str, Reading]:
    """A look with no reading and nothing to hand on."""
    return {}


class FakeSignalPass:
    """A signal pass over fake sessions.

    ``look`` turns each preview and its shot's shared results into the pass's readings by name,
    and may read or hand on shared results through them. The pass notes what each load was
    given, the size of each preview it measured and which sessions were open while it did.
    """

    def __init__(
        self,
        name: str,
        files: tuple[ModelFile, ...],
        *,
        opener: FakeOpener,
        readings: Sequence[Weighted] = (),
        reads: Sequence[str] = (),
        gives: Sequence[str] = (),
        reads_preview: bool = True,
        look: Look = says_nothing,
    ) -> None:
        self.name = name
        self.files = files
        self.readings: tuple[Weighted, ...] = tuple(readings)
        self.reads: tuple[str, ...] = tuple(reads)
        self.gives: tuple[str, ...] = tuple(gives)
        self.reads_preview = reads_preview
        self._opener = opener
        self._look = look
        #: The names of the sessions each load was given, in order.
        self.loads: list[list[str]] = []
        #: The size of each preview measured, in order.
        self.sizes: list[tuple[int, int]] = []
        #: The sessions open while each preview was measured.
        self.live: list[frozenset[str]] = []

    def load(self, sessions: Sequence[OnnxSession]) -> Measure:
        self.loads.append(
            [session.name for session in sessions if isinstance(session, FakeSession)]
        )

        def measure(preview: Image.Image, shared: Shared) -> Mapping[str, Reading]:
            # The sessions stay with the measure, as a real pass's do.
            assert len(sessions) == len(self.files)
            assert preview.mode == "RGB"
            self.sizes.append(preview.size)
            self.live.append(frozenset(self._opener.live))
            return self._look(preview, shared)

        return measure


def unit(degrees: float) -> NDArray[np.float32]:
    """A unit vector at ``degrees`` in a plane: two have the cosine of their angle as similarity."""
    radians = np.radians(degrees)
    return np.asarray([np.cos(radians), np.sin(radians), 0.0, 0.0], dtype=np.float32)


class FakeLookAlikes:
    """A look-alike pass over fake sessions, giving the previews ``angles`` in the order it sees
    them, each as a :func:`unit` vector. It notes the size of each preview and the sessions
    open while it measured it.
    """

    def __init__(
        self,
        files: tuple[ModelFile, ...],
        *,
        opener: FakeOpener,
        angles: Sequence[float],
        name: str = "look_alikes",
    ) -> None:
        self.name = name
        self.files = files
        self._opener = opener
        self._angles = list(angles)
        #: The size of each preview measured, in order.
        self.sizes: list[tuple[int, int]] = []
        #: The sessions open while each preview was measured.
        self.live: list[frozenset[str]] = []

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], NDArray[np.float32]]:
        def measure(preview: Image.Image) -> NDArray[np.float32]:
            assert len(sessions) == len(self.files)
            assert preview.mode == "RGB"
            self.sizes.append(preview.size)
            self.live.append(frozenset(self._opener.live))
            return unit(self._angles.pop(0))

        return measure
