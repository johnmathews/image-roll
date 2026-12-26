"""What the catalogue keeps about a kept file Immich does not hold (ADR-0014).

``Catalogue.record_upload`` records which files immich-go left out, the upload's own
event and the roll's move to ``uploaded`` in one transaction (``docs/catalogue.md`` §12).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from image_roll.catalogue import store
from image_roll.catalogue.models import REJECT_RETENTION, Roll, RollState, Stage
from image_roll.catalogue.store import (
    ROLL_STATE_CHANGED,
    Catalogue,
    IllegalRollMoveError,
    UnknownFileError,
)
from image_roll.config import Settings
from tests.catalogue.test_retention import (
    NOT_KEPT,
    Clock,
    archive,
    file_named,
    library_path,
    new_roll,
    sweep,
)
from tests.catalogue.test_store import snapshot

ACTION = "upload_succeeded"
REASON = "discovered unknown file: useless file"


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(store, "_now", clock)
    return clock


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


@pytest.fixture
def roll(catalogue: Catalogue) -> Roll:
    """Four shots: ``keep`` (RAW + JPEG) and ``also`` are kept, ``drop`` and ``clip`` not."""
    return new_roll(catalogue)


def sent(catalogue: Catalogue, roll: Roll) -> Roll:
    """What promote and upload do before the record: approve the roll, leave the shots not
    kept at ``rejected`` and move the kept ones on to ``uploaded``."""
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    for shot in catalogue.list_shots(roll.id):
        if shot.key.endswith(NOT_KEPT):
            catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="promote")
            continue
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="promote")
        catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="upload")
    return catalogue.get_roll_by_id(roll.id)


def marks(catalogue: Catalogue, roll: Roll) -> dict[str, str | None]:
    return {
        str(record.rel_path): record.not_in_immich
        for record in catalogue.list_files(roll_id=roll.id)
    }


def raw_update(db_path: Path, sql: str, *parameters: object) -> None:
    """Change a row behind the store's back, as a database tool could."""
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        connection.execute(sql, parameters)


# --- recording an upload --------------------------------------------------------------------


def test_record_upload_marks_the_files_logs_the_action_and_moves_the_roll(
    catalogue: Catalogue, roll: Roll
) -> None:
    sent(catalogue, roll)
    also = file_named(catalogue, roll, "also.jpg")
    before = len(catalogue.events())

    recorded = catalogue.record_upload(
        roll.id, {also.id: REASON}, actor="upload", action=ACTION, detail={"files": 3}
    )

    assert recorded.state is RollState.UPLOADED
    assert catalogue.get_roll_by_id(roll.id) == recorded
    assert marks(catalogue, roll) == {
        "keep.RAF": None,
        "keep.JPG": None,
        "also.jpg": REASON,
        "drop.jpg": None,
        "clip.MOV": None,
    }
    assert catalogue.get_file(also.id).not_in_immich == REASON
    # The upload's own event, then the roll's move: the order upload has always logged.
    succeeded, moved = catalogue.events()[before:]
    assert (succeeded.action, succeeded.actor, succeeded.roll_id) == (ACTION, "upload", roll.id)
    assert succeeded.detail == {
        "files": 3,
        "not_in_immich": [{"file_id": also.id, "path": "also.jpg", "reason": REASON}],
    }
    assert (moved.action, moved.actor, moved.old, moved.new) == (
        ROLL_STATE_CHANGED,
        "upload",
        "approved",
        "uploaded",
    )
    # The stages are the stage machine's, untouched.
    assert {record.stage for record in catalogue.list_files() if record.not_in_immich} == {
        Stage.UPLOADED
    }


def test_an_upload_that_left_nothing_out_marks_nothing(catalogue: Catalogue, roll: Roll) -> None:
    sent(catalogue, roll)

    catalogue.record_upload(roll.id, {}, actor="upload", action=ACTION)

    assert set(marks(catalogue, roll).values()) == {None}
    assert catalogue.events()[-2].detail == {"not_in_immich": []}
    assert catalogue.get_roll_by_id(roll.id).state is RollState.UPLOADED


def test_files_are_listed_in_the_event_by_id(catalogue: Catalogue, roll: Roll) -> None:
    sent(catalogue, roll)
    raf, jpg = (file_named(catalogue, roll, name) for name in ("keep.RAF", "keep.JPG"))

    catalogue.record_upload(
        roll.id, {jpg.id: "discarded banned", raf.id: REASON}, actor="upload", action=ACTION
    )

    assert catalogue.events()[-2].detail["not_in_immich"] == [
        {"file_id": raf.id, "path": "keep.RAF", "reason": REASON},
        {"file_id": jpg.id, "path": "keep.JPG", "reason": "discarded banned"},
    ]


def test_a_file_never_uploaded_reads_as_in_immich(catalogue: Catalogue, roll: Roll) -> None:
    assert set(marks(catalogue, roll).values()) == {None}


def test_the_mark_stays_through_the_archive_and_the_close(catalogue: Catalogue, roll: Roll) -> None:
    sent(catalogue, roll)
    also = file_named(catalogue, roll, "also.jpg")
    catalogue.record_upload(roll.id, {also.id: REASON}, actor="upload", action=ACTION)

    archived = catalogue.mark_archived(also.id, library_path(also), actor="archive")
    for record in catalogue.list_files(roll_id=roll.id):
        if record.stage is Stage.UPLOADED:
            catalogue.mark_archived(record.id, library_path(record), actor="archive")
    catalogue.close_roll(roll.id, actor="close")

    assert archived.not_in_immich == REASON
    after = catalogue.get_file(also.id)
    assert (after.stage, after.not_in_immich) == (Stage.ARCHIVED, REASON)
    assert catalogue.get_roll_by_id(roll.id).state is RollState.CLOSED


