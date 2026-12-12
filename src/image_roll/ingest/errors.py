"""The failures an ingest can meet, each written for the person who has to act on it."""

from __future__ import annotations

from image_roll.errors import ImageRollError


class IngestError(ImageRollError):
    """An ingest stopped. No roll was made unless the message says otherwise."""


class SourceError(IngestError):
    """The folder to ingest is missing, is no folder, cannot be read, or holds the dataset."""


class SourceNameError(IngestError):
    """``--source`` has a character a roll name cannot carry."""


class SourceReadError(IngestError):
    """A file or folder on the source could not be read, for example because a card was pulled."""


class DestinationError(IngestError):
    """The dataset is not set up, or refused a write."""


class DestinationFullError(DestinationError):
    """The new files do not fit in the dataset's free space."""


class VerificationError(IngestError):
    """A copy's SHA-256 does not match the source's."""


class InterruptedRollError(IngestError):
    """A roll an earlier run catalogued cannot be finished as it stands."""


class MissingCopyError(IngestError):
    """A file on the source is in the catalogue, and its catalogued copy is not on the dataset."""
