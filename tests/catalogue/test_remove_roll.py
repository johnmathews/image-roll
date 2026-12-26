"""Removing a roll under review (ADR-0003 section 5), and the store helpers the sweep reads.

A roll that is ``ingested`` or ``analysed``, with every file at ``inbox``, leaves the live
tables with fate ``removed``. The schema accepts that record for such a roll only, so the
exception that lets an event go stays as narrow as it was for a finished roll.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileFate,
    RetiredFile,
    RetiredOutcome,
    Roll,
    RollState,
    Stage,
)
from image_roll.catalogue.store import (
    Catalogue,
    ClockBehindError,
    DuplicateRollError,
    RollNotRemovableError,
    UnknownRollError,
)
from tests.catalogue.test_db import MOMENT, insert_file, insert_roll, insert_shot
from tests.catalogue.test_migration_0004 import RETIRE_ROLL, finished_roll, retire_files
from tests.catalogue.test_retention import (
    ROLL,
    START,
    Clock,
    archive,
    close,
    finish,
    new_roll,
    sweep,
    upload,
)
from tests.catalogue.test_store import execute, snapshot

OTHER = "2026-12-01_test_02"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    from image_roll.catalogue import store as store_module

    held = Clock()
    monkeypatch.setattr(store_module, "_now", held)
    return held


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def catalogue(db_path: Path, clock: Clock) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


@pytest.fixture
def roll(catalogue: Catalogue) -> Roll:
    return new_roll(catalogue)


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A fresh catalogue at the latest schema, on a plain connection, for the triggers."""
    opened, _ = db.open_database(tmp_path / "plain.db")
    with closing(opened):
        yield opened


# --- the store -----------------------------------------------------------------------------


@pytest.mark.parametrize("state", [RollState.INGESTED, RollState.ANALYSED])
def test_remove_roll_takes_a_roll_under_review_out_of_the_live_tables(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock, state: RollState
) -> None:
    other = new_roll(catalogue, OTHER, prefix="o-")
    catalogue.set_roll_state(roll.id, state, actor="analysis")
    shots = catalogue.list_shots(roll.id)
    catalogue.set_decision(shots[0].id, Decision.KEEP, actor="web")
    files = catalogue.list_files(roll_id=roll.id)
    events = len(catalogue.events(roll_id=roll.id))
    untouched = {
        table: [row for row in found if row[column] != roll.id]
        for (table, column), found in (
            ((table, {"rolls": 0, "shots": 1, "files": 1, "events": 4}[table]), found)
            for table, found in snapshot(db_path).items()
            if table in ("rolls", "shots", "files", "events")
        )
    }

    removed = catalogue.remove_roll(roll.id, actor="remove-roll")

    assert removed == catalogue.list_retired_rolls()[0]
    assert removed.outcome is RetiredOutcome.REMOVED
    assert (removed.id, removed.name, removed.source) == (roll.id, ROLL, "test")
    assert (removed.approved_at, removed.upload_recorded_at, removed.closed_at) == (None,) * 3
    assert removed.retired_at == clock.now
    assert (removed.files_archived, removed.files_deleted) == (0, 0)
    assert (removed.shots, removed.files_removed) == (len(shots), len(files)) == (4, 5)
    assert removed.events == events
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)
    assert catalogue.list_files(roll_id=roll.id) == []
    assert catalogue.list_shots(roll.id) == []
    assert catalogue.events(roll_id=roll.id) == []
    after = snapshot(db_path)
    for table in ("rolls", "shots", "files"):
        assert after[table] == untouched[table]
    assert len(catalogue.list_files(roll_id=other.id)) == 5
    # One event says the roll was removed. It names no roll: the roll row is gone.
    *kept, last = catalogue.events()
    assert [event.id for event in kept] == [row[0] for row in untouched["events"]]
    assert (last.action, last.actor, last.at) == ("roll_removed", "remove-roll", clock.now)
    assert (last.roll_id, last.shot_id, last.file_id) == (None, None, None)
    assert last.detail == {"roll": ROLL, "shots": 4, "files_removed": 5, "events": events}
    # Each file is on record as removed, at the time of the removal, and nowhere else.
    found = catalogue.retired_copies(record.sha256 for record in files)
    for record in files:
        assert found[record.sha256] == (
            RetiredFile(
                sha256=record.sha256,
                roll=ROLL,
                rel_path=record.rel_path,
                size=record.size,
                kind=record.kind,
                format=record.format,
                fate=FileFate.REMOVED,
                fate_at=removed.retired_at,
                immich_recorded=True,
            ),
        )
    assert catalogue.catalogued_copies(record.sha256 for record in files) == {}


