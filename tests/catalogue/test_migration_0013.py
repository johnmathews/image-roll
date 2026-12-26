"""Migration 0013 (the finished photos): two new empty tables, and every row of a schema 12
catalogue comes through as it is (ADR-0048)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from tests.catalogue.test_db import assert_rows_carried, rows, schema
from tests.catalogue.test_migration_0004 import SHIPPED, fill_schema_3
from tests.catalogue.test_migration_0007 import fill_schema_6

FINISHED = next(migration for migration in SHIPPED if migration.version == 13)
UP_TO_13 = SHIPPED[:13]
AT = "2026-12-26T10:00:00+00:00"
SHA1 = "b" * 40


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_12(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A real-shaped catalogue at schema 12, closed. Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:12])
    with closing(opened):
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.execute("INSERT INTO edits VALUES (?, '{}', ?, 'web')", ("a" * 64, AT))
        opened.execute("INSERT INTO preset_points VALUES ('Low lamp', 40, 0, ?, 'web')", (AT,))
        opened.execute("COMMIT")
        return rows(opened)


def test_migration_0013_adds_two_empty_tables_and_keeps_every_row(
    schema_12: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    opened, applied = db.open_database(db_path, migrations=UP_TO_13)

    with closing(opened):
        assert applied == (13,)
        after = rows(opened)
        for table in ("finished_luts", "finished_photos"):
            assert len(after.pop(table)) == 1, "the names of the columns, and no row"
        assert_rows_carried(schema_12, after)
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]


def test_one_that_fails_part_way_leaves_schema_12_and_runs_again(
    schema_12: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    broken = replace(FINISHED, sql=FINISHED.sql + "\nSELECT * FROM no_such_table;\n")
    with pytest.raises(db.MigrationError, match="still at schema version 12"):
        db.open_database(db_path, migrations=(*SHIPPED[:12], broken))
    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_12
    opened, applied = db.open_database(db_path, migrations=UP_TO_13)
    opened.close()
    assert applied == (13,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_12: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()
    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_13_is_refused_by_a_release_before_it(
    schema_12: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_13)[0].close()
    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:12])


GOOD = {
    **{"roll": "r", "shot": "s", "name": "n.jpg", "frozen": "{}", "state": "waiting"},
    **{"approved_at": AT, "changed_at": AT},
}


def insert(opened: sqlite3.Connection, **changes: object) -> None:
    row = {**GOOD, **changes}
    marks = ", ".join("?" * len(row))
    opened.execute(
        f"INSERT INTO finished_photos ({', '.join(row)}) VALUES ({marks})", (*row.values(),)
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"roll": " "},
        {"name": "a/b.jpg"},
        {"frozen": "[]"},
        {"state": "lost"},
        {"state": "failed"},  # without saying why
        {"state": "failed", "fault": "disk"},
        {"fault": "disk", "why": "It is gone."},  # and yet it waits
        {"next_try_at": AT},
        {"state": "made"},  # without a file
        {"sha1": SHA1},  # and yet it waits
        {"state": "made", "sha1": "b" * 39},
        {"state": "in_immich", "sha1": SHA1},  # without saying which
        {"state": "made", "sha1": SHA1, "asset_id": "x"},
        {"lut_sha256": "c" * 64},  # a LUT that is not there
        {"starts": -1},
    ],
)
def test_the_table_refuses_a_row_that_contradicts_itself(
    db_path: Path, changes: dict[str, object]
) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_13)
    with closing(opened):
        with pytest.raises(sqlite3.IntegrityError):
            insert(opened, **changes)
        insert(opened)
        with pytest.raises(sqlite3.IntegrityError):
            insert(opened)  # one for each shot of a roll


def test_a_row_is_never_removed_and_one_in_immich_never_changes(db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_13)
    with closing(opened):
        insert(opened, state="in_immich", sha1=SHA1, asset_id="x")
        with pytest.raises(sqlite3.IntegrityError, match="never forgotten"):
            opened.execute("DELETE FROM finished_photos")
        with pytest.raises(sqlite3.IntegrityError, match="stays so"):
            opened.execute("UPDATE finished_photos SET state = 'made', asset_id = NULL")
