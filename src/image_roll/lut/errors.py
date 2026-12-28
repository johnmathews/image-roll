"""The errors of the LUT tools."""

from __future__ import annotations

from dataclasses import dataclass

from image_roll.errors import ImageRollError


class LutError(ImageRollError):
    """A chart, a LUT file or a profile cannot be used."""


class ExportError(LutError):
    """An exported TIFF is missing, or was not exported the way these tools need it."""


class StrongTonesError(ExportError):
    """A preset's chart cannot be used, and the preset's own tone settings are the likely cause.

    The photos were exported as they should be, so they can do without the chart.
    """

    def __init__(self, message: str, *, tones: tuple[str, ...], hint: str | None = None) -> None:
        super().__init__(message, hint=hint)
        #: The settings, as the editor names them.
        self.tones = tones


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


@dataclass(frozen=True, slots=True)
class Refusal:
    """What an error said, for as long as it is needed.

    An exception that is kept keeps its traceback, and so everything the failed call held. For
    one photo that is about 150 MB of pictures.
    """

    message: str
    hint: str | None = None

    @classmethod
    def of(cls, error: ImageRollError) -> Refusal:
        return cls(error.message, error.hint)

    def __str__(self) -> str:
        return " ".join(part for part in (self.message, self.hint) if part)
