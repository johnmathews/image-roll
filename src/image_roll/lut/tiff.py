"""16-bit sRGB TIFFs: written uncompressed, and read back only when they are what they must be.

Pillow holds no 16-bit colour image, so tifffile does the reading and writing.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import tifffile
from numpy.typing import NDArray

from image_roll.lut.colour import is_srgb, profile_name, srgb_profile
from image_roll.lut.errors import ExportError

_EXPORT_AS = (
    "Export it again as TIFF with Compression None, Color Space sRGB and Bit Depth "
    "16 bits/component."
)
#: The compressed bytes held while a picture is read. The library's own limit holds a whole
#: 40-megapixel render, beside the picture itself.
_READ_AT_ONCE = 16 * 2**20
#: An editor writes some tens of kilobytes.
_LARGEST_XMP = 16 * 2**20
_READABLE = (
    tifffile.COMPRESSION.NONE,
    tifffile.COMPRESSION.ADOBE_DEFLATE,
    tifffile.COMPRESSION.DEFLATE,
)


def write_rgb16(path: Path, pixels: NDArray[np.uint16]) -> None:
    """Write sRGB-encoded pixels as an uncompressed TIFF. A file already there is kept."""
    created = False
    try:
        with path.open("xb") as file:
            created = True
            tifffile.imwrite(
                file, pixels, photometric="rgb", iccprofile=srgb_profile(), metadata=None
            )
    except FileExistsError as error:
        raise ExportError(
            f"{path} already exists, and is not replaced.",
            hint="Name another file, or remove that one first.",
        ) from error
    except OSError as error:
        if created:
            with suppress(OSError):
                path.unlink()
        raise ExportError(
            f"{path} cannot be written: {error.strerror}.",
            hint="Check that the folder exists, has space and can be written to.",
        ) from error


def read_rgb16(path: Path, *, size: tuple[int, int] | None = None) -> NDArray[np.uint16]:
    """The pixels of a 16-bit sRGB TIFF, height by width by 3.

    Anything else raises :class:`ExportError`, which says how the file differs and how to
    export it. ``size`` is the width and height it must have, checked before the pixels are
    read.
    """
    try:
        with tifffile.TiffFile(path) as tiff:
            page: Any = tiff.pages.first
            _check(path, page, size)
            pixels: NDArray[np.uint16] = page.asarray(buffersize=_READ_AT_ONCE)
    except ExportError:
        raise
    except OSError as error:
        raise ExportError(
            f"{path} cannot be read: {error.strerror or error}.",
            hint="Check the path and try again.",
        ) from error
    except Exception as error:  # tifffile raises many kinds on a file that is damaged
        raise ExportError(
            f"{path} is not a TIFF that can be read: {error}.", hint=_EXPORT_AS
        ) from error
    return pixels


@dataclass(frozen=True, slots=True)
class Facts:
    """What a TIFF's EXIF says about the photo in it. Empty where it says nothing."""

    make: str = ""
    model: str = ""
    #: When the photo was taken, by the camera's clock and without a time zone.
    taken: datetime | None = None


def read_facts(path: Path) -> Facts:
    """The camera and the capture time in a TIFF. ``ExportError`` when it is no TIFF."""
    try:
        with tifffile.TiffFile(path) as tiff:
            tags = tiff.pages.first.tags
            # Some programs put the capture time beside the picture's own tags, and some in a
            # directory of its own.
            exif = tags.valueof("ExifTag")
            inner = exif if isinstance(exif, dict) else {}
            taken = tags.valueof("DateTimeOriginal") or inner.get("DateTimeOriginal")
            return Facts(_text(tags.valueof("Make")), _text(tags.valueof("Model")), _time(taken))
    except OSError as error:
        raise ExportError(
            f"{path} cannot be read: {error.strerror or error}.",
            hint="Check the path and try again.",
        ) from error
    except Exception as error:  # tifffile raises many kinds on a file that is damaged
        raise ExportError(
            f"{path} is not a TIFF that can be read: {error}.", hint=_EXPORT_AS
        ) from error


def read_xmp(path: Path) -> bytes:
    """The XMP document in a TIFF, as it is in the file. Empty when it has none that is whole, or
    one of an absurd size."""
    try:
        with tifffile.TiffFile(path) as tiff:
            tag = tiff.pages.first.tags.get("XMP")
            if tag is None or tag.valuebytecount > _LARGEST_XMP:
                return b""
            found = tag.value
    except Exception:  # Whoever reads the pixels says what is wrong with the file.
        return b""
    return found if isinstance(found, bytes) else b""


def _text(value: object) -> str:
    return " ".join(value.replace("\0", " ").split()) if isinstance(value, str) else ""


def _time(value: object) -> datetime | None:
    try:
        return datetime.strptime(_text(value)[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def _check(path: Path, page: Any, size: tuple[int, int] | None) -> None:
    """Refuse a page that is not 16-bit sRGB of the right size, before its pixels are read."""
    bits, kind = page.bitspersample, page.sampleformat
    if bits != 16 or kind != tifffile.SAMPLEFORMAT.UINT:
        found = "at 8 bits a channel" if bits == 8 else f"as {bits}-bit numbers of another kind"
        raise ExportError(f"{path} was exported {found}, not 16 bits.", hint=_EXPORT_AS)
    if page.samplesperpixel != 3:
        raise ExportError(
            f"{path} has {page.samplesperpixel} channels, not the 3 of a colour picture.",
            hint=_EXPORT_AS + " Turn off Save Transparency.",
        )
    if page.photometric != tifffile.PHOTOMETRIC.RGB or page.axes != "YXS":
        raise ExportError(f"{path} does not hold ordinary RGB pixels.", hint=_EXPORT_AS)
    if page.compression not in _READABLE:
        raise ExportError(
            f"{path} is compressed in a way these tools do not read.", hint=_EXPORT_AS
        )
    profile = page.iccprofile
    if not profile:
        raise ExportError(
            f"{path} carries no colour profile, so its colour space is not known.", hint=_EXPORT_AS
        )
    if not is_srgb(profile):
        raise ExportError(
            f"{path} was exported in another colour space ({profile_name(profile)}).",
            hint=_EXPORT_AS,
        )
    if size is not None and (page.imagewidth, page.imagelength) != size:
        raise ExportError(
            f"{path} is {page.imagewidth} by {page.imagelength} pixels, not {size[0]} by "
            f"{size[1]}: it was resized or cropped.",
            hint="Undo any crop, turn off Resize to Fit, and export it again.",
        )
    # tifffile refuses a file that ends too soon, and fills a strip of no bytes with black.
    if 0 in page.databytecounts:
        raise ExportError(f"{path} is damaged: part of the picture is missing.", hint=_EXPORT_AS)
