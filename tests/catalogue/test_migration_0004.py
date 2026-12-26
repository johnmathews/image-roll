"""Migration 0004 (retention): what it carries across, how it survives a stopped run,
and what the schema itself enforces afterwards."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.models import FileFate, RollState, Stage
from image_roll.catalogue.store import Catalogue
from tests.catalogue.test_db import (
    MOMENT,
    assert_rows_carried,
    insert_file,
    insert_roll,
    insert_shot,
    raw,
    rows,
    schema,
    tables,
    version,
)

SHIPPED = db.discover_migrations()
RETENTION = next(migration for migration in SHIPPED if migration.version == 4)
#: The migrations up to this one: the tests of 0004 stop there, whatever comes later.
UP_TO_4 = SHIPPED[:4]

TRIGGERS = {
    "events_no_update",
    "events_no_delete",
    "files_no_delete",
    "rolls_no_delete",
    "rolls_not_retired",
    "retired_rolls_only_finished",
    "retired_rolls_only_under_review",
    "retired_rolls_no_update",
    "retired_rolls_no_delete",
    "retired_files_match",
    "retired_files_no_update",
    "retired_files_no_delete",
}
INDEXES = {
    "files_shot",
    "files_sha256",
    "files_content_once",
    "retired_files_sha256",
    "events_roll",
    "events_shot",
    "events_file",
    "analysis_shots_roll",
}


def statements(sql: str) -> list[str]:
    """The statements of a migration file, each with the comments above it."""
    found: list[str] = []
    current = ""
    for line in sql.splitlines(keepends=True):
        current += line
        if sqlite3.complete_statement(current):
            found.append(current)
            current = ""
    assert not current.strip()
    return found


STATEMENTS = statements(RETENTION.sql)


def at(second: int) -> str:
    """A time in the store's shape, ``second`` seconds into a fixed day."""
    return f"2025-12-01T10:{second // 60:02d}:{second % 60:02d}.{second:06d}+00:00"


def names(connection: sqlite3.Connection, kind: str) -> set[str]:
    found = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = ? AND name NOT LIKE 'sqlite_%'", (kind,)
    )
    return {row[0] for row in found}


def counts(connection: sqlite3.Connection, wanted: set[str]) -> dict[str, int]:
    return {
        table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in sorted(wanted)
    }


