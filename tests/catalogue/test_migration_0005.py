"""Migration 0005 (not in Immich): every row is kept and reads as in Immich (ADR-0014)."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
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
from tests.demo import support

NOT_IN_IMMICH = next(migration for migration in SHIPPED if migration.version == 5)
#: The migrations up to this one: the tests of 0005 stop there, whatever comes later.
UP_TO_5 = SHIPPED[:5]

#: The tables of a catalogue at schema 4, in an order the foreign keys accept.
TABLES_AT_4 = (
    "rolls",
    "shots",
    "files",
    "events",
    "analysis_groups",
    "analysis_shots",
    "analysis_signals",
    "retired_rolls",
    "retired_files",
)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_4(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A real-shaped catalogue at schema 4, closed: rolls at every state schema 3 had,
    migrated by 0004. Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:4])
    with closing(opened):
        assert applied == (4,)
        return rows(opened)


def demo_at_schema_4(source: Path, target: Path) -> None:
    """The demo catalogue at ``source`` as a catalogue at schema 4 at ``target``.

    The session's demo roll is built by this code, at the newest schema. Its rows
    are copied, column by column, into a catalogue that stops at migration 0004:
    the demo catalogue a release before 0005 would have made.
    """
    opened, _ = db.open_database(target, migrations=SHIPPED[:4])
    with closing(opened):
        opened.execute("ATTACH DATABASE ? AS source", (str(source),))
        opened.execute("BEGIN")
        for table in TABLES_AT_4:
            columns = ", ".join(
                row[1] for row in opened.execute(f"PRAGMA main.table_info({table})")
            )
            opened.execute(
                f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM source.{table}"
            )
        opened.execute("COMMIT")
        opened.execute("DETACH DATABASE source")
        assert db.schema_version(opened) == 4


@pytest.fixture
def demo_4(tmp_path_factory: pytest.TempPathFactory, tmp_path: Path) -> Iterator[Path]:
    """The demo catalogue at schema 4. The session's demo dataset is copied, never opened."""
    source = tmp_path / "demo.db"
    shutil.copy(support.template(tmp_path_factory).catalogue_db, source)
    target = tmp_path / "demo-4.db"
    demo_at_schema_4(source, target)
    yield target


def test_0005_is_the_migration_that_adds_the_column() -> None:
    assert UP_TO_5[-1] == NOT_IN_IMMICH
    assert NOT_IN_IMMICH.name == "0005_not_in_immich"


def test_migration_0005_keeps_every_row_of_a_real_shaped_catalogue(
    schema_4: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_4))

    opened, applied = db.open_database(db_path, migrations=UP_TO_5)

    with closing(opened):
        assert applied == (5,)
        assert db.schema_version(opened) == 5
        # Every row is there, value for value, and the one new column is null in each.
        assert_rows_carried(schema_4, rows(opened))
        assert counts(opened, set(schema_4)) == counted
        columns = [row[1] for row in opened.execute("PRAGMA table_info(files)")]
        assert columns[-1] == "not_in_immich"
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_rows_written_before_0005_read_as_in_immich(
    schema_4: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        # 0005 and every migration after it.
        assert catalogue.migrations_applied == tuple(m.version for m in SHIPPED[4:])
        files = catalogue.list_files()
        uploaded = [record for record in files if record.stage.value == "uploaded"]

    assert len(files) == len(schema_4["files"]) - 1
    assert uploaded  # a roll that was uploaded before the change
    assert {record.not_in_immich for record in files} == {None}


def test_migrating_the_demo_catalogue_keeps_every_row(demo_4: Path) -> None:
    with closing(sqlite3.connect(demo_4)) as plain:
        before = rows(plain)
        counted = counts(plain, set(before))
    assert len(before["files"]) > 40

    opened, applied = db.open_database(demo_4, migrations=UP_TO_5)
    with closing(opened):
        assert applied == (5,)
        assert_rows_carried(before, rows(opened))
        assert counts(opened, set(before)) == counted
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
    with Catalogue.open(demo_4) as catalogue:
        files = catalogue.list_files()
        (roll,) = catalogue.list_rolls()
        assert len(catalogue.list_shots(roll.id)) == 43
    assert len(files) == len(before["files"]) - 1
    assert {record.not_in_immich for record in files} == {None}


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_4: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_5_is_refused_by_a_release_before_it(
    schema_4: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    db.open_database(db_path, migrations=UP_TO_5)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:4])
