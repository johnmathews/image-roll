"""Synthetic camera cards for tests.

``make_card`` writes a small ``DCIM`` tree that holds every shot shape the
pipeline must handle (``docs/shots.md`` §1) and returns a :class:`Card` that
says what was written and which shots it should group into. Units that ingest,
promote, analyse or serve a roll test against it.

Rendered files are real, decodable images with EXIF. RAW files and videos are
fake bytes, so their metadata comes from the card's :class:`FakeMetadataReader`
and never from exiftool. Every file's bytes are unique, and they depend on the
seed, so two cards built with different seeds share no checksum.

The expected shots are written out by hand below. They do not come from
``group_into_shots``, so a test may compare the two.
"""

from __future__ import annotations

import hashlib
import os
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

import pillow_heif
from PIL import Image, ImageDraw

from image_roll.catalogue.models import FileKind, FileMetadata, ScannedFile, ShotShape

#: Local wall-clock time of the card's first capture.
BASE_TIME = datetime(2026, 12, 11, 10, 0, 0)
#: The UTC offset every timed fixture file records.
UTC_OFFSET_MINUTES = 60
CAMERA_MAKE = "ExampleCam"
CAMERA_MODEL = "EC-1"
PHONE_MAKE = "ExamplePhone"
PHONE_MODEL = "EP-2"
#: The content identifier shared by the Live Photo's still and video.
LIVE_PHOTO_ID = "1F2E3D4C-AAAA-BBBB-CCCC-0123456789AB"
#: Pixel size of every rendered fixture image.
IMAGE_SIZE = (96, 64)

_EXIF_IFD = 0x8769
_TAG_MAKE = 0x010F
_TAG_MODEL = 0x0110
_TAG_DATE_TIME_ORIGINAL = 0x9003
_TAG_OFFSET_TIME_ORIGINAL = 0x9011
_TAG_SUB_SEC_TIME_ORIGINAL = 0x9291

#: Kind and format name by extension, kept apart from ``formats.py`` so the card's
#: expectations do not depend on the code under test.
_KINDS: Mapping[str, tuple[FileKind, str]] = {
    "JPG": (FileKind.RENDERED, "jpeg"),
    "HIF": (FileKind.RENDERED, "heic"),
    "HEIC": (FileKind.RENDERED, "heic"),
    "RAF": (FileKind.RAW, "raf"),
    "MOV": (FileKind.VIDEO, "mov"),
    "MP4": (FileKind.VIDEO, "mp4"),
    "xmp": (FileKind.SIDECAR, "xmp"),
    "AAE": (FileKind.SIDECAR, "aae"),
    "BIN": (FileKind.OTHER, "bin"),
}


@dataclass(frozen=True, slots=True)
class CardFile:
    """One file on the card."""

    #: Path relative to the card root.
    rel_path: PurePosixPath
    kind: FileKind
    format: str
    #: What a metadata reader should report for the file.
    metadata: FileMetadata


@dataclass(frozen=True, slots=True)
class ExpectedShot:
    """A shot the card's files should group into."""

    key: str
    shape: ShotShape
    rel_paths: frozenset[PurePosixPath]
    #: The file that should come first in the shot.
    primary: PurePosixPath


class FakeMetadataReader:
    """A ``MetadataReader`` that knows the card's files wherever they were copied to.

    A path matches a card file by its longest trailing run of path parts, so
    ``…/00_inbox/.incoming/<roll>/DCIM/100MEDIA/IMG_0001.JPG`` and a bare
    ``IMG_0005.JPG`` both resolve. A path that matches no card file gets an empty
    ``FileMetadata()``, as exiftool gives for a file it cannot read. A path whose
    longest match fits two card files raises ``LookupError``: pass more of the path.
    """

    def __init__(self, known: Mapping[PurePosixPath, FileMetadata] | None = None) -> None:
        self._known: dict[PurePosixPath, FileMetadata] = {}
        self._by_suffix: dict[tuple[str, ...], list[PurePosixPath]] = {}
        #: The paths of every ``read`` call, in order, for asserting what was read.
        self.calls: list[tuple[Path, ...]] = []
        for rel_path, metadata in (known or {}).items():
            self.add(rel_path, metadata)

    def add(self, rel_path: PurePosixPath | str, metadata: FileMetadata) -> None:
        """Teach the reader about one more file, for tests that extend a card."""
        rel = PurePosixPath(rel_path)
        if rel not in self._known:
            for length in range(1, len(rel.parts) + 1):
                self._by_suffix.setdefault(rel.parts[-length:], []).append(rel)
        self._known[rel] = metadata

    def read(self, paths: Sequence[Path]) -> dict[Path, FileMetadata]:
        self.calls.append(tuple(paths))
        return {path: self._lookup(path) for path in paths}

    def _lookup(self, path: Path) -> FileMetadata:
        parts = PurePosixPath(path.as_posix()).parts
        for length in range(len(parts), 0, -1):
            matches = self._by_suffix.get(parts[-length:])
            if matches is None:
                continue
            if len(matches) > 1:
                names = ", ".join(str(match) for match in matches)
                raise LookupError(
                    f"{path} matches more than one card file ({names}). "
                    "Give a path that ends with the file's folder on the card."
                )
            return self._known[matches[0]]
        return FileMetadata()