def fill_schema_3(connection: sqlite3.Connection, *, padding: int = 0) -> None:
    """Rows shaped like a real catalogue at schema 3.

    A roll at every state that schema had, files at every stage and of every
    kind, shots with every decision, events of every kind the pipeline writes
    (one of them names no roll), analysis results, and two sidecars that share
    their bytes. ``padding`` adds that many plain files, to make the file big.
    """
    clock = iter(range(1, 100_000))

    def event(
        action: str,
        actor: str,
        roll: int | None = None,
        shot: int | None = None,
        file: int | None = None,
        old: str | None = None,
        new: str | None = None,
        detail: dict[str, object] | None = None,
    ) -> None:
        connection.execute(
            "INSERT INTO events (at, actor, action, roll_id, shot_id, file_id, old, new, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (at(next(clock)), actor, action, roll, shot, file, old, new, json.dumps(detail or {})),
        )

    def roll(name: str, state: str) -> int:
        roll_id = connection.execute(
            "INSERT INTO rolls (name, source, state, created_at) VALUES (?, 'ec-1', ?, ?)",
            (name, state, at(next(clock))),
        ).lastrowid
        assert roll_id is not None
        event("roll_created", "ingest", roll_id, detail={"source": "ec-1", "shots": 3, "files": 5})
        return roll_id

    def shot(roll_id: int, key: str, decision: str, shape: str = "rendered") -> int:
        shot_id = connection.execute(
            "INSERT INTO shots (roll_id, key, shape, decision, capture_time, make, model) "
            "VALUES (?, ?, ?, ?, '2026-11-30T23:59:59.000000', 'Maker', 'EC-1')",
            (roll_id, key, shape, decision),
        ).lastrowid
        assert shot_id is not None
        return shot_id

    serial = iter(range(1, 100_000))

    def file(
        roll_id: int,
        shot_id: int,
        path: str,
        stage: str,
        kind: str = "rendered",
        format: str = "jpeg",
        sha256: str | None = None,
    ) -> int:
        number = next(serial)
        file_id = connection.execute(
            "INSERT INTO files (roll_id, shot_id, rel_path, size, sha256, kind, format, stage, "
            "capture_time, utc_offset_minutes, make, model, width, height, duration_seconds, "
            "codec, content_identifier, extra) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
            "'2026-11-30T23:59:59.000000', 60, 'Maker', 'EC-1', 6000, 4000, ?, ?, ?, ?)",
            (
                roll_id,
                shot_id,
                path,
                1000 + number,
                sha256 or f"{number:064x}",
                kind,
                format,
                stage,
                2.5 if kind == "video" else None,
                "hvc1" if kind == "video" else None,
                f"ID-{number}" if format in ("heic", "mov") else None,
                json.dumps({"lens": "23mm", "iso": 200 + number}),
            ),
        ).lastrowid
        assert file_id is not None
        return file_id

    def move(roll_id: int, shot_id: int, file_id: int, route: tuple[str, ...]) -> None:
        for old, new in zip(("inbox", *route), route, strict=False):
            event("stage_changed", "promote", roll_id, shot_id, file_id, old, new)

    def decide(roll_id: int, shot_id: int, decision: str) -> None:
        event("decision_changed", "web", roll_id, shot_id, None, "undecided", decision)
        event(
            "decision_action",
            "web",
            roll_id,
            detail={"changes": [{"shot_id": shot_id, "old": "undecided", "new": decision}]},
        )

    # Under review, never analysed. The two sidecars hold the same bytes.
    ingested = roll("2025-12-01_ec-1_01", "ingested")
    pair = shot(ingested, "DCIM/A0001", "undecided", "raw+rendered")
    file(ingested, pair, "DCIM/A0001.RAF", "inbox", "raw", "raf")
    file(ingested, pair, "DCIM/A0001.JPG", "inbox")
    file(ingested, pair, "DCIM/A0001.xmp", "inbox", "sidecar", "xmp", "5" * 64)
    other = shot(ingested, "DCIM/A0002", "undecided", "other")
    file(ingested, other, "DCIM/A0002.bin", "inbox", "other", "bin")
    file(ingested, other, "DCIM/A0002.xmp", "inbox", "sidecar", "xmp", "5" * 64)

    # Analysed, with decisions of every kind and analysis results.
    analysed = roll("2025-12-01_ec-1_02", "analysed")
    event("roll_state_changed", "analysis", analysed, old="ingested", new="analysed")
    event("roll_analysed", "analysis", analysed, detail={"shots": 3, "groups": 2})
    kept = shot(analysed, "DCIM/B0001", "keep")
    kept_file = file(analysed, kept, "DCIM/B0001.JPG", "inbox")
    dropped = shot(analysed, "DCIM/B0002", "reject")
    dropped_file = file(analysed, dropped, "DCIM/B0002.HEIC", "inbox", "rendered", "heic")
    live = shot(analysed, "DCIM/B0003", "undecided", "live_photo")
    file(analysed, live, "DCIM/B0003.HEIC", "inbox", "rendered", "heic")
    file(analysed, live, "DCIM/B0003.MOV", "inbox", "video", "mov")
    decide(analysed, kept, "keep")
    decide(analysed, dropped, "reject")
    group = connection.execute(
        "INSERT INTO analysis_groups (roll_id, position, kind) VALUES (?, 0, 'similar')",
        (analysed,),
    ).lastrowid
    for position, (shot_id, file_id) in enumerate(((kept, kept_file), (dropped, dropped_file))):
        connection.execute(
            "INSERT INTO analysis_shots (shot_id, roll_id, group_id, position, source_file_id, "
            "dhash, proxy_digest, rank, score, suggestion, analysed_at) "
            "VALUES (?, ?, ?, ?, ?, '00ff00ff00ff00ff', ?, ?, ?, ?, ?)",
            (
                shot_id,
                analysed,
                group,
                position,
                file_id,
                "d" * 64,
                position + 1,
                90.0 - 40 * position,
                "pick" if position == 0 else "reject",
                at(next(clock)),
            ),
        )
        connection.execute(
            "INSERT INTO analysis_signals (shot_id, name, value, score, reasons) "
            "VALUES (?, 'sharpness', 0.4, 0.8, '[\"Soft\"]')",
            (shot_id,),
        )

    # Approved, stopped part-way through promote and upload: a file at every stage.
    approved = roll("2025-12-01_ec-1_03", "approved")
    event("roll_state_changed", "promote", approved, old="ingested", new="approved")
    event("approved", "promote", approved, detail={"keep_all": False, "reject_all": False})
    routes: dict[str, tuple[str, ...]] = {
        "inbox": (),
        "rejected": ("rejected",),
        "promoted": ("promoted",),
        "uploaded": ("promoted", "uploaded"),
    }
    for number, (stage, route) in enumerate(routes.items()):
        decision = "reject" if stage == "rejected" else "keep"
        each = shot(approved, f"DCIM/C000{number}", decision)
        decide(approved, each, decision)
        move(approved, each, file(approved, each, f"DCIM/C000{number}.JPG", stage), route)

    # Uploaded: Immich holds the keepers, and the reject is still in the inbox.
    uploaded = roll("2025-12-01_ec-1_04", "uploaded")
    event("roll_state_changed", "promote", uploaded, old="ingested", new="approved")
    clip = shot(uploaded, "DCIM/D0001", "keep", "video")
    move(
        uploaded,
        clip,
        file(uploaded, clip, "DCIM/D0001.MOV", "uploaded", "video", "mov"),
        routes["uploaded"],
    )
    reject = shot(uploaded, "DCIM/D0002", "reject")
    move(uploaded, reject, file(uploaded, reject, "DCIM/D0002.JPG", "rejected"), ("rejected",))
    event("upload_succeeded", "upload", uploaded, detail={"files": 1})
    event("roll_state_changed", "upload", uploaded, old="approved", new="uploaded")

    # Every shot rejected and confirmed, as promote records it at schema 3.
    nothing = roll("2025-12-01_ec-1_05", "uploaded")
    event("roll_state_changed", "promote", nothing, old="analysed", new="approved")
    only = shot(nothing, "DCIM/E0001", "reject")
    move(nothing, only, file(nothing, only, "DCIM/E0001.JPG", "rejected"), ("rejected",))
    event("nothing_to_upload", "promote", nothing, detail={"shots_rejected": 1, "reject_all": True})
    event("roll_state_changed", "promote", nothing, old="approved", new="uploaded")

    # A fact about no roll at all.
    event("duplicate_skipped", "ingest", detail={"files": 4})

    if padding:
        bulk = shot(ingested, "DCIM/PAD", "undecided", "other")
        for number in range(padding):
            file(ingested, bulk, f"PAD/{number:05d}.bin", "inbox", "other", "bin")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "catalogue.db"


