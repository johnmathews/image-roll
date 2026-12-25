"""Migration 0010 (the curve of a preset): one new empty table, and sliders saved before it
come through as they are (ADR-0041)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.look import Look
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

CURVES = next(migration for migration in SHIPPED if migration.version == 10)
#: The migrations up to this one: the tests of 0010 stop there, whatever comes later.
UP_TO_10 = SHIPPED[:10]
COLUMNS = ("preset", "darkest", "lightest", "points", "changed_at", "changed_by")
AT = "2026-12-25T10:00:00+00:00"
#: Two presets with sliders of their own, as schema 9 keeps them.
SAVED = [("Soft mono", 0, 0, -100, AT, "web"), ("Warm", 20, 35, -25, AT, "web")]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_9(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A dirty, real-shaped catalogue at schema 9, closed, with the sliders of two presets.
    Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:9])
    with closing(opened):
        assert applied == (4, 5, 6, 7, 8, 9)
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.executemany("INSERT INTO preset_sliders VALUES (?, ?, ?, ?, ?, ?)", SAVED)
        opened.execute("COMMIT")
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


def test_0010_is_the_migration_that_adds_the_curve() -> None:
    assert UP_TO_10[-1] == CURVES
    assert CURVES.name == "0010_preset_curves"


def test_migration_0010_adds_an_empty_table_and_keeps_every_row(
    schema_9: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_9))

    opened, applied = db.open_database(db_path, migrations=UP_TO_10)

    with closing(opened):
        assert applied == (10,)
        assert db.schema_version(opened) == 10
        after = rows(opened)
        assert after.pop("preset_curves") == [COLUMNS]
        assert_rows_carried(schema_9, after)
        assert after["preset_sliders"][1:] == SAVED
        assert counts(opened, set(schema_9)) == counted
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_saved_sliders_are_the_same_look_and_take_a_curve(
    schema_9: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        assert 10 in catalogue.migrations_applied
        assert catalogue.preset_looks() == {
            "Soft mono": Look(highlights=-100),
            "Warm": Look(20, 35, -25),
        }
        curved = Look(20, 35, -25, darkest=10, points=((72, 74),))
        catalogue.set_preset_look("Warm", curved, actor="web")
        assert catalogue.preset_looks()["Warm"] == curved
    with closing(sqlite3.connect(db_path)) as plain:
        assert plain.execute("SELECT * FROM preset_sliders ORDER BY preset").fetchall() == SAVED


def test_the_table_refuses_what_is_no_curve(db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_10)
    with closing(opened):
        insert = f"INSERT INTO preset_curves ({', '.join(COLUMNS)}) VALUES (?, ?, ?, ?, ?, ?)"
        for refused in (
            (" ", 10, None, "[]", AT, "web"),
            ("Warm", 10, None, "[]", AT, " "),
            ("Warm", -1, None, "[]", AT, "web"),
            ("Warm", None, 256, "[]", AT, "web"),
            ("Warm", 2.5, None, "[]", AT, "web"),
            ("Warm", 200, 100, "[]", AT, "web"),
            ("Warm", 10, None, None, AT, "web"),
            ("Warm", 10, None, "[[72, 74]", AT, "web"),
            ("Warm", 10, None, '{"72": 74}', AT, "web"),
            ("Warm", 10, None, "[1, 2, 3, 4, 5, 6]", AT, "web"),
            # No level and no point is a straight line, so it has no row.
            ("Warm", None, None, "[]", AT, "web"),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                opened.execute(insert, refused)
        opened.execute(insert, ("Warm", None, None, "[[72, 74]]", AT, "web"))
        opened.execute(insert, ("Soft mono", 0, None, "[]", AT, "web"))
        with pytest.raises(sqlite3.IntegrityError):
            opened.execute(insert, ("Warm", 1, None, "[]", AT, "web"))


def test_a_migration_0010_that_fails_part_way_leaves_schema_9_and_runs_again(
    schema_9: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    broken = replace(CURVES, sql=CURVES.sql + "\nSELECT * FROM no_such_table;\n")

    with pytest.raises(db.MigrationError, match="still at schema version 9"):
        db.open_database(db_path, migrations=(*SHIPPED[:9], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_9
        assert plain.execute("PRAGMA user_version").fetchone() == (9,)
    opened, applied = db.open_database(db_path, migrations=UP_TO_10)
    with closing(opened):
        assert applied == (10,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_9: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_10_is_refused_by_a_release_before_it(
    schema_9: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_10)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:9])