def test_a_removed_rolls_name_stays_taken(catalogue: Catalogue, roll: Roll) -> None:
    catalogue.remove_roll(roll.id, actor="remove-roll")

    with pytest.raises(DuplicateRollError, match="never used again"):
        new_roll(catalogue, ROLL, prefix="again-")
    # Its content is free: the same files are catalogued again under the next name.
    again = new_roll(catalogue, OTHER)
    assert again.id > roll.id
    assert len(catalogue.list_files(roll_id=again.id)) == 5


def to_state(catalogue: Catalogue, roll: Roll, clock: Clock, state: RollState) -> None:
    if state is RollState.APPROVED:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    elif state is RollState.UPLOADED:
        upload(catalogue, roll)
    elif state is RollState.NOTHING_KEPT:
        upload(catalogue, roll, not_kept=("",))
    else:
        finish(catalogue, roll, clock)


@pytest.mark.parametrize(
    "state",
    [RollState.APPROVED, RollState.UPLOADED, RollState.NOTHING_KEPT, RollState.CLOSED],
)
def test_a_roll_past_review_is_not_removed(
    catalogue: Catalogue, roll: Roll, db_path: Path, clock: Clock, state: RollState
) -> None:
    to_state(catalogue, roll, clock, state)
    assert catalogue.get_roll(ROLL).state is state
    before = snapshot(db_path)

    with pytest.raises(RollNotRemovableError) as refused:
        catalogue.remove_roll(roll.id, actor="remove-roll")

    assert ROLL in refused.value.message
    assert f"is {state.value}" in refused.value.message
    assert "Nothing was changed" in refused.value.message
    assert refused.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize("stage", sorted(set(Stage) - {Stage.INBOX}))
def test_a_roll_under_review_with_a_file_past_the_inbox_is_not_removed(
    catalogue: Catalogue, roll: Roll, db_path: Path, stage: Stage
) -> None:
    """A state the store never produces: the check is on the files, not only on the roll."""
    first = catalogue.list_files(roll_id=roll.id)[0]
    facts = {
        Stage.ARCHIVED: f", library_path = 'a.jpg', archived_at = '{MOMENT}'",
        Stage.SET_ASIDE: f", set_aside_at = '{MOMENT}'",
        Stage.DELETED: f", set_aside_at = '{MOMENT}', deleted_at = '{MOMENT}'",
    }.get(stage, "")
    execute(db_path, f"UPDATE files SET stage = '{stage.value}'{facts} WHERE id = {first.id}")
    before = snapshot(db_path)

    with pytest.raises(RollNotRemovableError, match=str(first.rel_path)):
        catalogue.remove_roll(roll.id, actor="remove-roll")

    assert snapshot(db_path) == before


def test_remove_roll_needs_an_actor_and_a_roll(catalogue: Catalogue, roll: Roll) -> None:
    with pytest.raises(ValueError, match="actor is empty"):
        catalogue.remove_roll(roll.id, actor=" ")
    with pytest.raises(UnknownRollError):
        catalogue.remove_roll(roll.id + 50, actor="remove-roll")
    assert catalogue.get_roll(ROLL) == roll


