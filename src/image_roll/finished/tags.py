"""The tags of a finished photo: what a person knows of the photo, copied from its original.

The tags come from a fixed list. The camera's own notes stay out: Immich links a Live Photo's video
and makes stacks by names in them. So do previews and thumbnails, which show the photo without its
edit, and the original's orientation, for the picture is upright already.
``docs/promote-upload.md`` §17.6.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from image_roll.catalogue.finished import Frozen
from image_roll.render.engine import dies_with_us, own_environment
from image_roll.render.errors import FileNotRenderedError, Why

_TIME_LIMIT_SECONDS = 120.0
_WORDS_CHARACTERS = 300

#: Copied when the original has them, to the group they belong in.
COPIED = (
    # When. Immich takes the first of them that a file has, in an order of its own.
    *("ExifIFD:DateTimeOriginal", "ExifIFD:SubSecTimeOriginal", "ExifIFD:OffsetTimeOriginal"),
    *("ExifIFD:CreateDate", "ExifIFD:SubSecTimeDigitized", "ExifIFD:OffsetTimeDigitized"),
    # With what.
    *("IFD0:Make", "IFD0:Model", "ExifIFD:LensMake", "ExifIFD:LensModel", "ExifIFD:LensInfo"),
    # How.
    *("ExifIFD:ExposureTime", "ExifIFD:FNumber", "ExifIFD:ISO", "ExifIFD:SensitivityType"),
    *("ExifIFD:ExposureProgram", "ExifIFD:ExposureCompensation", "ExifIFD:MeteringMode"),
    *("ExifIFD:Flash", "ExifIFD:FocalLength", "ExifIFD:FocalLengthIn35mmFormat"),
    # By whom.
    *("IFD0:Artist", "IFD0:Copyright"),
)

#: What a program that starts another exits with when it can't: ``setpriv`` (``dies_with_us``) and
#: ``env``, for a program that may not run and for one that is not there. exiftool's own are 0 to 2.
_NOT_STARTED = (126, 127)


def write_tags(
    exiftool: str,
    photo: Path,
    original: Path,
    frozen: Frozen,
    size: tuple[int, int],
    *,
    keep_open: Sequence[int] = (),
) -> None:
    """Give ``photo`` its tags. ``original`` is only read.

    Raises :class:`~image_roll.render.errors.FileNotRenderedError` when exiftool can't.
    """
    try:
        said = subprocess.run(
            [*dies_with_us(), exiftool, *_arguments(original, frozen, size), str(photo)],
            env=own_environment(photo.parent),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            pass_fds=tuple(keep_open),
            timeout=_TIME_LIMIT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise _failed(f"it gave no answer in {_TIME_LIMIT_SECONDS:g} seconds") from error
    except OSError as error:
        raise FileNotRenderedError(
            f"exiftool does not start: {error.strerror or error}", why=Why.PROGRAM
        ) from error
    if said.returncode != 0:
        words = " ".join(said.stderr.decode("utf-8", "replace").split())[:_WORDS_CHARACTERS]
        words = (words or f"exit code {said.returncode}").rstrip(".")
        if said.returncode in _NOT_STARTED:
            raise FileNotRenderedError(f"exiftool does not start: {words}", why=Why.PROGRAM)
        raise _failed(words)


def _arguments(original: Path, frozen: Frozen, size: tuple[int, int]) -> list[str]:
    """What exiftool is told. A later one goes before an earlier one for the same tag."""
    told = ["-overwrite_original", "-m"]
    if frozen.capture_time is not None:
        # For an original that says when only in a place that is not copied.
        told += _time(frozen.capture_time)
    if frozen.utc_offset is not None:
        # Only what the catalogue read in one of the shot's files. Never a guess.
        told.append(f"-ExifIFD:OffsetTimeOriginal={_offset(frozen.utc_offset)}")
    told += ["-tagsFromFile", str(original)]
    told.append("-ExifIFD:LensModel<LensID")  # What the camera's notes say, if it is all there is.
    for tag in COPIED:
        name = tag.partition(":")[2]
        # From wherever the original has it, and before that from its EXIF.
        told += [f"-{tag}<{name}", f"-{tag}<EXIF:{name}"]
    told.append("-GPS:all")
    if frozen.rating is not None:
        told += [f"-{group}:Rating={frozen.rating}" for group in ("IFD0", "XMP-xmp")]
    width, height = size
    return [
        *told,
        "-IFD0:Orientation#=1",
        "-ExifIFD:ColorSpace#=1",
        f"-ExifIFD:ExifImageWidth={width}",
        f"-ExifIFD:ExifImageHeight={height}",
    ]


def _time(moment: datetime) -> list[str]:
    told = [f"-ExifIFD:DateTimeOriginal={moment:%Y:%m:%d %H:%M:%S}"]
    if moment.microsecond:
        told.append(f"-ExifIFD:SubSecTimeOriginal={moment:%f}".rstrip("0"))
    return told


def _offset(minutes: int) -> str:
    hours, rest = divmod(abs(minutes), 60)
    return f"{'-' if minutes < 0 else '+'}{hours:02}:{rest:02}"


def _failed(why: str) -> FileNotRenderedError:
    return FileNotRenderedError(f"exiftool could not write the photo's tags: {why}")
