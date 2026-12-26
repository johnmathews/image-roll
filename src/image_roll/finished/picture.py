"""A finished photo's pixels: the steps of the Edit view on the whole picture, written as a JPEG.

It runs in a process of its own, which gives all its memory back (``image_roll.render.reduced``).
A picture of 102 megapixels takes 612 MB in 16 bits, and darktable's queue may use 2200, so it is
worked on in strips: the tones in place, and the shape straight into the 8 bits of the JPEG. The
pixels are the same as in one go (``docs/promote-upload.md`` §17.5).
"""

from __future__ import annotations

import contextlib
import io
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageCms, ImageOps

from image_roll.catalogue.edit import Edit
from image_roll.catalogue.finished import Frozen
from image_roll.catalogue.look import NO_LOOK
from image_roll.edit.finish import (
    Size,
    contrast_factor,
    cut_of_camera,
    cut_of_raw,
    edited,
    finished,
    look_with,
    shape_of,
)
from image_roll.edit.place import PlaceError, find_place
from image_roll.edit.reshape import reshaped
from image_roll.edit.shape import Cut, Rect, frame_of
from image_roll.edit.tones import Ends, Pixels, ends_of
from image_roll.lut.colour import srgb_profile
from image_roll.lut.cube import Lut, cube_in
from image_roll.lut.errors import ExportError
from image_roll.lut.own_change import Rule, Tones, tones_of
from image_roll.lut.tiff import read_rgb16
from image_roll.render.reduced import LONG_SIDE, reduced

QUALITY = 95
#: The rows worked on at once.
STRIP = 512
_CHUNK = 1024 * 1024


class NoPictureError(Exception):
    """The original makes no picture. The text says why."""


@dataclass(frozen=True, slots=True)
class Source:
    """The files that a finished photo is made from. They are only read."""

    #: The render of the RAW, or the JPG or HEIC itself.
    picture: Path
    is_render: bool
    #: The ``.cube`` file's bytes.
    lut: bytes | None = None
    #: The JPG or HEIC beside a RAW, when the two have not been compared yet.
    camera: Path | None = None


def write_picture(source: Source, frozen: Frozen, target: Path) -> tuple[int, int]:
    """Make the picture and write it to ``target``, with no tags but its colour profile. Its size.

    Raises :class:`NoPictureError` for a JPG or HEIC that can't be decoded,
    :class:`~image_roll.lut.errors.LutError` for a damaged render or LUT, and ``OSError`` when a
    disk fails.
    """
    pixels = in_eight_bits(source, frozen)
    image = Image.fromarray(pixels)
    del pixels
    with target.open("wb") as file:
        image.save(file, "JPEG", quality=QUALITY, subsampling=0, icc_profile=srgb_profile())
    return image.size


def in_eight_bits(source: Source, frozen: Frozen, *, strip: int = STRIP) -> NDArray[np.uint8]:
    """The finished picture, 8 bits a channel."""
    edit = frozen.edit
    if edit is None:
        raise ValueError("a photo without an edit has no finished picture")
    if source.is_render:
        pixels = _rendered(source.picture)
        lut = None if source.lut is None else cube_in(source.lut, source.picture)
        rule = None if frozen.rule is None else Rule.from_json(dict(frozen.rule))
        tones = None if rule is None else tones_of(pixels)
        size = _size(pixels)
        small = reduced(pixels) if _reads_ends(frozen, edit) or source.camera else None
        cut = _cut_of_raw(frozen, edit, size, source.camera, small)
        ends = None if small is None else _ends(frozen, edit, small, rule, tones, lut)
        _toned(pixels, frozen, edit, rule, tones, lut, ends, strip)
    else:
        pixels = _decoded(source.picture)
        cut = cut_of_camera(shape_of(edit), _size(pixels), frozen.lies.raw_size)
        if edit.needs_raw:  # tones, on a shot that has no RAW
            small = reduced(pixels) if _reads_ends(frozen, edit) else None
            ends = None if small is None else _ends(frozen, edit, small, None, None, None)
            _toned(pixels, frozen, edit, None, None, None, ends, strip)
    return _shaped(pixels, cut, strip)


def _rendered(path: Path) -> Pixels:
    try:
        return read_rgb16(path)
    except ExportError as error:
        if isinstance(error.__cause__, OSError):
            raise error.__cause__ from None  # the disk, and not the render
        # numpy takes an error of the disk for the end of the file. This raises it.
        with path.open("rb", buffering=0) as file:
            while file.read(_CHUNK):
                pass
        raise


