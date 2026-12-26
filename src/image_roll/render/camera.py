"""The camera's own picture beside a RAW file, which says where the RAW lies in the shot's frame.

It is measured on the shot's cached preview, so no original is opened for it. This module only
names that file. It does not import ``image_roll.analysis``, whose libraries would stay in the
queue's memory while darktable runs. A test holds the two names together.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from image_roll.catalogue.edit import originals
from image_roll.catalogue.models import FileRecord, Shot
from image_roll.config import Settings
from image_roll.preview_cache import cache_file


@dataclass(frozen=True, slots=True)
class CameraPicture:
    """The rendered file of a shot that has a RAW too."""

    file: FileRecord
    #: Its preview, upright and 2048 px on the long side. It is there once the roll is analysed.
    preview: Path


def camera_picture(
    settings: Settings, roll: str, shot: Shot, files: Sequence[FileRecord]
) -> CameraPicture | None:
    """The one that an edit of the shot reads, or ``None`` for a RAW alone."""
    found = originals(shot.shape, files)
    if found is None or found.rendered is None:
        return None
    file = found.rendered
    return CameraPicture(file, cache_file(settings, "v1", roll, file.sha256, "preview.jpg"))
