"""Migration 0009 (the sliders of a preset): one new empty table, every row kept (ADR-0039)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.sliders import Sliders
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

SLIDERS = next(migration for migration in SHIPPED if migration.version == 9)
#: The migrations up to this one: the tests of 0009 stop there, whatever comes later.
UP_TO_9 = SHIPPED[:9]
COLUMNS = ("preset", "shadows", "midtone_contrast", "highlights", "changed_at", "changed_by")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_8(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A dirty, real-shaped catalogue at schema 8, closed, with a shot that has stars.
    Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:8])
    with closing(opened):
        assert applied == (4, 5, 6, 7, 8)
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.execute(
            "UPDATE shots SET rating = 4 WHERE id = (SELECT min(id) FROM shots WHERE decision = "
            "'keep')"
        )
        opened.execute(
            "INSERT INTO preferences VALUES ('depth_colours', 'ramp', "
            "'2026-12-19T10:00:00+00:00', 'web')"
        )
        opened.execute("COMMIT")
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


def test_0009_is_the_migration_that_adds_the_sliders() -> None:
    assert UP_TO_9[-1] == SLIDERS
    assert SLIDERS.name == "0009_preset_sliders"


def test_the_filled_schema_8_catalogue_is_dirty_enough(
    schema_8: dict[str, list[tuple[object, ...]]],
) -> None:
    columns, *shots = schema_8["shots"]
    assert any(row[columns.index("rating")] == 4 for row in shots)
    assert len(schema_8["account"]) > 1
    assert len(schema_8["retired_rolls"]) > 1
    assert len(schema_8["preferences"]) > 1


def test_migration_0009_adds_an_empty_table_and_keeps_every_row(
    schema_8: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_8))

    opened, applied = db.open_database(db_path, migrations=UP_TO_9)

    with closing(opened):
        assert applied == (9,)
        assert db.schema_version(opened) == 9
        after = rows(opened)
        assert after.pop("preset_sliders") == [COLUMNS]
        assert_rows_carried(schema_8, after)
        assert counts(opened, set(schema_8)) == counted
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        # No trigger and no index of an earlier migration is lost, and none is added beyond
        # the primary key's own.
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_the_table_refuses_what_is_no_adjustment(db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_9)
    at = "2026-12-25T10:00:00+00:00"
    with closing(opened):
        insert = f"INSERT INTO preset_sliders ({', '.join(COLUMNS)}) VALUES (?, ?, ?, ?, ?, ?)"
        for refused in (
            (" ", 20, 0, 0, at, "web"),
            ("Warm", 20, 0, 0, at, " "),
            ("Warm", 101, 0, 0, at, "web"),
            ("Warm", 0, -101, 0, at, "web"),
            ("Warm", 0, 0, 101, at, "web"),
            ("Warm", 2.5, 0, 0, at, "web"),
            ("Warm", "much", 0, 0, at, "web"),
            ("Warm", None, 0, 0, at, "web"),
            # All three at 0 is no adjustment, so it has no row.
            ("Warm", 0, 0, 0, at, "web"),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                opened.execute(insert, refused)
        opened.execute(insert, ("Warm", -100, 0, 100, at, "web"))
        with pytest.raises(sqlite3.IntegrityError):
            opened.execute(insert, ("Warm", 1, 2, 3, at, "web"))


def test_a_migrated_catalogue_has_no_sliders_and_takes_some(
    schema_8: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        assert 9 in catalogue.migrations_applied
        assert catalogue.preset_sliders() == {}
        catalogue.set_preset_sliders("Warm", Sliders(20, 35, -25), actor="web")
        assert catalogue.preset_sliders() == {"Warm": Sliders(20, 35, -25)}
        assert catalogue.preferences() == {"depth_colours": "ramp"}


def test_a_migration_0009_that_fails_part_way_leaves_schema_8_and_runs_again(
    schema_8: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    broken = replace(SLIDERS, sql=SLIDERS.sql + "\nSELECT * FROM no_such_table;\n")

    with pytest.raises(db.MigrationError, match="still at schema version 8"):
        db.open_database(db_path, migrations=(*SHIPPED[:8], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_8
        assert plain.execute("PRAGMA user_version").fetchone() == (8,)
    opened, applied = db.open_database(db_path, migrations=UP_TO_9)
    with closing(opened):
        assert applied == (9,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_8: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_9_is_refused_by_a_release_before_it(
    schema_8: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_9)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:8])
