"""The errors of the preset check."""

from __future__ import annotations

from image_roll.errors import ImageRollError


class PresetCheckError(ImageRollError):
    """The preset check could not run, or what it wrote cannot be read."""


class LutsNotReadError(ImageRollError):
    """The disk did not give the LUTs of the last preset check, so nobody knows which there are.

    That passes, or a person mends the disk. It never means that there is no LUT.
    """

    def __init__(self, error: OSError, path: object, *, said: str = "", hint: str = "") -> None:
        #: Why, in the system's words, without the path.
        self.why = error.strerror or type(error).__name__
        self.reason = f"the server's disk did not give {path} ({self.why})"
        super().__init__(
            said or f"Couldn't read the LUTs of the presets: {self.reason}.",
            hint=hint
            or "Check that the photos dataset is mounted, that its disk works and that "
            "image-roll's user can read it. Then try again.",
        )
        self.error, self.path = error, path
