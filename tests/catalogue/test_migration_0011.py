"""Migration 0011 (the black and white points of a preset): one new empty table, and the sliders
and curves saved before it come through as they are (ADR-0042)."""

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

POINTS = next(migration for migration in SHIPPED if migration.version == 11)
#: The migrations up to this one: the tests of 0011 stop there, whatever comes later.
UP_TO_11 = SHIPPED[:11]
COLUMNS = ("preset", "black_point", "white_point", "changed_at", "changed_by")
AT = "2026-12-25T10:00:00+00:00"
#: What schema 10 keeps of three presets: one with sliders, one with a curve, one with both.
SLIDERS = [("Soft mono", 0, 0, -100, AT, "web"), ("Warm", 20, 35, -25, AT, "web")]
CURVES = [
    ("Low lamp", None, 240, "[]", AT, "web"),
    ("Warm", 10, None, "[[72, 74], [180, 190]]", AT, "web"),
]
LOOKS = {
    "Soft mono": Look(highlights=-100),
    "Low lamp": Look(lightest=240),
    "Warm": Look(20, 35, -25, darkest=10, points=((72, 74), (180, 190))),
}


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_10(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A dirty, real-shaped catalogue at schema 10, closed, with the looks of three presets.
    Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:10])
    with closing(opened):
        assert applied == (4, 5, 6, 7, 8, 9, 10)
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.executemany("INSERT INTO preset_sliders VALUES (?, ?, ?, ?, ?, ?)", SLIDERS)
        opened.executemany("INSERT INTO preset_curves VALUES (?, ?, ?, ?, ?, ?)", CURVES)
        opened.execute("COMMIT")
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


def test_0011_is_the_migration_that_adds_the_points() -> None:
    assert UP_TO_11[-1] == POINTS
    assert POINTS.name == "0011_preset_points"


def test_migration_0011_adds_an_empty_table_and_keeps_every_row(
    schema_10: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_10))

    opened, applied = db.open_database(db_path, migrations=UP_TO_11)

    with closing(opened):
        assert applied == (11,)
        assert db.schema_version(opened) == 11
        after = rows(opened)
        assert after.pop("preset_points") == [COLUMNS]
        assert_rows_carried(schema_10, after)
        assert after["preset_sliders"][1:] == SLIDERS
        assert after["preset_curves"][1:] == CURVES
        assert counts(opened, set(schema_10)) == counted
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_saved_looks_are_the_same_and_take_a_point(
    schema_10: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        assert 11 in catalogue.migrations_applied
        assert catalogue.preset_looks() == LOOKS
        for preset, look in LOOKS.items():
            catalogue.set_preset_look(preset, replace(look, black_point=40), actor="web")
        assert catalogue.preset_looks() == {
            preset: replace(look, black_point=40) for preset, look in LOOKS.items()
        }
    with closing(sqlite3.connect(db_path)) as plain:
        assert plain.execute("SELECT * FROM preset_sliders ORDER BY preset").fetchall() == SLIDERS
        assert plain.execute("SELECT * FROM preset_curves ORDER BY preset").fetchall() == CURVES


def test_the_table_refuses_what_is_no_point(db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_11)
    with closing(opened):
        insert = f"INSERT INTO preset_points ({', '.join(COLUMNS)}) VALUES (?, ?, ?, ?, ?)"
        for refused in (
            (" ", 40, 0, AT, "web"),
            ("Warm", 40, 0, AT, " "),
            ("Warm", -1, 5, AT, "web"),
            ("Warm", 101, 0, AT, "web"),
            ("Warm", 0, 101, AT, "web"),
            ("Warm", 2.5, 0, AT, "web"),
            ("Warm", None, 5, AT, "web"),
            ("Warm", 5, None, AT, "web"),
            # Two points that are off change nothing, so they have no row.
            ("Warm", 0, 0, AT, "web"),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                opened.execute(insert, refused)
        opened.execute(insert, ("Warm", 100, 0, AT, "web"))
        opened.execute(insert, ("Soft mono", 0, 100, AT, "web"))
        with pytest.raises(sqlite3.IntegrityError):
            opened.execute(insert, ("Warm", 1, 1, AT, "web"))


def test_a_migration_0011_that_fails_part_way_leaves_schema_10_and_runs_again(
    schema_10: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    broken = replace(POINTS, sql=POINTS.sql + "\nSELECT * FROM no_such_table;\n")

    with pytest.raises(db.MigrationError, match="still at schema version 10"):
        db.open_database(db_path, migrations=(*SHIPPED[:10], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_10
        assert plain.execute("PRAGMA user_version").fetchone() == (10,)
    opened, applied = db.open_database(db_path, migrations=UP_TO_11)
    with closing(opened):
        assert applied == (11,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_10: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_11_is_refused_by_a_release_before_it(
    schema_10: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_11)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:10])