def test_a_retired_roll_still_says_which_file_immich_did_not_take_and_why(
    clock: Clock, catalogue: Catalogue, roll: Roll
) -> None:
    """ADR-0049. The roll's rows go, and with them the only other place that says it."""
    sent(catalogue, roll)
    also = file_named(catalogue, roll, "also.jpg")
    catalogue.record_upload(roll.id, {also.id: REASON}, actor="upload", action=ACTION)
    archive(catalogue, roll)
    catalogue.close_roll(roll.id, actor="close")
    sweep(catalogue, clock.advance(REJECT_RETENTION))
    files = catalogue.list_files(roll_id=roll.id)

    catalogue.retire_roll(roll.id, actor="sweep")

    found = catalogue.retired_copies(record.sha256 for record in files)
    copies = {copy.rel_path: copy for each in found.values() for copy in each}
    assert len(copies) == len(files) == 5
    assert {str(path) for path, copy in copies.items() if copy.not_in_immich} == {
        str(also.rel_path)
    }
    assert copies[also.rel_path].not_in_immich == REASON
    assert copies[also.rel_path].library_path == library_path(also)
    # Of the others it says that nothing was recorded against them, not that it is unknown.
    assert all(copy.immich_recorded for copy in copies.values())


# --- what it refuses ------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["ingested", "uploaded"])
def test_record_upload_refuses_a_roll_that_is_not_approved(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: str
) -> None:
    if state == "uploaded":
        sent(catalogue, roll)
        catalogue.record_upload(roll.id, {}, actor="upload", action=ACTION)
    also = file_named(catalogue, roll, "also.jpg")
    before = snapshot(db_path)

    with pytest.raises(IllegalRollMoveError) as caught:
        catalogue.record_upload(roll.id, {also.id: REASON}, actor="upload", action=ACTION)

    assert roll.name in caught.value.message
    assert f"'{state}'" in caught.value.message
    assert "Nothing was changed" in caught.value.message
    assert caught.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize("fault", ["other roll", "not uploaded", "empty reason", "unknown"])
def test_record_upload_refuses_a_faulty_file_and_changes_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path, fault: str
) -> None:
    sent(catalogue, roll)
    other = new_roll(catalogue, "2026-12-02_test_01", prefix="other-")
    also = file_named(catalogue, roll, "also.jpg")
    named: dict[int, str] = {also.id: REASON}
    if fault == "other roll":
        named[file_named(catalogue, other, "other-also.jpg").id] = REASON
    elif fault == "not uploaded":
        named[file_named(catalogue, roll, "drop.jpg").id] = REASON
    elif fault == "empty reason":
        named[also.id] = "  "
    else:
        named[99_999] = REASON
    before = snapshot(db_path)

    with pytest.raises(UnknownFileError if fault == "unknown" else ValueError):
        catalogue.record_upload(roll.id, named, actor="upload", action=ACTION)

    assert snapshot(db_path) == before
    assert catalogue.get_roll_by_id(roll.id).state is RollState.APPROVED


@pytest.mark.parametrize("action", ["", "stage_changed", "roll_state_changed"])
def test_record_upload_refuses_an_action_the_store_keeps_for_itself(
    catalogue: Catalogue, roll: Roll, db_path: Path, action: str
) -> None:
    sent(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="cannot be recorded"):
        catalogue.record_upload(roll.id, {}, actor="upload", action=action)

    assert snapshot(db_path) == before


def test_a_failure_before_the_commit_marks_no_file(
    catalogue: Catalogue, roll: Roll, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One transaction: the marks exist only together with the roll's move to ``uploaded``."""
    sent(catalogue, roll)
    also = file_named(catalogue, roll, "also.jpg")
    before = snapshot(db_path)

    def failing(*args: object, **kwargs: object) -> None:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr(Catalogue, "_set_roll_state", failing)
    with pytest.raises(RuntimeError, match="the disk went away"):
        catalogue.record_upload(roll.id, {also.id: REASON}, actor="upload", action=ACTION)

    assert snapshot(db_path) == before
    assert catalogue.get_file(also.id).not_in_immich is None


# --- what the schema holds ------------------------------------------------------------------


def test_the_schema_keeps_a_mark_once_it_is_set(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    sent(catalogue, roll)
    also = file_named(catalogue, roll, "also.jpg")
    catalogue.record_upload(roll.id, {also.id: REASON}, actor="upload", action=ACTION)

    for value in (None, "uploaded after all"):
        with pytest.raises(sqlite3.IntegrityError, match="stays so"):
            raw_update(db_path, "UPDATE files SET not_in_immich = ? WHERE id = ?", value, also.id)
    # Writing the same value again is no change, and other columns still change.
    raw_update(db_path, "UPDATE files SET not_in_immich = ? WHERE id = ?", REASON, also.id)
    raw_update(db_path, "UPDATE files SET make = 'Maker' WHERE id = ?", also.id)

    assert catalogue.get_file(also.id).not_in_immich == REASON


def test_the_schema_allows_a_mark_only_on_a_file_after_its_upload(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    waiting = file_named(catalogue, roll, "also.jpg")  # still at inbox
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        raw_update(db_path, "UPDATE files SET not_in_immich = ? WHERE id = ?", REASON, waiting.id)
    sent(catalogue, roll)
    dropped = file_named(catalogue, roll, "drop.jpg")  # at rejected
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        raw_update(db_path, "UPDATE files SET not_in_immich = ? WHERE id = ?", REASON, dropped.id)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        raw_update(db_path, "UPDATE files SET not_in_immich = '' WHERE id = ?", waiting.id)

    assert set(marks(catalogue, roll).values()) == {None}
