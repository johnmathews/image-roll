"""What a file says about itself, read through exiftool.

``MetadataReader`` is the contract the rest of the pipeline depends on.
``ExiftoolReader`` implements it by running the ``exiftool`` binary with JSON
output, in batches (ADR-0005). ``metadata_from_tags`` is the pure mapping from
one exiftool JSON object to a :class:`FileMetadata`.

Nothing here compares against a device's make or model. Tags are looked up by
name, and a tag that only some devices write is simply absent for the others.
``docs/shots.md`` §3 has the mapping table and the time-zone handling.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from image_roll.catalogue.models import FileMetadata
from image_roll.config import ENV_EXIFTOOL
from image_roll.errors import ImageRollError

#: The oldest exiftool the reader accepts, as (major, minor). From this version the
#: Live Photo identifier has one tag name on stills and videos (ADR-0005).
MINIMUM_EXIFTOOL_VERSION = (12, 88)
#: How many files one exiftool process reads.
DEFAULT_BATCH_SIZE = 500

#: Tags kept in ``FileMetadata.extra`` when a file has them. Burst and bracketing
#: markers, exposure, and how to turn the picture upright.
EXTRA_TAGS: tuple[str, ...] = (
    "SequenceNumber",
    "DriveMode",
    "ImageCount",
    "AutoBracketing",
    "BurstUUID",
    "LensModel",
    "ISO",
    "ExposureTime",
    "FNumber",
    "FocalLength",
    "Orientation",
    "Rotation",
    "VideoFrameRate",
    "StillImageTime",
)
#: The key in ``FileMetadata.extra`` that names the tag the capture time came from.
CAPTURE_TIME_SOURCE = "capture_time_source"

#: Tags whose number matters more than exiftool's description of it. A ``#`` asks
#: exiftool for the plain value: seconds, degrees, an f-number.
_NUMERIC_TAGS = frozenset(
    {
        "Duration",
        "ExposureTime",
        "FNumber",
        "FocalLength",
        "Orientation",
        "Rotation",
        "VideoFrameRate",
    }
)
_MAPPED_TAGS: tuple[str, ...] = (
    "SubSecDateTimeOriginal",
    "DateTimeOriginal",
    "OffsetTimeOriginal",
    "CreationDate",
    "CreateDate",
    "Make",
    "Model",
    "ImageSize",
    "ImageWidth",
    "ImageHeight",
    "Duration",
    "CompressorID",
    "VideoCodec",
    "ContentIdentifier",
    "MediaGroupUUID",
)
#: The arguments every exiftool call starts with: JSON, keys as ``Group:Tag`` with
#: the family 1 group, and only the tags the mapping reads.
EXIFTOOL_OPTIONS: tuple[str, ...] = (
    "-json",
    "-G1",
    *(f"-{tag}#" if tag in _NUMERIC_TAGS else f"-{tag}" for tag in (*_MAPPED_TAGS, *EXTRA_TAGS)),
)

_TIMESTAMP = re.compile(
    r"(\d{4})[:-](\d{2})[:-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?\s*(Z|[+-]\d{2}:?\d{2})?"
)
_OFFSET = re.compile(r"([+-])(\d{2}):?(\d{2})")
_IMAGE_SIZE = re.compile(r"(\d+)\D+(\d+)")
_VERSION = re.compile(r"(\d+)\.(\d+)")

_INSTALL_HINT = (
    "Install exiftool 12.88 or later (macOS: brew install exiftool. Debian or Ubuntu: "
    f"apt install libimage-exiftool-perl), or set {ENV_EXIFTOOL} to the full path of the binary."
)


class MetadataReader(Protocol):
    """Reads metadata for a batch of files."""

    def read(self, paths: Sequence[Path]) -> dict[Path, FileMetadata]:
        """Metadata for every path given.

        Every input path is a key in the result. A file that cannot be read has
        an empty ``FileMetadata()``.
        """
        ...


#: Tags by bare name: each entry is the full ``Group:Tag`` key, the group and the value.
type _Index = dict[str, list[tuple[str, str, Any]]]


def metadata_from_tags(tags: Mapping[str, Any]) -> FileMetadata:
    """Map one exiftool JSON object to a ``FileMetadata``.

    Keys are ``Group:Tag`` as ``exiftool -G1 -json`` prints them. A key with no
    group is read too. Missing or malformed tags leave their field empty.
    """
    index: _Index = {}
    for key, value in tags.items():
        if value is None:
            continue
        group, _, name = key.rpartition(":")
        index.setdefault(name, []).append((key, group, value))

    capture_time, utc_offset_minutes, source = _capture_time(index)
    width, height = _dimensions(index)
    extra: dict[str, Any] = {}
    if source is not None:
        extra[CAPTURE_TIME_SOURCE] = source
    for name in EXTRA_TAGS:
        value = _find(index, name)
        if _is_plain(value):
            extra[name] = value

    return FileMetadata(
        capture_time=capture_time,
        utc_offset_minutes=utc_offset_minutes,
        make=_text(_find(index, "Make", ("IFD0", "Keys", "UserData"))),
        model=_text(_find(index, "Model", ("IFD0", "Keys", "UserData"))),
        width=width,
        height=height,
        duration_seconds=_seconds(_find(index, "Duration", ("QuickTime", "Composite"))),
        codec=_text(_find(index, "CompressorID")) or _text(_find(index, "VideoCodec")),
        content_identifier=(
            _text(_find(index, "ContentIdentifier")) or _text(_find(index, "MediaGroupUUID"))
        ),
        extra=extra,
    )


def _find(index: _Index, name: str, preferred_groups: Sequence[str] = ()) -> Any:
    """The value of a tag by bare name: a preferred group first, else the first found."""
    found = index.get(name, [])
    for wanted in preferred_groups:
        for _, group, value in found:
            if group == wanted:
                return value
    return found[0][2] if found else None


def _capture_time(index: _Index) -> tuple[datetime | None, int | None, str | None]:
    """The capture time, its UTC offset in minutes, and the tag it came from.

    The time is the camera's local wall-clock time. An offset is reported beside
    it and never applied to it.
    """
    # 1. The EXIF capture time, with sub-seconds and offset when the file has them.
    for name in ("SubSecDateTimeOriginal", "DateTimeOriginal"):
        for key, _, value in index.get(name, []):
            parsed = _parse_timestamp(value)
            if parsed is not None:
                moment, offset = parsed
                if offset is None:
                    offset = _parse_offset(_find(index, "OffsetTimeOriginal"))
                return moment, offset, key
    # 2. The creation date phones write on video: local time with an offset.
    # 3. The QuickTime header date. The specification says UTC and many cameras
    #    write local time, so it is kept as written with no offset claimed.
    for name, group in (("CreationDate", "Keys"), ("CreateDate", "QuickTime")):
        for key, found_group, value in index.get(name, []):
            parsed = _parse_timestamp(value) if found_group == group else None
            if parsed is not None:
                return parsed[0], parsed[1], key
    return None, None, None


def _parse_timestamp(value: Any) -> tuple[datetime, int | None] | None:
    """Split an exiftool timestamp into a naive time and an offset in minutes."""
    if not isinstance(value, str):
        return None
    match = _TIMESTAMP.fullmatch(value.strip())
    if match is None:
        return None
    year, month, day, hour, minute, second = (int(part) for part in match.groups()[:6])
    microsecond = int((match.group(7) or "")[:6].ljust(6, "0"))
    try:
        moment = datetime(year, month, day, hour, minute, second, microsecond)
    except ValueError:
        # A clock that was never set reads 0000:00:00 00:00:00.
        return None
    return moment, _parse_offset(match.group(8))


def _parse_offset(value: Any) -> int | None:
    """``+01:00`` → 60, ``-05:30`` → -330, ``Z`` → 0."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text == "Z":
        return 0
    match = _OFFSET.fullmatch(text)
    if match is None:
        return None
    minutes = int(match.group(2)) * 60 + int(match.group(3))
    return -minutes if match.group(1) == "-" else minutes