@pytest.fixture
def schema_3(db_path: Path) -> dict[str, list[tuple[object, ...]]]:
    """A catalogue at schema 3 with real-shaped rows, closed. Returns its rows."""
    opened, applied = db.open_database(db_path, migrations=SHIPPED[:3])
    assert applied == (1, 2, 3)
    with closing(opened):
        fill_schema_3(opened)
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        return rows(opened)


@pytest.fixture
def connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """A fresh catalogue at the latest schema, as the store gets it."""
    opened, _ = db.open_database(db_path)
    with closing(opened):
        yield opened


# --- what the migration carries across -----------------------------------------------------


def test_the_filled_schema_3_catalogue_is_real_shaped(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """The rows the migration tests rest on cover what a schema-3 catalogue could hold."""
    with raw(db_path) as connection:
        assert version(db_path) == 3
        states = {row[0] for row in connection.execute("SELECT state FROM rolls")}
        stages = {row[0] for row in connection.execute("SELECT stage FROM files")}
        decisions = {row[0] for row in connection.execute("SELECT decision FROM shots")}
        kinds = {row[0] for row in connection.execute("SELECT kind FROM files")}
        actions = {row[0] for row in connection.execute("SELECT action FROM events")}
        loose = connection.execute("SELECT count(*) FROM events WHERE roll_id IS NULL").fetchone()
        shared = connection.execute(
            "SELECT count(*) FROM files WHERE sha256 = ?", ("5" * 64,)
        ).fetchone()
    assert states == {"ingested", "analysed", "approved", "uploaded"}
    assert stages == {"inbox", "rejected", "promoted", "uploaded"}
    assert decisions == {"undecided", "keep", "reject"}
    assert kinds == {"raw", "rendered", "video", "sidecar", "other"}
    assert actions == {
        "roll_created",
        "roll_state_changed",
        "roll_analysed",
        "decision_changed",
        "decision_action",
        "stage_changed",
        "approved",
        "upload_succeeded",
        "nothing_to_upload",
        "duplicate_skipped",
    }
    assert loose == (1,)
    assert shared == (2,)
    assert all(len(table) > 1 for table in schema_3.values())  # no table is empty


def test_migration_0004_keeps_every_row_of_every_table(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with raw(db_path) as connection:
        counted = counts(connection, set(schema_3))

    opened, applied = db.open_database(db_path, migrations=UP_TO_4)

    with closing(opened):
        assert applied == (4,)
        assert db.schema_version(opened) == 4
        assert_rows_carried(schema_3, rows(opened))
        assert counts(opened, set(schema_3)) == counted
        assert counts(opened, {"retired_rolls", "retired_files"}) == {
            "retired_files": 0,
            "retired_rolls": 0,
        }
        assert opened.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert names(opened, "trigger") == TRIGGERS
        assert names(opened, "index") == INDEXES
        assert "rolls_new" not in names(opened, "table")
        assert "files_new" not in names(opened, "table")
        # The next roll id is above every id the catalogue ever gave out.
        assert opened.execute(
            "SELECT seq FROM sqlite_sequence WHERE name = 'rolls'"
        ).fetchone() == (len(schema_3["rolls"]) - 1,)


def test_a_migrated_catalogue_is_the_same_schema_as_a_new_one(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path
) -> None:
    db.open_database(db_path)[0].close()
    db.open_database(tmp_path / "new.db")[0].close()

    assert schema(db_path) == schema(tmp_path / "new.db")


def test_the_store_reads_a_migrated_catalogue(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    with Catalogue.open(db_path) as catalogue:
        # 0004 and every migration after it.
        assert catalogue.migrations_applied == tuple(m.version for m in SHIPPED[3:])
        rolls = {roll.name[-2:]: roll for roll in catalogue.list_rolls()}
        assert [rolls[number].state for number in ("01", "02", "03", "04", "05")] == [
            RollState.INGESTED,
            RollState.ANALYSED,
            RollState.APPROVED,
            RollState.UPLOADED,
            RollState.UPLOADED,
        ]
        files = catalogue.list_files()
        assert len(files) == len(schema_3["files"]) - 1
        assert {record.stage for record in files} == {
            Stage.INBOX,
            Stage.REJECTED,
            Stage.PROMOTED,
            Stage.UPLOADED,
        }
        for record in files:
            assert record.library_path is None
            assert record.archived_at is record.set_aside_at is record.deleted_at is None
        assert len(catalogue.events()) == len(schema_3["events"]) - 1
        assert catalogue.list_analysis_groups(rolls["02"].id)[0].shots[0].score == 90.0
        # The roll that had nothing to upload closes like any other finished roll.
        assert catalogue.close_roll(rolls["05"].id, actor="close").state is RollState.CLOSED


def test_the_append_only_triggers_work_after_0004_as_before(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    opened, _ = db.open_database(db_path)
    with closing(opened):
        before = rows(opened)["events"]

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            opened.execute("UPDATE events SET actor = 'someone else'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            opened.execute("DELETE FROM events")
        for row in opened.execute("SELECT id FROM events").fetchall():
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                opened.execute("DELETE FROM events WHERE id = ?", row)
        # Inside a transaction somebody else opened, too.
        opened.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            opened.execute("DELETE FROM events WHERE roll_id = 1")
        opened.execute("COMMIT")

        assert rows(opened)["events"] == before
    # And from a plain connection that never saw the store's settings.
    with raw(db_path) as plain:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            plain.execute("DELETE FROM events")
        assert plain.execute("SELECT count(*) FROM events").fetchone() == (len(before) - 1,)


# --- a run that stops part-way --------------------------------------------------------------


@pytest.mark.parametrize("done", range(len(STATEMENTS) + 1))
def test_migration_0004_finishes_or_changes_nothing_from_any_partial_state(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path, tmp_path: Path, done: int
) -> None:
    """The first ``done`` statements were run by hand, each committed on its own.

    db.py never leaves this: it runs the file in one transaction. Somebody with a
    database tool can. From every such state the next open either finishes the
    migration with every row in place, or refuses and changes nothing.
    """
    clean = tmp_path / "clean.db"
    shutil.copy(db_path, clean)
    db.open_database(clean, migrations=UP_TO_4)[0].close()
    with raw(db_path) as by_hand:
        for statement in STATEMENTS[:done]:
            by_hand.execute(statement)
        dirty = rows(by_hand)
    assert version(db_path) == 3

    if {"rolls", "files"} <= tables(db_path):
        opened, applied = db.open_database(db_path, migrations=UP_TO_4)
        with closing(opened):
            assert applied == (4,)
            assert_rows_carried(schema_3, rows(opened))
            assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert schema(db_path) == schema(clean)
        return

    # The run stopped between dropping a table and renaming its copy: the copy holds
    # the only rows, and the migration must not touch it.
    with pytest.raises(db.MigrationError) as caught:
        db.open_database(db_path, migrations=UP_TO_4)
    assert "rolled back" in caught.value.message
    assert "no such table" in caught.value.message
    assert caught.value.hint is not None
    assert version(db_path) == 3
    with raw(db_path) as after:
        assert rows(after) == dirty
    missing = ({"rolls", "files"} - tables(db_path)).pop()
    assert_rows_carried({missing: schema_3[missing]}, {missing: dirty[f"{missing}_new"]})


def test_exactly_two_partial_states_are_refused() -> None:
    """The states the test above expects a refusal from: one per table made again."""
    dropped = [
        index for index, statement in enumerate(STATEMENTS) if "DROP TABLE" in statement.upper()
    ]
    refused = [
        index
        for index, statement in enumerate(STATEMENTS)
        if statement.strip().splitlines()[-1].upper() in ("DROP TABLE ROLLS;", "DROP TABLE FILES;")
    ]
    assert len(refused) == 2
    assert set(refused) < set(dropped)
    for index in refused:
        assert "RENAME TO" in STATEMENTS[index + 1].upper()


def test_migration_0004_drops_a_stray_table_only_while_the_real_one_is_there(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """Leftovers that are not this migration's own shape do not stop it or leak into it."""
    with raw(db_path) as by_hand:
        by_hand.execute("CREATE TABLE rolls_new (junk TEXT)")
        by_hand.execute("INSERT INTO rolls_new VALUES ('left behind')")
        by_hand.execute("CREATE TABLE files_new (id INTEGER PRIMARY KEY, stage TEXT)")
        by_hand.execute("INSERT INTO files_new VALUES (999, 'set_aside')")

    opened, applied = db.open_database(db_path, migrations=UP_TO_4)

    with closing(opened):
        assert applied == (4,)
        assert_rows_carried(schema_3, rows(opened))
        assert not {"rolls_new", "files_new"} & names(opened, "table")
        assert opened.execute("SELECT count(*) FROM files WHERE id = 999").fetchone() == (0,)
        assert opened.execute(
            "SELECT count(*) FROM files WHERE stage = 'set_aside'"
        ).fetchone() == (0,)


KILLED_PART_WAY = """
import json, os, signal, sqlite3, sys

path, statements = sys.argv[1], json.loads(open(sys.argv[2], encoding="utf-8").read())
connection = sqlite3.connect(path, autocommit=True)
connection.execute("PRAGMA cache_size = 10")  # so changed pages reach the file before a commit
connection.execute("PRAGMA foreign_keys = OFF")
connection.execute("BEGIN IMMEDIATE")
for statement in statements:
    connection.execute(statement)
os.kill(os.getpid(), signal.SIGKILL)
"""


def test_a_process_killed_part_way_through_0004_leaves_a_catalogue_the_next_open_finishes(
    db_path: Path, tmp_path: Path
) -> None:
    """The leftovers of a killed run: a half-written file and SQLite's rollback journal."""
    opened, _ = db.open_database(db_path, migrations=SHIPPED[:3])
    with closing(opened):
        opened.execute("BEGIN")
        fill_schema_3(opened, padding=3000)
        opened.execute("COMMIT")
        before = rows(opened)
    untouched = db_path.read_bytes()
    stop = next(i for i, s in enumerate(STATEMENTS) if "files_new RENAME TO files" in s) + 1
    script = tmp_path / "killed.py"
    script.write_text(KILLED_PART_WAY, encoding="utf-8")
    part = tmp_path / "statements.json"
    part.write_text(json.dumps(STATEMENTS[:stop]), encoding="utf-8")

    killed = subprocess.run(
        [sys.executable, "-I", str(script), str(db_path), str(part)],
        capture_output=True,
        timeout=120,
        check=False,
    )

    assert killed.returncode < 0, killed.stderr.decode()  # died by the signal, not an error
    journal = db_path.with_name(db_path.name + "-journal")
    assert journal.exists()
    assert journal.stat().st_size > 0
    assert db_path.read_bytes() != untouched  # the file really was left half-written

    opened, applied = db.open_database(db_path, migrations=UP_TO_4)

    with closing(opened):
        assert applied == (4,)
        assert_rows_carried(before, rows(opened))
        assert opened.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert opened.execute("PRAGMA foreign_key_check").fetchall() == []
        assert names(opened, "trigger") == TRIGGERS
    assert not journal.exists()


def test_a_failure_inside_0004_leaves_the_catalogue_at_schema_3_untouched(
    schema_3: dict[str, list[tuple[object, ...]]], db_path: Path
) -> None:
    """A fault near the end of the file undoes everything before it."""
    faulty = db.Migration(4, RETENTION.name, RETENTION.sql + "\nINSERT INTO nowhere VALUES (1);")
    before = schema(db_path)

    with pytest.raises(db.MigrationError) as caught:
        db.open_database(db_path, migrations=(*SHIPPED[:3], faulty))

    assert "rolled back" in caught.value.message
    assert version(db_path) == 3
    assert schema(db_path) == before
    with raw(db_path) as after:
        assert rows(after) == schema_3
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            after.execute("DELETE FROM events")


# --- what the schema itself enforces after 0004 --------------------------------------------


def test_the_schema_holds_every_trigger_and_index(connection: sqlite3.Connection) -> None:
    """A later migration that makes a table again drops its triggers: this fails until
    that migration creates them again. 0005 adds one of its own, and 0013 two."""
    assert names(connection, "trigger") == TRIGGERS | {
        "files_not_in_immich_kept",
        "finished_photos_no_delete",
        "finished_photos_stay_in_immich",
    }
    assert names(connection, "index") == INDEXES | {"finished_photos_state"}


def test_the_fates_are_the_two_final_stages_and_removed() -> None:
    """``retired_files_match`` compares a file's stage with a retired file's fate as text.
    ``removed`` is no stage: it is the fate of an inbox file whose roll was removed."""
    assert {fate.value for fate in FileFate} == {
        Stage.ARCHIVED.value,
        Stage.DELETED.value,
        "removed",
    }
    assert "removed" not in {stage.value for stage in Stage}


@pytest.mark.parametrize(
    ("stage", "facts"),
    [
        ("archived", {"library_path": None, "archived_at": MOMENT}),
        ("archived", {"library_path": "2025/12/01/a.jpg", "archived_at": None}),
        ("set_aside", {"set_aside_at": None}),
        ("set_aside", {"set_aside_at": MOMENT, "deleted_at": MOMENT}),
        ("deleted", {"set_aside_at": MOMENT, "deleted_at": None}),
        ("deleted", {"set_aside_at": None, "deleted_at": MOMENT}),
        ("inbox", {"set_aside_at": MOMENT}),
        ("rejected", {"deleted_at": MOMENT}),
        ("promoted", {"library_path": "2025/12/01/a.jpg"}),
        ("uploaded", {"library_path": "2025/12/01/a.jpg", "archived_at": MOMENT}),
        ("set_aside", {"set_aside_at": MOMENT, "library_path": "2025/12/01/a.jpg"}),
        ("deleted", {"set_aside_at": MOMENT, "deleted_at": MOMENT, "archived_at": MOMENT}),
    ],
)
def test_the_schema_ties_each_retention_fact_to_its_stage(
    connection: sqlite3.Connection, stage: str, facts: dict[str, str | None]
) -> None:
    roll = insert_roll(connection)
    shot = insert_shot(connection, roll)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert_file(connection, roll, shot, stage=stage, facts=facts)


@pytest.mark.parametrize(
    "text",
    [
        "now",
        "2025-12-01 10:00:00",
        "2025-12-01T10:00:00+00:00",
        "2025-12-01T10:00:00.000000",
        "2025-12-01T10:00:00.000000Z",
        "2025-12-01T11:00:00.000000+01:00",
        "2025-12-01T10:00:00.000+00:00",
        " 2025-12-01T10:00:00.000000+00:00",
    ],
)
def test_the_schema_refuses_a_set_aside_time_in_another_shape(
    connection: sqlite3.Connection, text: str
) -> None:
    """``deletable_files`` compares the column as text, which is time order in one shape only."""
    roll = insert_roll(connection)
    shot = insert_shot(connection, roll)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        insert_file(connection, roll, shot, stage="set_aside", facts={"set_aside_at": text})
    insert_file(connection, roll, shot, stage="set_aside", facts={"set_aside_at": MOMENT})


def finished_roll(connection: sqlite3.Connection, name: str = "done") -> tuple[int, int, int]:
    """A closed roll with one archived and one deleted file, and an event for each.

    Returns the ids of the roll and of the two files.
    """
    roll = insert_roll(connection, name, "closed")
    shot = insert_shot(connection, roll)
    kept = insert_file(
        connection, roll, shot, "kept.jpg", f"{name}-kept".ljust(64, "0"), "archived"
    )
    gone = insert_file(connection, roll, shot, "gone.jpg", f"{name}-gone".ljust(64, "0"), "deleted")
    for file_id in (kept, gone):
        connection.execute(
            "INSERT INTO events (at, actor, action, roll_id, shot_id, file_id) "
            "VALUES (?, 'test', 'stage_changed', ?, ?, ?)",
            (MOMENT, roll, shot, file_id),
        )
    return roll, kept, gone


RETIRE_ROLL = (
    "INSERT INTO retired_rolls (id, name, source, created_at, retired_at, shots, "
    "files_archived, files_deleted, events) VALUES (?, ?, 'test', 'now', 'now', 1, 1, 1, 2)"
)


def retire_files(connection: sqlite3.Connection) -> str:
    """The statement that copies a roll's files. Since 0014 it says what is known of Immich."""
    since_0014 = any(
        row[1] == "immich_recorded"
        for row in connection.execute("PRAGMA table_info(retired_files)")
    )
    into, out = (
        (", immich_recorded, not_in_immich", ", 1, not_in_immich") if since_0014 else ("", "")
    )
    return (
        "INSERT INTO retired_files (retired_roll_id, rel_path, size, sha256, kind, format, fate, "
        f"library_path, set_aside_at, fate_at{into}) "
        "SELECT roll_id, rel_path, size, sha256, kind, format, stage, library_path, set_aside_at, "
        f"coalesce(deleted_at, archived_at){out} FROM files WHERE roll_id = ?"
    )


def retire(connection: sqlite3.Connection, roll: int, name: str = "done") -> None:
    """What ``retire_roll`` does, statement by statement."""
    connection.execute(RETIRE_ROLL, (roll, name))
    connection.execute(retire_files(connection), (roll,))
    for table in ("events", "files", "shots"):
        connection.execute(f"DELETE FROM {table} WHERE roll_id = ?", (roll,))
    connection.execute("DELETE FROM rolls WHERE id = ?", (roll,))


def test_an_event_goes_only_with_its_retired_roll(connection: sqlite3.Connection) -> None:
    roll, _, _ = finished_roll(connection)
    other, _, _ = finished_roll(connection, "other")
    connection.execute("INSERT INTO events (at, actor, action) VALUES ('now', 'test', 'noted')")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))
    connection.execute("BEGIN IMMEDIATE")
    connection.execute(RETIRE_ROLL, (roll, "done"))
    # The record is written: this roll's events may go, and no others.
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id = ?", (other,))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id IS NULL")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("UPDATE events SET actor = 'x' WHERE roll_id = ?", (roll,))
    connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))
    connection.execute("ROLLBACK")

    # Rolled back, the record is gone and so is the exception.
    assert connection.execute("SELECT count(*) FROM events").fetchone() == (5,)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))


