"""The errors of the LUT tools."""

from __future__ import annotations

from image_roll.errors import ImageRollError


class LutError(ImageRollError):
    """A chart, a LUT file or a profile cannot be used."""


class ExportError(LutError):
    """An exported TIFF is missing, or was not exported the way these tools need it."""


class CubeError(LutError):
    """A ``.cube`` file is malformed, or is of a kind these tools do not take."""


class ProfileError(LutError):
    """A preset or profile file holds no colour table these tools can read."""


class PairError(LutError):
    """Two pictures are not one photo developed twice, or do not lie on one another."""


class MatchError(LutError):
    """A LUT cannot be fitted, or belongs to another camera or recipe."""


class ScratchError(ImageRollError):
    """The tools cannot keep their own files. No photo is at fault, so the work stops."""
