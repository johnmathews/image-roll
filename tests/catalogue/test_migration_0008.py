"""Migration 0008 (the reviewer's preferences): one new empty table, every row kept (ADR-0030)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.store import Catalogue
from tests.catalogue.test_db import assert_rows_carried, rows, schema
from tests.catalogue.test_migration_0004 import (
    INDEXES,
    SHIPPED,
    TRIGGERS,
    counts,
    fill_schema_3,
    names,
)
from tests.catalogue.test_migration_0007 import fill_schema_6

PREFERENCES = next(migration for migration in SHIPPED if migration.version == 8)
#: The migrations up to this one: the tests of 0008 stop there, whatever comes later.
UP_TO_8 = SHIPPED[:8]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_7(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A dirty, real-shaped catalogue at schema 7, closed, with a shot that has stars.
    Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:7])
    with closing(opened):
        assert applied == (4, 5, 6, 7)
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.execute(
            "UPDATE shots SET rating = 4 WHERE id = (SELECT min(id) FROM shots WHERE decision = "
            "'keep')"
        )
        opened.execute("COMMIT")
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


def test_0008_is_the_migration_that_adds_the_preferences() -> None:
    assert UP_TO_8[-1] == PREFERENCES
    assert PREFERENCES.name == "0008_preferences"


def test_the_filled_schema_7_catalogue_is_dirty_enough(
    schema_7: dict[str, list[tuple[object, ...]]],
) -> None:
    columns, *shots = schema_7["shots"]
    assert any(row[columns.index("rating")] == 4 for row in shots)
    assert len(schema_7["account"]) > 1
    assert len(schema_7["retired_rolls"]) > 1


def test_migration_0008_adds_an_empty_table_and_keeps_every_row(
    schema_7: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_7))

    opened, applied = db.open_database(db_path, migrations=UP_TO_8)

    with closing(opened):
        assert applied == (8,)
        assert db.schema_version(opened) == 8
        after = rows(opened)
        assert after.pop("preferences") == [("name", "value", "changed_at", "changed_by")]
        assert_rows_carried(schema_7, after)
        assert counts(opened, set(schema_7)) == counted
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        # No trigger and no index of an earlier migration is lost, and none is added beyond
        # the primary key's own.
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_the_table_is_strict_and_refuses_an_empty_name_or_actor(db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_8)
    with closing(opened):
        insert = "INSERT INTO preferences (name, value, changed_at, changed_by) VALUES (?, ?, ?, ?)"
        for refused in (
            (" ", "ramp", "2026-12-19T10:00:00+00:00", "web"),
            ("depth_colours", "ramp", "2026-12-19T10:00:00+00:00", " "),
            ("depth_colours", b"\x00ramp", "2026-12-19T10:00:00+00:00", "web"),
            ("depth_colours", None, "2026-12-19T10:00:00+00:00", "web"),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                opened.execute(insert, refused)
        opened.execute(insert, ("depth_colours", "ramp", "2026-12-19T10:00:00+00:00", "web"))
        with pytest.raises(sqlite3.IntegrityError):
            opened.execute(insert, ("depth_colours", "hues", "2026-12-19T10:00:00+00:00", "web"))
        # The value is not checked here: the names and values live in Python (ADR-0030).
        opened.execute(insert, ("a_later_preference", "any", "2026-12-19T10:00:00+00:00", "web"))


def test_a_migrated_catalogue_reads_the_defaults_and_takes_a_change(
    schema_7: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        assert 8 in catalogue.migrations_applied
        assert catalogue.preferences() == {"depth_colours": "hues"}
        assert catalogue.set_preferences({"depth_colours": "ramp"}, actor="web") == {
            "depth_colours": "ramp"
        }
        assert catalogue.stored_password() is not None


def test_a_migration_0008_that_fails_part_way_leaves_schema_7_and_runs_again(
    schema_7: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    broken = replace(PREFERENCES, sql=PREFERENCES.sql + "\nSELECT * FROM no_such_table;\n")

    with pytest.raises(db.MigrationError, match="still at schema version 7"):
        db.open_database(db_path, migrations=(*SHIPPED[:7], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_7
        assert plain.execute("PRAGMA user_version").fetchone() == (7,)
    opened, applied = db.open_database(db_path, migrations=UP_TO_8)
    with closing(opened):
        assert applied == (8,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_7: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_8_is_refused_by_a_release_before_it(
    schema_7: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_8)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:7])
