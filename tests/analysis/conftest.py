"""Rolls of generated images for the analysis tests, and the guard that keeps them offline.

Every image is made here with Pillow and numpy: no camera file is involved.
A roll is written under ``settings.inbox/<roll>/``, made read-only like a real
ingested roll, and catalogued with ``Catalogue.create_roll``.

No analysis test reaches the network (:func:`no_network`). The fetch tests talk to a server
of their own on 127.0.0.1, and they ask the guard for that address alone.
"""

from __future__ import annotations

import hashlib
import io
import socket
import stat
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

import av
import numpy as np
import pillow_heif
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from image_roll.analysis import cli as analysis_cli
from image_roll.analysis import run as analysis_run
from image_roll.catalogue.models import (
    FileKind,
    FileMetadata,
    Roll,
    ScannedFile,
    ShotDraft,
    ShotShape,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.dng import dng_bytes

#: The capture time of the first frame of every test roll.
T0 = datetime(2026, 12, 1, 10, 0, 0)

SIZE = (320, 240)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


# --- no network ----------------------------------------------------------------------------

#: The one address a test may connect to, and only after :meth:`NetworkGuard.allow_loopback`.
LOOPBACK = "127.0.0.1"


class NetworkRefusedError(OSError):
    """An analysis test tried to connect somewhere it may not."""


class NetworkGuard:
    """Refuses every connection a test makes, except to 127.0.0.1 once a test allows it.

    A socket of the machine's own (``AF_UNIX``) is no network and is let through.
    """

    def __init__(self) -> None:
        self.loopback = False
        #: Every address refused, in order.
        self.refused: list[object] = []

    def allow_loopback(self) -> None:
        """Let this test connect to :data:`LOOPBACK`, for a server it runs itself."""
        self.loopback = True

    def check(self, family: int, address: object) -> None:
        if family == getattr(socket, "AF_UNIX", None):
            return
        if (
            self.loopback
            and family == socket.AF_INET
            and isinstance(address, tuple)
            and address[0] == LOOPBACK
        ):
            return
        self.refused.append(address)
        raise NetworkRefusedError(f"an analysis test may not connect to {address!r}")


@pytest.fixture
def no_model_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    """``image-roll analyse`` with no model pass: CI has no model file.

    The command measures every default model signal (``model_passes.DEFAULT_MODEL_SIGNALS``)
    and runs the look-alike pass (``model_passes.DEFAULT_LOOK_ALIKES``). A test of what the
    command does with the rest of the roll asks for this fixture instead of fetching the
    models, the way a test calling ``analyse_roll`` passes ``model_signals=(), look_alikes=None``.
    """
    monkeypatch.setattr(
        analysis_cli,
        "analyse_roll",
        partial(analysis_run.analyse_roll, model_signals=(), look_alikes=None),
    )


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> NetworkGuard:
    """Make every connection an analysis test opens raise, so none can reach the network.

    Every connection Python opens goes through ``socket.socket.connect`` or ``connect_ex``.
    """
    guard = NetworkGuard()
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def connect(self: socket.socket, address: Any) -> None:
        guard.check(self.family, address)
        real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        guard.check(self.family, address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    return guard


# --- images --------------------------------------------------------------------------------


def scene(seed: int, size: tuple[int, int] = SIZE, *, shift: int = 0) -> Image.Image:
    """A sharp frame: large blocks of tone that differ per seed, with fine detail on top.

    The blocks give each seed its own difference hash. The fine detail is what
    a blur removes. Values stay clear of both ends, so nothing is clipped.
    ``shift`` lifts the whole frame a little: the same picture, different pixels.
    """
    rng = np.random.default_rng(seed)
    blocks = rng.integers(50, 206, size=(3, 4, 3), dtype=np.uint8)
    coarse = Image.fromarray(blocks).resize(size, Image.Resampling.BICUBIC)
    detail = rng.normal(0.0, 22.0, size=(size[1], size[0], 1))
    pixels = np.asarray(coarse, dtype=np.float64) + detail + shift
    return Image.fromarray(np.clip(pixels, 24, 232).astype(np.uint8))


def blurred(image: Image.Image, radius: float) -> Image.Image:
    return image.filter(ImageFilter.GaussianBlur(radius))


def retaken(image: Image.Image) -> Image.Image:
    """Almost the same picture: a grey patch in the middle moves a few bits of its hash."""
    result = image.copy()
    width, height = image.size
    result.paste(
        (128, 128, 128), (width * 3 // 8, height * 3 // 8, width * 5 // 8, height * 5 // 8)
    )
    return result


def with_white_block(image: Image.Image, fraction: float) -> Image.Image:
    """The frame with its left ``fraction`` blown out to pure white."""
    result = image.copy()
    result.paste((255, 255, 255), (0, 0, round(image.width * fraction), image.height))
    return result


def jpeg_bytes(image: Image.Image, *, quality: int = 92, **save: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality, **save)
    return buffer.getvalue()


def heic_bytes(image: Image.Image) -> bytes:
    pillow_heif.register_heif_opener()
    buffer = io.BytesIO()
    image.save(buffer, "HEIF", quality=90)
    return buffer.getvalue()


def orientation_exif(value: int) -> bytes:
    exif = Image.Exif()
    exif[0x0112] = value
    return exif.tobytes()


def mosaic(seed: int = 3, size: tuple[int, int] = (96, 64)) -> NDArray[np.uint16]:
    """A Bayer mosaic: bright on the left, dark on the right."""
    rng = np.random.default_rng(seed)
    width, height = size
    pixels = np.full((height, width), 8000, dtype=np.uint16)
    pixels[:, : width // 2] = 50000
    return pixels + rng.integers(0, 2000, (height, width), dtype=np.uint16)


def synthetic_dng(*, preview: Image.Image | None = None) -> bytes:
    """A DNG LibRaw reads, with or without an embedded JPEG preview."""
    if preview is None:
        return dng_bytes(mosaic())
    return dng_bytes(mosaic(), preview=jpeg_bytes(preview), preview_size=preview.size)


# --- rolls ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class NewFile:
    path: str
    data: bytes
    kind: FileKind = FileKind.RENDERED
    format: str = "jpeg"


@dataclass(frozen=True)
class NewShot:
    key: str
    files: tuple[NewFile, ...]
    shape: ShotShape = ShotShape.RENDERED
    capture_time: datetime | None = None
    make: str | None = None
    model: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def jpeg_shot(key: str, image: Image.Image, capture_time: datetime | None, **save: Any) -> NewShot:
    """A shot of one JPEG."""
    return NewShot(
        key, (NewFile(f"{key}.JPG", jpeg_bytes(image, **save)),), capture_time=capture_time
    )


def raw_shot(key: str, data: bytes, capture_time: datetime | None) -> NewShot:
    """A shot of one RAW file."""
    return NewShot(
        key,
        (NewFile(f"{key}.RAF", data, FileKind.RAW, "raf"),),
        shape=ShotShape.RAW,
        capture_time=capture_time,
    )


def video_shot(key: str, capture_time: datetime | None, data: bytes | None = None) -> NewShot:
    """A shot of one MOV. With no ``data`` it holds bytes no decoder reads."""
    if data is None:
        data = b"not really a movie: " + key.encode()
    return NewShot(
        key,
        (NewFile(f"{key}.MOV", data, FileKind.VIDEO, "mov"),),
        shape=ShotShape.VIDEO,
        capture_time=capture_time,
    )


# --- clips ---------------------------------------------------------------------------------

#: The frame rate of every test clip. Frame ``i`` starts at ``i / CLIP_RATE`` seconds.
CLIP_RATE = 10


def clip_level(index: int) -> int:
    """The grey of frame ``index`` of a test clip, so a poster tells which frame it is."""
    return 40 + 8 * index


def clip_bytes(
    *,
    frames: int = 15,
    size: tuple[int, int] = (64, 48),
    rotation: int = 0,
    container: str = "mov",
) -> bytes:
    """A clip PyAV writes in memory, in MPEG-4 Part 2, ``CLIP_RATE`` frames a second.

    Frame ``i`` is grey at :func:`clip_level` with its left quarter white, so
    the white tells which way up a poster is. ``rotation`` is the display
    rotation in degrees counter-clockwise, as FFmpeg stores it: -90 is what a
    phone writes for a portrait clip, which exiftool reads as ``Rotation`` 90.
    """
    buffer = io.BytesIO()
    width, height = size
    with av.open(buffer, "w", format=container) as output:
        stream = output.add_stream("mpeg4", rate=CLIP_RATE)
        stream.codec_context.width = width
        stream.codec_context.height = height
        stream.codec_context.pix_fmt = "yuv420p"
        if rotation:
            stream.set_display_rotation(rotation)
        for index in range(frames):
            pixels = np.full((height, width, 3), clip_level(index), dtype=np.uint8)
            pixels[:, : width // 4] = 255
            for packet in stream.encode(av.VideoFrame.from_ndarray(pixels, format="rgb24")):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return buffer.getvalue()


def sound_only_bytes() -> bytes:
    """A MOV with one audio stream and no video."""
    buffer = io.BytesIO()
    with av.open(buffer, "w", format="mov") as output:
        stream = output.add_stream("pcm_s16le", rate=8000, layout="mono")
        samples = np.zeros((1, 800), dtype=np.int16)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = 8000
        for packet in stream.encode(frame):
            output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return buffer.getvalue()


def _make_read_only(folder: Path) -> None:
    for path in sorted(folder.rglob("*"), reverse=True):
        path.chmod(path.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    folder.chmod(folder.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def _make_writable(folder: Path) -> None:
    if not folder.exists():
        return
    folder.chmod(folder.stat().st_mode | stat.S_IWUSR)
    for path in folder.rglob("*"):
        path.chmod(path.stat().st_mode | stat.S_IWUSR)


type MakeRoll = Callable[[str, Sequence[NewShot]], Roll]


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


@pytest.fixture
def make_roll(settings: Settings, catalogue: Catalogue) -> Iterator[MakeRoll]:
    """Write a roll's files to the inbox, make them read-only and catalogue them."""
    made: list[Path] = []

    def make(name: str, shots: Sequence[NewShot]) -> Roll:
        folder = settings.inbox / name
        folder.mkdir()
        made.append(folder)
        drafts: list[ShotDraft] = []
        for shot in shots:
            scanned: list[ScannedFile] = []
            for new in shot.files:
                target = folder / new.path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(new.data)
                scanned.append(
                    ScannedFile(
                        rel_path=PurePosixPath(new.path),
                        size=len(new.data),
                        sha256=hashlib.sha256(new.data).hexdigest(),
                        kind=new.kind,
                        format=new.format,
                        metadata=FileMetadata(capture_time=shot.capture_time),
                    )
                )
            drafts.append(
                ShotDraft(
                    key=shot.key,
                    shape=shot.shape,
                    files=tuple(scanned),
                    capture_time=shot.capture_time,
                    make=shot.make,
                    model=shot.model,
                )
            )
        _make_read_only(folder)
        return catalogue.create_roll(name, "test", drafts, actor="ingest")

    yield make
    for folder in made:
        _make_writable(folder)


def tree(folder: Path) -> dict[str, tuple[str, int, int]]:
    """Every entry under ``folder``: its content hash, its mode and its modification time."""
    found: dict[str, tuple[str, int, int]] = {}
    for path in sorted(folder.rglob("*")):
        status = path.stat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "folder"
        found[path.relative_to(folder).as_posix()] = (digest, status.st_mode, status.st_mtime_ns)
    return found


class ImageOpens:
    """Every path ``PIL.Image.open`` was asked to open, in order."""

    def __init__(self) -> None:
        self.calls: list[Any] = []

    def clear(self) -> None:
        self.calls.clear()

    def under(self, folder: Path) -> list[Path]:
        return [
            Path(call)
            for call in self.calls
            if isinstance(call, str | Path) and Path(call).is_relative_to(folder)
        ]

    def __len__(self) -> int:
        return len(self.calls)


@pytest.fixture
def opens(monkeypatch: pytest.MonkeyPatch) -> ImageOpens:
    """Count image opens. Every decode in the analysis goes through ``Image.open``."""
    recorder = ImageOpens()
    real = Image.open

    def counting_open(fp: Any, *args: Any, **kwargs: Any) -> Any:
        recorder.calls.append(fp)
        return real(fp, *args, **kwargs)

    monkeypatch.setattr(Image, "open", counting_open)
    return recorder


class FakeRawDecoder:
    """A ``RawDecoder`` that returns what the test tells it to and records its calls."""

    def __init__(
        self,
        *,
        embedded: Image.Image | Exception | None = None,
        rendered: Image.Image | Exception | None = None,
    ) -> None:
        self.embedded = embedded
        self.rendered = rendered
        self.calls: list[tuple[str, Path]] = []

    def embedded_preview(self, path: Path) -> Image.Image | None:
        self.calls.append(("embedded_preview", path))
        if isinstance(self.embedded, Exception):
            raise self.embedded
        return None if self.embedded is None else self.embedded.copy()

    def render(self, path: Path) -> Image.Image:
        self.calls.append(("render", path))
        if isinstance(self.rendered, Exception):
            raise self.rendered
        assert self.rendered is not None, "the test did not expect a render"
        return self.rendered.copy()