def test_after_a_retirement_no_event_can_be_deleted(
    connection: sqlite3.Connection, db_path: Path
) -> None:
    roll, _, _ = finished_roll(connection)
    finished_roll(connection, "other")
    connection.execute("INSERT INTO events (at, actor, action) VALUES ('now', 'test', 'noted')")
    retire(connection, roll)

    assert connection.execute("SELECT count(*) FROM events").fetchone() == (3,)
    with closing(sqlite3.connect(db_path, autocommit=True)) as other:
        for target in (connection, other):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                target.execute("DELETE FROM events")
            for row in target.execute("SELECT id FROM events").fetchall():
                with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                    target.execute("DELETE FROM events WHERE id = ?", row)
            target.execute("BEGIN IMMEDIATE")
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                target.execute("DELETE FROM events")
            target.execute("ROLLBACK")
    assert connection.execute("SELECT count(*) FROM events").fetchone() == (3,)


def test_a_retired_rolls_id_and_name_are_never_used_again(connection: sqlite3.Connection) -> None:
    first, _, _ = finished_roll(connection)
    retire(connection, first)

    assert connection.execute("SELECT count(*) FROM rolls").fetchone() == (0,)
    with pytest.raises(sqlite3.IntegrityError, match="never used again"):
        insert_roll(connection, "done")
    with pytest.raises(sqlite3.IntegrityError, match="never used again"):
        connection.execute(
            "INSERT INTO rolls (id, name, source, state, created_at) "
            "VALUES (?, 'fresh', 'test', 'ingested', 'now')",
            (first,),
        )
    # The table is empty, and the next id is still a new one: an event of the new
    # roll can never match the retired roll's exception.
    second = insert_roll(connection, "fresh")
    assert second > first
    connection.execute(
        "INSERT INTO events (at, actor, action, roll_id) VALUES ('now', 'test', 'noted', ?)",
        (second,),
    )
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events")


