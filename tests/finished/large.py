"""A large roll in the catalogue alone, for what an approval costs."""

from __future__ import annotations

import hashlib
from pathlib import PurePosixPath

from image_roll.catalogue.edit import Edit
from image_roll.catalogue.models import (
    FileKind,
    FileMetadata,
    Roll,
    ScannedFile,
    ShotDraft,
    ShotShape,
)
from image_roll.catalogue.store import Catalogue
from tests.finished.rolls import TAKEN


def large_roll(catalogue: Catalogue, *, shots: int, edits: int, edit: Edit) -> Roll:
    """So many pairs, the first of them with this edit."""
    drafts = []
    for number in range(shots):
        key = f"DCIM/100TEST/DSCF{number:04}"
        files = tuple(
            ScannedFile(
                PurePosixPath(key + ending),
                1000,
                hashlib.sha256((key + ending).encode()).hexdigest(),
                kind,
                file_format,
                FileMetadata(TAKEN, 60, "Demo", "Demo Camera", 6000, 4000),
            )
            for ending, kind, file_format in (
                (".JPG", FileKind.RENDERED, "jpeg"),
                (".RAF", FileKind.RAW, "raf"),
            )
        )
        drafts.append(ShotDraft(key, ShotShape.RAW_RENDERED, files, TAKEN, "Demo", "Demo Camera"))
    roll = catalogue.create_roll("2026-12-02_test_01", "test", drafts, actor="test")
    for shot in catalogue.list_shots(roll.id)[:edits]:
        catalogue.set_edit(shot.id, edit, made_on=None, actor="test", action="edited")
    return roll
