"""The photo with its saved edit, as the app shows it: two JPEGs at the sizes of the plain previews
(``docs/edit.md`` §2).

It is made from what the preview cache holds, never from an original: the RAW's reduced picture,
or the cached preview of the JPG or HEIC. The steps are those of the browser's drawing, on the
same pixels, so the result is what the Edit view showed.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import io
import json
import logging
import secrets
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageCms

from image_roll.analysis.preview import EDGES, QUALITY, ProxySize
from image_roll.catalogue.edit import Edit, named_by
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.config import Settings
from image_roll.edit.finish import Size, cut_of_camera, cut_of_raw, edited, shape_of
from image_roll.edit.reshape import reshaped
from image_roll.edit.tones import Pixels
from image_roll.lut.cube import Lut
from image_roll.lut.errors import LutError
from image_roll.presets.fitted import Fitted
from image_roll.preview_cache import EDITED, cache_file, drop_some, inside, through_a_link
from image_roll.render.reduced import Measured, read_picture

#: Part of each picture's key. Raise it when the same edit is to give another picture.
_MADE_AS = 1
#: So many LUTs stay in memory, at 431 KB each.
_LUTS_KEPT = 8
#: In the name of each file that this run of the server is writing. A process id would not do: in a
#: container each run has the same one.
_THIS_RUN = secrets.token_hex(4)

logger = logging.getLogger(__name__)


class DamagedError(Exception):
    """What is in a file that the picture is made from is no good. The text is for the log.

    An error of the disk is an ``OSError`` instead: it can pass, and says nothing about the file.
    """


@dataclass(frozen=True, slots=True)
class FromRaw:
    """An edit that reads the RAW: its reduced picture, with what goes with it."""

    #: The reduced picture, and what stands for its content.
    picture: Path
    stamp: tuple[int, int]
    measured: Measured
    #: The preview of the JPG or HEIC beside the RAW. ``None`` for a RAW alone.
    camera: Path | None
    camera_stamp: tuple[int, int] | None
    #: The LUT of the edit's preset, or of no preset, where one fits.
    fitted: Fitted | None
    #: The preset's look.
    look: Look = NO_LOOK

    @property
    def lined_up(self) -> Path | None:
        """The camera's preview where the picture depends on it, by its size."""
        return None if self.measured.place is None else self.camera


@dataclass(frozen=True, slots=True)
class FromPreview:
    """An edit that reads the JPG or HEIC: its cached preview. It also stands in for a RAW that is
    not ready."""

    picture: Path
    stamp: tuple[int, int]
    #: The size of the RAW beside it, whose picture is the frame. ``None`` when there is none, or
    #: nobody knows it: the JPG is the frame then.
    raw_size: Size | None
    #: Whether the edit reads the RAW, and this is its quick version until that is ready.
    quick: bool = False


@dataclass(frozen=True, slots=True)
class Wanted:
    """A picture that can be made: all it depends on, and nothing else."""

    roll: str
    #: The checksum of the original that the edit belongs to.
    owner: str
    edit: Edit
    source: FromRaw | FromPreview

    @property
    def quick(self) -> bool:
        """Whether another picture takes the place of this one once the RAW is ready."""
        return isinstance(self.source, FromPreview) and self.source.quick

    @property
    def key(self) -> str:
        """What stands for the picture: another one as soon as anything in it would differ."""
        source = self.source
        said: dict[str, object] = {
            "made_as": _MADE_AS,
            "edit": named_by(self.edit),
            "picture": [source.picture.name, *source.stamp],
        }
        if isinstance(source, FromRaw):
            fitted = source.fitted
            said["measured"] = asdict(source.measured)
            said["look"] = asdict(source.look)
            if source.lined_up is not None:
                said["camera"] = source.camera_stamp
            if fitted is not None:
                said["lut"] = [
                    fitted.sha256,
                    *asdict(fitted.change_for(source.measured.tones)).values(),
                ]
        else:
            said["raw_size"] = source.raw_size
            if source.quick:
                said["quick"] = True
        return hashlib.sha256(json.dumps(said, sort_keys=True).encode()).hexdigest()[:16]

    @property
    def lut_stamp(self) -> tuple[int, int] | None:
        """What stands for the LUT's file as it is. The key has the content it should have."""
        fitted = self.source.fitted if isinstance(self.source, FromRaw) else None
        return None if fitted is None else stamp_of(fitted.cube)

    def file(self, settings: Settings, size: ProxySize) -> Path:
        """Where the picture is, or will be."""
        return cache_file(settings, EDITED, self.roll, self.owner, f"{self.key}.{size.value}.jpg")


def drawn(wanted: Wanted) -> Pixels:
    """The picture in 16 bits a channel. Raises :class:`DamagedError`, and ``OSError`` when a disk
    fails."""
    source, shape = wanted.source, shape_of(wanted.edit)
    if isinstance(source, FromPreview):
        photo = _preview(source.picture)
        toned = edited(photo, wanted.edit) if wanted.edit.needs_raw else photo
        return reshaped(toned, cut_of_camera(shape, _size(photo), source.raw_size))
    render = read_picture(source.picture)
    if render is None:
        raise DamagedError(f"{source.picture} is no whole reduced picture")
    camera = None if source.lined_up is None else _size_of_preview(source.lined_up)
    fitted = source.fitted
    try:
        lut = None if fitted is None else _lut(fitted)
    except LutError as error:
        if isinstance(error.__cause__, OSError):
            raise error.__cause__ from None
        raise DamagedError(error.message) from error
    toned = edited(
        render,
        wanted.edit,
        look=source.look,
        rule=None if fitted is None else fitted.rule,
        lut=lut,
        tones=source.measured.tones,
    )
    return reshaped(toned, cut_of_raw(shape, _size(render), camera, source.measured.place))