@dataclass(frozen=True, slots=True)
class Card:
    """A synthetic card on disk and what it should turn into."""

    root: Path
    #: Every file written, sorted by relative path.
    files: tuple[CardFile, ...]
    #: The shots the files should group into, in ``group_into_shots`` order.
    expected_shots: tuple[ExpectedShot, ...]
    metadata_reader: FakeMetadataReader

    @property
    def rel_paths(self) -> tuple[PurePosixPath, ...]:
        return tuple(file.rel_path for file in self.files)

    def path(self, rel_path: PurePosixPath | str) -> Path:
        """The absolute path of a card file."""
        return self.root / PurePosixPath(rel_path)

    def shot(self, key: str) -> ExpectedShot:
        """The expected shot with this key."""
        return next(shot for shot in self.expected_shots if shot.key == key)

    def shots_of(self, shape: ShotShape) -> tuple[ExpectedShot, ...]:
        """The expected shots of one shape."""
        return tuple(shot for shot in self.expected_shots if shot.shape == shape)

    def scanned_files(self) -> list[ScannedFile]:
        """The card's files as ingest would scan them: size and checksum from disk."""
        scanned: list[ScannedFile] = []
        for file in self.files:
            data = self.path(file.rel_path).read_bytes()
            scanned.append(
                ScannedFile(
                    rel_path=file.rel_path,
                    size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    kind=file.kind,
                    format=file.format,
                    metadata=file.metadata,
                )
            )
        return scanned


@dataclass(frozen=True, slots=True)
class _ShotSpec:
    key: str
    shape: ShotShape
    #: File names in the key's folder, primary first.
    names: tuple[str, ...]
    #: Seconds after ``BASE_TIME``. ``None`` for a shot with no capture time.
    at: float | None
    phone: bool = False
    content_identifier: str | None = None


_FOLDER_A = "DCIM/100MEDIA"
_FOLDER_B = "DCIM/101MEDIA"

