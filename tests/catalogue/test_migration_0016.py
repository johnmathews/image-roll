"""Migration 0016 (viewed or not): each kept shot is viewed, no other one is, and nothing else
changes (ADR-0056)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.models import Decision
from image_roll.catalogue.store import Catalogue
from tests.catalogue.test_db import rows, schema
from tests.catalogue.test_migration_0004 import SHIPPED, fill_schema_3, names
from tests.catalogue.test_migration_0007 import fill_schema_6

UP_TO_16 = SHIPPED[:16]

type Rows = dict[str, list[tuple[object, ...]]]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_15(db_path: Path) -> Rows:
    """A real-shaped catalogue at schema 15, closed: rolls under review and at every state past
    it, shots with every decision, stars, and a finished roll that was retired."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:15])
    with closing(opened):
        opened.execute("BEGIN")
        fill_schema_6(opened)
        opened.execute("UPDATE shots SET rating = 4 WHERE decision = 'keep'")
        opened.execute("COMMIT")
        return rows(opened)


def column(found: Rows, table: str, name: str) -> list[object]:
    columns, *listed = found[table]
    return [row[columns.index(name)] for row in listed]


def test_0016_is_the_migration_that_adds_viewed() -> None:
    assert [each.name for each in SHIPPED[15:16]] == ["0016_viewed"]


def test_each_kept_shot_is_viewed_and_no_other_value_changes(
    schema_15: Rows, db_path: Path
) -> None:
    assert set(column(schema_15, "shots", "decision")) == {"undecided", "keep", "reject"}
    assert {"ingested", "analysed", "approved", "uploaded", "nothing_kept", "closed"} == set(
        column(schema_15, "rolls", "state")
    )

    with closing(sqlite3.connect(db_path)) as plain:
        triggers = names(plain, "trigger")

    opened, applied = db.open_database(db_path, migrations=UP_TO_16)

    with closing(opened):
        assert applied == (16,)
        after = rows(opened)
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert names(opened, "trigger") == triggers
    columns, *listed = after.pop("shots")
    before_columns, *before = schema_15.pop("shots")
    assert columns == (*before_columns, "viewed")
    assert [row[:-1] for row in listed] == before
    decisions = [row[columns.index("decision")] for row in listed]
    assert [row[-1] for row in listed] == [int(decision == "keep") for decision in decisions]
    assert after == schema_15


def test_the_column_holds_0_or_1_and_nothing_else(schema_15: Rows, db_path: Path) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_16)
    with closing(opened):
        for wrong in (2, -1, None):
            with pytest.raises(sqlite3.IntegrityError):
                opened.execute("UPDATE shots SET viewed = ?", (wrong,))


def test_the_store_reads_a_migrated_catalogue_and_its_old_actions(
    schema_15: Rows, db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        shots = [s for roll in catalogue.list_rolls() for s in catalogue.list_shots(roll.id)]
        assert len(shots) == len(schema_15["shots"]) - 1
        assert all(shot.viewed == (shot.decision is Decision.KEEP) for shot in shots)
        changes = [
            change
            for event in catalogue.events()
            if event.action == "decision_action"
            for change in event.detail["changes"]
        ]
        assert changes and all("old_viewed" not in change for change in changes)


def test_one_that_fails_part_way_leaves_schema_15_and_runs_again(
    schema_15: Rows, db_path: Path
) -> None:
    viewed = UP_TO_16[15]
    broken = replace(viewed, sql=viewed.sql + "\nSELECT * FROM no_such_table;\n")
    with pytest.raises(db.MigrationError, match="still at schema version 15"):
        db.open_database(db_path, migrations=(*SHIPPED[:15], broken))

    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_15
    opened, applied = db.open_database(db_path, migrations=UP_TO_16)
    opened.close()
    assert applied == (16,)


def test_a_migrated_catalogue_has_the_schema_of_a_new_one(
    schema_15: Rows, db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path, migrations=UP_TO_16)[0].close()
    db.open_database(tmp_path / "new.db", migrations=UP_TO_16)[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_release_before_it_refuses_the_catalogue(schema_15: Rows, db_path: Path) -> None:
    db.open_database(db_path, migrations=UP_TO_16)[0].close()
    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:15])
