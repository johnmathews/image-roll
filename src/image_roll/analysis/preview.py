"""Previews: the image a shot is seen through, cached as two JPEG proxies.

A shot is looked at through one file: a rendered file when it has one, else its
RAW's embedded preview, else a quick render of the RAW. A shot with neither, a
video, is seen through one frame of its video file: its poster. The choice uses
each file's ``kind`` from the catalogue and nothing else, so no camera or
extension is named here. The originals are opened for reading only. Everything
written goes under ``Settings.previews``. ``docs/analysis.md`` §2.

Beside a photo's proxies the cache keeps what the shot view's overlay draws: the
subject's mask, the detector's boxes and the depth bands, one small ``.npz`` file
per shot under the same key (:func:`overlay_cache_path`, ``docs/analysis.md`` §2.6).
"""

from __future__ import annotations

import io
import logging
import os
import zipfile
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import av
import numpy as np
import pillow_heif
import rawpy
from numpy.typing import NDArray
from PIL import Image, ImageOps, UnidentifiedImageError

from image_roll.analysis.depth import BAND_NAMES, DEPTH_BANDS
from image_roll.analysis.detection import DETECTIONS, MAX_BOXES, PACKED_COLUMNS
from image_roll.analysis.errors import PreviewCacheError
from image_roll.analysis.subject import MASK_EDGE, SUBJECT_MASK
from image_roll.catalogue.models import FileKind, FileRecord, Roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.originals import locate_original
from image_roll.preview_cache import cache_file

# Teach Pillow to open HEIC and HEIF. Pillow picks a decoder from a file's content.
pillow_heif.register_heif_opener()


class ProxySize(StrEnum):
    """The two cached sizes of a shot's proxy."""

    THUMBNAIL = "thumb"
    PREVIEW = "preview"


#: The longest edge of each proxy, in pixels. A proxy is never larger than its source.
EDGES: dict[ProxySize, int] = {ProxySize.THUMBNAIL: 640, ProxySize.PREVIEW: 2048}
#: The JPEG quality of each.
QUALITY: dict[ProxySize, int] = {ProxySize.THUMBNAIL: 80, ProxySize.PREVIEW: 85}

#: The previews' area of the cache (``preview_cache``). Raise it when the way proxies are made
#: changes.
CACHE_VERSION = "v1"

NO_PHOTO_FILE = "This shot has no photo file to preview."

#: A video's poster is its first frame at or after this many seconds (ADR-0021).
POSTER_SECONDS = 1.0

logger = logging.getLogger("image_roll.analysis")


def cache_path(settings: Settings, roll_name: str, source_sha256: str, size: ProxySize) -> Path:
    """Where the proxy made from the file with this checksum lives.

    The key is the source file's content, which never changes once the file is
    in the inbox, so an entry never goes stale.
    """
    return cache_file(settings, CACHE_VERSION, roll_name, source_sha256, f"{size.value}.jpg")


def proxy_path(
    settings: Settings, catalogue: Catalogue, shot_id: int, size: ProxySize
) -> Path | None:
    """The cached proxy of an analysed shot, or ``None`` when there is none to serve.

    There is none when the shot has no analysis result (a roll not analysed
    yet, or a video of a roll analysed before videos had posters), when the
    shot gave no preview, or when the cache file is gone. The path always lies
    inside ``Settings.previews``.
    """
    result = catalogue.get_shot_analysis(shot_id)
    if result is None or result.source_sha256 is None:
        return None
    roll = catalogue.get_roll_by_id(result.roll_id)
    path = cache_path(settings, roll.name, result.source_sha256, size)
    return path if path.is_file() else None


# --- RAW files -----------------------------------------------------------------------------


class RawReadError(Exception):
    """A RAW file could not be read. The text says why, in LibRaw's words."""


class RawDecoder(Protocol):
    """The two things analysis asks of a RAW file. Tests pass a fake."""

    def embedded_preview(self, path: Path) -> Image.Image | None:
        """The preview the camera stored in the file, or ``None`` when it holds none."""

    def render(self, path: Path) -> Image.Image:
        """A quick half-size render of the sensor data."""


class RawpyDecoder:
    """RAW files through rawpy (LibRaw). One file at a time, in this process."""

    def embedded_preview(self, path: Path) -> Image.Image | None:
        try:
            with rawpy.imread(str(path)) as raw:
                try:
                    thumb = raw.extract_thumb()
                except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError):
                    return None
                if thumb.format == rawpy.ThumbFormat.JPEG:
                    image = Image.open(io.BytesIO(thumb.data))
                    image.load()
                    return image
                return Image.fromarray(np.asarray(thumb.data))
        except rawpy.LibRawError as error:
            raise RawReadError(_libraw_text(error)) from error

    def render(self, path: Path) -> Image.Image:
        try:
            with rawpy.imread(str(path)) as raw:
                return Image.fromarray(
                    raw.postprocess(half_size=True, use_camera_wb=True, output_bps=8)
                )
        except rawpy.LibRawError as error:
            raise RawReadError(_libraw_text(error)) from error