def make(settings: Settings, wanted: Wanted) -> None:
    """Make both sizes, and remove those of the photo's earlier edits.

    Raises :class:`DamagedError`, and ``OSError`` when a file can't be read or written. The
    thumbnail gets its name last: once it is there, both are.
    """
    targets = {size: wanted.file(settings, size) for size in ProxySize}
    beside = wanted.source.camera if isinstance(wanted.source, FromRaw) else None
    for path in (wanted.source.picture, beside):
        if path is not None and not inside(settings, path):
            raise OSError(
                errno.ELOOP, "leads outside the previews folder through a link", str(path)
            )
    for path in targets.values():
        if through_a_link(settings, path):
            raise OSError(errno.ELOOP, "is reached through a link", str(path))
    pixels = drawn(wanted)
    # The nearest of 256 tones, as a browser rounds.
    large = Image.fromarray(((pixels.astype(np.uint32) + 128) // 257).astype(np.uint8))
    del pixels
    for size in (ProxySize.PREVIEW, ProxySize.THUMBNAIL):
        large.thumbnail((EDGES[size],) * 2, Image.Resampling.LANCZOS)
        content = io.BytesIO()
        large.save(content, "JPEG", quality=QUALITY[size])
        _write(targets[size], content.getvalue())
    drop_earlier(settings, wanted.roll, wanted.owner, keep=wanted.key)


def stamp_of(path: Path) -> tuple[int, int] | None:
    """What stands for the content of a file of the cache, or ``None`` when it is not there."""
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


def drop(settings: Settings, wanted: Wanted) -> None:
    """Remove this picture, and its folder when nothing else is in it. Never raises."""
    mine = f"{wanted.owner}.{wanted.key}."
    _drop(settings, wanted.roll, wanted.owner, lambda name: name.startswith(mine), whole=True)


def drop_earlier(settings: Settings, roll: str, owner: str, *, keep: str | None = None) -> None:
    """Remove the pictures of the photo but for those of the key ``keep``, and what a killed
    server left half written. Never raises: one that stays is served to nobody, and goes with the
    roll."""

    def goes(name: str) -> bool:
        if name.startswith("."):
            return not name.endswith(f".{_THIS_RUN}.part")
        return not name.startswith(f"{owner}.{keep}.")

    _drop(settings, roll, owner, goes)


def _drop(
    settings: Settings, roll: str, owner: str, goes: Callable[[str], bool], *, whole: bool = False
) -> None:
    dropped = drop_some(settings, EDITED, roll, owner, goes, empty_folder=whole)
    for left in dropped.left:
        logger.warning("an earlier edited picture stays: %s: %s", left.path, left.reason)


@lru_cache(maxsize=_LUTS_KEPT)
def _lut(fitted: Fitted) -> Lut:
    """In memory, because reading one takes 0.24 s, and a roll's photos share a few."""
    return fitted.lut()


def _size(photo: Pixels) -> Size:
    return photo.shape[1], photo.shape[0]


def _size_of_preview(path: Path) -> Size:
    with _opened(path) as image:
        return image.size


@contextlib.contextmanager
def _opened(path: Path) -> Iterator[Image.Image]:
    """A cached JPEG. It is read whole first, so that an error of the disk stays an ``OSError``:
    Pillow raises the same for a file that is no picture."""
    content = path.read_bytes()
    try:
        with Image.open(io.BytesIO(content)) as image:
            yield image
    except MemoryError:
        raise
    except Exception as error:
        raise DamagedError(f"{path} is no whole picture: {error}") from error


def _preview(path: Path) -> Pixels:
    """A cached preview in sRGB, 16 bits a channel. A photo in another colour space is turned into
    sRGB, which is what the browser draws on."""
    with _opened(path) as image:
        seen = _in_srgb(image)
    return np.asarray(seen).astype(np.uint16) * np.uint16(257)


def small_preview(settings: Settings, path: Path, long_side: int) -> NDArray[np.uint8]:
    """A cached preview at this size, in sRGB, 8 bits a channel. Raises as :func:`drawn` does."""
    if not inside(settings, path):
        raise DamagedError(f"{path} leads outside the previews folder through a link")
    with _opened(path) as image:
        # Before the colours: a JPEG is decoded small then, which takes half the time.
        image.thumbnail((long_side, long_side), Image.Resampling.LANCZOS)
        return np.asarray(_in_srgb(image))


def _in_srgb(image: Image.Image) -> Image.Image:
    profile, seen = image.info.get("icc_profile"), image.convert("RGB")
    if profile:
        # A profile that nobody can read counts as none, as in a browser.
        with contextlib.suppress(ImageCms.PyCMSError, OSError):
            seen = (
                ImageCms.profileToProfile(
                    seen,
                    ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                    ImageCms.createProfile("sRGB"),
                    renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                )
                or seen
            )
    return seen


def _write(target: Path, content: bytes) -> None:
    """Under a temporary name, then renamed. The name has the checksum, so the clean-up finds one
    that a killed server left."""
    target.parent.mkdir(parents=True, exist_ok=True)
    unfinished = target.with_name(f".{target.name}.{_THIS_RUN}.part")
    try:
        unfinished.write_bytes(content)
        unfinished.replace(target)
    except BaseException:
        with contextlib.suppress(OSError):
            unfinished.unlink()
        raise
