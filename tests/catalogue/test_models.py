from __future__ import annotations

from datetime import timedelta
from pathlib import PurePosixPath

import pytest

from image_roll.catalogue.models import (
    CLOSABLE_ROLL_STATES,
    LEGAL_ROLL_MOVES,
    LEGAL_STAGE_MOVES,
    REJECT_RETENTION,
    RETENTION_STAGES,
    REVIEWABLE_ROLL_STATES,
    STAGE_MOVES_BY_ROLL_STATE,
    Decision,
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


def test_nothing_leaves_archived_or_deleted_and_nothing_skips_promotion() -> None:
    assert not any(src in (Stage.ARCHIVED, Stage.DELETED) for src, _ in LEGAL_STAGE_MOVES)
    assert (Stage.INBOX, Stage.UPLOADED) not in LEGAL_STAGE_MOVES
    assert (Stage.REJECTED, Stage.PROMOTED) not in LEGAL_STAGE_MOVES
    assert (Stage.REJECTED, Stage.INBOX) in LEGAL_STAGE_MOVES  # undo a reject


def test_only_an_uploaded_file_is_archived_and_only_a_set_aside_file_is_deleted() -> None:
    """ADR-0010: a keeper is never deleted, and a set-aside file waits out the retention first."""
    assert {old for old, new in LEGAL_STAGE_MOVES if new is Stage.ARCHIVED} == {Stage.UPLOADED}
    assert {old for old, new in LEGAL_STAGE_MOVES if new is Stage.SET_ASIDE} == {Stage.REJECTED}
    assert {old for old, new in LEGAL_STAGE_MOVES if new is Stage.DELETED} == {Stage.SET_ASIDE}
    assert frozenset({Stage.ARCHIVED, Stage.SET_ASIDE, Stage.DELETED}) == RETENTION_STAGES


def test_a_file_is_deleted_only_while_its_roll_is_closed() -> None:
    allowing = {
        state
        for state, moves in STAGE_MOVES_BY_ROLL_STATE.items()
        if (Stage.SET_ASIDE, Stage.DELETED) in moves
    }
    assert allowing == {RollState.CLOSED}


def test_a_file_is_set_aside_only_once_nothing_of_its_roll_is_on_its_way_to_immich() -> None:
    allowing = {
        state
        for state, moves in STAGE_MOVES_BY_ROLL_STATE.items()
        if (Stage.REJECTED, Stage.SET_ASIDE) in moves
    }
    assert allowing == CLOSABLE_ROLL_STATES == {RollState.UPLOADED, RollState.NOTHING_KEPT}


def test_a_roll_is_closed_only_from_a_state_that_records_its_upload() -> None:
    assert {old for old, new in LEGAL_ROLL_MOVES if new is RollState.CLOSED} == CLOSABLE_ROLL_STATES
    assert not any(src is RollState.CLOSED for src, _ in LEGAL_ROLL_MOVES)
    assert {old for old, new in LEGAL_ROLL_MOVES if new is RollState.NOTHING_KEPT} == {
        RollState.APPROVED
    }


def test_set_aside_files_are_kept_for_fourteen_days() -> None:
    assert timedelta(days=14) == REJECT_RETENTION


def test_a_roll_can_be_approved_without_analysis() -> None:
    assert (RollState.INGESTED, RollState.APPROVED) in LEGAL_ROLL_MOVES


def test_decisions_are_open_only_before_approval() -> None:
    assert frozenset({RollState.INGESTED, RollState.ANALYSED}) == REVIEWABLE_ROLL_STATES


def test_a_reject_an_earlier_release_stored_is_shown_as_undecided() -> None:
    """ADR-0013: a shot is marked keep or left undecided. ``reject`` is only ever read."""
    assert Decision.REJECT.shown is Decision.UNDECIDED
    assert Decision.UNDECIDED.shown is Decision.UNDECIDED
    assert Decision.KEEP.shown is Decision.KEEP
