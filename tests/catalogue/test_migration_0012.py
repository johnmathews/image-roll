"""Migration 0012 (the edit of a photo): one new empty table, and every row of a schema 11
catalogue comes through as it is (ADR-0046)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.edit import Edit
from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES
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

EDITS = next(migration for migration in SHIPPED if migration.version == 12)
#: The migrations up to this one: the tests of 0012 stop there, whatever comes later.
UP_TO_12 = SHIPPED[:12]
COLUMNS = ("sha256", "document", "changed_at", "changed_by")
AT = "2026-12-26T10:00:00+00:00"
SLIDERS = [("Warm", 20, 35, -25, AT, "web")]
CURVES = [("Warm", 10, None, "[[72, 74], [180, 190]]", AT, "web")]
POINTS = [("Low lamp", 40, 0, AT, "web")]
PREFERENCES = [("depth_colours", "ramp", AT, "web")]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_11(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A dirty, real-shaped catalogue at schema 11, closed. Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:11])
    with closing(opened):
        assert applied == tuple(range(4, 12))
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.execute(
            "UPDATE shots SET rating = 3 WHERE id = "
            "(SELECT id FROM shots WHERE decision = 'keep' LIMIT 1)"
        )
        opened.executemany("INSERT INTO preferences VALUES (?, ?, ?, ?)", PREFERENCES)
        opened.executemany("INSERT INTO preset_sliders VALUES (?, ?, ?, ?, ?, ?)", SLIDERS)
        opened.executemany("INSERT INTO preset_curves VALUES (?, ?, ?, ?, ?, ?)", CURVES)
        opened.executemany("INSERT INTO preset_points VALUES (?, ?, ?, ?, ?)", POINTS)
        opened.execute("COMMIT")
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


def test_0012_is_the_migration_that_adds_the_edits() -> None:
    assert UP_TO_12[-1] == EDITS
    assert EDITS.name == "0012_edits"


def test_migration_0012_adds_an_empty_table_and_keeps_every_row(
    schema_11: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_11))
    assert all(len(found) > 1 for found in schema_11.values()), "every table holds a row"

    opened, applied = db.open_database(db_path, migrations=UP_TO_12)

    with closing(opened):
        assert applied == (12,)
        assert db.schema_version(opened) == 12
        after = rows(opened)
        assert after.pop("edits") == [COLUMNS]
        assert_rows_carried(schema_11, after)
        assert counts(opened, set(schema_11)) == counted
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_a_photo_from_before_takes_an_edit(
    schema_11: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        assert 12 in catalogue.migrations_applied
        reviewed = [r for r in catalogue.list_rolls() if r.state in REVIEWABLE_ROLL_STATES]
        shot = next(
            shot
            for roll in reviewed
            for shot in catalogue.list_shots(roll.id)
            if any(f.kind in ("raw", "rendered") for f in catalogue.list_files(shot_id=shot.id))
        )
        assert catalogue.edit_of(shot.id) is None
        catalogue.set_edit(
            shot.id, Edit(exposure=5), made_on=None, actor="web", action="edit_action"
        )
        assert catalogue.edit_of(shot.id) == Edit(exposure=5)


def test_the_table_refuses_what_is_no_edit(db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_12)
    with closing(opened):
        insert = f"INSERT INTO edits ({', '.join(COLUMNS)}) VALUES (?, ?, ?, ?)"
        for refused in (
            ("a" * 63, "{}", AT, "web"),
            ("", "{}", AT, "web"),
            (None, "{}", AT, "web"),
            ("a" * 64, "{", AT, "web"),
            ("a" * 64, "[]", AT, "web"),
            ("a" * 64, None, AT, "web"),
            ("a" * 64, "{}", None, "web"),
            ("a" * 64, "{}", AT, " "),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                opened.execute(insert, refused)
        opened.execute(insert, ("a" * 64, "{}", AT, "web"))
        with pytest.raises(sqlite3.IntegrityError):
            opened.execute(insert, ("a" * 64, "{}", AT, "web"))


def test_a_migration_0012_that_fails_part_way_leaves_schema_11_and_runs_again(
    schema_11: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    broken = replace(EDITS, sql=EDITS.sql + "\nSELECT * FROM no_such_table;\n")

    with pytest.raises(db.MigrationError, match="still at schema version 11"):
        db.open_database(db_path, migrations=(*SHIPPED[:11], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_11
        assert plain.execute("PRAGMA user_version").fetchone() == (11,)
    opened, applied = db.open_database(db_path, migrations=UP_TO_12)
    with closing(opened):
        assert applied == (12,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_11: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_12_is_refused_by_a_release_before_it(
    schema_11: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_12)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:11])