def _libraw_text(error: Exception) -> str:
    """LibRaw's message, which rawpy carries as bytes."""
    parts = [part.decode("utf-8", "replace") for part in error.args if isinstance(part, bytes)]
    return " ".join(parts) or type(error).__name__


# --- video files ---------------------------------------------------------------------------


class VideoReadError(Exception):
    """A video gave no frame. The text says why, in plain words."""


def read_video_frame(path: Path) -> Image.Image:
    """The video's poster: one frame, upright, at the stream's full size.

    The frame is the first at or after :data:`POSTER_SECONDS`, or the first
    frame when the container says the clip is shorter. A clip that ends sooner
    with no length in its header gives its last frame. The stream's display
    rotation is applied in quarter turns. A clip whose decoding breaks before
    that time gives the last frame decoded before the break. Raises :class:`VideoReadError`, or
    PyAV's own error, when no frame can be read.
    """
    with av.open(str(path)) as container:
        if not container.streams.video:
            raise VideoReadError("it holds no video stream")
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        short = container.duration is not None and container.duration < POSTER_SECONDS * 1e6
        chosen: av.VideoFrame | None = None
        try:
            for frame in container.decode(stream):
                chosen = frame
                if short or frame.time is None or frame.time >= POSTER_SECONDS:
                    break
        except av.FFmpegError:
            # Damage before the poster's time: the last good frame will do.
            if chosen is None:
                raise
        if chosen is None:
            raise VideoReadError("no frame of it could be decoded")
        return _turned(chosen.to_image(), chosen.rotation)


#: A counter-clockwise display rotation, in quarter turns, as Pillow turns an image.
_QUARTER_TURNS: dict[int, Image.Transpose] = {
    1: Image.Transpose.ROTATE_90,
    2: Image.Transpose.ROTATE_180,
    3: Image.Transpose.ROTATE_270,
}


def _turned(image: Image.Image, rotation: float) -> Image.Image:
    """The frame turned by the display rotation FFmpeg reports: degrees counter-clockwise."""
    turns = round(rotation / 90) % 4
    return image if turns == 0 else image.transpose(_QUARTER_TURNS[turns])


# --- making the proxies --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Proxies:
    """A shot's two cached proxies and the file they were made from."""

    source: FileRecord
    preview: Path
    thumbnail: Path
    #: True when both files were already in the cache and no original was opened.
    reused: bool


@dataclass(frozen=True, slots=True)
class NoPreview:
    """No file of the shot gave an image."""

    #: Why, in plain words, naming each file that was tried.
    reason: str


def ensure_proxies(
    settings: Settings,
    roll: Roll,
    files: Sequence[FileRecord],
    *,
    raw_decoder: RawDecoder,
    rebuild: bool = False,
) -> Proxies | NoPreview:
    """Make or reuse the two proxies of the shot these ``files`` belong to.

    Rendered files are tried first, then RAW files, each in the order given.
    Only a shot with neither has its video files tried: a Live Photo is seen
    through its still. The first that decodes is the source. A cache entry for a candidate is
    reused without opening the original, unless ``rebuild`` is set. A file that
    cannot be decoded is passed over and named in the reason: it never raises.

    Raises :class:`PreviewCacheError` when a proxy cannot be written.
    """
    candidates = [record for record in files if record.kind is FileKind.RENDERED]
    candidates += [record for record in files if record.kind is FileKind.RAW]
    if not candidates:
        candidates = [record for record in files if record.kind is FileKind.VIDEO]
    if not candidates:
        return NoPreview(NO_PHOTO_FILE)
    failures: list[str] = []
    for record in candidates:
        preview = cache_path(settings, roll.name, record.sha256, ProxySize.PREVIEW)
        thumbnail = cache_path(settings, roll.name, record.sha256, ProxySize.THUMBNAIL)
        if not rebuild and preview.is_file() and thumbnail.is_file():
            return Proxies(record, preview, thumbnail, reused=True)
        try:
            original = _original(settings, roll, record)
            large, profile = _decode(original, record.kind, raw_decoder)
        except Exception as error:
            # Any failure to decode one file is that file's problem, whatever the decoder
            # raised. It is recorded as the reason and the next candidate is tried.
            failures.append(f"{record.rel_path.name} could not be read: {_why(error)}.")
            continue
        small = large.copy()
        small.thumbnail((EDGES[ProxySize.THUMBNAIL],) * 2, Image.Resampling.LANCZOS)
        for image, path, size in (
            (large, preview, ProxySize.PREVIEW),
            (small, thumbnail, ProxySize.THUMBNAIL),
        ):
            _write_jpeg(image, path, QUALITY[size], profile, f"{roll.name}/{record.rel_path}")
        return Proxies(record, preview, thumbnail, reused=False)
    return NoPreview(" ".join(failures))


