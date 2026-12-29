"""The catalogue's connection settings, its migrations and what the schema itself enforces."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from importlib import resources
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.models import Decision, FileKind, RollState, Stage
from image_roll.errors import ImageRollError

LATEST = db.discover_migrations()[-1].version

FIRST = "CREATE TABLE one (id INTEGER PRIMARY KEY, label TEXT NOT NULL) STRICT;"
SECOND = "CREATE TABLE two (id INTEGER PRIMARY KEY) STRICT;\nALTER TABLE one ADD COLUMN extra TEXT;"


def write_migrations(folder: Path, files: dict[str, str]) -> Path:
    folder.mkdir()
    for name, sql in files.items():
        (folder / name).write_text(sql, encoding="utf-8")
    return folder


def raw(path: Path) -> closing[sqlite3.Connection]:
    """A plain connection for looking at what the code under test left behind."""
    return closing(sqlite3.connect(path, autocommit=True))


def tables(path: Path) -> set[str]:
    with raw(path) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows if not row[0].startswith("sqlite_")}


def schema(path: Path) -> list[tuple[str, str]]:
    with raw(path) as connection:
        return connection.execute(
            "SELECT name, sql FROM sqlite_master ORDER BY type, name"
        ).fetchall()


def version(path: Path) -> int:
    with raw(path) as connection:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """A migrated catalogue connection, as the store gets it."""
    opened, _ = db.open_database(db_path)
    with closing(opened):
        yield opened


# --- acceptance criterion 1: fresh, reopened, newer ---------------------------------------


def test_a_fresh_database_migrates_to_the_latest_version(db_path: Path) -> None:
    opened, applied = db.open_database(db_path)
    with closing(opened):
        assert db.schema_version(opened) == LATEST
    assert applied == tuple(range(1, LATEST + 1))
    assert version(db_path) == LATEST
    assert {"rolls", "shots", "files", "events"} <= tables(db_path)


def test_opening_a_migrated_database_again_applies_nothing(db_path: Path) -> None:
    first, _ = db.open_database(db_path)
    first.close()
    before = schema(db_path)

    second, applied = db.open_database(db_path)
    second.close()

    assert applied == ()
    assert schema(db_path) == before
    assert version(db_path) == LATEST


def test_a_database_newer_than_the_code_refuses_to_open(db_path: Path) -> None:
    first, _ = db.open_database(db_path)
    first.close()
    with raw(db_path) as connection:
        connection.execute(f"PRAGMA user_version = {LATEST + 1}")
    before = schema(db_path)

    with pytest.raises(db.CatalogueTooNewError) as caught:
        db.open_database(db_path)

    assert isinstance(caught.value, ImageRollError)
    assert str(db_path) in caught.value.message
    assert f"version {LATEST + 1}" in caught.value.message
    assert f"version {LATEST}" in caught.value.message
    assert caught.value.hint is not None
    assert "Upgrade image-roll" in caught.value.hint
    assert version(db_path) == LATEST + 1
    assert schema(db_path) == before


# --- acceptance criterion 6: connection settings (finding F15) -----------------------------


def test_a_connection_uses_the_rollback_journal_with_foreign_keys_on(
    connection: sqlite3.Connection,
) -> None:
    assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_a_database_left_in_wal_mode_is_switched_back(db_path: Path) -> None:
    with raw(db_path) as other:
        assert other.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"

    opened, _ = db.open_database(db_path)
    with closing(opened):
        assert opened.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_a_database_held_in_wal_mode_by_another_process_refuses_to_open(db_path: Path) -> None:
    with raw(db_path) as other:
        other.execute("PRAGMA journal_mode=WAL")
        other.execute("CREATE TABLE held (id INTEGER)")

        with pytest.raises(db.CatalogueOpenError) as caught:
            db.open_database(db_path, timeout=0.05)

    assert str(db_path) in caught.value.message
    assert "WAL" in caught.value.message
    assert caught.value.hint is not None


def test_opening_creates_the_parent_folder(tmp_path: Path) -> None:
    path = tmp_path / "local" / "disk" / "catalogue.db"
    opened, _ = db.open_database(path)
    opened.close()
    assert path.is_file()


# --- opening something that is not a usable database --------------------------------------


def test_a_file_that_is_not_a_database_is_a_clear_error(db_path: Path) -> None:
    db_path.write_bytes(b"this is a photo, honest" * 200)
    before = db_path.read_bytes()

    with pytest.raises(db.CatalogueOpenError) as caught:
        db.open_database(db_path)

    assert str(db_path) in caught.value.message
    assert "not a database" in caught.value.message
    assert caught.value.hint is not None
    assert db_path.read_bytes() == before


def test_a_folder_where_the_database_should_be_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(db.CatalogueOpenError) as caught:
        db.open_database(tmp_path)
    assert str(tmp_path) in caught.value.message
    assert caught.value.hint is not None


def test_a_file_where_the_parent_folder_should_be_is_a_clear_error(tmp_path: Path) -> None:
    (tmp_path / "blocker").write_text("in the way")
    path = tmp_path / "blocker" / "catalogue.db"

    with pytest.raises(db.CatalogueOpenError) as caught:
        db.open_database(path)

    assert str(path) in caught.value.message
    assert caught.value.hint is not None


def test_a_locked_database_is_reported_as_busy(db_path: Path) -> None:
    first, _ = db.open_database(db_path)
    first.close()
    with raw(db_path) as other:
        other.execute("BEGIN EXCLUSIVE")

        with pytest.raises(db.CatalogueBusyError) as caught:
            db.open_database(db_path, timeout=0.05)

        other.execute("ROLLBACK")

    assert str(db_path) in caught.value.message
    assert caught.value.hint is not None


def test_a_migration_that_cannot_get_the_write_lock_is_reported_as_busy(db_path: Path) -> None:
    with raw(db_path) as other:
        other.execute("CREATE TABLE unrelated (id INTEGER)")
        other.execute("BEGIN IMMEDIATE")  # holds the write lock, still lets others read

        with pytest.raises(db.CatalogueBusyError):
            db.open_database(db_path, timeout=0.05)

        other.execute("ROLLBACK")

    assert version(db_path) == 0
    assert tables(db_path) == {"unrelated"}
    opened, applied = db.open_database(db_path)
    opened.close()
    assert applied == tuple(range(1, LATEST + 1))


# --- migrations ----------------------------------------------------------------------------


def test_the_shipped_migrations_live_inside_the_package() -> None:
    folder = resources.files("image_roll.catalogue").joinpath("migrations")
    assert folder.joinpath("0001_initial.sql").is_file()
    shipped = db.discover_migrations()
    assert shipped[0].version == 1
    assert shipped[0].name == "0001_initial"
    assert "CREATE TABLE" in shipped[0].sql


def test_migrations_are_found_by_listing_the_folder(tmp_path: Path) -> None:
    folder = write_migrations(
        tmp_path / "migrations",
        {"0002_second.sql": SECOND, "0001_first.sql": FIRST, "__init__.py": "", "notes.txt": "x"},
    )

    found = db.discover_migrations(folder)

    assert [(m.version, m.name) for m in found] == [(1, "0001_first"), (2, "0002_second")]
    assert found[0].sql == FIRST


def test_a_new_migration_file_upgrades_an_existing_database(tmp_path: Path, db_path: Path) -> None:
    old = db.discover_migrations(write_migrations(tmp_path / "old", {"0001_first.sql": FIRST}))
    new = db.discover_migrations(
        write_migrations(tmp_path / "new", {"0001_first.sql": FIRST, "0002_second.sql": SECOND})
    )
    opened, applied = db.open_database(db_path, migrations=old)
    assert applied == (1,)
    opened.execute("INSERT INTO one (label) VALUES ('kept')")
    opened.close()

    opened, applied = db.open_database(db_path, migrations=new)

    with closing(opened):
        assert applied == (2,)
        assert db.schema_version(opened) == 2
        assert opened.execute("SELECT label, extra FROM one").fetchall() == [("kept", None)]
    assert tables(db_path) == {"one", "two"}


def test_a_failing_migration_rolls_back_whole(tmp_path: Path, db_path: Path) -> None:
    broken = "CREATE TABLE two (id INTEGER PRIMARY KEY) STRICT;\nINSERT INTO nowhere VALUES (1);"
    migrations = db.discover_migrations(
        write_migrations(tmp_path / "m", {"0001_first.sql": FIRST, "0002_broken.sql": broken})
    )

    with pytest.raises(db.MigrationError) as caught:
        db.open_database(db_path, migrations=migrations)

    assert "0002_broken" in caught.value.message
    assert "nowhere" in caught.value.message
    assert "rolled back" in caught.value.message
    assert caught.value.hint is not None
    assert version(db_path) == 1
    assert tables(db_path) == {"one"}


def test_a_migration_that_ends_its_own_transaction_is_reported(
    tmp_path: Path, db_path: Path
) -> None:
    commits = "CREATE TABLE one (id INTEGER PRIMARY KEY) STRICT;\nCOMMIT;"
    migrations = db.discover_migrations(
        write_migrations(tmp_path / "m", {"0001_commits.sql": commits})
    )

    with pytest.raises(db.MigrationError) as caught:
        db.open_database(db_path, migrations=migrations)

    assert "0001_commits" in caught.value.message
    assert "COMMIT" in caught.value.message
    assert version(db_path) == 0


def test_applying_a_migration_another_process_already_applied_does_nothing(
    connection: sqlite3.Connection, db_path: Path
) -> None:
    before = schema(db_path)

    applied = db.apply_migration(connection, db.discover_migrations()[0], db_path)

    assert applied is False
    assert not connection.in_transaction
    assert schema(db_path) == before


PARENT_AND_CHILD = (
    "CREATE TABLE parent (id INTEGER PRIMARY KEY) STRICT;\n"
    "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent (id)) STRICT;"
)


def test_a_migration_may_rebuild_a_table_that_other_rows_point_at(
    tmp_path: Path, db_path: Path
) -> None:
    """SQLite cannot drop a constraint in place: the table is made again and its rows copied."""
    rebuild = (
        "CREATE TABLE parent_new (id INTEGER PRIMARY KEY, note TEXT) STRICT;\n"
        "INSERT INTO parent_new (id) SELECT id FROM parent;\n"
        "DROP TABLE parent;\n"
        "ALTER TABLE parent_new RENAME TO parent;"
    )
    old = db.discover_migrations(
        write_migrations(tmp_path / "old", {"0001_a.sql": PARENT_AND_CHILD})
    )
    new = db.discover_migrations(
        write_migrations(tmp_path / "new", {"0001_a.sql": PARENT_AND_CHILD, "0002_b.sql": rebuild})
    )
    opened, _ = db.open_database(db_path, migrations=old)
    opened.execute("INSERT INTO parent (id) VALUES (7)")
    opened.execute("INSERT INTO child (id, parent_id) VALUES (1, 7)")
    opened.close()

    opened, applied = db.open_database(db_path, migrations=new)

    with closing(opened):
        assert applied == (2,)
        assert opened.execute("SELECT id, note FROM parent").fetchall() == [(7, None)]
        assert opened.execute("SELECT id, parent_id FROM child").fetchall() == [(1, 7)]
        # Foreign keys are enforced again once the migration is in.
        assert opened.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            opened.execute("DELETE FROM parent")


def test_a_migration_that_leaves_a_row_pointing_at_nothing_is_rolled_back(
    tmp_path: Path, db_path: Path
) -> None:
    old = db.discover_migrations(
        write_migrations(tmp_path / "old", {"0001_a.sql": PARENT_AND_CHILD})
    )
    new = db.discover_migrations(
        write_migrations(
            tmp_path / "new",
            {"0001_a.sql": PARENT_AND_CHILD, "0002_loses.sql": "DELETE FROM parent;"},
        )
    )
    opened, _ = db.open_database(db_path, migrations=old)
    opened.execute("INSERT INTO parent (id) VALUES (7)")
    opened.execute("INSERT INTO child (id, parent_id) VALUES (1, 7)")
    opened.close()

    with pytest.raises(db.MigrationError) as caught:
        db.open_database(db_path, migrations=new)

    assert "0002_loses" in caught.value.message
    assert "child" in caught.value.message
    assert "rolled back" in caught.value.message
    assert version(db_path) == 1
    with raw(db_path) as connection:
        assert connection.execute("SELECT id FROM parent").fetchall() == [(7,)]


def test_a_migration_that_runs_out_of_disk_is_reported_as_a_full_disk(
    tmp_path: Path, db_path: Path
) -> None:
    """A migration that makes a table again needs room. That is no fault in the file."""
    grows = "INSERT INTO one (label) SELECT hex(randomblob(2000)) FROM one;"
    old = db.discover_migrations(write_migrations(tmp_path / "old", {"0001_first.sql": FIRST}))
    new = db.discover_migrations(
        write_migrations(tmp_path / "new", {"0001_first.sql": FIRST, "0002_grows.sql": grows})
    )
    opened, _ = db.open_database(db_path, migrations=old)
    with closing(opened):
        opened.executemany("INSERT INTO one (label) VALUES (?)", [("kept",)] * 200)
        pages = opened.execute("PRAGMA page_count").fetchone()[0]
        opened.execute(f"PRAGMA max_page_count = {pages}")  # SQLite answers as on a full disk

        with pytest.raises(db.CatalogueFullError) as caught:
            db.migrate(opened, db_path, new)

        assert str(db_path) in caught.value.message
        assert isinstance(caught.value.__cause__, sqlite3.OperationalError)
        assert not opened.in_transaction
        assert opened.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert version(db_path) == 1
    with raw(db_path) as connection:
        assert connection.execute("SELECT count(*) FROM one").fetchone()[0] == 200


def test_only_a_full_disk_and_a_read_only_database_count_as_storage_errors(db_path: Path) -> None:
    with raw(db_path) as connection, pytest.raises(sqlite3.OperationalError) as fault:
        connection.execute("SELECT * FROM nowhere")

    assert db.storage_error(db_path, fault.value) is None
    assert db.storage_error(db_path, sqlite3.OperationalError("raised without a code")) is None


def rows(connection: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    """Every row of every catalogue table, with its column names."""
    names = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        )
    ]
    found: dict[str, list[tuple[object, ...]]] = {}
    for name in names:
        cursor = connection.execute(f"SELECT * FROM {name} ORDER BY rowid")
        columns = tuple(column[0] for column in cursor.description)
        found[name] = [columns, *cursor.fetchall()]
    return found


def assert_rows_carried(
    before: dict[str, list[tuple[object, ...]]], after: dict[str, list[tuple[object, ...]]]
) -> None:
    """Every table and row from before is there after, value for value.

    A later migration may add tables, and columns at the end of a table. A
    column it adds is null in every row that was carried across, but for
    ``shots.viewed``, which is 1 for a kept shot and 0 for any other (0016).
    """
    assert set(before) <= set(after)
    for table, (columns, *rows_before) in before.items():
        columns_after, *rows_after = after[table]
        width = len(columns)
        assert columns_after[:width] == columns, table
        assert len(rows_after) == len(rows_before), table
        assert [row[:width] for row in rows_after] == rows_before, table
        for row in rows_after:
            added = dict(zip(columns_after[width:], row[width:], strict=True))
            if table == "shots" and "viewed" in added:
                assert added.pop("viewed") == int(row[columns.index("decision")] == "keep")
            assert set(added.values()) <= {None}, table


def test_migration_0003_keeps_every_row_and_lets_only_sidecars_share_a_checksum(
    db_path: Path,
) -> None:
    """A catalogue made before 0003, holding rows that other rows point at, is upgraded."""
    shipped = db.discover_migrations()
    opened, applied = db.open_database(db_path, migrations=shipped[:2])
    assert applied == (1, 2)
    roll = insert_roll(opened)
    shot = insert_shot(opened, roll)
    photo = insert_file(opened, roll, shot, "DCIM/a.jpg", "a" * 64)
    xmp = insert_file(opened, roll, shot, "DCIM/a.xmp", "b" * 64, kind=FileKind.SIDECAR.value)
    opened.execute(
        "UPDATE files SET capture_time = '2026-12-11T10:00:00', utc_offset_minutes = 60, "
        "make = 'M', model = 'X', width = 96, height = 64, duration_seconds = 2.5, "
        "codec = 'avc1', content_identifier = 'ID', extra = '{\"lens\": \"23mm\"}' WHERE id = ?",
        (photo,),
    )
    opened.execute(
        "INSERT INTO events (at, actor, action, roll_id, shot_id, file_id, old, new) "
        "VALUES ('now', 'promote', 'stage_changed', ?, ?, ?, 'inbox', 'promoted')",
        (roll, shot, xmp),
    )
    group = opened.execute(
        "INSERT INTO analysis_groups (roll_id, position, kind) VALUES (?, 0, 'single')", (roll,)
    ).lastrowid
    opened.execute(
        "INSERT INTO analysis_shots (shot_id, roll_id, group_id, position, source_file_id, "
        "suggestion, analysed_at) VALUES (?, ?, ?, 0, ?, 'none', 'now')",
        (shot, roll, group, photo),
    )
    before = rows(opened)
    opened.close()
    assert len(before["files"]) == 3  # the column names and two rows

    opened, applied = db.open_database(db_path)

    with closing(opened):
        assert applied == tuple(range(3, LATEST + 1))
        assert_rows_carried(before, rows(opened))
        assert opened.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        other = insert_shot(opened, roll, "b")
        # A second sidecar with the same bytes is a row of its own now.
        insert_file(opened, roll, other, "DCIM/b.xmp", "b" * 64, kind=FileKind.SIDECAR.value)
        # Every other kind of file is still catalogued once.
        with pytest.raises(sqlite3.IntegrityError, match=r"files\.sha256"):
            insert_file(opened, roll, other, "DCIM/b.jpg", "a" * 64)
        # A file row still cannot be deleted: since 0004 a trigger says so before the
        # rows that point at the file get to.
        with pytest.raises(sqlite3.IntegrityError, match="removed only when its roll is retired"):
            opened.execute("DELETE FROM files WHERE id = ?", (xmp,))
        with pytest.raises(sqlite3.IntegrityError, match="removed only when its roll is retired"):
            opened.execute("DELETE FROM files WHERE id = ?", (photo,))


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"0001_a.sql": FIRST, "0003_c.sql": SECOND}, "0001, 0003"),
        ({"0001_a.sql": FIRST, "0001_b.sql": SECOND}, "0001, 0001"),
        ({"0002_b.sql": SECOND}, "0002"),
        ({"0001_a.sql": FIRST, "2_b.sql": SECOND}, "2_b.sql"),
        ({"0001_a.sql": FIRST, "0002-b.sql": SECOND}, "0002-b.sql"),
    ],
)
def test_misnumbered_or_misnamed_migration_files_are_refused(
    tmp_path: Path, files: dict[str, str], expected: str
) -> None:
    folder = write_migrations(tmp_path / "m", files)

    with pytest.raises(db.MigrationError) as caught:
        db.discover_migrations(folder)

    assert expected in caught.value.message
    assert caught.value.hint is not None


def test_no_migrations_at_all_is_refused(tmp_path: Path) -> None:
    folder = write_migrations(tmp_path / "m", {})
    with pytest.raises(db.MigrationError):
        db.discover_migrations(folder)


# --- what the schema itself enforces -------------------------------------------------------


def insert_roll(connection: sqlite3.Connection, name: str = "roll", state: str = "ingested") -> int:
    cursor = connection.execute(
        "INSERT INTO rolls (name, source, state, created_at) VALUES (?, 'test', ?, 'now')",
        (name, state),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def insert_shot(
    connection: sqlite3.Connection, roll_id: int, key: str = "a", decision: str = "undecided"
) -> int:
    cursor = connection.execute(
        "INSERT INTO shots (roll_id, key, shape, decision) VALUES (?, ?, 'rendered', ?)",
        (roll_id, key, decision),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


#: A time in the shape the store writes: UTC with microseconds.
MOMENT = "2025-12-01T10:00:00.000000+00:00"

#: What a row at each retention stage must also say (migration 0004's CHECKs).
STAGE_FACTS: dict[str, dict[str, str]] = {
    "archived": {"library_path": "2025/12/01/a.jpg", "archived_at": MOMENT},
    "set_aside": {"set_aside_at": MOMENT},
    "deleted": {"set_aside_at": MOMENT, "deleted_at": MOMENT},
}


def insert_file(
    connection: sqlite3.Connection,
    roll_id: int,
    shot_id: int,
    rel_path: str = "a.jpg",
    sha256: str = "a" * 64,
    stage: str = "inbox",
    kind: str = "rendered",
    facts: dict[str, str | None] | None = None,
) -> int:
    """Insert a file row. A retention stage gets the facts it needs unless ``facts`` says."""
    columns: dict[str, object] = {
        "roll_id": roll_id,
        "shot_id": shot_id,
        "rel_path": rel_path,
        "size": 1,
        "sha256": sha256,
        "kind": kind,
        "format": "jpeg",
        "stage": stage,
        **(STAGE_FACTS.get(stage, {}) if facts is None else facts),
    }
    cursor = connection.execute(
        f"INSERT INTO files ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        tuple(columns.values()),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def test_the_schema_refuses_a_second_file_with_the_same_checksum(
    connection: sqlite3.Connection,
) -> None:
    first_roll = insert_roll(connection, "first")
    second_roll = insert_roll(connection, "second")
    insert_file(connection, first_roll, insert_shot(connection, first_roll))
    shot = insert_shot(connection, second_roll)

    with pytest.raises(sqlite3.IntegrityError, match=r"files\.sha256"):
        insert_file(connection, second_roll, shot, rel_path="other.jpg")


@pytest.mark.parametrize("kind", sorted(set(FileKind) - {FileKind.SIDECAR}))
def test_the_schema_catalogues_every_kind_of_file_once_except_a_sidecar(
    kind: FileKind, connection: sqlite3.Connection
) -> None:
    """The index names the sidecar kind in SQL: this fails when the enum and it drift apart."""
    roll = insert_roll(connection)
    shot = insert_shot(connection, roll)
    for number in range(2):
        insert_file(connection, roll, shot, f"{number}.xmp", "c" * 64, kind=FileKind.SIDECAR.value)
    insert_file(connection, roll, shot, "first", "c" * 64, kind=kind.value)

    with pytest.raises(sqlite3.IntegrityError, match=r"files\.sha256"):
        insert_file(connection, roll, shot, "second", "c" * 64, kind=kind.value)


def test_the_schema_refuses_repeated_names_keys_and_paths(connection: sqlite3.Connection) -> None:
    roll = insert_roll(connection)
    shot = insert_shot(connection, roll)
    insert_file(connection, roll, shot)

    with pytest.raises(sqlite3.IntegrityError, match=r"rolls\.name"):
        insert_roll(connection)
    with pytest.raises(sqlite3.IntegrityError, match=r"shots\.roll_id, shots\.key"):
        insert_shot(connection, roll)
    with pytest.raises(sqlite3.IntegrityError, match=r"files\.roll_id, files\.rel_path"):
        insert_file(connection, roll, shot, sha256="b" * 64)


def test_the_schema_refuses_rows_that_point_at_nothing(connection: sqlite3.Connection) -> None:
    roll = insert_roll(connection)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        insert_shot(connection, roll + 1)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        insert_file(connection, roll, 999)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        connection.execute(
            "INSERT INTO events (at, actor, action, roll_id) VALUES ('now', 'test', 'x', 999)"
        )


def test_the_schema_accepts_every_stage_decision_and_roll_state(
    connection: sqlite3.Connection,
) -> None:
    """A new enum member needs a migration: this test fails until one widens the CHECK."""
    for number, state in enumerate(RollState):
        insert_roll(connection, f"roll-{number}", state.value)
    roll = insert_roll(connection)
    for number, decision in enumerate(Decision):
        insert_shot(connection, roll, f"shot-{number}", decision.value)
    shot = insert_shot(connection, roll)
    for number, stage in enumerate(Stage):
        insert_file(connection, roll, shot, f"{number}.jpg", f"{number:064d}", stage.value)


def test_the_schema_refuses_an_unknown_stage_decision_or_roll_state(
    connection: sqlite3.Connection,
) -> None:
    roll = insert_roll(connection)
    shot = insert_shot(connection, roll)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert_roll(connection, "other", "lost")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert_shot(connection, roll, "b", "maybe")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert_file(connection, roll, shot, stage="lost")


def test_events_cannot_be_updated_or_deleted(connection: sqlite3.Connection) -> None:
    connection.execute("INSERT INTO events (at, actor, action) VALUES ('now', 'test', 'noted')")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("UPDATE events SET actor = 'someone else'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events")

    assert connection.execute("SELECT actor, action FROM events").fetchall() == [("test", "noted")]
