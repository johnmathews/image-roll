"""Migration 0014 (a retired file and Immich): two columns, both null in every row that is
there, and a trigger that holds new rows to the live file's row (ADR-0049)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.models import FileFate
from image_roll.catalogue.store import Catalogue
from tests.catalogue.test_db import (
    assert_rows_carried,
    insert_file,
    insert_roll,
    insert_shot,
    rows,
    schema,
)
from tests.catalogue.test_migration_0004 import (
    RETIRE_ROLL,
    SHIPPED,
    fill_schema_3,
    finished_roll,
    names,
    retire_files,
)
from tests.catalogue.test_migration_0007 import fill_schema_6

IMMICH = next(migration for migration in SHIPPED if migration.version == 14)
UP_TO_14 = SHIPPED[:14]
AT = "2026-12-26T10:00:00+00:00"
REASON = "discovered unknown file: useless file"
MARK = "UPDATE files SET not_in_immich = ? WHERE id = ?"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_13(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A real-shaped catalogue at schema 13, closed: live rolls at every state, one of them with
    a file Immich lacks, a finished roll that was retired and one that was removed."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        fill_schema_3(opened)
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:13])
    with closing(opened):
        opened.execute("BEGIN")
        fill_schema_6(opened)
        _, kept, _ = finished_roll(opened, "2025-12-02_ec-1_08")
        opened.execute(MARK, (REASON, kept))
        remove_a_roll(opened)
        opened.execute("COMMIT")
        return rows(opened)


def remove_a_roll(connection: sqlite3.Connection) -> None:
    """What ``remove_roll`` of a release before 0014 leaves behind."""
    name = "2025-12-02_ec-1_09"
    roll = insert_roll(connection, name)
    insert_file(connection, roll, insert_shot(connection, roll), "r.jpg", "9" * 64)
    connection.execute(
        "INSERT INTO retired_rolls (id, name, source, created_at, retired_at, shots, "
        "files_archived, files_deleted, files_removed, events, outcome) "
        "VALUES (?, ?, 'test', ?, ?, 1, 0, 0, 1, 0, 'removed')",
        (roll, name, AT, AT),
    )
    connection.execute(
        "INSERT INTO retired_files (retired_roll_id, rel_path, size, sha256, kind, format, fate, "
        "fate_at) SELECT roll_id, rel_path, size, sha256, kind, format, 'removed', ? "
        "FROM files WHERE roll_id = ?",
        (AT, roll),
    )
    for table in ("files", "shots"):
        connection.execute(f"DELETE FROM {table} WHERE roll_id = ?", (roll,))
    connection.execute("DELETE FROM rolls WHERE id = ?", (roll,))


def test_migration_0014_keeps_every_row_and_every_trigger(
    schema_13: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path)) as plain:
        triggers = names(plain, "trigger")

    opened, applied = db.open_database(db_path, migrations=UP_TO_14)

    with closing(opened):
        assert applied == (14,)
        assert_rows_carried(schema_13, rows(opened))
        columns = [row[1] for row in opened.execute("PRAGMA table_info(retired_files)")]
        assert columns[-2:] == ["immich_recorded", "not_in_immich"]
        assert names(opened, "trigger") == triggers
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        for change in ("UPDATE retired_files SET immich_recorded = 1", "DELETE FROM retired_files"):
            with pytest.raises(sqlite3.IntegrityError, match="lasting record"):
                opened.execute(change)


def test_a_file_retired_before_0014_reads_as_not_known(
    schema_13: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """Never as in Immich: the row that said so was dropped when its roll was retired."""
    columns, *retired = schema_13["retired_files"]
    checksums = [str(row[columns.index("sha256")]) for row in retired]

    with Catalogue.open(db_path) as catalogue:
        found = catalogue.retired_copies(checksums)

    copies = [copy for each in found.values() for copy in each]
    assert {copy.fate for copy in copies} == set(FileFate)
    assert {(copy.immich_recorded, copy.not_in_immich) for copy in copies} == {(False, None)}


def test_one_that_fails_part_way_leaves_schema_13_and_runs_again(
    schema_13: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    before = schema(db_path)
    broken = replace(IMMICH, sql=IMMICH.sql + "\nSELECT * FROM no_such_table;\n")
    with pytest.raises(db.MigrationError, match="still at schema version 13"):
        db.open_database(db_path, migrations=(*SHIPPED[:13], broken))
    assert schema(db_path) == before
    with closing(sqlite3.connect(db_path)) as plain:
        assert rows(plain) == schema_13
    opened, applied = db.open_database(db_path, migrations=UP_TO_14)
    opened.close()
    assert applied == (14,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_13: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()
    assert schema(db_path) == schema(tmp_path / "new.db")


def test_a_catalogue_at_schema_14_is_refused_by_a_release_before_it(
    schema_13: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """One-way: the backup taken before the upgrade is the only way back (runbook §3.1)."""
    db.open_database(db_path, migrations=UP_TO_14)[0].close()
    with pytest.raises(db.CatalogueTooNewError):
        db.open_database(db_path, migrations=SHIPPED[:13])


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("1, NULL", "copy of a file row"),  # the live row names a reason
        ("1, 'another reason'", "copy of a file row"),
        ("NULL, NULL", "copy of a file row"),  # "not known" is for rows from before 0014
        ("0, NULL", "copy of a file row"),
        ("NULL, not_in_immich", "copy of a file row"),
    ],
)
def test_a_retirement_cannot_leave_out_that_immich_lacks_a_file(
    db_path: Path, said: str, why: str
) -> None:
    opened, _ = db.open_database(db_path, migrations=UP_TO_14)
    with closing(opened):
        roll, kept, _ = finished_roll(opened)
        opened.execute(MARK, (REASON, kept))
        opened.execute(RETIRE_ROLL, (roll, "done"))
        copy = retire_files(opened)
        with pytest.raises(sqlite3.IntegrityError, match=why):
            opened.execute(copy.replace("1, not_in_immich FROM", f"{said} FROM"), (roll,))
        opened.execute(copy, (roll,))
        assert opened.execute(
            "SELECT rel_path, immich_recorded, not_in_immich FROM retired_files ORDER BY rel_path"
        ).fetchall() == [("gone.jpg", 1, None), ("kept.jpg", 1, REASON)]


@pytest.mark.parametrize(
    ("file", "said"),
    [
        ("kept.jpg", "0, NULL"),
        ("kept.jpg", "NULL, 'a reason'"),  # a reason in a row that says nothing is known
        ("kept.jpg", "1, ' '"),
        ("gone.jpg", "1, 'a reason'"),  # it was never uploaded
    ],
)
def test_the_table_refuses_a_row_that_contradicts_itself(
    db_path: Path, file: str, said: str
) -> None:
    """The trigger refuses these first. Without it the table's own rules have to."""
    opened, _ = db.open_database(db_path, migrations=UP_TO_14)
    with closing(opened):
        roll, _, _ = finished_roll(opened)
        opened.execute(RETIRE_ROLL, (roll, "done"))
        opened.execute("DROP TRIGGER retired_files_match")
        copy = retire_files(opened) + " AND rel_path = ?"
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            opened.execute(copy.replace("1, not_in_immich FROM", f"{said} FROM"), (roll, file))
        opened.execute(copy, (roll, file))