def test_a_failure_part_way_through_a_removal_leaves_the_roll_live_and_whole(
    catalogue: Catalogue, roll: Roll, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = snapshot(db_path)
    real = Catalogue._log

    def failing(self: Catalogue, action: str, *args: object, **kwargs: object) -> None:
        if action == "roll_removed":
            raise RuntimeError("the process stopped here")
        real(self, action, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Catalogue, "_log", failing)

    with pytest.raises(RuntimeError, match="stopped here"):
        catalogue.remove_roll(roll.id, actor="remove-roll")

    assert snapshot(db_path) == before


def test_delete_from_events_fails_before_and_after_a_removal(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    """Only ``retire_roll`` and ``remove_roll`` delete an event, each for its own roll."""
    other = new_roll(catalogue, OTHER, prefix="o-")
    catalogue.record_event("noted", actor="test")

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

        removed = catalogue.remove_roll(roll.id, actor="remove-roll")

        left = before - removed.events + 1
        assert plain.execute("SELECT count(*) FROM events").fetchone()[0] == left
        gone = plain.execute(f"SELECT count(*) FROM events WHERE roll_id = {roll.id}")
        assert gone.fetchone() == (0,)
        refused(plain, other.id)
        plain.execute("BEGIN IMMEDIATE")
        refused(plain, other.id)
        plain.execute("COMMIT")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            plain.execute("UPDATE events SET actor = 'someone else'")
        assert plain.execute("SELECT count(*) FROM events").fetchone()[0] == left


def test_a_finished_roll_still_retires_as_finished(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    finish(catalogue, roll, clock)

    retired = catalogue.retire_roll(roll.id, actor="sweep")

    assert retired.outcome is RetiredOutcome.FINISHED
    assert (retired.files_archived, retired.files_deleted, retired.files_removed) == (3, 2, 0)


# --- helpers the sweep reads ---------------------------------------------------------------


def test_retirable_rolls_are_the_closed_rolls_with_every_file_archived_or_deleted(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    waiting = new_roll(catalogue, OTHER, prefix="o-")
    kept_all = new_roll(catalogue, "2026-12-01_test_03", prefix="k-")
    under_review = new_roll(catalogue, "2026-12-01_test_04", prefix="r-")
    uploaded = new_roll(catalogue, "2026-12-01_test_05", prefix="u-")
    upload(catalogue, uploaded)
    archive(catalogue, uploaded)
    assert catalogue.retirable_rolls() == []

    close(catalogue, roll)
    assert catalogue.retirable_rolls() == []  # two files are still set aside

    close(catalogue, kept_all, not_kept=("no shot has this name",))
    assert [each.name for each in catalogue.retirable_rolls()] == [kept_all.name]

    close(catalogue, waiting)
    clock.advance(REJECT_RETENTION - timedelta(days=1))
    due = clock.advance(timedelta(days=1))
    first_due = [each for each in catalogue.deletable_files(due) if each.roll_id == roll.id]
    catalogue.mark_deleted(first_due[0].file_id, now=due, actor="sweep")
    assert [each.name for each in catalogue.retirable_rolls()] == [kept_all.name]
    catalogue.mark_deleted(first_due[1].file_id, now=due, actor="sweep")

    # Oldest first, and never a roll under review, uploaded, or with a file still set aside.
    assert [each.name for each in catalogue.retirable_rolls()] == [ROLL, kept_all.name]
    assert under_review.name not in {each.name for each in catalogue.retirable_rolls()}
    for each in catalogue.retirable_rolls():
        catalogue.retire_roll(each.id, actor="sweep")
    assert catalogue.retirable_rolls() == []
    assert len(sweep(catalogue, clock.advance(timedelta(days=1)))) == 2


def test_check_clock_refuses_a_time_earlier_than_the_newest_event(
    catalogue: Catalogue, roll: Roll, clock: Clock
) -> None:
    catalogue.check_clock(clock.now, "run the sweep")
    catalogue.check_clock(clock.now + timedelta(days=400), "run the sweep")

    with pytest.raises(ClockBehindError) as refused:
        catalogue.check_clock(clock.now - timedelta(microseconds=1), "run the sweep")

    assert "Couldn't run the sweep" in refused.value.message
    assert refused.value.hint is not None and "timedatectl" in refused.value.hint
    with pytest.raises(ValueError, match="no time zone"):
        catalogue.check_clock(START.replace(tzinfo=None), "run the sweep")


# --- what the schema itself enforces -------------------------------------------------------

REMOVE_ROLL = (
    "INSERT INTO retired_rolls (id, name, source, created_at, retired_at, shots, "
    "files_archived, files_deleted, files_removed, events, outcome) "
    f"VALUES (?, ?, 'test', 'now', '{MOMENT}', 1, 0, 0, 2, 1, 'removed')"
)
REMOVE_FILES = (
    "INSERT INTO retired_files (retired_roll_id, rel_path, size, sha256, kind, format, fate, "
    "fate_at, immich_recorded) "
    f"SELECT roll_id, rel_path, size, sha256, kind, format, 'removed', '{MOMENT}', 1 "
    "FROM files WHERE roll_id = ?"
)


def reviewed_roll(connection: sqlite3.Connection, state: str = "analysed") -> int:
    """A roll under review with two files in the inbox and one event."""
    roll = insert_roll(connection, "review", state)
    shot = insert_shot(connection, roll)
    insert_file(connection, roll, shot, "one.jpg", "1" * 64)
    insert_file(connection, roll, shot, "two.jpg", "2" * 64)
    connection.execute(
        "INSERT INTO events (at, actor, action, roll_id) VALUES (?, 'test', 'roll_created', ?)",
        (MOMENT, roll),
    )
    return roll


@pytest.mark.parametrize("state", ["ingested", "analysed"])
def test_the_schema_lets_a_roll_under_review_go_as_removed(
    connection: sqlite3.Connection, state: str
) -> None:
    roll = reviewed_roll(connection, state)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))
    with pytest.raises(sqlite3.IntegrityError, match="removed only when its roll is retired"):
        connection.execute("DELETE FROM files WHERE roll_id = ?", (roll,))

    connection.execute("BEGIN IMMEDIATE")
    connection.execute(REMOVE_ROLL, (roll, "review"))
    connection.execute(REMOVE_FILES, (roll,))
    for table in ("events", "files", "shots"):
        connection.execute(f"DELETE FROM {table} WHERE roll_id = ?", (roll,))
    connection.execute("DELETE FROM rolls WHERE id = ?", (roll,))
    connection.execute("COMMIT")

    assert connection.execute("SELECT name, outcome FROM retired_rolls").fetchall() == [
        ("review", "removed")
    ]
    assert connection.execute(
        "SELECT rel_path, fate, library_path, set_aside_at FROM retired_files ORDER BY rel_path"
    ).fetchall() == [("one.jpg", "removed", None, None), ("two.jpg", "removed", None, None)]
    with pytest.raises(sqlite3.IntegrityError, match="never used again"):
        insert_roll(connection, "review")
    with pytest.raises(sqlite3.IntegrityError, match="lasting record"):
        connection.execute("DELETE FROM retired_rolls")


@pytest.mark.parametrize("state", sorted(set(RollState) - {RollState.INGESTED, RollState.ANALYSED}))
def test_only_a_roll_under_review_gets_a_removed_record(
    connection: sqlite3.Connection, state: RollState
) -> None:
    roll = reviewed_roll(connection)
    connection.execute("UPDATE rolls SET state = ? WHERE id = ?", (state.value, roll))

    with pytest.raises(sqlite3.IntegrityError, match="removed only while it is under review"):
        connection.execute(REMOVE_ROLL, (roll, "review"))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))


