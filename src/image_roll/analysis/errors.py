"""The failures of an analysis run that a person can act on."""

from __future__ import annotations

from image_roll.errors import ImageRollError


class AnalysisError(ImageRollError):
    """Something analysis refused or could not do."""


class RollNotAnalysableError(AnalysisError):
    """The roll is approved or uploaded: its results are fixed."""


class RollNotAnalysedError(AnalysisError):
    """A re-rank was asked for a roll that has no analysis results yet."""


class RollFolderMissingError(AnalysisError):
    """The roll is in the catalogue and its folder is not in the inbox."""


class TuningFileError(AnalysisError):
    """The tuning file is unreadable or holds a value analysis cannot use."""


class PreviewCacheError(AnalysisError):
    """A proxy could not be written to the preview cache."""


class ModelFileError(AnalysisError):
    """A model file could not be fetched, or is missing or wrong where it is opened."""
