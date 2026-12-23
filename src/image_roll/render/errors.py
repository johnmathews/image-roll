"""The failures of a render that a person can act on."""

from __future__ import annotations

from image_roll.errors import ImageRollError


class RenderError(ImageRollError):
    """Something stops the whole run."""


class EngineError(RenderError):
    """darktable is missing, does not start, or is another version."""


class NoRoomError(RenderError):
    """A disk has no room for the next file."""


class FileNotRenderedError(ImageRollError):
    """One file gave no render. The run goes on with the next one."""