@pytest.mark.parametrize("state", sorted(set(RollState) - {RollState.CLOSED}))
def test_only_a_closed_roll_gets_a_retired_record(
    connection: sqlite3.Connection, state: RollState
) -> None:
    roll, _, _ = finished_roll(connection)
    connection.execute("UPDATE rolls SET state = ? WHERE id = ?", (state.value, roll))

    with pytest.raises(sqlite3.IntegrityError, match="retired only when it is closed"):
        connection.execute(RETIRE_ROLL, (roll, "done"))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))


@pytest.mark.parametrize("stage", sorted(set(Stage) - {Stage.ARCHIVED, Stage.DELETED}))
def test_a_roll_with_an_unfinished_file_gets_no_retired_record(
    connection: sqlite3.Connection, stage: Stage
) -> None:
    roll, _, _ = finished_roll(connection)
    shot = insert_shot(connection, roll, "late")
    insert_file(connection, roll, shot, "late.jpg", "e" * 64, stage.value)

    with pytest.raises(sqlite3.IntegrityError, match="every file of it is archived or deleted"):
        connection.execute(RETIRE_ROLL, (roll, "done"))


def test_a_retired_record_needs_the_live_roll_it_names(connection: sqlite3.Connection) -> None:
    roll, _, _ = finished_roll(connection)

    with pytest.raises(sqlite3.IntegrityError, match="retired only when"):
        connection.execute(RETIRE_ROLL, (roll + 50, "done"))
    with pytest.raises(sqlite3.IntegrityError, match="retired only when"):
        connection.execute(RETIRE_ROLL, (roll, "another name"))


