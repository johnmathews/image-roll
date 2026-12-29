"""Migration 0015 (the quarter turns of a photo): no row and no table changes, and a release that
does not know the field refuses the catalogue (ADR-0053)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.edit import Edit, as_json, version_of
from image_roll.catalogue.store import Catalogue
from tests.catalogue.test_db import rows, schema
from tests.catalogue.test_migration_0004 import SHIPPED
from tests.catalogue.test_store import raw_plus_jpeg

UP_TO_15 = SHIPPED[:15]
AT = "2026-12-28T10:00:00+00:00"
OLD = Edit(exposure=5, straighten=-12)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def shot_id(db_path: Path) -> int:
    """A shot in a catalogue at schema 14, with an edit as that release stored it."""
    with Catalogue.open(db_path) as catalogue:
        roll = catalogue.create_roll(
            "2026-12-01_test_01", "test", [raw_plus_jpeg("a")], actor="ingest"
        )
        (shot,) = catalogue.list_shots(roll.id)
        owner = next(f for f in catalogue.list_files(shot_id=shot.id) if f.kind == "raw")
    document = {name: value for name, value in as_json(OLD).items() if name != "turn"}
    with closing(sqlite3.connect(db_path, autocommit=True)) as plain:
        plain.execute(
            "INSERT INTO edits VALUES (?, ?, ?, 'web')", (owner.sha256, json.dumps(document), AT)
        )
        plain.execute("ALTER TABLE shots DROP COLUMN viewed")  # of 0016
        plain.execute("PRAGMA user_version = 14")
    return shot.id


def test_an_edit_from_before_stays_as_it_is_and_can_be_turned(db_path: Path, shot_id: int) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        before, tables = rows(plain), schema(db_path)

    opened, applied = db.open_database(db_path, migrations=UP_TO_15)
    with closing(opened):
        assert applied == (15,)
        assert rows(opened) == before
    assert schema(db_path) == tables

    with Catalogue.open(db_path) as catalogue:
        assert catalogue.edit_of(shot_id) == OLD
        turned = Edit(exposure=5, straighten=-12, turn=1)
        catalogue.set_edit(
            shot_id, turned, made_on=version_of(OLD), actor="web", action="edit_action"
        )
        assert catalogue.edit_of(shot_id) == turned


def test_a_release_before_it_refuses_the_catalogue(db_path: Path, shot_id: int) -> None:
    db.open_database(db_path, migrations=UP_TO_15)[0].close()
    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:14])