def _dimensions(index: _Index) -> tuple[int | None, int | None]:
    """Stored pixel width and height, before any rotation."""
    size = _find(index, "ImageSize", ("Composite",))
    if isinstance(size, str):
        match = _IMAGE_SIZE.fullmatch(size.strip())
        if match is not None:
            return int(match.group(1)), int(match.group(2))
    width = _find(index, "ImageWidth", ("File",))
    height = _find(index, "ImageHeight", ("File",))
    if _is_positive_int(width) and _is_positive_int(height):
        return width, height
    return None, None


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _seconds(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _text(value: Any) -> str | None:
    """A tag value as text. exiftool prints an all-digit name as a JSON number."""
    if value is None or isinstance(value, bool | list | dict):
        return None
    return str(value).strip() or None


def _is_plain(value: Any) -> bool:
    """Whether a value is worth keeping in ``extra``: a JSON scalar, not a binary blob."""
    if isinstance(value, str):
        return not value.startswith("(Binary data")
    return isinstance(value, bool | int | float)


class ExiftoolReader:
    """Reads metadata by running exiftool, one process per batch of files."""

    def __init__(self, exiftool: str = "exiftool", batch_size: int = DEFAULT_BATCH_SIZE) -> None:
        if batch_size < 1:
            raise ValueError(f"batch_size must be at least 1, got {batch_size}")
        self.exiftool = exiftool
        self.batch_size = batch_size
        self._version: str | None = None

    def version(self) -> str:
        """The binary's version, for example ``13.55``. Checked once, then remembered.

        Raises ``ImageRollError`` when the binary is missing, is not exiftool, or
        is older than ``MINIMUM_EXIFTOOL_VERSION``.
        """
        if self._version is None:
            self._version = self._checked_version()
        return self._version

    def read(self, paths: Sequence[Path]) -> dict[Path, FileMetadata]:
        """Metadata for every path given, in the order given.

        A file exiftool cannot read or cannot find has an empty ``FileMetadata()``.
        A problem with exiftool itself raises ``ImageRollError``.
        """
        return {path: metadata_from_tags(tags) for path, tags in self.read_tags(paths).items()}

    def read_tags(self, paths: Sequence[Path]) -> dict[Path, dict[str, Any]]:
        """The tags exiftool printed for every path given, as ``Group:Tag`` → value.

        A file exiftool cannot read or cannot find has no tags.
        """
        unique = list(dict.fromkeys(paths))
        result: dict[Path, dict[str, Any]] = {path: {} for path in unique}
        if not unique:
            return result
        self.version()
        for start in range(0, len(unique), self.batch_size):
            by_argument = {
                _argument(path): path for path in unique[start : start + self.batch_size]
            }
            for argument, tags in self._read_batch(list(by_argument)).items():
                result[by_argument[argument]] = tags
        return result

    def _checked_version(self) -> str:
        completed = self._run(["-ver"], b"")
        printed = completed.stdout.decode("utf-8", "replace").strip()
        match = _VERSION.fullmatch(printed)
        if completed.returncode != 0 or match is None:
            raise ImageRollError(
                f"Couldn't read file metadata: `{self.exiftool} -ver` did not report an "
                f"exiftool version (exit status {completed.returncode}, output {printed[:80]!r}).",
                hint=f"Check that {ENV_EXIFTOOL} points to exiftool. "
                "`exiftool -ver` prints a number such as 13.55.",
            )
        if (int(match.group(1)), int(match.group(2))) < MINIMUM_EXIFTOOL_VERSION:
            major, minor = MINIMUM_EXIFTOOL_VERSION
            raise ImageRollError(
                f"Couldn't read file metadata: {self.exiftool!r} is exiftool {printed}, "
                f"and image-roll needs {major}.{minor} or later.",
                hint="Upgrade exiftool (macOS: brew upgrade exiftool. Debian or Ubuntu: a newer "
                "libimage-exiftool-perl package, or the download from exiftool.org), "
                f"or set {ENV_EXIFTOOL} to a newer binary.",
            )
        return printed

    def _read_batch(self, arguments: Sequence[str]) -> dict[str, dict[str, Any]]:
        """Run exiftool on one batch. Returns tags by the argument that named the file."""
        # Arguments go to exiftool on stdin, one per line, so a long batch cannot
        # overflow the command line. A name with a line break cannot be written
        # that way and goes on the command line instead.
        on_command_line = [name for name in arguments if "\n" in name or "\r" in name]
        on_stdin = [name for name in arguments if name not in on_command_line]
        stdin = "\n".join([*EXIFTOOL_OPTIONS, *on_stdin, ""]).encode("utf-8", "surrogateescape")
        completed = self._run(["-@", "-", *on_command_line], stdin)

        output = completed.stdout.decode("utf-8", "surrogateescape").strip()
        if not output:
            # exiftool prints nothing and exits 1 when it could read no file in the batch.
            if completed.returncode in (0, 1):
                return {}
            reported = completed.stderr.decode("utf-8", "replace").strip()[-300:]
            raise ImageRollError(
                f"Couldn't read file metadata: exiftool stopped with exit status "
                f"{completed.returncode} and printed no results for {len(arguments)} file(s). "
                f"It reported: {reported or 'nothing'}",
                hint=f"Run `{self.exiftool} -ver` to check the installation, then try again.",
            )
        try:
            entries = json.loads(output)
        except ValueError as error:
            raise self._not_json(str(error)) from error
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            raise self._not_json("expected a list of objects")

        wanted = set(arguments)
        found: dict[str, dict[str, Any]] = {}
        for entry in entries:
            source = entry.pop("SourceFile", None)
            if source in wanted:
                found[source] = entry
        return found

    def _not_json(self, reason: str) -> ImageRollError:
        return ImageRollError(
            f"Couldn't read file metadata: exiftool's output was not the JSON image-roll "
            f"asked for ({reason}).",
            hint=f"Check that {ENV_EXIFTOOL} points to exiftool and run "
            f"`{self.exiftool} -ver`, then try again.",
        )

    def _run(self, arguments: Sequence[str], stdin: bytes) -> subprocess.CompletedProcess[bytes]:
        try:
            return subprocess.run(
                [self.exiftool, *arguments], input=stdin, capture_output=True, check=False
            )
        except FileNotFoundError as error:
            raise ImageRollError(
                f"Couldn't read file metadata: the exiftool program {self.exiftool!r} "
                "was not found.",
                hint=_INSTALL_HINT,
            ) from error
        except OSError as error:
            raise ImageRollError(
                f"Couldn't read file metadata: the exiftool program {self.exiftool!r} "
                f"could not be started ({error.strerror or error}).",
                hint=f"Check that the file is exiftool and is executable, or set {ENV_EXIFTOOL} "
                "to the full path of the binary.",
            ) from error


def _argument(path: Path) -> str:
    """A path as exiftool should receive it.

    A relative path gets a leading ``./`` so a name that starts with ``-``, ``#``
    or a space is never read as an option, a comment or padding.
    """
    text = os.fspath(path)
    return text if path.is_absolute() else f"./{text}"
