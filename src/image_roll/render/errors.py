"""The failures of a render that a person can act on."""

from __future__ import annotations

import errno
from enum import StrEnum

from image_roll.errors import ImageRollError


class Why(StrEnum):
    """What kind of failure it was. The app has its own words for each (``render.reasons``)."""

    #: darktable or exiftool is missing, does not run or is another version.
    PROGRAM = "program"
    NO_ROOM = "no_room"
    CHANGED = "changed"
    MEMORY = "memory"
    NO_PICTURE = "no_picture"
    #: A file or folder is missing or cannot be used: most often the dataset is not mounted.
    DISK = "disk"
    NOT_STARTED = "not_started"
    UNKNOWN = "unknown"


class RenderError(ImageRollError):
    """Something stops the whole run."""

    def __init__(self, message: str, *, hint: str | None = None, why: Why = Why.UNKNOWN) -> None:
        super().__init__(message, hint=hint)
        self.why = why


class EngineError(RenderError):
    """darktable is missing, does not start, or is another version."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message, hint=hint, why=Why.PROGRAM)


class NoRoomError(RenderError):
    """A disk has no room for the next file."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message, hint=hint, why=Why.NO_ROOM)


class FileNotRenderedError(ImageRollError):
    """One file gave no render. The run goes on with the next one."""

    def __init__(self, message: str, *, why: Why = Why.UNKNOWN) -> None:
        super().__init__(message)
        self.why = why


def why_the_disk(error: OSError) -> Why:
    """Whether a disk is full, or fails in another way."""
    return Why.NO_ROOM if error.errno in (errno.ENOSPC, errno.EDQUOT) else Why.DISK