def test_a_finished_roll_gets_no_removed_record(connection: sqlite3.Connection) -> None:
    """A closed roll's events leave only with a finished record, which says what became of
    each file. The removed record would hide a deletion."""
    roll, _, _ = finished_roll(connection)

    with pytest.raises(sqlite3.IntegrityError, match="removed only while it is under review"):
        connection.execute(REMOVE_ROLL, (roll, "done"))


@pytest.mark.parametrize("stage", sorted(set(Stage) - {Stage.INBOX}))
def test_a_roll_with_a_file_past_the_inbox_gets_no_removed_record(
    connection: sqlite3.Connection, stage: Stage
) -> None:
    roll = reviewed_roll(connection)
    shot = insert_shot(connection, roll, "late")
    insert_file(connection, roll, shot, "late.jpg", "e" * 64, stage.value)

    with pytest.raises(sqlite3.IntegrityError, match="every file of it is in the inbox"):
        connection.execute(REMOVE_ROLL, (roll, "review"))


def test_a_roll_under_review_gets_no_finished_record(connection: sqlite3.Connection) -> None:
    roll = reviewed_roll(connection)

    with pytest.raises(sqlite3.IntegrityError, match="retired only when it is closed"):
        connection.execute(RETIRE_ROLL, (roll, "review"))