# --- the tones ---------------------------------------------------------------------------------


def _reads_ends(frozen: Frozen, edit: Edit) -> bool:
    return look_with(frozen.look, edit).end_points != NO_LOOK.end_points


def _ends(
    frozen: Frozen,
    edit: Edit,
    small: Pixels,
    rule: Rule | None,
    tones: Tones | None,
    lut: Lut | None,
) -> Ends | None:
    """The darkest and the lightest tones, from the picture of the size that the Edit view had."""
    if not _reads_ends(frozen, edit):
        return None
    after_the_lut = finished(
        small,
        rule=rule,
        tones=tones,
        stops=edit.exposure / 10,
        contrast=contrast_factor(edit.contrast),
        lut=lut,
    )
    return ends_of(after_the_lut)


def _toned(
    pixels: Pixels,
    frozen: Frozen,
    edit: Edit,
    rule: Rule | None,
    tones: Tones | None,
    lut: Lut | None,
    ends: Ends | None,
    strip: int,
) -> None:
    """Every step before the shape, each strip in its own place."""
    for top in range(0, len(pixels), strip):
        rows = slice(top, top + strip)
        pixels[rows] = edited(
            pixels[rows], edit, look=frozen.look, rule=rule, lut=lut, tones=tones, ends=ends
        )


# --- the shape ---------------------------------------------------------------------------------


def _cut_of_raw(
    frozen: Frozen, edit: Edit, size: Size, camera: Path | None, small: Pixels | None
) -> Cut:
    lies, shape = frozen.lies, shape_of(edit)
    if lies.measured or camera is None or small is None:
        place = None if lies.place is None else Rect(*lies.place)
        return cut_of_raw(shape, size, lies.camera_size, place)
    # The Edit view's preview of the camera's picture, which the place is measured on.
    seen = _upright(camera)
    seen.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    try:
        found = find_place(small, np.asarray(seen), camera.name)
        place = found.raw_in(frame_of(size, seen.size))
    except (PlaceError, ArithmeticError, ValueError):
        place = None  # The whole RAW is the frame then, as in the Edit view.
    return cut_of_raw(shape, size, seen.size, place)


def _shaped(pixels: Pixels, cut: Cut, strip: int) -> NDArray[np.uint8]:
    result = np.empty((cut.height, cut.width, 3), dtype=np.uint8)
    a, b, c, d, e, f, g, h, k = cut.matrix
    for top in range(0, cut.height, strip):
        # The same shape, with the result's first row further down.
        lower = (a, b, c + b * top, d, e, f + e * top, g, h, k + h * top)
        band = replace(cut, height=min(strip, cut.height - top), matrix=lower)
        part = reshaped(pixels, band)
        # The nearest of 256 tones, as a browser rounds.
        result[top : top + strip] = (part.astype(np.uint32) + 128) // 257
    return result


# --- a JPG or HEIC -----------------------------------------------------------------------------


def _decoded(path: Path) -> Pixels:
    """The picture upright and in sRGB, 16 bits a channel."""
    return np.asarray(_upright(path)).astype(np.uint16) * np.uint16(257)


def _upright(path: Path) -> Image.Image:
    # Here and not above: the queue's own process never decodes a picture.
    import pillow_heif

    pillow_heif.register_heif_opener()
    # Read first, so that what goes wrong from here on is the file's content and not the disk.
    content = path.read_bytes()
    try:
        with Image.open(io.BytesIO(content)) as image:
            profile = image.info.get("icc_profile")
            seen = ImageOps.exif_transpose(_in_eight_bits(image)).convert("RGB")
    except MemoryError:
        raise
    except Exception as error:  # Pillow raises many kinds for a damaged file.
        raise NoPictureError(str(error) or type(error).__name__) from error
    if profile:
        # A profile that nobody can read counts as none, as in a browser.
        with contextlib.suppress(ImageCms.PyCMSError, OSError):
            ImageCms.profileToProfile(
                seen,
                ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"),
                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
                inPlace=True,
            )
    seen.info = {}
    return seen


def _in_eight_bits(image: Image.Image) -> Image.Image:
    if not image.mode.startswith("I"):
        return image
    # 16-bit greyscale. A plain conversion would clip it to white.
    return image.point(lambda value: value * (1 / 256)).convert("L")


def _size(pixels: Pixels) -> Size:
    return pixels.shape[1], pixels.shape[0]
