"""Retention in the catalogue (ADR-0010): archiving a keeper, closing a roll, which files
may be deleted, recording a deletion, and retiring a finished roll."""

from __future__ import annotations

import random
import shutil
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pytest

from image_roll.catalogue import store as store_module
from image_roll.catalogue.analysis_models import (
    AnalysisGroupDraft,
    GroupKind,
    ShotAnalysisDraft,
    Suggestion,
)
from image_roll.catalogue.models import (
    CLOSABLE_ROLL_STATES,
    REJECT_RETENTION,
    STAGE_MOVES_BY_ROLL_STATE,
    Decision,
    DeletableFile,
    FileFate,
    FileKind,
    FileRecord,
    RetiredFile,
    Roll,
    RollState,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import (
    Catalogue,
    CataloguedCopy,
    ClockBehindError,
    DuplicateRollError,
    FileNotDeletableError,
    IllegalStageMoveError,
    InvalidLibraryPathError,
    RollNotClosableError,
    RollNotRetirableError,
    UnknownFileError,
    UnknownRollError,
)
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from tests.catalogue.test_store import draft, execute, raw_plus_jpeg, scanned, snapshot

START = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
ROLL = "2026-12-01_test_01"
#: The shots of the test roll that the reviewer did not keep.
NOT_KEPT = ("drop", "clip")


class Clock:
    """The store's clock, held by the test. Each reading is a millisecond after the last."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        self.now += timedelta(milliseconds=1)
        return self.now

    def advance(self, by: timedelta) -> datetime:
        self.now += by
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    held = Clock()
    monkeypatch.setattr(store_module, "_now", held)
    return held


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path, clock: Clock) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


def new_roll(catalogue: Catalogue, name: str = ROLL, prefix: str = "") -> Roll:
    """A roll of four shots: ``keep`` (RAW + JPEG), ``also``, ``drop`` and the video ``clip``."""
    return catalogue.create_roll(
        name,
        "test",
        [
            raw_plus_jpeg(f"{prefix}keep"),
            draft(f"{prefix}also"),
            draft(f"{prefix}drop"),
            draft(
                f"{prefix}clip",
                scanned(f"{prefix}clip.MOV", kind=FileKind.VIDEO, format="mov"),
                shape=ShotShape.VIDEO,
            ),
        ],
        actor="ingest",
    )


@pytest.fixture
def roll(catalogue: Catalogue) -> Roll:
    return new_roll(catalogue)


def library_path(record: FileRecord) -> PurePosixPath:
    return PurePosixPath("2026/12/01") / record.rel_path.name


def upload(catalogue: Catalogue, roll: Roll, not_kept: tuple[str, ...] = NOT_KEPT) -> None:
    """Approve the roll, leave the shots named at ``rejected`` and record the upload of the rest."""
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    kept = 0
    for shot in catalogue.list_shots(roll.id):
        if shot.key.endswith(not_kept):
            catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="promote")
            continue
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="promote")
        catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="upload")
        kept += 1
    state = RollState.UPLOADED if kept else RollState.NOTHING_KEPT
    catalogue.set_roll_state(roll.id, state, actor="upload")


def archive(catalogue: Catalogue, roll: Roll) -> None:
    for record in catalogue.list_files(roll_id=roll.id):
        if record.stage is Stage.UPLOADED:
            catalogue.mark_archived(record.id, library_path(record), actor="archive")


def close(catalogue: Catalogue, roll: Roll, not_kept: tuple[str, ...] = NOT_KEPT) -> Roll:
    """Take a new roll all the way to closed."""
    upload(catalogue, roll, not_kept)
    archive(catalogue, roll)
    return catalogue.close_roll(roll.id, actor="close")


def sweep(catalogue: Catalogue, now: datetime) -> list[int]:
    """Record the deletion of every file that may be deleted at ``now``."""
    deleted = []
    for each in catalogue.deletable_files(now):
        catalogue.mark_deleted(each.file_id, now=now, actor="sweep")
        deleted.append(each.file_id)
    return deleted


def by_stage(catalogue: Catalogue, roll: Roll) -> dict[str, Stage]:
    return {str(record.rel_path): record.stage for record in catalogue.list_files(roll_id=roll.id)}


def file_named(catalogue: Catalogue, roll: Roll, name: str) -> FileRecord:
    return next(
        record for record in catalogue.list_files(roll_id=roll.id) if str(record.rel_path) == name
    )


# --- archiving a keeper --------------------------------------------------------------------


def test_mark_archived_records_the_place_the_time_and_one_event(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    upload(catalogue, roll)
    record = file_named(catalogue, roll, "keep.RAF")
    earlier = len(catalogue.events())

    archived = catalogue.mark_archived(
        record.id, PurePosixPath("2026/12/01/keep.RAF"), actor="archive"
    )

    assert archived.stage is Stage.ARCHIVED
    assert archived.library_path == PurePosixPath("2026/12/01/keep.RAF")
    assert archived.archived_at == clock.now
    assert archived.set_aside_at is archived.deleted_at is None
    assert archived == catalogue.get_file(record.id)
    (event,) = catalogue.events()[earlier:]
    assert (event.action, event.actor, event.at) == ("stage_changed", "archive", clock.now)
    assert (event.roll_id, event.shot_id, event.file_id) == (roll.id, record.shot_id, record.id)
    assert (event.old, event.new) == ("uploaded", "archived")
    assert event.detail == {"library_path": "2026/12/01/keep.RAF"}
    # The other file of the shot is archived by its own call.
    assert file_named(catalogue, roll, "keep.JPG").stage is Stage.UPLOADED


def test_archiving_a_file_again_at_the_same_place_changes_and_logs_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    """A rerun after a crash finds the file already recorded and carries on."""
    upload(catalogue, roll)
    record = file_named(catalogue, roll, "also.jpg")
    first = catalogue.mark_archived(record.id, library_path(record), actor="archive")
    before = snapshot(db_path)

    again = catalogue.mark_archived(record.id, library_path(record), actor="archive")

    assert again == first
    assert snapshot(db_path) == before


def test_an_archived_file_does_not_move_to_another_place(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    upload(catalogue, roll)
    record = file_named(catalogue, roll, "also.jpg")
    catalogue.mark_archived(record.id, library_path(record), actor="archive")
    before = snapshot(db_path)

    with pytest.raises(InvalidLibraryPathError) as caught:
        catalogue.mark_archived(record.id, PurePosixPath("2026/12/02/also.jpg"), actor="archive")

    assert isinstance(caught.value, ImageRollError)
    assert "'2026/12/01/also.jpg'" in caught.value.message
    assert "'2026/12/02/also.jpg'" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


@pytest.mark.parametrize("path", ["/library/2026/a.jpg", "", ".", "2026/../../a.jpg", "../a.jpg"])
def test_a_library_path_that_leaves_the_library_is_refused(
    catalogue: Catalogue, roll: Roll, db_path: Path, path: str
) -> None:
    upload(catalogue, roll)
    record = file_named(catalogue, roll, "also.jpg")
    before = snapshot(db_path)

    with pytest.raises(InvalidLibraryPathError) as caught:
        catalogue.mark_archived(record.id, PurePosixPath(path), actor="archive")

    assert "does not stay inside the library folder" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


@pytest.mark.parametrize("stage", [Stage.INBOX, Stage.REJECTED, Stage.PROMOTED])
def test_only_an_uploaded_file_is_archived(
    catalogue: Catalogue, roll: Roll, db_path: Path, stage: Stage
) -> None:
    upload(catalogue, roll)
    record = file_named(catalogue, roll, "also.jpg")
    execute(db_path, f"UPDATE files SET stage = '{stage.value}' WHERE id = {record.id}")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.mark_archived(record.id, library_path(record), actor="archive")

    assert isinstance(caught.value, ImageRollError)
    assert "also.jpg" in caught.value.message
    assert f"from '{stage.value}' to 'archived'" in caught.value.message
    assert caught.value.hint is not None
    assert f"From '{stage.value}' a file can move to" in caught.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize("state", sorted(set(RollState) - {RollState.UPLOADED}))
def test_a_file_is_archived_only_once_its_rolls_upload_is_recorded(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: RollState
) -> None:
    """Upload moves a file to ``uploaded`` before it records the roll's upload."""
    upload(catalogue, roll)
    record = file_named(catalogue, roll, "also.jpg")
    execute(db_path, f"UPDATE rolls SET state = '{state.value}' WHERE id = {roll.id}")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.mark_archived(record.id, library_path(record), actor="archive")

    assert f"its roll is {state.value}" in caught.value.message
    assert roll.name in caught.value.message
    assert caught.value.hint == (
        "A file moves from 'uploaded' to 'archived' while its roll is uploaded."
    )
    assert snapshot(db_path) == before


def test_an_unknown_file_is_a_named_error(catalogue: Catalogue, roll: Roll) -> None:
    with pytest.raises(UnknownFileError) as caught:
        catalogue.get_file(999)
    assert "999" in caught.value.message
    assert caught.value.hint is not None
    with pytest.raises(UnknownFileError):
        catalogue.mark_archived(999, PurePosixPath("2026/12/01/a.jpg"), actor="archive")
    with pytest.raises(UnknownFileError):
        catalogue.mark_deleted(999, now=START, actor="sweep")


def test_catalogued_copies_says_at_which_stage_and_where_in_the_library_a_file_is(
    catalogue: Catalogue, roll: Roll
) -> None:
    close(catalogue, roll)
    kept = file_named(catalogue, roll, "also.jpg")
    aside = file_named(catalogue, roll, "drop.jpg")

    found = catalogue.catalogued_copies([kept.sha256, aside.sha256])

    assert found[kept.sha256] == (
        CataloguedCopy(
            sha256=kept.sha256,
            roll=ROLL,
            rel_path=PurePosixPath("also.jpg"),
            size=1,
            kind=FileKind.RENDERED,
            stage=Stage.ARCHIVED,
            library_path=PurePosixPath("2026/12/01/also.jpg"),
        ),
    )
    assert [(copy.stage, copy.library_path) for copy in found[aside.sha256]] == [
        (Stage.SET_ASIDE, None)
    ]


# --- closing a roll ------------------------------------------------------------------------


def test_close_roll_sets_every_file_not_kept_aside_at_one_time_and_closes_the_roll(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    upload(catalogue, roll)
    archive(catalogue, roll)
    earlier = len(catalogue.events())

    closed = catalogue.close_roll(roll.id, actor="close")

    assert closed.state is RollState.CLOSED
    assert closed == catalogue.get_roll(roll.name)
    assert by_stage(catalogue, roll) == {
        "keep.RAF": Stage.ARCHIVED,
        "keep.JPG": Stage.ARCHIVED,
        "also.jpg": Stage.ARCHIVED,
        "drop.jpg": Stage.SET_ASIDE,
        "clip.MOV": Stage.SET_ASIDE,
    }
    aside = [
        record
        for record in catalogue.list_files(roll_id=roll.id)
        if record.stage is Stage.SET_ASIDE
    ]
    assert {record.set_aside_at for record in aside} == {clock.now}
    assert all(record.deleted_at is None and record.library_path is None for record in aside)
    *moves, state = catalogue.events()[earlier:]
    assert [(e.action, e.file_id, e.old, e.new) for e in moves] == [
        ("stage_changed", record.id, "rejected", "set_aside") for record in aside
    ]
    assert (state.action, state.roll_id, state.old, state.new) == (
        "roll_state_changed",
        roll.id,
        "uploaded",
        "closed",
    )
    assert {event.at for event in (*moves, state)} == {clock.now}
    assert {event.actor for event in (*moves, state)} == {"close"}


def test_a_roll_with_nothing_kept_closes_with_every_file_set_aside(
    catalogue: Catalogue, roll: Roll
) -> None:
    """Its confirmation counts as the record of its upload: it has nothing to upload."""
    upload(catalogue, roll, not_kept=("keep", "also", "drop", "clip"))
    assert catalogue.get_roll(roll.name).state is RollState.NOTHING_KEPT

    closed = catalogue.close_roll(roll.id, actor="close")

    assert closed.state is RollState.CLOSED
    assert set(by_stage(catalogue, roll).values()) == {Stage.SET_ASIDE}
    assert catalogue.events(roll_id=roll.id)[-1].old == "nothing_kept"


def test_a_roll_promoted_with_keep_everything_closes_with_nothing_set_aside(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    """ADR-0010: the stage decides, never the decision. These shots are undecided and were kept."""
    assert {shot.decision for shot in catalogue.list_shots(roll.id)} == {Decision.UNDECIDED}

    closed = close(catalogue, roll, not_kept=())

    assert closed.state is RollState.CLOSED
    assert set(by_stage(catalogue, roll).values()) == {Stage.ARCHIVED}
    assert catalogue.deletable_files(clock.advance(timedelta(days=400))) == ()


@pytest.mark.parametrize(
    "state", sorted(set(RollState) - CLOSABLE_ROLL_STATES - {RollState.CLOSED})
)
def test_a_roll_whose_upload_is_not_recorded_is_not_closed(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: RollState
) -> None:
    """Even with every file at a stage the close would accept."""
    upload(catalogue, roll, not_kept=("keep", "also", "drop", "clip"))
    execute(db_path, f"UPDATE rolls SET state = '{state.value}' WHERE id = {roll.id}")
    before = snapshot(db_path)

    with pytest.raises(RollNotClosableError) as caught:
        catalogue.close_roll(roll.id, actor="close")

    assert isinstance(caught.value, ImageRollError)
    assert roll.name in caught.value.message
    assert f"the roll is {state.value}" in caught.value.message
    assert "uploaded or nothing_kept" in caught.value.message
    assert caught.value.hint is not None
    command = "promote" if state in (RollState.INGESTED, RollState.ANALYSED) else "upload"
    assert f"image-roll {command} {roll.name}" in caught.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize("stage", [Stage.INBOX, Stage.PROMOTED, Stage.UPLOADED])
def test_a_roll_with_a_keeper_that_is_not_archived_is_not_closed(
    catalogue: Catalogue, roll: Roll, db_path: Path, stage: Stage
) -> None:
    upload(catalogue, roll)
    archive(catalogue, roll)
    record = file_named(catalogue, roll, "also.jpg")
    execute(
        db_path,
        f"UPDATE files SET stage = '{stage.value}', library_path = NULL, archived_at = NULL "
        f"WHERE id = {record.id}",
    )
    before = snapshot(db_path)

    with pytest.raises(RollNotClosableError) as caught:
        catalogue.close_roll(roll.id, actor="close")

    assert "1 file of it is neither archived nor at stage 'rejected'" in caught.value.message
    assert f"also.jpg, at stage '{stage.value}'" in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll upload {roll.name}" in caught.value.hint
    assert snapshot(db_path) == before
    assert catalogue.get_roll(roll.name).state is RollState.UPLOADED


def test_closing_a_closed_roll_changes_and_logs_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    """A second close must not restart the 14 days."""
    first = close(catalogue, roll)
    before = snapshot(db_path)
    clock.advance(timedelta(days=3))

    again = catalogue.close_roll(roll.id, actor="close")

    assert again == first
    assert snapshot(db_path) == before


def test_close_roll_refuses_a_clock_that_reads_earlier_than_the_log(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    """A set-aside time earlier than the log's newest time would be deleted early."""
    upload(catalogue, roll)
    archive(catalogue, roll)
    newest = catalogue.newest_recorded_time()
    before = snapshot(db_path)
    clock.advance(-timedelta(days=30))

    with pytest.raises(ClockBehindError) as caught:
        catalogue.close_roll(roll.id, actor="close")

    assert isinstance(caught.value, ImageRollError)
    assert f"close roll {roll.name!r}" in caught.value.message
    assert f"{newest:%Y-%m-%d %H:%M:%S} UTC" in caught.value.message
    assert "2026-11-01" in caught.value.message
    assert caught.value.hint is not None
    assert "timedatectl" in caught.value.hint
    assert snapshot(db_path) == before


def test_close_roll_obeys_the_table_of_stage_moves(
    catalogue: Catalogue, roll: Roll, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(catalogue, roll)
    archive(catalogue, roll)
    without = {**STAGE_MOVES_BY_ROLL_STATE, RollState.UPLOADED: frozenset[tuple[Stage, Stage]]()}
    monkeypatch.setattr(store_module, "STAGE_MOVES_BY_ROLL_STATE", without)
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.close_roll(roll.id, actor="close")

    assert "from 'rejected' to 'set_aside'" in caught.value.message
    assert caught.value.hint == (
        "A file moves from 'rejected' to 'set_aside' while its roll is nothing_kept."
    )
    assert snapshot(db_path) == before


# --- which files may be deleted ------------------------------------------------------------


def test_nothing_is_deletable_until_fourteen_days_after_the_set_aside(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    close(catalogue, roll)
    set_aside_at = clock.now
    drop = file_named(catalogue, roll, "drop.jpg")
    clip = file_named(catalogue, roll, "clip.MOV")

    assert catalogue.deletable_files(set_aside_at) == ()
    assert catalogue.deletable_files(set_aside_at + timedelta(days=13)) == ()
    just_before = set_aside_at + REJECT_RETENTION - timedelta(microseconds=1)
    assert catalogue.deletable_files(just_before) == ()

    found = catalogue.deletable_files(set_aside_at + REJECT_RETENTION)

    assert found == (
        DeletableFile(
            file_id=drop.id,
            roll_id=roll.id,
            roll=ROLL,
            rel_path=PurePosixPath("drop.jpg"),
            size=1,
            sha256=drop.sha256,
            kind=FileKind.RENDERED,
            set_aside_at=set_aside_at,
        ),
        DeletableFile(
            file_id=clip.id,
            roll_id=roll.id,
            roll=ROLL,
            rel_path=PurePosixPath("clip.MOV"),
            size=1,
            sha256=clip.sha256,
            kind=FileKind.VIDEO,
            set_aside_at=set_aside_at,
        ),
    )
    assert catalogue.deletable_files(set_aside_at + timedelta(days=400)) == found


def test_deletable_files_takes_a_time_in_any_zone(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    close(catalogue, roll)
    due = clock.now + REJECT_RETENTION
    amsterdam = timezone(timedelta(hours=1))

    assert len(catalogue.deletable_files(due.astimezone(amsterdam))) == 2
    early = (due - timedelta(seconds=1)).astimezone(timezone(timedelta(hours=-8)))
    assert catalogue.deletable_files(early) == ()


def test_a_time_without_a_zone_is_refused(catalogue: Catalogue, roll: Roll) -> None:
    close(catalogue, roll)
    record = file_named(catalogue, roll, "drop.jpg")

    with pytest.raises(ValueError, match="no time zone"):
        catalogue.deletable_files(datetime(2027, 6, 1, 12, 0, 0))
    with pytest.raises(ValueError, match="no time zone"):
        catalogue.mark_deleted(record.id, now=datetime(2027, 6, 1), actor="sweep")


def test_deletable_files_refuses_a_clock_earlier_than_the_newest_recorded_time(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    close(catalogue, roll)
    newest = catalogue.newest_recorded_time()
    assert newest == clock.now

    with pytest.raises(ClockBehindError) as caught:
        catalogue.deletable_files(newest - timedelta(microseconds=1))

    assert isinstance(caught.value, ImageRollError)
    assert "list the files that may be deleted" in caught.value.message
    assert f"{newest:%Y-%m-%d %H:%M:%S} UTC" in caught.value.message
    assert "14 days" in caught.value.message
    assert caught.value.hint is not None
    assert "timedatectl" in caught.value.hint
    # The newest time itself is not earlier.
    assert catalogue.deletable_files(newest) == ()


def test_a_clock_that_was_ahead_delays_every_deletion_until_it_is_passed(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    """Never early: an event written by a fast clock holds the sweep back, whatever is due."""
    close(catalogue, roll)
    due = clock.now + REJECT_RETENTION
    clock.advance(timedelta(days=60))
    catalogue.record_event("noted", actor="test")  # written while the clock ran ahead
    ahead = clock.now

    with pytest.raises(ClockBehindError):
        catalogue.deletable_files(due)
    with pytest.raises(ClockBehindError):
        catalogue.deletable_files(ahead - timedelta(seconds=1))
    assert len(catalogue.deletable_files(ahead)) == 2


def test_the_newest_recorded_time_is_the_newest_event(
    db_path: Path, clock: Clock, catalogue: Catalogue
) -> None:
    assert catalogue.newest_recorded_time() is None
    assert catalogue.deletable_files(START - timedelta(days=9000)) == ()
    roll = new_roll(catalogue)
    assert catalogue.newest_recorded_time() == clock.now
    # The newest time, not the last row: a row written by a slow clock does not lower it.
    newest = clock.now
    clock.advance(-timedelta(hours=1))
    catalogue.record_event("noted", actor="test", roll_id=roll.id)

    assert catalogue.newest_recorded_time() == newest


#: How far around the 14-day edge a generated set-aside time lies. Zero is the edge itself.
EDGES = (
    timedelta(0),
    timedelta(microseconds=1),
    -timedelta(microseconds=1),
    timedelta(seconds=1),
    -timedelta(seconds=1),
    timedelta(hours=1),
    -timedelta(hours=1),
    timedelta(days=1),
    -timedelta(days=1),
    timedelta(days=13),
    -timedelta(days=400),
)
ZONES = (UTC, timezone(timedelta(hours=1)), timezone(timedelta(hours=-9, minutes=-30)))
CATALOGUES = 600
#: What the generator draws from. Every state and stage is there, and the ones the query
#: names come up more often, so the files near a yes are many.
STATES = (*RollState, RollState.CLOSED, RollState.CLOSED)
STAGES = (*Stage, Stage.SET_ASIDE, Stage.SET_ASIDE, Stage.DELETED)


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="microseconds")


def generate(
    path: Path, rng: random.Random, now: datetime
) -> dict[int, tuple[Stage, RollState, datetime | None]]:
    """Write a random catalogue behind the store's back. Returns every file's facts.

    Rolls at any state hold files at any stage, whether the pipeline could have
    produced that or not: the query must be right on its own conditions.
    """
    files: dict[int, tuple[Stage, RollState, datetime | None]] = {}
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        connection.execute("BEGIN")
        for roll_number in range(rng.randint(1, 5)):
            state = rng.choice(STATES)
            roll_id = connection.execute(
                "INSERT INTO rolls (name, source, state, created_at) VALUES (?, 'test', ?, ?)",
                (f"roll-{roll_number}", state.value, stamp(now - timedelta(days=500))),
            ).lastrowid
            shot_id = connection.execute(
                "INSERT INTO shots (roll_id, key, shape, decision) VALUES (?, 'a', 'rendered', ?)",
                (roll_id, rng.choice(list(Decision)).value),
            ).lastrowid
            for file_number in range(rng.randint(0, 9)):
                stage = rng.choice(STAGES)
                edge = (
                    rng.choice(EDGES)
                    if rng.random() < 0.8
                    else timedelta(seconds=rng.uniform(-40 * 86400, 40 * 86400))
                )
                set_aside_at = now - REJECT_RETENTION - edge
                columns: dict[str, object] = {
                    "roll_id": roll_id,
                    "shot_id": shot_id,
                    "rel_path": f"{file_number}.jpg",
                    "size": rng.randint(0, 10**9),
                    "sha256": f"{rng.getrandbits(256):064x}",
                    "kind": rng.choice(list(FileKind)).value,
                    "format": "jpeg",
                    "stage": stage.value,
                }
                if stage is Stage.ARCHIVED:
                    columns["library_path"] = f"2026/12/01/{roll_number}-{file_number}.jpg"
                    columns["archived_at"] = stamp(set_aside_at)
                if stage in (Stage.SET_ASIDE, Stage.DELETED):
                    columns["set_aside_at"] = stamp(set_aside_at)
                if stage is Stage.DELETED:
                    columns["deleted_at"] = stamp(now - timedelta(days=rng.randint(0, 30)))
                file_id = connection.execute(
                    f"INSERT INTO files ({', '.join(columns)}) "
                    f"VALUES ({', '.join('?' * len(columns))})",
                    tuple(columns.values()),
                ).lastrowid
                assert file_id is not None
                files[file_id] = (
                    stage,
                    state,
                    set_aside_at if stage in (Stage.SET_ASIDE, Stage.DELETED) else None,
                )
        # The log's newest time is never after ``now``, and sometimes it is ``now``.
        newest = now - rng.choice((timedelta(0), timedelta(microseconds=1), timedelta(days=2)))
        connection.execute(
            "INSERT INTO events (at, actor, action) VALUES (?, 'test', 'noted')", (stamp(newest),)
        )
        connection.execute("COMMIT")
    return files


def test_deletable_files_returns_exactly_the_files_that_qualify_in_generated_catalogues(
    tmp_path: Path,
) -> None:
    """Acceptance criterion 1, over 600 varied catalogues.

    Never a file that is not ``set_aside``, never one whose roll's upload is not
    recorded (the roll is not ``closed``), never one set aside less than 14 days
    ago. And always every file that is all three.
    """
    rng = random.Random(20261212)
    template = tmp_path / "template.db"
    Catalogue.open(template).close()
    seen: Counter[tuple[Stage, RollState]] = Counter()
    reasons: Counter[str] = Counter()
    for case in range(CATALOGUES):
        path = tmp_path / "case.db"
        shutil.copy(template, path)
        now = START + timedelta(seconds=rng.randrange(10**8), microseconds=rng.randrange(10**6))
        files = generate(path, rng, now)

        with Catalogue.open(path) as catalogue:
            found = catalogue.deletable_files(now.astimezone(rng.choice(ZONES)))

        for each in found:
            stage, state, set_aside_at = files[each.file_id]
            where = f"catalogue {case}, file {each.file_id}"
            assert stage is Stage.SET_ASIDE, f"{where}: returned a file at stage {stage}"
            assert state is RollState.CLOSED, f"{where}: returned a file of a roll that is {state}"
            assert set_aside_at is not None
            age = now - set_aside_at
            assert age >= REJECT_RETENTION, f"{where}: returned a file set aside {age} ago"
            assert each.set_aside_at == set_aside_at
        qualifying = [
            file_id
            for file_id, (stage, state, set_aside_at) in files.items()
            if stage is Stage.SET_ASIDE
            and state is RollState.CLOSED
            and set_aside_at is not None
            and now - set_aside_at >= REJECT_RETENTION
        ]
        assert [each.file_id for each in found] == sorted(qualifying), f"catalogue {case}"

        for stage, state, set_aside_at in files.values():
            seen[stage, state] += 1
            old_enough = set_aside_at is not None and now - set_aside_at >= REJECT_RETENTION
            if stage is Stage.SET_ASIDE and state is RollState.CLOSED:
                reasons["returned" if old_enough else "too young"] += 1
                if set_aside_at is not None and now - set_aside_at == REJECT_RETENTION:
                    reasons["returned, on the edge"] += 1
                if set_aside_at is not None and (
                    REJECT_RETENTION - (now - set_aside_at) == timedelta(microseconds=1)
                ):
                    reasons["too young by a microsecond"] += 1
            elif stage is Stage.SET_ASIDE and old_enough:
                reasons[f"upload not recorded: {state.value}"] += 1
            elif state is RollState.CLOSED and old_enough:
                reasons[f"wrong stage: {stage.value}"] += 1

    # The generator really was varied: every stage met every roll state, and each way a
    # file can fail to qualify happened many times, so each condition was needed.
    assert set(seen) == {(stage, state) for stage in Stage for state in RollState}
    assert reasons["returned"] >= 100
    assert reasons["too young"] >= 100
    assert reasons["returned, on the edge"] >= 10
    assert reasons["too young by a microsecond"] >= 10
    assert reasons["wrong stage: deleted"] >= 100
    for state in set(RollState) - {RollState.CLOSED}:
        assert reasons[f"upload not recorded: {state.value}"] >= 20, state


# --- recording a deletion ------------------------------------------------------------------


def test_mark_deleted_records_the_time_and_one_event(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    close(catalogue, roll)
    set_aside_at = clock.now
    record = file_named(catalogue, roll, "drop.jpg")
    now = clock.advance(REJECT_RETENTION)
    earlier = len(catalogue.events())

    deleted = catalogue.mark_deleted(record.id, now=now, actor="sweep")

    assert deleted.stage is Stage.DELETED
    assert deleted.deleted_at == clock.now
    assert deleted.set_aside_at == set_aside_at
    assert deleted == catalogue.get_file(record.id)
    (event,) = catalogue.events()[earlier:]
    assert (event.action, event.actor, event.at) == ("stage_changed", "sweep", clock.now)
    assert (event.roll_id, event.shot_id, event.file_id) == (roll.id, record.shot_id, record.id)
    assert (event.old, event.new) == ("set_aside", "deleted")
    assert file_named(catalogue, roll, "clip.MOV").stage is Stage.SET_ASIDE
    # What is left to delete no longer names it.
    assert [each.rel_path.name for each in catalogue.deletable_files(clock.now)] == ["clip.MOV"]


def test_recording_a_deletion_again_changes_and_logs_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    close(catalogue, roll)
    record = file_named(catalogue, roll, "drop.jpg")
    now = clock.advance(REJECT_RETENTION)
    first = catalogue.mark_deleted(record.id, now=now, actor="sweep")
    before = snapshot(db_path)

    again = catalogue.mark_deleted(record.id, now=now, actor="sweep")

    assert again == first
    assert snapshot(db_path) == before


def test_a_deletion_before_the_fourteen_days_are_up_is_not_recorded(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    """The store asks the same question as ``deletable_files`` about the one file."""
    close(catalogue, roll)
    record = file_named(catalogue, roll, "drop.jpg")
    now = clock.advance(REJECT_RETENTION - timedelta(seconds=1))
    assert catalogue.deletable_files(now) == ()
    before = snapshot(db_path)

    with pytest.raises(FileNotDeletableError) as caught:
        catalogue.mark_deleted(record.id, now=now, actor="sweep")

    assert isinstance(caught.value, ImageRollError)
    assert "drop.jpg" in caught.value.message
    assert roll.name in caught.value.message
    assert "less than 14 days" in caught.value.message
    assert caught.value.hint is not None
    assert "Catalogue.deletable_files" in caught.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize("stage", sorted(set(Stage) - {Stage.SET_ASIDE, Stage.DELETED}))
def test_only_a_set_aside_file_is_recorded_as_deleted(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock, stage: Stage
) -> None:
    close(catalogue, roll)
    record = file_named(catalogue, roll, "drop.jpg")
    facts = (
        f", library_path = 'x.jpg', archived_at = '{stamp(START)}'"
        if stage is Stage.ARCHIVED
        else ""
    )
    execute(
        db_path,
        f"UPDATE files SET stage = '{stage.value}', set_aside_at = NULL{facts} "
        f"WHERE id = {record.id}",
    )
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.mark_deleted(record.id, now=clock.advance(timedelta(days=400)), actor="sweep")

    assert f"from '{stage.value}' to 'deleted'" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


@pytest.mark.parametrize("state", sorted(set(RollState) - {RollState.CLOSED}))
def test_a_deletion_is_recorded_only_while_the_roll_is_closed(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock, state: RollState
) -> None:
    close(catalogue, roll)
    record = file_named(catalogue, roll, "drop.jpg")
    execute(db_path, f"UPDATE rolls SET state = '{state.value}' WHERE id = {roll.id}")
    now = clock.advance(timedelta(days=400))
    before = snapshot(db_path)

    assert catalogue.deletable_files(now) == ()
    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.mark_deleted(record.id, now=now, actor="sweep")

    assert f"its roll is {state.value}" in caught.value.message
    assert caught.value.hint == (
        "A file moves from 'set_aside' to 'deleted' while its roll is closed."
    )
    assert snapshot(db_path) == before


@pytest.mark.parametrize("call", ["mark_archived", "close_roll", "mark_deleted", "retire_roll"])
def test_every_retention_change_needs_an_actor(
    catalogue: Catalogue, roll: Roll, db_path: Path, call: str
) -> None:
    before = snapshot(db_path)
    with pytest.raises(ValueError, match="actor is empty"):
        if call == "mark_archived":
            catalogue.mark_archived(1, PurePosixPath("a.jpg"), actor=" ")
        elif call == "mark_deleted":
            catalogue.mark_deleted(1, now=START, actor="")
        else:
            getattr(catalogue, call)(roll.id, actor="")
    assert snapshot(db_path) == before


# --- retiring a roll -----------------------------------------------------------------------


def finish(catalogue: Catalogue, roll: Roll, clock: Clock) -> None:
    """Close the roll and delete its set-aside files once the 14 days are up."""
    close(catalogue, roll)
    assert len(sweep(catalogue, clock.advance(REJECT_RETENTION))) == 2


def test_retire_roll_moves_a_finished_roll_into_the_retired_tables(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    other = new_roll(catalogue, "2026-12-01_test_02", prefix="o-")
    shots = catalogue.list_shots(roll.id)
    source = file_named(catalogue, roll, "also.jpg")
    catalogue.replace_roll_analysis(
        roll.id,
        [
            AnalysisGroupDraft(
                kind=GroupKind.SINGLE,
                shots=(
                    ShotAnalysisDraft(
                        shot_id=source.shot_id,
                        source_file_id=source.id,
                        suggestion=Suggestion.NONE,
                    ),
                ),
            )
        ],
    )
    upload(catalogue, roll)
    approved_at, uploaded_at = (
        event.at for event in catalogue.events(roll_id=roll.id) if event.action.startswith("roll_s")
    )
    archive(catalogue, roll)
    archived = {
        str(record.rel_path): record.archived_at for record in catalogue.list_files(roll_id=roll.id)
    }
    catalogue.close_roll(roll.id, actor="close")
    closed_at = clock.now
    sweep(catalogue, clock.advance(REJECT_RETENTION))
    files = catalogue.list_files(roll_id=roll.id)
    events = len(catalogue.events(roll_id=roll.id))
    # Where each live table holds the roll's id, to tell this roll's rows from the rest.
    roll_column = {"rolls": 0, "shots": 1, "files": 1, "events": 4}
    untouched = {
        table: [row for row in found if row[roll_column[table]] != roll.id]
        for table, found in snapshot(db_path).items()
        if table in roll_column
    }

    retired = catalogue.retire_roll(roll.id, actor="sweep")

    assert retired == catalogue.list_retired_rolls()[0]
    assert (retired.id, retired.name, retired.source) == (roll.id, ROLL, "test")
    assert retired.created_at == roll.created_at
    assert (retired.approved_at, retired.upload_recorded_at) == (approved_at, uploaded_at)
    assert (retired.closed_at, retired.retired_at) == (closed_at, clock.now)
    assert (retired.shots, retired.files_archived, retired.files_deleted) == (len(shots), 3, 2)
    assert retired.events == events > 10
    # Nothing of the roll is left in the live tables, and the other roll is whole.
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)
    assert catalogue.list_files(roll_id=roll.id) == []
    assert catalogue.list_shots(roll.id) == []
    assert catalogue.events(roll_id=roll.id) == []
    assert catalogue.list_analysis_groups(roll.id) == []
    assert catalogue.get_shot_analysis(source.shot_id) is None
    after = snapshot(db_path)
    assert after["rolls"] == untouched["rolls"]
    assert after["shots"] == untouched["shots"]
    assert after["files"] == untouched["files"]
    assert len(catalogue.list_files(roll_id=other.id)) == 5
    # One event says the roll was retired. It names no roll: the roll row is gone.
    *kept, last = catalogue.events()
    assert [event.id for event in kept] == [row[0] for row in untouched["events"]]
    assert (last.action, last.actor, last.at) == ("roll_retired", "sweep", clock.now)
    assert (last.roll_id, last.shot_id, last.file_id) == (None, None, None)
    assert last.detail == {
        "roll": ROLL,
        "shots": 4,
        "files_archived": 3,
        "files_deleted": 2,
        "events": events,
    }
    # Every file's fate, by checksum.
    found = catalogue.retired_copies(record.sha256 for record in files)
    assert set(found) == {record.sha256 for record in files}
    for record in files:
        fate = FileFate.ARCHIVED if record.stage is Stage.ARCHIVED else FileFate.DELETED
        assert found[record.sha256] == (
            RetiredFile(
                sha256=record.sha256,
                roll=ROLL,
                rel_path=record.rel_path,
                size=record.size,
                kind=record.kind,
                format=record.format,
                fate=fate,
                fate_at=record.deleted_at or archived[str(record.rel_path)],  # type: ignore[arg-type]
                library_path=record.library_path,
                set_aside_at=record.set_aside_at,
                immich_recorded=True,
            ),
        )
    assert {copy[0].fate for copy in found.values()} == {FileFate.ARCHIVED, FileFate.DELETED}
    # The live lookup no longer knows them: ingest asks both.
    assert catalogue.catalogued_copies(record.sha256 for record in files) == {}


def test_retired_copies_reports_only_checksums_a_retired_file_has(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    live = new_roll(catalogue, "2026-12-01_test_02", prefix="o-")
    finish(catalogue, roll, clock)
    known = file_named(catalogue, roll, "drop.jpg").sha256
    catalogue.retire_roll(roll.id, actor="sweep")
    unknown = {f"{number:064x}" for number in range(1200)}
    still_live = catalogue.list_files(roll_id=live.id)[0].sha256

    found = catalogue.retired_copies(iter(sorted(unknown | {known, still_live})))

    assert set(found) == {known}
    (copy,) = found[known]
    assert (copy.roll, copy.fate, copy.library_path) == (ROLL, FileFate.DELETED, None)
    assert copy.set_aside_at is not None
    assert copy.fate_at - copy.set_aside_at >= REJECT_RETENTION
    assert catalogue.retired_copies([]) == {}


def test_recorded_sizes_reads_live_files_at_every_stage_and_finished_retired_ones(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    """What ingest asks before it reads a card (``docs/ingest.md`` §3.3): path and size only."""
    finish(catalogue, roll, clock)
    catalogue.retire_roll(roll.id, actor="sweep")  # archived: keep.*, also.jpg. Deleted: the rest
    closed = new_roll(catalogue, "2026-12-01_test_02", prefix="c-")
    close(catalogue, closed)  # c-keep.* archived, c-drop.jpg and c-clip.MOV set aside
    catalogue.create_roll(
        "2026-12-01_test_03",
        "test",
        [draft("also", scanned("also.jpg", sha256="a" * 64, size=7)), draft("new")],
        actor="ingest",
    )
    removed = catalogue.create_roll(
        "2026-12-01_test_04", "test", [draft("gone", scanned("gone.jpg", size=3))], actor="ingest"
    )
    catalogue.remove_roll(removed.id, actor="remove-roll")
    asked = ["keep.RAF", "also.jpg", "drop.jpg", "c-keep.JPG", "c-drop.jpg", "new.jpg"]
    asked += ["gone.jpg", "never.jpg", *(f"x/{number}.jpg" for number in range(1200))]

    found = catalogue.recorded_sizes(PurePosixPath(path) for path in asked)

    assert found == {
        PurePosixPath("keep.RAF"): frozenset({1}),  # retired, archived
        PurePosixPath("also.jpg"): frozenset({1, 7}),  # retired, and live in another roll
        PurePosixPath("drop.jpg"): frozenset({1}),  # retired, deleted
        PurePosixPath("c-keep.JPG"): frozenset({1}),  # live, archived
        PurePosixPath("c-drop.jpg"): frozenset({1}),  # live, set aside
        PurePosixPath("new.jpg"): frozenset({1}),  # live, in the inbox
    }
    assert catalogue.recorded_sizes([]) == {}


@pytest.mark.parametrize("state", sorted(set(RollState) - {RollState.CLOSED}))
def test_only_a_closed_roll_is_retired(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock, state: RollState
) -> None:
    finish(catalogue, roll, clock)
    execute(db_path, f"UPDATE rolls SET state = '{state.value}' WHERE id = {roll.id}")
    before = snapshot(db_path)

    with pytest.raises(RollNotRetirableError) as caught:
        catalogue.retire_roll(roll.id, actor="sweep")

    assert isinstance(caught.value, ImageRollError)
    assert roll.name in caught.value.message
    assert f"the roll is {state.value}" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


def test_a_roll_with_a_file_still_set_aside_is_not_retired(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    close(catalogue, roll)
    now = clock.advance(REJECT_RETENTION)
    catalogue.mark_deleted(file_named(catalogue, roll, "drop.jpg").id, now=now, actor="sweep")
    before = snapshot(db_path)

    with pytest.raises(RollNotRetirableError) as caught:
        catalogue.retire_roll(roll.id, actor="sweep")

    assert "1 file of it is neither archived nor deleted" in caught.value.message
    assert "clip.MOV, at stage 'set_aside'" in caught.value.message
    assert caught.value.hint is not None
    assert "14 days" in caught.value.hint
    assert snapshot(db_path) == before


def test_a_roll_with_nothing_set_aside_is_retired_as_soon_as_it_is_closed(
    catalogue: Catalogue, roll: Roll
) -> None:
    close(catalogue, roll, not_kept=())

    retired = catalogue.retire_roll(roll.id, actor="close")

    assert (retired.files_archived, retired.files_deleted) == (5, 0)
    assert catalogue.list_rolls() == []


def test_a_roll_with_nothing_kept_is_retired_with_every_file_deleted(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    close(catalogue, roll, not_kept=("keep", "also", "drop", "clip"))
    assert len(sweep(catalogue, clock.advance(REJECT_RETENTION))) == 5

    retired = catalogue.retire_roll(roll.id, actor="sweep")

    assert (retired.files_archived, retired.files_deleted) == (0, 5)
    assert retired.upload_recorded_at is not None  # the move to nothing_kept


def test_a_failure_part_way_through_a_retirement_leaves_the_roll_live_and_whole(
    catalogue: Catalogue,
    roll: Roll,
    db_path: Path,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The last statement of the retirement fails: every row it moved is back."""
    finish(catalogue, roll, clock)
    before = snapshot(db_path)
    real = Catalogue._log

    def failing(self: Catalogue, action: str, *args: object, **kwargs: object) -> None:
        if action == "roll_retired":
            raise RuntimeError("the process stopped here")
        real(self, action, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Catalogue, "_log", failing)

    with pytest.raises(RuntimeError, match="stopped here"):
        catalogue.retire_roll(roll.id, actor="sweep")

    assert snapshot(db_path) == before
    monkeypatch.undo()
    # Nothing was left switched on: the log is append-only, and the next call retires it.
    with closing(sqlite3.connect(db_path, autocommit=True)) as plain:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            plain.execute("DELETE FROM events")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            plain.execute("DELETE FROM events WHERE roll_id = ?", (roll.id,))


def test_delete_from_events_fails_before_during_and_after_a_retirement(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    """Acceptance criterion 2: only ``retire_roll`` deletes an event."""
    other = new_roll(catalogue, "2026-12-01_test_02", prefix="o-")
    catalogue.record_event("noted", actor="test")  # an event that names no roll
    finish(catalogue, roll, clock)

    def refused(connection: sqlite3.Connection, of_roll: int) -> None:
        for sql in (
            "DELETE FROM events",
            f"DELETE FROM events WHERE roll_id = {of_roll}",
            "DELETE FROM events WHERE roll_id IS NULL",
            "DELETE FROM events WHERE id = (SELECT max(id) FROM events)",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                connection.execute(sql)

    with closing(sqlite3.connect(db_path, autocommit=True)) as plain:
        before = plain.execute("SELECT count(*) FROM events").fetchone()[0]
        refused(plain, roll.id)
        plain.execute("BEGIN IMMEDIATE")
        refused(plain, roll.id)
        plain.execute("COMMIT")
        assert plain.execute("SELECT count(*) FROM events").fetchone()[0] == before

        retired = catalogue.retire_roll(roll.id, actor="sweep")

        left = before - retired.events + 1
        assert plain.execute("SELECT count(*) FROM events").fetchone()[0] == left
        # No event of the retired roll is left for the exception to match.
        gone = plain.execute(f"SELECT count(*) FROM events WHERE roll_id = {roll.id}")
        assert gone.fetchone() == (0,)
        refused(plain, other.id)
        plain.execute("BEGIN IMMEDIATE")
        refused(plain, other.id)
        plain.execute("COMMIT")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            plain.execute("UPDATE events SET actor = 'someone else'")
        assert plain.execute("SELECT count(*) FROM events").fetchone()[0] == left


def test_a_retired_rolls_name_is_not_given_to_a_new_roll(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock
) -> None:
    finish(catalogue, roll, clock)
    catalogue.retire_roll(roll.id, actor="sweep")
    before = snapshot(db_path)

    with pytest.raises(DuplicateRollError) as caught:
        new_roll(catalogue, ROLL, prefix="again-")

    assert isinstance(caught.value, ImageRollError)
    assert repr(ROLL) in caught.value.message
    assert "retired" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before
    # A new name is taken, with an id no roll has had.
    fresh = new_roll(catalogue, "2026-12-01_test_02", prefix="again-")
    assert fresh.id > roll.id
    assert [each.name for each in catalogue.list_retired_rolls()] == [ROLL]


def test_the_log_keeps_its_newest_time_through_a_retirement(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    """The clock check still has something to read once a roll's events are gone."""
    finish(catalogue, roll, clock)
    retired = catalogue.retire_roll(roll.id, actor="sweep")

    assert catalogue.newest_recorded_time() == retired.retired_at
    with pytest.raises(ClockBehindError):
        catalogue.deletable_files(retired.retired_at - timedelta(days=1))


def test_the_whole_life_of_a_roll_through_the_store(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    """Day 0 close, day 13 nothing, day 14 the set-aside files, then the roll is retired."""
    close(catalogue, roll)
    closed_at = clock.now

    assert sweep(catalogue, closed_at + timedelta(days=13)) == []
    with pytest.raises(RollNotRetirableError):
        catalogue.retire_roll(roll.id, actor="sweep")
    clock.advance(REJECT_RETENTION)
    assert len(sweep(catalogue, clock.now)) == 2
    assert sweep(catalogue, clock()) == []
    catalogue.retire_roll(roll.id, actor="sweep")

    assert catalogue.list_rolls() == []
    assert catalogue.list_files() == []
    assert [event.action for event in catalogue.events()] == ["roll_retired"]
    assert catalogue.deletable_files(clock.advance(timedelta(days=400))) == ()
