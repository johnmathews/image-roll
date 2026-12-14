"""Migration 0006 (the account): every row is kept and no password is stored (ADR-0016)."""

from __future__ import annotations

import sqlite3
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

ACCOUNT = next(migration for migration in SHIPPED if migration.version == 6)
#: The migrations up to this one: the tests of 0006 stop there, whatever comes later.
UP_TO_6 = SHIPPED[:6]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_5(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A real-shaped catalogue at schema 5, closed: rolls at every state, files at every
    stage, analysis results and events, migrated by 0004 and 0005. Returns its rows."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:5])
    with closing(opened):
        assert applied == (4, 5)
        return rows(opened)


def test_0006_is_the_migration_that_adds_the_account() -> None:
    assert UP_TO_6[-1] == ACCOUNT
    assert ACCOUNT.name == "0006_account"


def test_migration_0006_keeps_every_row_and_adds_an_empty_account_table(
    schema_5: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        counted = counts(plain, set(schema_5))

    opened, applied = db.open_database(db_path, migrations=UP_TO_6)

    with closing(opened):
        assert applied == (6,)
        assert db.schema_version(opened) == 6
        after = rows(opened)
        # Every row is there, value for value, and the one new table holds none.
        assert_rows_carried(schema_5, after)
        assert counts(opened, set(schema_5)) == counted
        assert set(after) - set(schema_5) == {"account"}
        assert counts(opened, {"account"}) == {"account": 0}
        columns = [row[1] for row in opened.execute("PRAGMA table_info(account)")]
        assert columns == ["id", "username", "password_hash", "changed_at", "changed_by"]
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        # No trigger and no index of an earlier migration is lost, and none is added.
        assert names(opened, "trigger") == TRIGGERS | {"files_not_in_immich_kept"}
        assert names(opened, "index") == INDEXES


def test_a_catalogue_migrated_to_0006_holds_no_password(
    schema_5: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """Until someone changes the password, the settings file's logs in as before."""
    with Catalogue.open(db_path) as catalogue:
        assert 6 in catalogue.migrations_applied
        assert catalogue.stored_password() is None


def test_the_account_table_is_strict() -> None:
    sql = ACCOUNT.sql
    assert "CREATE TABLE account" in sql
    assert ") STRICT;" in sql


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_5: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_6_is_refused_by_a_release_before_it(
    schema_5: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_6)[0].close()

    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:5])
