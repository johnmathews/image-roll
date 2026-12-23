"""The errors of the preset check."""

from __future__ import annotations

from image_roll.errors import ImageRollError


class PresetCheckError(ImageRollError):
    """The preset check could not run, or what it wrote cannot be read."""