def _original(settings: Settings, roll: Roll, record: FileRecord) -> Path:
    """The file to look at: the one in the roll's inbox folder, or where it has moved to.

    The inbox comes first whatever the row's stage, and a link there is followed:
    ``scripts/measure_models.py`` links a closed roll's files into a scratch inbox.
    Raises ``FileNotFoundError`` when the file is gone.
    """
    in_roll = settings.inbox / roll.name / record.rel_path
    if in_roll.exists():
        return in_roll
    path = locate_original(settings, roll.name, record).path
    if path is None:
        raise FileNotFoundError(record.rel_path)
    return path


def _decode(
    original: Path, kind: FileKind, raw_decoder: RawDecoder
) -> tuple[Image.Image, bytes | None]:
    """The file as an upright RGB image at preview size, with its colour profile."""
    if kind is FileKind.RAW:
        return _upright(_decode_raw(original, raw_decoder))
    if kind is FileKind.VIDEO:
        return _upright(read_video_frame(original))
    with Image.open(original) as image:
        return _upright(image)


def _decode_raw(original: Path, raw_decoder: RawDecoder) -> Image.Image:
    """The embedded preview when it is large enough, else a render, else a small preview."""
    small: Image.Image | None = None
    embedded_failure: Exception | None = None
    try:
        embedded = raw_decoder.embedded_preview(original)
    except Exception as error:
        embedded, embedded_failure = None, error
    if embedded is not None:
        if max(embedded.size) >= EDGES[ProxySize.THUMBNAIL]:
            return embedded
        small = embedded
    try:
        return raw_decoder.render(original)
    except Exception as error:
        if small is not None:
            return small
        reasons = [_why(failure) for failure in (embedded_failure, error) if failure is not None]
        raise RawReadError(", ".join(dict.fromkeys(reasons))) from error


def _upright(image: Image.Image) -> tuple[Image.Image, bytes | None]:
    """Apply the EXIF orientation, convert to RGB and reduce to the preview size.

    Returns the image and the ICC profile it came with. The image carries no
    other metadata, so two sources with the same pixels give the same proxy.
    """
    edge = EDGES[ProxySize.PREVIEW]
    profile = image.info.get("icc_profile")
    scale = edge / max(image.size)
    if scale < 1:
        # A JPEG can be decoded straight to a smaller size. Other formats ignore this.
        image.draft(None, (round(image.width * scale), round(image.height * scale)))
    if image.mode.startswith("I"):
        # 16-bit greyscale. Scale it to 8 bits first: a plain conversion would clip it to white.
        image = image.point(lambda value: value * (1 / 256)).convert("L")
    upright = ImageOps.exif_transpose(image).convert("RGB")
    upright.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    upright.info = {}
    return upright, profile if isinstance(profile, bytes) else None


def _why(error: Exception) -> str:
    if isinstance(error, FileNotFoundError):
        return "the file is missing from the roll folder"
    if isinstance(error, UnidentifiedImageError):
        return "it is not an image file that can be decoded"
    if isinstance(error, av.FFmpegError):
        # FFmpeg's own words, without the file's path on the server that PyAV adds.
        return error.strerror or type(error).__name__
    return str(error) or type(error).__name__