#: The card. Order is the order ``group_into_shots`` returns: capture time, then key,
#: with untimed shots last.
_SHOTS: tuple[_ShotSpec, ...] = (
    # A burst of four RAW+JPEG pairs, a quarter of a second apart.
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0001", ShotShape.RAW_RENDERED, ("IMG_0001.JPG", "IMG_0001.RAF"), 0.0
    ),
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0002", ShotShape.RAW_RENDERED, ("IMG_0002.JPG", "IMG_0002.RAF"), 0.25
    ),
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0003", ShotShape.RAW_RENDERED, ("IMG_0003.JPG", "IMG_0003.RAF"), 0.5
    ),
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0004", ShotShape.RAW_RENDERED, ("IMG_0004.JPG", "IMG_0004.RAF"), 0.75
    ),
    # Single RAW+JPEG pairs. The first has a sidecar named by stem.
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0005",
        ShotShape.RAW_RENDERED,
        ("IMG_0005.JPG", "IMG_0005.RAF", "IMG_0005.xmp"),
        300.0,
    ),
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0006", ShotShape.RAW_RENDERED, ("IMG_0006.JPG", "IMG_0006.RAF"), 450.0
    ),
    # RAW+HEIF.
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0007", ShotShape.RAW_RENDERED, ("IMG_0007.HIF", "IMG_0007.RAF"), 600.0
    ),
    # RAW only, with a sidecar named after the whole file.
    _ShotSpec(f"{_FOLDER_A}/IMG_0008", ShotShape.RAW, ("IMG_0008.RAF", "IMG_0008.RAF.xmp"), 720.0),
    # JPEG only.
    _ShotSpec(f"{_FOLDER_A}/IMG_0009", ShotShape.RENDERED, ("IMG_0009.JPG",), 900.0),
    # HEIC only, with an edit sidecar.
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0010",
        ShotShape.RENDERED,
        ("IMG_0010.HEIC", "IMG_0010.AAE"),
        1200.0,
        phone=True,
    ),
    # Live Photo: still and video share a content identifier.
    _ShotSpec(
        f"{_FOLDER_A}/IMG_0011",
        ShotShape.LIVE_PHOTO,
        ("IMG_0011.HEIC", "IMG_0011.MOV"),
        1500.0,
        phone=True,
        content_identifier=LIVE_PHOTO_ID,
    ),
    # A plain video.
    _ShotSpec(f"{_FOLDER_A}/IMG_0012", ShotShape.VIDEO, ("IMG_0012.MP4",), 1800.0),
    # A still and a video that share a stem and are not a Live Photo: two shots.
    _ShotSpec(f"{_FOLDER_A}/IMG_0013", ShotShape.RENDERED, ("IMG_0013.JPG",), 2100.0),
    _ShotSpec(f"{_FOLDER_A}/IMG_0013~2", ShotShape.VIDEO, ("IMG_0013.MOV",), 2101.0),
    # The same stem as the first shot, in a second folder.
    _ShotSpec(f"{_FOLDER_B}/IMG_0001", ShotShape.RENDERED, ("IMG_0001.JPG",), 3600.0),
    # An unknown file type and a sidecar with no companion. Neither has a capture time.
    _ShotSpec(f"{_FOLDER_B}/DATA0001", ShotShape.OTHER, ("DATA0001.BIN",), None),
    _ShotSpec(f"{_FOLDER_B}/IMG_0099", ShotShape.OTHER, ("IMG_0099.xmp",), None),
)


def make_card(root: Path, *, seed: int = 0) -> Card:
    """Write the synthetic card under ``root`` and describe it.

    The tree is the same for every seed. The bytes of every file depend on the
    seed, and the same seed always gives the same bytes and modification times.
    """
    files: list[CardFile] = []
    expected: list[ExpectedShot] = []
    for spec in _SHOTS:
        folder = PurePosixPath(spec.key).parent
        rel_paths = [folder / name for name in spec.names]
        for rel_path in rel_paths:
            kind, format_name = _KINDS[rel_path.suffix[1:]]
            metadata = _metadata_for(spec, kind)
            _write_file(root / rel_path, kind, format_name, metadata, f"{seed}:{rel_path}")
            _set_mtime(root / rel_path, metadata.capture_time)
            files.append(CardFile(rel_path, kind, format_name, metadata))
        expected.append(ExpectedShot(spec.key, spec.shape, frozenset(rel_paths), rel_paths[0]))
    files.sort(key=lambda file: file.rel_path.as_posix())
    reader = FakeMetadataReader({file.rel_path: file.metadata for file in files})
    return Card(root, tuple(files), tuple(expected), reader)


def tree_snapshot(root: Path) -> dict[str, tuple[int, str, int]]:
    """Every file under ``root``: relative POSIX path → (size, sha256, mtime in ns).

    Compare two snapshots to assert that an operation changed nothing.
    """
    snapshot: dict[str, tuple[int, str, int]] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        stat = path.stat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        snapshot[path.relative_to(root).as_posix()] = (stat.st_size, digest, stat.st_mtime_ns)
    return snapshot


def write_jpeg(path: Path, *, seed: str | int, metadata: FileMetadata | None = None) -> None:
    """Write a small real JPEG whose picture depends on ``seed``, with EXIF from ``metadata``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _picture(str(seed)).save(path, format="JPEG", quality=80, exif=_exif(metadata))


def write_heic(path: Path, *, seed: str | int, metadata: FileMetadata | None = None) -> None:
    """Write a small real HEIC whose picture depends on ``seed``, with EXIF from ``metadata``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pillow_heif.register_heif_opener()
    _picture(str(seed)).save(path, format="HEIF", quality=60, exif=_exif(metadata))


