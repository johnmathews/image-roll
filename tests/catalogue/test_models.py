from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from image_roll.catalogue.models import (
    LEGAL_ROLL_MOVES,
    LEGAL_STAGE_MOVES,
    REVIEWABLE_ROLL_STATES,
    FileKind,
    RollState,
    ScannedFile,
    ShotDraft,
    ShotShape,
    Stage,
)


def scanned(path: str, kind: FileKind = FileKind.RENDERED) -> ScannedFile:
    return ScannedFile(
        rel_path=PurePosixPath(path), size=1, sha256="0" * 64, kind=kind, format="jpeg"
    )


@pytest.mark.parametrize(
    ("path", "stem"),
    [
        ("DCIM/100_FUJI/DSCF0001.RAF", "DSCF0001"),
        ("DCIM/100_FUJI/DSCF0001.RAF.xmp", "DSCF0001"),
        ("IMG_1234.HEIC", "IMG_1234"),
        ("notes", "notes"),
    ],
)
def test_stem_is_the_name_up_to_the_first_dot(path: str, stem: str) -> None:
    assert scanned(path).stem == stem


def test_a_shot_needs_at_least_one_file() -> None:
    with pytest.raises(ValueError, match="no files"):
        ShotDraft(key="DCIM/DSCF0001", shape=ShotShape.RAW, files=())


def test_nothing_leaves_uploaded_and_nothing_skips_promotion() -> None:
    assert not any(src is Stage.UPLOADED for src, _ in LEGAL_STAGE_MOVES)
    assert (Stage.INBOX, Stage.UPLOADED) not in LEGAL_STAGE_MOVES
    assert (Stage.REJECTED, Stage.PROMOTED) not in LEGAL_STAGE_MOVES
    assert (Stage.REJECTED, Stage.INBOX) in LEGAL_STAGE_MOVES  # undo a reject


def test_a_roll_can_be_approved_without_analysis() -> None:
    assert (RollState.INGESTED, RollState.APPROVED) in LEGAL_ROLL_MOVES
    assert not any(src is RollState.UPLOADED for src, _ in LEGAL_ROLL_MOVES)


def test_decisions_are_open_only_before_approval() -> None:
    assert frozenset({RollState.INGESTED, RollState.ANALYSED}) == REVIEWABLE_ROLL_STATES
