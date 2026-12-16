"""Migration 0007 (stars on keepers): every row is kept and no shot has stars (ADR-0022)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.models import Decision
from image_roll.catalogue.store import Catalogue
from tests.catalogue.test_db import (
    MOMENT,
    assert_rows_carried,
    insert_file,
    insert_shot,
    rows,
    schema,
)
from tests.catalogue.test_migration_0004 import (
    INDEXES,
    SHIPPED,
    TRIGGERS,
    counts,
    fill_schema_3,
    names,
    retire,
)

RATING = next(migration for migration in SHIPPED if migration.version == 7)
#: The migrations up to this one: the tests of 0007 stop there, whatever comes later.
UP_TO_7 = SHIPPED[:7]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


def live_roll(connection: sqlite3.Connection, name: str, state: str) -> int:
    """A roll row as the store writes it, with a real creation time."""
    cursor = connection.execute(
        "INSERT INTO rolls (name, source, state, created_at) VALUES (?, 'ec-1', ?, ?)",
        (name, state, MOMENT),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def fill_schema_6(connection: sqlite3.Connection) -> None:
    """What a catalogue gains between schema 3 and schema 6, as real use leaves it.

    A roll at each state schema 3 lacked (``nothing_kept`` and ``closed``, one of each
    finished and still live), a finished roll moved into the retired tables, a decision
    action an earlier release recorded without ratings, and a changed password.
    """
    nothing = live_roll(connection, "2025-12-02_ec-1_01", "nothing_kept")
    insert_file(
        connection,
        nothing,
        insert_shot(connection, nothing, "DCIM/N0001", "reject"),
        "DCIM/N0001.JPG",
        "1" * 64,
        "rejected",
    )
    for name in ("2025-12-02_ec-1_02", "2025-12-02_ec-1_03"):
        closed = live_roll(connection, name, "closed")
        shot = insert_shot(connection, closed, "DCIM/C0001", "keep")
        insert_file(connection, closed, shot, "kept.jpg", f"{name}-kept".ljust(64, "0"), "archived")
        insert_file(connection, closed, shot, "gone.jpg", f"{name}-gone".ljust(64, "0"), "deleted")
    retire(connection, closed, "2025-12-02_ec-1_03")
    roll = live_roll(connection, "2025-12-02_ec-1_04", "analysed")
    shot = insert_shot(connection, roll, "DCIM/F0001", "keep")
    connection.execute(
        "INSERT INTO events (at, actor, action, roll_id, detail) "
        "VALUES (?, 'web', 'decision_action', ?, ?)",
        (
            MOMENT,
            roll,
            json.dumps(
                {
                    "id": "0123456789ab",
                    "decision": "keep",
                    "changes": [{"shot_id": shot, "old": "undecided", "new": "keep"}],
                }
            ),
        ),
    )
    connection.execute(
        "INSERT INTO account (id, username, password_hash, changed_at, changed_by) "
        "VALUES (1, 'demo', 'scrypt:16384:8:1$c2FsdA$aGFzaA', ?, 'web')",
        (MOMENT,),
    )


@pytest.fixture
def schema_6(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A dirty, real-shaped catalogue at schema 6, closed: rolls at every state, files at
    every stage, every decision (old ``reject`` rows included), retired rows, an account
    row and events of every kind. Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:6])
    with closing(opened):
        assert applied == (4, 5, 6)
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.execute("COMMIT")
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


def test_0007_is_the_migration_that_adds_the_rating() -> None:
    assert UP_TO_7[-1] == RATING
    assert RATING.name == "0007_rating"


def test_the_filled_schema_6_catalogue_is_dirty_enough(
    schema_6: dict[str, list[tuple[object, ...]]],
) -> None:
    """The rows the tests rest on hold what a long-used catalogue can hold."""
    columns, *shots = schema_6["shots"]
    decision = columns.index("decision")
    assert {row[decision] for row in shots} == {"undecided", "keep", "reject"}
    state = schema_6["rolls"][0].index("state")
    assert {row[state] for row in schema_6["rolls"][1:]} == {
        "ingested",
        "analysed",
        "approved",
        "uploaded",
        "nothing_kept",
        "closed",
    }
    assert len(schema_6["retired_rolls"]) > 1
    assert len(schema_6["retired_files"]) > 1
    assert len(schema_6["account"]) > 1


def test_migration_0007_keeps_every_row_and_gives_no_shot_stars(
    schema_6: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_6))

    opened, applied = db.open_database(db_path, migrations=UP_TO_7)

    with closing(opened):
        assert applied == (7,)
        assert db.schema_version(opened) == 7
        # Every row is there, value for value, and the one new column is null in each.
        assert_rows_carried(schema_6, rows(opened))
        assert counts(opened, set(schema_6)) == counted
        columns = [row[1] for row in opened.execute("PRAGMA table_info(shots)")]
        assert columns[-1] == "rating"
        assert opened.execute("SELECT count(*) FROM shots WHERE rating IS NOT NULL").fetchone() == (
            0,
        )
        # The old ``reject`` rows are as they were.
        assert opened.execute("SELECT count(*) FROM shots WHERE decision = 'reject'").fetchone()[
            0
        ] == sum(1 for row in schema_6["shots"][1:] if "reject" in row)
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        # No trigger and no index of an earlier migration is lost, and none is added.
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_a_migrated_catalogue_reads_every_shot_without_stars_and_takes_new_ones(
    schema_6: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        assert 7 in catalogue.migrations_applied
        rolls = {roll.name: roll for roll in catalogue.list_rolls()}
        every = [shot for roll in rolls.values() for shot in catalogue.list_shots(roll.id)]
        assert {shot.rating for shot in every} == {None}
        assert {shot.decision for shot in every} == set(Decision)

        # A roll under review takes stars at once; the old action without ratings undoes.
        roll = rolls["2025-12-02_ec-1_04"]
        (shot,) = catalogue.list_shots(roll.id)
        catalogue.set_decisions(
            roll.id, [(shot.id, Decision.KEEP)], actor="web", action="batch", ratings={shot.id: 4}
        )
        assert catalogue.get_shot(shot.id).rating == 4


def test_a_migration_0007_that_fails_part_way_leaves_schema_6_and_runs_again(
    schema_6: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One transaction: a failure after the column is added leaves no column behind."""
    broken = replace(RATING, sql=RATING.sql + "\nSELECT * FROM no_such_table;\n")

    with pytest.raises(db.MigrationError, match="still at schema version 6"):
        db.open_database(db_path, migrations=(*SHIPPED[:6], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_6
        assert plain.execute("PRAGMA user_version").fetchone() == (6,)
    opened, applied = db.open_database(db_path, migrations=UP_TO_7)
    with closing(opened):
        assert applied == (7,)
        assert_rows_carried(schema_6, rows(opened))


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_6: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_7_is_refused_by_a_release_before_it(
    schema_6: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_7)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:6])