@pytest.mark.parametrize(
    "change",
    [
        "rel_path = 'invented.jpg'",
        "size = size + 1",
        "sha256 = 'f'",
        "kind = 'raw'",
        "format = 'heic'",
        "fate = CASE fate WHEN 'archived' THEN 'deleted' ELSE 'archived' END",
        "library_path = CASE fate WHEN 'archived' THEN 'elsewhere.jpg' END",
        "set_aside_at = CASE fate WHEN 'deleted' THEN '2020-01-01T00:00:00.000000+00:00' END",
        "fate_at = '2020-01-01T00:00:00.000000+00:00'",
        "not_in_immich = CASE fate WHEN 'archived' THEN 'invented' END",
        "immich_recorded = NULL",
    ],
)
def test_a_retired_file_is_the_copy_of_a_finished_file_row(
    connection: sqlite3.Connection, change: str
) -> None:
    """No retired file can be invented or say something the live row did not."""
    roll, _, _ = finished_roll(connection)
    connection.execute(RETIRE_ROLL, (roll, "done"))
    connection.execute("CREATE TEMP TABLE draft AS SELECT * FROM retired_files WHERE 0")
    connection.execute(retire_files(connection).replace("retired_files", "draft"), (roll,))
    connection.execute(f"UPDATE draft SET {change}")
    copy = (
        "INSERT INTO retired_files (retired_roll_id, rel_path, size, sha256, kind, format, "
        "fate, library_path, set_aside_at, fate_at, immich_recorded, not_in_immich) "
        "SELECT retired_roll_id, rel_path, size, sha256, kind, format, fate, library_path, "
        "set_aside_at, fate_at, immich_recorded, not_in_immich FROM draft"
    )

    with pytest.raises(sqlite3.IntegrityError, match=r"copy of a file row|CHECK"):
        connection.execute(copy)
    assert connection.execute("SELECT count(*) FROM retired_files").fetchone() == (0,)