def _write_jpeg(
    image: Image.Image, path: Path, quality: int, profile: bytes | None, source: str
) -> None:
    """Write under a temporary name, then rename, so no reader sees half a file."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(temporary, "JPEG", quality=quality, icc_profile=profile)
        temporary.replace(path)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise PreviewCacheError(
            f"Couldn't write the preview of {source} to the cache at {path}: {error}.",
            hint="Check that this user can write to the previews folder and that the disk has "
            "space, then run the analysis again.",
        ) from error


# --- the overlay's data --------------------------------------------------------------------

#: The shared results the overlay keeps, by their names in the run (``docs/analysis.md`` §2.6):
#: the subject's mask (uint8, 0 to 255), the detector's boxes (float32 rows of
#: ``detection.PACKED_COLUMNS``) and the depth bands (uint8, 0 to 2). Each is optional.
OVERLAY_PARTS: tuple[str, ...] = (SUBJECT_MASK, DETECTIONS, DEPTH_BANDS)
#: The overlay's file beside the proxies: ``<sha256 of the source file>.overlay.npz``.
OVERLAY_SUFFIX = "overlay.npz"

type OverlayParts = Mapping[str, NDArray[Any]]


def overlay_cache_path(settings: Settings, roll_name: str, source_sha256: str) -> Path:
    """Where the overlay of the shot seen through the file with this checksum lives.

    The proxies' key (:func:`cache_path`): the file sits beside the shot's previews, and the
    close and a roll's removal remove both by ``preview_cache``'s rule.
    """
    return cache_file(settings, CACHE_VERSION, roll_name, source_sha256, OVERLAY_SUFFIX)


def overlay_path(settings: Settings, catalogue: Catalogue, shot_id: int) -> Path | None:
    """The cached overlay of an analysed photo shot, or ``None`` when there is none.

    There is none for a shot with no analysis result or no preview, for a video, for a shot
    analysed before the overlay was kept, and when the file was deleted. The path always lies
    inside ``Settings.previews``.
    """
    result = catalogue.get_shot_analysis(shot_id)
    if result is None or result.source_sha256 is None:
        return None
    roll = catalogue.get_roll_by_id(result.roll_id)
    path = overlay_cache_path(settings, roll.name, result.source_sha256)
    return path if path.is_file() else None


def write_overlay(
    settings: Settings, roll_name: str, source_sha256: str, parts: OverlayParts
) -> Path | None:
    """Keep a shot's overlay, or remove a stale one when the run gave it no part.

    ``parts`` holds the shot's shared results by name; those not in :data:`OVERLAY_PARTS` are
    left out, and a part the run did not give is simply absent from the file. The file is one
    compressed ``.npz`` of plain arrays, written under a temporary name and renamed into place,
    so no reader sees half a file. Returns the path written, or ``None`` when nothing was kept.
    Raises :class:`PreviewCacheError` when the file cannot be written or removed.
    """
    path = overlay_cache_path(settings, roll_name, source_sha256)
    kept = {name: _part(name, parts[name]) for name in OVERLAY_PARTS if name in parts}
    if not kept:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            raise _cache_error(
                f"Couldn't remove the stale overlay of a shot of {roll_name} from the cache at "
                f"{path}: {error}."
            ) from error
        return None
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("wb") as file:
            np.savez_compressed(file, allow_pickle=False, **kept)
        temporary.replace(path)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise _cache_error(
            f"Couldn't write the overlay of a shot of {roll_name} to the cache at {path}: {error}."
        ) from error
    return path


def read_overlay(path: Path) -> dict[str, NDArray[Any]] | None:
    """The parts a cached overlay holds, or ``None`` when the file is gone or not one.

    Only arrays are read, never a pickled object. A part of the wrong type or shape is left
    out, and a file that cannot be read at all is logged and taken as no overlay: the overlay is
    derived, and the next ``analyse`` writes it again.
    """
    try:
        # Given a path, numpy leaves the file open when it is not whole.
        with path.open("rb") as file, np.load(file, allow_pickle=False) as archive:
            stored = {name: np.asarray(archive[name]) for name in archive.files}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, zipfile.BadZipFile, EOFError) as error:
        logger.warning("The overlay at %s could not be read and is not shown: %s", path, error)
        return None
    parts: dict[str, NDArray[Any]] = {}
    for name in OVERLAY_PARTS:
        if name in stored:
            try:
                parts[name] = _part(name, stored[name])
            except ValueError as error:
                logger.warning("The overlay at %s has a bad part, left out: %s", path, error)
    return parts


def _part(name: str, value: NDArray[Any]) -> NDArray[Any]:
    """One part, checked and in its stored type: a ``ValueError`` names what is wrong."""
    array = np.asarray(value)
    if name == DETECTIONS:
        if array.dtype.kind != "f" or array.ndim != 2 or array.shape[1] != len(PACKED_COLUMNS):
            raise ValueError(f"{name} is not rows of {len(PACKED_COLUMNS)} numbers")
        if array.shape[0] > MAX_BOXES or not np.isfinite(array).all():
            raise ValueError(f"{name} holds more than {MAX_BOXES} boxes or a value not finite")
        return np.ascontiguousarray(array, dtype=np.float32)
    if array.dtype != np.uint8 or array.ndim != 2 or not 0 < max(array.shape) <= MASK_EDGE:
        raise ValueError(f"{name} is not a uint8 map of at most {MASK_EDGE} cells a side")
    if min(array.shape) == 0:
        raise ValueError(f"{name} is empty")
    if name == DEPTH_BANDS and int(array.max()) >= len(BAND_NAMES):
        raise ValueError(f"{name} holds a band past {len(BAND_NAMES) - 1}")
    return np.ascontiguousarray(array)


def _cache_error(message: str) -> PreviewCacheError:
    return PreviewCacheError(
        message,
        hint="Check that this user can write to the previews folder and that the disk has "
        "space, then run the analysis again.",
    )