def test_a_removed_record_needs_the_live_roll_it_names(connection: sqlite3.Connection) -> None:
    roll = reviewed_roll(connection)

    with pytest.raises(sqlite3.IntegrityError, match="removed only while"):
        connection.execute(REMOVE_ROLL, (roll + 50, "review"))
    with pytest.raises(sqlite3.IntegrityError, match="removed only while"):
        connection.execute(REMOVE_ROLL, (roll, "another name"))


@pytest.mark.parametrize(
    "change",
    [
        "rel_path = 'invented.jpg'",
        "size = size + 1",
        "sha256 = 'f'",
        "kind = 'raw'",
        "format = 'heic'",
        "fate = 'archived'",
        "fate = 'deleted'",
        "library_path = 'elsewhere.jpg'",
        f"set_aside_at = '{MOMENT}'",
        "fate_at = '2020-01-01T00:00:00.000000+00:00'",
    ],
)
def test_a_removed_file_is_the_copy_of_an_inbox_file_row(
    connection: sqlite3.Connection, change: str
) -> None:
    roll = reviewed_roll(connection)
    connection.execute(REMOVE_ROLL, (roll, "review"))
    connection.execute("CREATE TEMP TABLE draft AS SELECT * FROM retired_files WHERE 0")
    connection.execute(REMOVE_FILES.replace("retired_files", "draft"), (roll,))
    connection.execute(f"UPDATE draft SET {change}")
    copy = (
        "INSERT INTO retired_files (retired_roll_id, rel_path, size, sha256, kind, format, "
        "fate, library_path, set_aside_at, fate_at, immich_recorded, not_in_immich) "
        "SELECT retired_roll_id, rel_path, size, sha256, kind, format, fate, library_path, "
        "set_aside_at, fate_at, immich_recorded, not_in_immich FROM draft"
    )

    with pytest.raises(sqlite3.IntegrityError, match=r"copy of a file row|CHECK"):
        connection.execute(copy)
    assert connection.execute("SELECT count(*) FROM retired_files").fetchone() == (0,)


def test_a_finished_rolls_file_is_never_recorded_as_removed(
    connection: sqlite3.Connection,
) -> None:
    """The fate ``removed`` belongs to a removed roll: it cannot stand in for ``deleted``."""
    roll, _, _ = finished_roll(connection)
    connection.execute(RETIRE_ROLL, (roll, "done"))

    with pytest.raises(sqlite3.IntegrityError, match=r"copy of a file row|CHECK"):
        connection.execute(REMOVE_FILES, (roll,))
    connection.execute(retire_files(connection), (roll,))


@pytest.mark.parametrize(
    "values",
    [
        "1, 0, 0, 2, 1, 'gone'",  # an outcome the schema does not know
        "1, 1, 0, 2, 1, 'removed'",  # a removed roll has no archived file
        "1, 0, 1, 2, 1, 'removed'",  # and no deleted one
        "1, 0, 0, -1, 1, 'removed'",
    ],
)
def test_the_schema_checks_a_retired_rolls_outcome_and_counts(
    connection: sqlite3.Connection, values: str
) -> None:
    roll = reviewed_roll(connection)

    # An outcome the schema does not know is held to the rule for a finished roll first.
    with pytest.raises(sqlite3.IntegrityError, match=r"CHECK|retired only when it is closed"):
        connection.execute(
            "INSERT INTO retired_rolls (id, name, source, created_at, retired_at, shots, "
            "files_archived, files_deleted, files_removed, events, outcome) "
            f"VALUES (?, 'review', 'test', 'now', 'now', {values})",
            (roll,),
        )


def test_a_finished_record_counts_no_removed_file(connection: sqlite3.Connection) -> None:
    roll, _, _ = finished_roll(connection)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        connection.execute(
            "INSERT INTO retired_rolls (id, name, source, created_at, retired_at, shots, "
            "files_archived, files_deleted, files_removed, events) "
            "VALUES (?, 'done', 'test', 'now', 'now', 1, 1, 1, 1, 2)",
            (roll,),
        )