def test_a_file_row_and_a_roll_row_go_only_once_their_retired_rows_are_written(
    connection: sqlite3.Connection,
) -> None:
    """No silent loss: nothing leaves the live tables without leaving its record."""
    roll, kept, gone = finished_roll(connection)
    connection.execute("BEGIN IMMEDIATE")
    connection.execute(RETIRE_ROLL, (roll, "done"))
    connection.execute("DELETE FROM events WHERE roll_id = ?", (roll,))
    with pytest.raises(sqlite3.IntegrityError, match="removed only when its roll is retired"):
        connection.execute("DELETE FROM files WHERE id = ?", (kept,))
    connection.execute(retire_files(connection) + " AND id = ?", (roll, kept))
    connection.execute("DELETE FROM files WHERE id = ?", (kept,))
    with pytest.raises(sqlite3.IntegrityError, match="removed only when its roll is retired"):
        connection.execute("DELETE FROM files WHERE id = ?", (gone,))
    connection.execute("ROLLBACK")

    with pytest.raises(sqlite3.IntegrityError, match="removed only when the roll is retired"):
        connection.execute("DELETE FROM rolls WHERE id = ?", (roll,))
    with pytest.raises(sqlite3.IntegrityError, match="removed only when its roll is retired"):
        connection.execute("DELETE FROM files")
    assert connection.execute("SELECT count(*) FROM files").fetchone() == (2,)


def test_the_retired_tables_are_a_lasting_record(connection: sqlite3.Connection) -> None:
    roll, _, _ = finished_roll(connection)
    retire(connection, roll)

    for table, column in (("retired_rolls", "name"), ("retired_files", "sha256")):
        with pytest.raises(sqlite3.IntegrityError, match="lasting record"):
            connection.execute(f"UPDATE {table} SET {column} = 'changed'")
        with pytest.raises(sqlite3.IntegrityError, match="lasting record"):
            connection.execute(f"DELETE FROM {table}")
    assert connection.execute("SELECT name FROM retired_rolls").fetchall() == [("done",)]
    assert connection.execute(
        "SELECT rel_path, fate, library_path FROM retired_files ORDER BY rel_path"
    ).fetchall() == [("gone.jpg", "deleted", None), ("kept.jpg", "archived", "2025/12/01/a.jpg")]