def _metadata_for(spec: _ShotSpec, kind: FileKind) -> FileMetadata:
    if spec.at is None or kind in (FileKind.SIDECAR, FileKind.OTHER):
        return FileMetadata()
    capture_time = BASE_TIME + timedelta(seconds=spec.at)
    make, model = (PHONE_MAKE, PHONE_MODEL) if spec.phone else (CAMERA_MAKE, CAMERA_MODEL)
    if kind is FileKind.VIDEO:
        return FileMetadata(
            capture_time=capture_time,
            utc_offset_minutes=UTC_OFFSET_MINUTES,
            make=make,
            model=model,
            width=1920,
            height=1080,
            duration_seconds=2.5 if spec.content_identifier else 12.5,
            codec="hvc1" if spec.phone else "avc1",
            content_identifier=spec.content_identifier,
        )
    width, height = IMAGE_SIZE if kind is FileKind.RENDERED else (6240, 4160)
    return FileMetadata(
        capture_time=capture_time,
        utc_offset_minutes=UTC_OFFSET_MINUTES,
        make=make,
        model=model,
        width=width,
        height=height,
        content_identifier=spec.content_identifier if kind is FileKind.RENDERED else None,
    )


def _write_file(
    path: Path, kind: FileKind, format_name: str, metadata: FileMetadata, seed: str
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if format_name == "jpeg":
        write_jpeg(path, seed=seed, metadata=metadata)
    elif format_name == "heic":
        write_heic(path, seed=seed, metadata=metadata)
    elif kind is FileKind.SIDECAR:
        path.write_text(f"<sidecar for={path.name!r} seed={seed!r}/>\n", encoding="utf-8")
    else:
        # Fake RAW, video and unknown files: a readable header, then noise.
        size = 4096 if kind is FileKind.VIDEO else 2048
        noise = random.Random(seed).randbytes(size)
        path.write_bytes(f"image-roll test {kind.value} {seed}\n".encode() + noise)


def _set_mtime(path: Path, capture_time: datetime | None) -> None:
    local = capture_time or BASE_TIME
    moment = (local - timedelta(minutes=UTC_OFFSET_MINUTES)).replace(tzinfo=UTC)
    nanoseconds = int(moment.timestamp()) * 1_000_000_000 + local.microsecond * 1_000
    os.utime(path, ns=(nanoseconds, nanoseconds))


def _picture(seed: str) -> Image.Image:
    """A small picture that looks different for every seed: a gradient under a few shapes."""
    rng = random.Random(seed)
    width, height = IMAGE_SIZE
    start = [rng.randrange(256) for _ in range(3)]
    end = [rng.randrange(256) for _ in range(3)]
    image = Image.new("RGB", IMAGE_SIZE)
    draw = ImageDraw.Draw(image)
    for x in range(width):
        colour = tuple(start[i] + (end[i] - start[i]) * x // (width - 1) for i in range(3))
        draw.line([(x, 0), (x, height)], fill=colour)
    for _ in range(5):
        left, top = rng.randrange(width - 16), rng.randrange(height - 16)
        box = (left, top, left + rng.randrange(8, 32), top + rng.randrange(8, 32))
        fill = (rng.randrange(256), rng.randrange(256), rng.randrange(256))
        if rng.random() < 0.5:
            draw.rectangle(box, fill=fill)
        else:
            draw.ellipse(box, fill=fill)
    return image


def _exif(metadata: FileMetadata | None) -> Image.Exif:
    exif = Image.Exif()
    if metadata is None:
        return exif
    if metadata.make is not None:
        exif[_TAG_MAKE] = metadata.make
    if metadata.model is not None:
        exif[_TAG_MODEL] = metadata.model
    if metadata.capture_time is not None:
        ifd = exif.get_ifd(_EXIF_IFD)
        ifd[_TAG_DATE_TIME_ORIGINAL] = metadata.capture_time.strftime("%Y:%m:%d %H:%M:%S")
        if metadata.capture_time.microsecond:
            fraction = f"{metadata.capture_time.microsecond:06d}".rstrip("0")
            ifd[_TAG_SUB_SEC_TIME_ORIGINAL] = fraction
        if metadata.utc_offset_minutes is not None:
            sign = "-" if metadata.utc_offset_minutes < 0 else "+"
            hours, minutes = divmod(abs(metadata.utc_offset_minutes), 60)
            ifd[_TAG_OFFSET_TIME_ORIGINAL] = f"{sign}{hours:02d}:{minutes:02d}"
    return exif
