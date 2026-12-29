"""The catalogue store: what it records, which changes it accepts, and what it logs."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.catalogue import db
from image_roll.catalogue.edit import Edit, version_of
from image_roll.catalogue.models import (
    LEGAL_ROLL_MOVES,
    LEGAL_STAGE_MOVES,
    REJECT_RETENTION,
    RETENTION_STAGES,
    REVIEWABLE_ROLL_STATES,
    STAGE_MOVES_BY_ROLL_STATE,
    Decision,
    FileKind,
    FileMetadata,
    Roll,
    RollState,
    ScannedFile,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import (
    STATE_CHANGE_ACTIONS,
    Catalogue,
    CataloguedCopy,
    DecisionChange,
    DuplicateChecksumError,
    DuplicateRollError,
    Event,
    IllegalRollMoveError,
    IllegalStageMoveError,
    InvalidRollError,
    KeptRaw,
    NoEditPossibleError,
    RollNotReviewableError,
    UnknownRollError,
    UnknownShotError,
)
from image_roll.config import Settings
from image_roll.errors import ImageRollError

TABLES = ("rolls", "shots", "files", "events", "retired_rolls", "retired_files")

#: The moves ``move_shot_files`` makes that take a new file to each stage of an approved
#: roll. ``walk_to`` reaches the retention stages through their own methods.
STAGE_ROUTES: dict[Stage, tuple[Stage, ...]] = {
    Stage.INBOX: (),
    Stage.REJECTED: (Stage.REJECTED,),
    Stage.PROMOTED: (Stage.PROMOTED,),
    Stage.UPLOADED: (Stage.PROMOTED, Stage.UPLOADED),
}
#: The legal moves ``move_shot_files`` makes: every one but those into a retention stage.
SHOT_MOVES = sorted(move for move in LEGAL_STAGE_MOVES if move[1] not in RETENTION_STAGES)
ILLEGAL_STAGE_MOVES = sorted(
    (old, new)
    for old, new in product(Stage, Stage)
    if old is not new and (old, new) not in LEGAL_STAGE_MOVES
)
ILLEGAL_ROLL_MOVES = sorted(
    (old, new)
    for old, new in product(RollState, RollState)
    if old is not new and (old, new) not in LEGAL_ROLL_MOVES
)


def scanned(
    path: str,
    *,
    sha256: str | None = None,
    kind: FileKind = FileKind.RENDERED,
    format: str = "jpeg",
    size: int = 1,
    metadata: FileMetadata | None = None,
) -> ScannedFile:
    return ScannedFile(
        rel_path=PurePosixPath(path),
        size=size,
        sha256=sha256 or hashlib.sha256(path.encode()).hexdigest(),
        kind=kind,
        format=format,
        metadata=metadata or FileMetadata(),
    )


def draft(
    key: str,
    *files: ScannedFile,
    shape: ShotShape = ShotShape.RENDERED,
    capture_time: datetime | None = None,
    make: str | None = None,
    model: str | None = None,
) -> ShotDraft:
    return ShotDraft(
        key=key,
        shape=shape,
        files=files or (scanned(f"{key}.jpg"),),
        capture_time=capture_time,
        make=make,
        model=model,
    )


def sidecar(path: str, sha256: str) -> ScannedFile:
    return scanned(path, sha256=sha256, kind=FileKind.SIDECAR, format="xmp")


def raw_plus_jpeg(key: str) -> ShotDraft:
    return draft(
        key,
        scanned(f"{key}.RAF", kind=FileKind.RAW, format="raf"),
        scanned(f"{key}.JPG"),
        shape=ShotShape.RAW_RENDERED,
    )


def snapshot(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Every row of every table, read through a separate plain connection."""
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            for table in TABLES
        }


def execute(path: Path, sql: str) -> None:
    """Change the database behind the store's back, to set up a state it never produces."""
    with closing(sqlite3.connect(path, autocommit=True)) as connection:
        connection.execute(sql)


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


@pytest.fixture
def roll(catalogue: Catalogue) -> Roll:
    """A roll of two shots: ``a`` (RAW + JPEG) and ``b`` (one JPEG)."""
    return catalogue.create_roll(
        "2026-12-01_test_01", "test", [raw_plus_jpeg("a"), draft("b")], actor="ingest"
    )


@pytest.fixture
def shot(catalogue: Catalogue, roll: Roll) -> Shot:
    """The two-file shot ``a``."""
    return next(s for s in catalogue.list_shots(roll.id) if s.key == "a")


def stages(catalogue: Catalogue, shot_id: int) -> list[Stage]:
    return [record.stage for record in catalogue.list_files(shot_id=shot_id)]


def walk_roll_to(catalogue: Catalogue, roll_id: int, state: RollState) -> None:
    """Take a new roll to ``state`` through the store's own methods.

    ``nothing_kept`` and ``closed`` are reached with no shot kept.
    """
    if state is RollState.INGESTED:
        return
    if state is RollState.ANALYSED:
        catalogue.set_roll_state(roll_id, RollState.ANALYSED, actor="setup")
        return
    catalogue.set_roll_state(roll_id, RollState.APPROVED, actor="setup")
    if state is RollState.APPROVED:
        return
    if state is RollState.UPLOADED:
        catalogue.set_roll_state(roll_id, RollState.UPLOADED, actor="setup")
        return
    for each in catalogue.list_shots(roll_id):
        catalogue.move_shot_files(each.id, Stage.REJECTED, actor="setup")
    catalogue.set_roll_state(roll_id, RollState.NOTHING_KEPT, actor="setup")
    if state is RollState.CLOSED:
        catalogue.close_roll(roll_id, actor="setup")


# --- opening and closing -------------------------------------------------------------------


def test_open_creates_the_folder_and_the_file_and_migrates(tmp_path: Path) -> None:
    path = tmp_path / "local" / "catalogue.db"

    with Catalogue.open(path) as catalogue:
        assert catalogue.path == path
        assert catalogue.schema_version == db.discover_migrations()[-1].version
        assert catalogue.migrations_applied == tuple(range(1, catalogue.schema_version + 1))
        assert catalogue.list_rolls() == []

    assert path.is_file()
    with Catalogue.open(path) as again:
        assert again.migrations_applied == ()


def test_a_closed_catalogue_cannot_be_used_and_close_is_repeatable(db_path: Path) -> None:
    with Catalogue.open(db_path) as catalogue:
        pass
    catalogue.close()
    with pytest.raises(sqlite3.ProgrammingError):
        catalogue.list_rolls()


def test_open_refuses_a_database_newer_than_the_code(db_path: Path) -> None:
    Catalogue.open(db_path).close()
    execute(db_path, "PRAGMA user_version = 9999")

    with pytest.raises(db.CatalogueTooNewError) as caught:
        Catalogue.open(db_path)

    assert "9999" in caught.value.message


def test_the_store_connection_uses_the_rollback_journal_with_foreign_keys_on(
    catalogue: Catalogue,
) -> None:
    connection = catalogue._connection
    assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_a_catalogue_belongs_to_the_thread_that_opened_it(catalogue: Catalogue) -> None:
    raised: list[BaseException] = []

    def use_from_another_thread() -> None:
        try:
            catalogue.list_rolls()
        except BaseException as error:
            raised.append(error)

    thread = threading.Thread(target=use_from_another_thread)
    thread.start()
    thread.join()

    assert len(raised) == 1
    assert isinstance(raised[0], sqlite3.ProgrammingError)


# --- creating a roll -----------------------------------------------------------------------


def test_create_roll_records_the_roll_its_shots_and_its_files(catalogue: Catalogue) -> None:
    before = datetime.now(UTC)

    roll = catalogue.create_roll(
        "2026-12-01_test_01", "test", [raw_plus_jpeg("a"), draft("b")], actor="ingest"
    )

    after = datetime.now(UTC)
    assert roll.name == "2026-12-01_test_01"
    assert roll.source == "test"
    assert roll.state is RollState.INGESTED
    assert roll.created_at.utcoffset() == timedelta(0)
    assert before <= roll.created_at <= after
    assert catalogue.get_roll("2026-12-01_test_01") == roll

    shots = catalogue.list_shots(roll.id)
    assert [(s.key, s.shape, s.decision, s.roll_id) for s in shots] == [
        ("a", ShotShape.RAW_RENDERED, Decision.UNDECIDED, roll.id),
        ("b", ShotShape.RENDERED, Decision.UNDECIDED, roll.id),
    ]
    files = catalogue.list_files(roll_id=roll.id)
    assert [(f.rel_path, f.kind, f.format, f.stage, f.shot_id) for f in files] == [
        (PurePosixPath("a.RAF"), FileKind.RAW, "raf", Stage.INBOX, shots[0].id),
        (PurePosixPath("a.JPG"), FileKind.RENDERED, "jpeg", Stage.INBOX, shots[0].id),
        (PurePosixPath("b.jpg"), FileKind.RENDERED, "jpeg", Stage.INBOX, shots[1].id),
    ]
    assert all(f.roll_id == roll.id and f.size == 1 for f in files)
    assert files[0].sha256 == hashlib.sha256(b"a.RAF").hexdigest()


def test_create_roll_writes_one_roll_created_event(catalogue: Catalogue) -> None:
    before = datetime.now(UTC)
    roll = catalogue.create_roll("r", "x100", [raw_plus_jpeg("a"), draft("b")], actor="ingest")

    events = catalogue.events()

    assert len(events) == 1
    event = events[0]
    assert isinstance(event, Event)
    assert (event.action, event.actor, event.roll_id) == ("roll_created", "ingest", roll.id)
    assert (event.shot_id, event.file_id, event.old, event.new) == (None, None, None, None)
    assert event.detail == {"source": "x100", "shots": 2, "files": 3}
    assert event.at.utcoffset() == timedelta(0)
    assert before <= event.at <= datetime.now(UTC)


def test_file_metadata_round_trips_exactly(catalogue: Catalogue) -> None:
    metadata = FileMetadata(
        capture_time=datetime(2026, 11, 30, 23, 59, 59, 123456),
        utc_offset_minutes=-330,
        make="Fujifilm",
        model="X100VI",
        width=7728,
        height=5152,
        duration_seconds=12.345678901234567,
        codec="hevc",
        content_identifier="5F3C1B0A-0000-4000-8000-ABCDEF012345",
        extra={
            "lens": "23mm ƒ/2",
            "iso": 3200,
            "exposure": 0.004,
            "flash": False,
            "gps": None,
            "burst": {"mode": "CH", "frames": [1, 2, 3]},
        },
    )
    roll = catalogue.create_roll(
        "r",
        "test",
        [draft("full", scanned("full.mov", metadata=metadata)), draft("bare")],
        actor="t",
    )

    full, bare = catalogue.list_files(roll_id=roll.id)

    assert asdict(full.metadata) == asdict(metadata)
    assert full.metadata.capture_time is not None
    assert full.metadata.capture_time.tzinfo is None
    assert type(full.metadata.width) is int
    assert type(full.metadata.duration_seconds) is float
    assert asdict(bare.metadata) == asdict(FileMetadata())


def test_shot_fields_round_trip(catalogue: Catalogue) -> None:
    taken = datetime(2026, 12, 1, 8, 30, 0, 500000)
    roll = catalogue.create_roll(
        "r",
        "test",
        [draft("v", shape=ShotShape.VIDEO, capture_time=taken, make="Apple", model="iPhone 17")],
        actor="t",
    )

    (shot,) = catalogue.list_shots(roll.id)

    assert shot == Shot(
        id=shot.id,
        roll_id=roll.id,
        key="v",
        shape=ShotShape.VIDEO,
        decision=Decision.UNDECIDED,
        capture_time=taken,
        make="Apple",
        model="iPhone 17",
    )
    assert catalogue.get_shot(shot.id) == shot


def test_a_roll_may_have_no_shots(catalogue: Catalogue) -> None:
    roll = catalogue.create_roll("empty", "test", [], actor="t")
    assert catalogue.list_shots(roll.id) == []
    assert catalogue.events()[0].detail == {"source": "test", "shots": 0, "files": 0}


def test_a_second_roll_with_the_same_name_is_refused(catalogue: Catalogue, db_path: Path) -> None:
    catalogue.create_roll("r", "test", [draft("a")], actor="t")
    before = snapshot(db_path)

    with pytest.raises(DuplicateRollError) as caught:
        catalogue.create_roll("r", "test", [draft("other")], actor="t")

    assert isinstance(caught.value, ImageRollError)
    assert "'r'" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


# --- acceptance criterion 4: one checksum, one file ---------------------------------------


def test_a_file_already_catalogued_is_refused_and_the_whole_roll_rolls_back(
    catalogue: Catalogue, db_path: Path
) -> None:
    catalogue.create_roll(
        "first", "test", [draft("a", scanned("a.jpg", sha256="f" * 64))], actor="t"
    )
    before = snapshot(db_path)

    with pytest.raises(DuplicateChecksumError) as caught:
        catalogue.create_roll(
            "second",
            "test",
            [draft("new"), draft("copy", scanned("DCIM/copy.jpg", sha256="f" * 64))],
            actor="t",
        )

    error = caught.value
    assert isinstance(error, ImageRollError)
    assert error.sha256 == "f" * 64
    assert "'second'" in error.message
    assert "DCIM/copy.jpg" in error.message
    assert "first/a.jpg" in error.message
    assert error.hint is not None
    assert snapshot(db_path) == before
    with pytest.raises(UnknownRollError):
        catalogue.get_roll("second")


def test_the_same_content_twice_in_one_roll_is_refused(catalogue: Catalogue, db_path: Path) -> None:
    before = snapshot(db_path)

    with pytest.raises(DuplicateChecksumError) as caught:
        catalogue.create_roll(
            "r",
            "test",
            [
                draft("a", scanned("a.jpg", sha256="e" * 64)),
                draft("b", scanned("b.jpg", sha256="e" * 64)),
            ],
            actor="t",
        )

    assert caught.value.sha256 == "e" * 64
    assert "a.jpg" in caught.value.message
    assert "b.jpg" in caught.value.message
    assert snapshot(db_path) == before


def test_sidecars_may_share_their_content_within_a_roll_and_across_rolls(
    catalogue: Catalogue,
) -> None:
    """Two photos rated the same way have byte-identical sidecars. Each shot keeps its own."""
    same = "5" * 64
    first = catalogue.create_roll(
        "first",
        "test",
        [
            draft("a", scanned("a.jpg"), sidecar("a.xmp", same)),
            draft("b", scanned("b.jpg"), sidecar("b.xmp", same)),
        ],
        actor="t",
    )
    second = catalogue.create_roll(
        "second",
        "test",
        [draft("a", scanned("a.jpg", sha256="1" * 64), sidecar("a.xmp", same))],
        actor="t",
    )

    def shared(roll: Roll) -> list[str]:
        return [str(f.rel_path) for f in catalogue.list_files(roll_id=roll.id) if f.sha256 == same]

    assert shared(first) == ["a.xmp", "b.xmp"]
    assert shared(second) == ["a.xmp"]
    assert catalogue.known_checksums([same]) == {same}


def test_a_file_that_is_no_sidecar_is_catalogued_once_whatever_a_sidecar_holds(
    catalogue: Catalogue, db_path: Path
) -> None:
    same = "6" * 64
    catalogue.create_roll("first", "test", [draft("a", sidecar("a.xmp", same))], actor="t")

    # A sidecar's bytes do not make another kind of file a duplicate.
    catalogue.create_roll("second", "test", [draft("a", scanned("a.jpg", sha256=same))], actor="t")
    before = snapshot(db_path)

    # The second file of another kind with those bytes is refused, as ever.
    with pytest.raises(DuplicateChecksumError) as caught:
        catalogue.create_roll(
            "third", "test", [draft("b", scanned("b.jpg", sha256=same))], actor="t"
        )

    assert "second/a.jpg" in caught.value.message
    assert snapshot(db_path) == before


def test_catalogued_copies_says_where_each_known_checksum_is(catalogue: Catalogue) -> None:
    same = "7" * 64
    catalogue.create_roll(
        "first",
        "test",
        [
            draft(
                "a", scanned("DCIM/a.jpg", sha256="a" * 64, size=1200), sidecar("DCIM/a.xmp", same)
            )
        ],
        actor="t",
    )
    catalogue.create_roll("second", "test", [draft("b", sidecar("DCIM/b.xmp", same))], actor="t")
    unknown = {f"{number:064x}" for number in range(2500)}

    found = catalogue.catalogued_copies(iter(sorted(unknown | {"a" * 64, same})))

    assert set(found) == {"a" * 64, same}
    [photo] = found["a" * 64]
    assert photo == CataloguedCopy(
        sha256="a" * 64,
        roll="first",
        rel_path=PurePosixPath("DCIM/a.jpg"),
        size=1200,
        kind=FileKind.RENDERED,
        stage=Stage.INBOX,
        library_path=None,
    )
    # Every catalogued file with the checksum, in the order catalogued.
    assert [(copy.roll, str(copy.rel_path), copy.kind) for copy in found[same]] == [
        ("first", "DCIM/a.xmp", FileKind.SIDECAR),
        ("second", "DCIM/b.xmp", FileKind.SIDECAR),
    ]
    assert catalogue.catalogued_copies([]) == {}
    assert catalogue.catalogued_copies(unknown) == {}


def test_known_checksums_reports_only_those_already_catalogued(
    catalogue: Catalogue, roll: Roll
) -> None:
    catalogued = {record.sha256 for record in catalogue.list_files(roll_id=roll.id)}
    unknown = {f"{number:064x}" for number in range(2500)}

    assert catalogue.known_checksums(unknown | catalogued) == catalogued
    assert catalogue.known_checksums(iter(sorted(catalogued))) == catalogued
    assert catalogue.known_checksums(unknown) == set()
    assert catalogue.known_checksums([]) == set()


# --- acceptance criterion 5: all of a roll or none of it ------------------------------------


def test_a_database_failure_midway_through_a_roll_leaves_no_rows(
    catalogue: Catalogue, db_path: Path
) -> None:
    execute(
        db_path,
        "CREATE TRIGGER forced_failure BEFORE INSERT ON files WHEN NEW.rel_path = 'b/2.jpg' "
        "BEGIN SELECT RAISE(ABORT, 'forced failure'); END",
    )
    shots = [raw_plus_jpeg("a"), draft("b", scanned("b/1.jpg"), scanned("b/2.jpg")), draft("c")]
    before = snapshot(db_path)

    with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
        catalogue.create_roll("r", "test", shots, actor="ingest")

    assert snapshot(db_path) == before
    assert all(rows == [] for rows in before.values())

    execute(db_path, "DROP TRIGGER forced_failure")
    roll = catalogue.create_roll("r", "test", shots, actor="ingest")
    assert len(catalogue.list_files(roll_id=roll.id)) == 5


def test_a_python_failure_midway_through_a_roll_leaves_no_rows(
    catalogue: Catalogue, db_path: Path
) -> None:
    unserialisable = FileMetadata(extra={"lens": object()})
    shots = [raw_plus_jpeg("a"), draft("b", scanned("b.jpg", metadata=unserialisable))]

    with pytest.raises(TypeError):
        catalogue.create_roll("r", "test", shots, actor="ingest")

    assert all(rows == [] for rows in snapshot(db_path).values())
    assert catalogue.create_roll("r", "test", [draft("c")], actor="ingest").name == "r"


@pytest.mark.parametrize("name", ["", "  ", ".", "..", ".incoming", "a/b", "a\\b", "roll\n"])
def test_a_roll_name_that_cannot_be_a_folder_is_refused(
    catalogue: Catalogue, db_path: Path, name: str
) -> None:
    with pytest.raises(InvalidRollError) as caught:
        catalogue.create_roll(name, "test", [draft("a")], actor="t")
    assert repr(name) in caught.value.message
    assert caught.value.hint is not None
    assert all(rows == [] for rows in snapshot(db_path).values())


@pytest.mark.parametrize("path", ["/etc/passwd", "../other-roll/a.jpg", "DCIM/../../a.jpg", "."])
def test_a_file_path_that_leaves_the_roll_folder_is_refused(
    catalogue: Catalogue, db_path: Path, path: str
) -> None:
    with pytest.raises(InvalidRollError) as caught:
        catalogue.create_roll("r", "test", [draft("a", scanned(path))], actor="t")
    assert path in caught.value.message
    assert all(rows == [] for rows in snapshot(db_path).values())


def test_two_shots_with_one_key_or_two_files_with_one_path_are_refused(
    catalogue: Catalogue, db_path: Path
) -> None:
    with pytest.raises(InvalidRollError, match="key 'a'"):
        catalogue.create_roll(
            "r", "test", [draft("a", scanned("1.jpg")), draft("a", scanned("2.jpg"))], actor="t"
        )
    with pytest.raises(InvalidRollError, match=r"same\.jpg"):
        catalogue.create_roll(
            "r",
            "test",
            [
                draft("a", scanned("same.jpg", sha256="1" * 64)),
                draft("b", scanned("same.jpg", sha256="2" * 64)),
            ],
            actor="t",
        )
    assert all(rows == [] for rows in snapshot(db_path).values())


# --- reading -------------------------------------------------------------------------------


def test_an_unknown_roll_is_a_named_error_that_lists_what_exists(catalogue: Catalogue) -> None:
    with pytest.raises(UnknownRollError) as empty:
        catalogue.get_roll("missing")
    assert isinstance(empty.value, ImageRollError)
    assert "'missing'" in empty.value.message
    assert str(catalogue.path) in empty.value.message
    assert empty.value.hint is not None
    assert "no rolls yet" in empty.value.hint

    catalogue.create_roll("2026-12-01_test_01", "test", [], actor="t")
    with pytest.raises(UnknownRollError) as caught:
        catalogue.get_roll("missing")
    assert caught.value.hint is not None
    assert "2026-12-01_test_01" in caught.value.hint

    with pytest.raises(UnknownRollError, match="id 999"):
        catalogue.get_roll_by_id(999)


def test_get_roll_by_id_returns_the_roll(catalogue: Catalogue, roll: Roll) -> None:
    assert catalogue.get_roll_by_id(roll.id) == roll


def test_list_rolls_returns_the_newest_first(catalogue: Catalogue) -> None:
    names = ["first", "second", "third"]
    created = [catalogue.create_roll(name, "test", [], actor="t") for name in names]
    assert catalogue.list_rolls() == list(reversed(created))


def test_an_unknown_shot_is_a_named_error(catalogue: Catalogue) -> None:
    with pytest.raises(UnknownShotError) as caught:
        catalogue.get_shot(41)
    assert isinstance(caught.value, ImageRollError)
    assert "41" in caught.value.message
    assert caught.value.hint is not None


def test_list_shots_orders_by_capture_time_with_none_last_then_by_key(catalogue: Catalogue) -> None:
    noon = datetime(2026, 12, 1, 12, 0, 0)
    roll = catalogue.create_roll(
        "r",
        "test",
        [
            draft("no-time-b"),
            draft("late", capture_time=noon + timedelta(seconds=1)),
            draft("tie-b", capture_time=noon),
            draft("no-time-a"),
            draft("half", capture_time=noon + timedelta(microseconds=500000)),
            draft("tie-a", capture_time=noon),
        ],
        actor="t",
    )
    other = catalogue.create_roll("other", "test", [draft("elsewhere")], actor="t")

    assert [s.key for s in catalogue.list_shots(roll.id)] == [
        "tie-a",
        "tie-b",
        "half",
        "late",
        "no-time-a",
        "no-time-b",
    ]
    assert [s.key for s in catalogue.list_shots(other.id)] == ["elsewhere"]
    assert catalogue.list_shots(999) == []


def test_list_files_filters_by_roll_and_by_shot(catalogue: Catalogue, roll: Roll) -> None:
    other = catalogue.create_roll("other", "test", [draft("z")], actor="t")
    a, b = catalogue.list_shots(roll.id)

    def paths(**filters: int) -> list[str]:
        return [str(record.rel_path) for record in catalogue.list_files(**filters)]

    assert paths(roll_id=roll.id) == ["a.RAF", "a.JPG", "b.jpg"]
    assert paths(shot_id=a.id) == ["a.RAF", "a.JPG"]
    assert paths(shot_id=b.id) == ["b.jpg"]
    assert paths(roll_id=roll.id, shot_id=b.id) == ["b.jpg"]
    assert paths(roll_id=other.id, shot_id=b.id) == []
    assert paths() == ["a.RAF", "a.JPG", "b.jpg", "z.jpg"]


# --- acceptance criterion 3: decisions -----------------------------------------------------


def test_a_decision_change_leaves_exactly_one_event(
    catalogue: Catalogue, roll: Roll, shot: Shot
) -> None:
    updated = catalogue.set_decision(shot.id, Decision.KEEP, actor="web")

    assert updated.decision is Decision.KEEP
    assert updated == catalogue.get_shot(shot.id)
    (event,) = catalogue.events(shot_id=shot.id)
    assert (event.action, event.actor) == ("decision_changed", "web")
    assert (event.roll_id, event.shot_id, event.file_id) == (roll.id, shot.id, None)
    assert (event.old, event.new) == ("undecided", "keep")


def test_an_undo_is_a_second_event(catalogue: Catalogue, shot: Shot) -> None:
    catalogue.set_decision(shot.id, Decision.KEEP, actor="web")
    catalogue.set_decision(shot.id, Decision.UNDECIDED, actor="web")

    assert catalogue.get_shot(shot.id).decision is Decision.UNDECIDED
    assert [(e.old, e.new) for e in catalogue.events(shot_id=shot.id)] == [
        ("undecided", "keep"),
        ("keep", "undecided"),
    ]


def test_setting_the_decision_a_shot_already_has_changes_and_logs_nothing(
    catalogue: Catalogue, shot: Shot, db_path: Path
) -> None:
    catalogue.set_decision(shot.id, Decision.KEEP, actor="web")
    before = snapshot(db_path)

    again = catalogue.set_decision(shot.id, Decision.KEEP, actor="web")

    assert again.decision is Decision.KEEP
    assert snapshot(db_path) == before


@pytest.mark.parametrize("state", sorted(REVIEWABLE_ROLL_STATES))
def test_decisions_change_while_the_roll_is_reviewable(
    catalogue: Catalogue, roll: Roll, shot: Shot, state: RollState
) -> None:
    walk_roll_to(catalogue, roll.id, state)
    assert catalogue.set_decision(shot.id, Decision.KEEP, actor="web").decision is Decision.KEEP


@pytest.mark.parametrize("state", sorted(set(RollState) - REVIEWABLE_ROLL_STATES))
@pytest.mark.parametrize("decision", [Decision.UNDECIDED, Decision.KEEP])
def test_a_decision_on_a_roll_past_review_is_refused(
    catalogue: Catalogue,
    roll: Roll,
    shot: Shot,
    db_path: Path,
    state: RollState,
    decision: Decision,
) -> None:
    catalogue.set_decision(shot.id, Decision.KEEP, actor="web")
    walk_roll_to(catalogue, roll.id, state)
    before = snapshot(db_path)

    with pytest.raises(RollNotReviewableError) as caught:
        catalogue.set_decision(shot.id, decision, actor="web")

    assert isinstance(caught.value, ImageRollError)
    assert roll.name in caught.value.message
    assert state.value in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


def test_a_decision_on_an_unknown_shot_is_refused(catalogue: Catalogue, db_path: Path) -> None:
    with pytest.raises(UnknownShotError):
        catalogue.set_decision(7, Decision.KEEP, actor="web")
    assert snapshot(db_path)["events"] == []


# --- several decisions and their record in one transaction ---------------------------------


def both_shots(catalogue: Catalogue, roll: Roll) -> tuple[Shot, Shot]:
    a, b = sorted(catalogue.list_shots(roll.id), key=lambda found: found.key)
    return a, b


def test_set_decisions_changes_each_shot_and_logs_the_action_after_the_changes(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, b = both_shots(catalogue, roll)
    catalogue.set_decision(b.id, Decision.KEEP, actor="web")
    earlier = len(catalogue.events())

    changed = catalogue.set_decisions(
        roll.id,
        [(a.id, Decision.KEEP), (b.id, Decision.KEEP)],
        actor="web",
        action="decision_action",
        detail={"id": "abc"},
    )

    assert changed == (
        DecisionChange(a.id, Decision.UNDECIDED, Decision.KEEP, old_viewed=False, new_viewed=True),
    )
    assert catalogue.get_shot(a.id).decision is Decision.KEEP
    change, action = catalogue.events()[earlier:]
    assert (change.action, change.actor, change.shot_id) == ("decision_changed", "web", a.id)
    assert (change.old, change.new) == ("undecided", "keep")
    assert (action.action, action.actor) == ("decision_action", "web")
    assert (action.roll_id, action.shot_id, action.file_id) == (roll.id, None, None)
    assert action.detail == {
        "id": "abc",
        "changes": [
            {
                "shot_id": a.id,
                "old": "undecided",
                "new": "keep",
                "old_rating": None,
                "new_rating": None,
                "old_viewed": False,
                "new_viewed": True,
            }
        ],
    }


def test_set_decisions_takes_a_decision_per_shot_and_keeps_the_order_given(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, b = both_shots(catalogue, roll)
    catalogue.set_decision(a.id, Decision.KEEP, actor="web")

    changed = catalogue.set_decisions(
        roll.id, [(b.id, Decision.KEEP), (a.id, Decision.UNDECIDED)], actor="web", action="batch"
    )

    assert changed == (
        DecisionChange(b.id, Decision.UNDECIDED, Decision.KEEP, old_viewed=False, new_viewed=True),
        DecisionChange(a.id, Decision.KEEP, Decision.UNDECIDED, old_viewed=True, new_viewed=True),
    )
    assert [entry["shot_id"] for entry in catalogue.events()[-1].detail["changes"]] == [b.id, a.id]


def test_set_decisions_that_changes_nothing_logs_nothing_unless_asked_to(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = both_shots(catalogue, roll)
    before = snapshot(db_path)
    same = [(a.id, Decision.UNDECIDED), (b.id, Decision.UNDECIDED)]

    assert catalogue.set_decisions(roll.id, same, actor="web", action="batch") == ()
    assert snapshot(db_path) == before

    closed = catalogue.set_decisions(
        roll.id, same, actor="web", action="undone", detail={"undoes": "abc"}, always_record=True
    )

    assert closed == ()
    (event,) = catalogue.events()[len(before["events"]) :]
    assert (event.action, event.roll_id) == ("undone", roll.id)
    assert event.detail == {"undoes": "abc", "changes": []}


def test_set_decisions_whose_action_event_fails_changes_no_decision_and_writes_no_event(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    """Issue #5: the decisions and the record that undo reads are one transaction."""
    a, b = both_shots(catalogue, roll)
    execute(
        db_path,
        "CREATE TRIGGER forced_failure BEFORE INSERT ON events WHEN NEW.action = 'batch' "
        "BEGIN SELECT RAISE(ABORT, 'forced failure'); END",
    )
    before = snapshot(db_path)

    with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
        catalogue.set_decisions(
            roll.id, [(a.id, Decision.KEEP), (b.id, Decision.KEEP)], actor="web", action="batch"
        )

    assert snapshot(db_path) == before
    assert {shot.decision for shot in catalogue.list_shots(roll.id)} == {Decision.UNDECIDED}

    execute(db_path, "DROP TRIGGER forced_failure")
    catalogue.set_decisions(roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch")
    assert catalogue.get_shot(a.id).decision is Decision.KEEP


def test_set_decisions_that_meets_an_unknown_shot_part_way_changes_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = both_shots(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(UnknownShotError):
        catalogue.set_decisions(
            roll.id,
            [(a.id, Decision.KEEP), (a.id + b.id + 1, Decision.KEEP), (b.id, Decision.KEEP)],
            actor="web",
            action="batch",
        )

    assert snapshot(db_path) == before


def test_set_decisions_refuses_a_shot_of_another_roll_and_changes_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, _ = both_shots(catalogue, roll)
    other = catalogue.create_roll("2026-12-02_test_01", "test", [draft("c")], actor="ingest")
    (stranger,) = catalogue.list_shots(other.id)
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="belongs to another roll"):
        catalogue.set_decisions(
            roll.id,
            [(a.id, Decision.KEEP), (stranger.id, Decision.KEEP)],
            actor="web",
            action="batch",
        )

    assert snapshot(db_path) == before


@pytest.mark.parametrize("state", sorted(set(RollState) - REVIEWABLE_ROLL_STATES))
def test_set_decisions_on_a_roll_past_review_is_refused(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: RollState
) -> None:
    a, _ = both_shots(catalogue, roll)
    walk_roll_to(catalogue, roll.id, state)
    before = snapshot(db_path)

    with pytest.raises(RollNotReviewableError) as caught:
        catalogue.set_decisions(
            roll.id, [(a.id, Decision.UNDECIDED)], actor="web", action="batch", always_record=True
        )

    assert roll.name in caught.value.message
    assert state.value in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


@pytest.mark.parametrize("action", ["", "  ", *sorted(STATE_CHANGE_ACTIONS)])
def test_set_decisions_cannot_log_an_empty_action_or_claim_a_state_change(
    catalogue: Catalogue, roll: Roll, db_path: Path, action: str
) -> None:
    a, _ = both_shots(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="cannot be recorded"):
        catalogue.set_decisions(roll.id, [(a.id, Decision.KEEP)], actor="web", action=action)
    with pytest.raises(ValueError, match="actor is empty"):
        catalogue.set_decisions(roll.id, [(a.id, Decision.KEEP)], actor=" ", action="batch")

    assert snapshot(db_path) == before


def test_set_decisions_on_an_unknown_roll_is_refused(catalogue: Catalogue) -> None:
    with pytest.raises(UnknownRollError):
        catalogue.set_decisions(7, [], actor="web", action="batch")


# --- acceptance criteria 2 and 3: stage moves ----------------------------------------------


def walk_to(catalogue: Catalogue, shot_id: int, stage: Stage) -> None:
    """Take every file of the shot to ``stage`` through the store's own methods.

    Up to ``uploaded`` the roll is left approved, the state in which a shot's
    files move. ``archived`` leaves it uploaded. ``set_aside`` and ``deleted``
    reject the roll's other shots too and leave the roll closed.
    """
    roll_id = catalogue.get_shot(shot_id).roll_id
    catalogue.set_roll_state(roll_id, RollState.APPROVED, actor="setup")
    if stage not in RETENTION_STAGES:
        for step in STAGE_ROUTES[stage]:
            catalogue.move_shot_files(shot_id, step, actor="setup")
        return
    if stage is Stage.ARCHIVED:
        catalogue.move_shot_files(shot_id, Stage.PROMOTED, actor="setup")
        catalogue.move_shot_files(shot_id, Stage.UPLOADED, actor="setup")
        catalogue.set_roll_state(roll_id, RollState.UPLOADED, actor="setup")
        for record in catalogue.list_files(shot_id=shot_id):
            catalogue.mark_archived(
                record.id, PurePosixPath("2026/12/01") / record.rel_path.name, actor="setup"
            )
        return
    for each in catalogue.list_shots(roll_id):
        catalogue.move_shot_files(each.id, Stage.REJECTED, actor="setup")
    catalogue.set_roll_state(roll_id, RollState.NOTHING_KEPT, actor="setup")
    catalogue.close_roll(roll_id, actor="setup")
    if stage is Stage.DELETED:
        later = datetime.now(UTC) + REJECT_RETENTION + timedelta(days=1)
        for record in catalogue.list_files(shot_id=shot_id):
            catalogue.mark_deleted(record.id, now=later, actor="setup")


@pytest.mark.parametrize(("old", "new"), SHOT_MOVES)
def test_a_legal_move_moves_every_file_of_the_shot_with_one_event_each(
    catalogue: Catalogue, roll: Roll, shot: Shot, old: Stage, new: Stage
) -> None:
    walk_to(catalogue, shot.id, old)
    files = catalogue.list_files(shot_id=shot.id)
    other = next(s for s in catalogue.list_shots(roll.id) if s.id != shot.id)
    earlier = len(catalogue.events())

    catalogue.move_shot_files(shot.id, new, actor="promote")

    assert stages(catalogue, shot.id) == [new, new]
    assert stages(catalogue, other.id) == [Stage.INBOX]
    events = catalogue.events()[earlier:]
    assert len(events) == len(files) == 2
    assert [e.file_id for e in events] == [f.id for f in files]
    for event in events:
        assert (event.action, event.actor) == ("stage_changed", "promote")
        assert (event.roll_id, event.shot_id) == (roll.id, shot.id)
        assert (event.old, event.new) == (old.value, new.value)
    for record in files:
        assert len(catalogue.events(file_id=record.id)) == len(STAGE_ROUTES[old]) + 1


@pytest.mark.parametrize(("old", "new"), ILLEGAL_STAGE_MOVES)
def test_an_illegal_move_raises_and_writes_nothing(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path, old: Stage, new: Stage
) -> None:
    walk_to(catalogue, shot.id, old)
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, new, actor="web")

    assert isinstance(caught.value, ImageRollError)
    assert f"'{old.value}'" in caught.value.message
    assert f"'{new.value}'" in caught.value.message
    assert "a.RAF" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before
    assert stages(catalogue, shot.id) == [old, old]


def test_an_uploaded_file_cannot_go_back_to_the_inbox(
    catalogue: Catalogue, shot: Shot, db_path: Path
) -> None:
    walk_to(catalogue, shot.id, Stage.UPLOADED)
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, Stage.INBOX, actor="web")

    assert caught.value.hint == "From 'uploaded' a file can move to: archived."
    assert snapshot(db_path) == before


@pytest.mark.parametrize("stage", [Stage.ARCHIVED, Stage.DELETED])
def test_nothing_leaves_archived_or_deleted(
    catalogue: Catalogue, shot: Shot, db_path: Path, stage: Stage
) -> None:
    walk_to(catalogue, shot.id, stage)
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, Stage.INBOX, actor="web")

    assert caught.value.hint is not None
    assert f"Nothing leaves '{stage.value}'" in caught.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize(
    ("old", "new", "method"),
    [
        (Stage.UPLOADED, Stage.ARCHIVED, "mark_archived"),
        (Stage.REJECTED, Stage.SET_ASIDE, "close_roll"),
        (Stage.SET_ASIDE, Stage.DELETED, "mark_deleted"),
    ],
)
def test_move_shot_files_leaves_each_retention_stage_to_its_own_method(
    catalogue: Catalogue, shot: Shot, db_path: Path, old: Stage, new: Stage, method: str
) -> None:
    """A retention stage carries a place or a time, which this call does not take."""
    assert {(old, new)} == {move for move in LEGAL_STAGE_MOVES if move[1] is new}
    walk_to(catalogue, shot.id, old)
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, new, actor="probe")

    assert f"to stage '{new.value}'" in caught.value.message
    assert "a.RAF" in caught.value.message
    assert caught.value.hint is not None
    assert f"Catalogue.{method}" in caught.value.hint
    assert snapshot(db_path) == before
    assert stages(catalogue, shot.id) == [old, old]


def test_one_file_that_cannot_move_stops_the_whole_shot(
    catalogue: Catalogue, shot: Shot, db_path: Path
) -> None:
    walk_to(catalogue, shot.id, Stage.INBOX)
    first, second = catalogue.list_files(shot_id=shot.id)
    execute(db_path, f"UPDATE files SET stage = 'uploaded' WHERE id = {second.id}")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="promote")

    assert str(second.rel_path) in caught.value.message
    assert snapshot(db_path) == before
    assert stages(catalogue, shot.id) == [Stage.INBOX, Stage.UPLOADED]
    assert catalogue.events(file_id=first.id) == []


@pytest.mark.parametrize("stage", sorted(Stage))
def test_moving_a_shot_to_the_stage_it_is_at_changes_and_logs_nothing(
    catalogue: Catalogue, shot: Shot, db_path: Path, stage: Stage
) -> None:
    walk_to(catalogue, shot.id, stage)
    before = snapshot(db_path)

    catalogue.move_shot_files(shot.id, stage, actor="promote")

    assert snapshot(db_path) == before


def test_every_roll_state_lists_its_stage_moves_and_together_they_are_the_legal_moves() -> None:
    assert set(STAGE_MOVES_BY_ROLL_STATE) == set(RollState)
    assert frozenset().union(*STAGE_MOVES_BY_ROLL_STATE.values()) == LEGAL_STAGE_MOVES


@pytest.mark.parametrize("state", sorted(RollState))
@pytest.mark.parametrize(("old", "new"), SHOT_MOVES)
def test_a_legal_move_is_made_only_while_the_roll_is_in_a_state_that_allows_it(
    catalogue: Catalogue,
    roll: Roll,
    shot: Shot,
    db_path: Path,
    state: RollState,
    old: Stage,
    new: Stage,
) -> None:
    walk_to(catalogue, shot.id, old)
    execute(db_path, f"UPDATE rolls SET state = '{state.value}' WHERE id = {roll.id}")
    before = snapshot(db_path)

    if (old, new) in STAGE_MOVES_BY_ROLL_STATE[state]:
        catalogue.move_shot_files(shot.id, new, actor="promote")
        assert stages(catalogue, shot.id) == [new, new]
        return
    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, new, actor="promote")

    assert f"'{old.value}' to '{new.value}'" in caught.value.message
    assert f"its roll {roll.name!r} is {state.value}" in caught.value.message
    assert "a.RAF" in caught.value.message
    assert caught.value.hint is not None
    if state in REVIEWABLE_ROLL_STATES:
        assert f"image-roll promote {roll.name}" in caught.value.hint
    else:
        assert f"While a roll is {state.value} its files can make these moves" in caught.value.hint
    assert snapshot(db_path) == before
    assert stages(catalogue, shot.id) == [old, old]


def test_the_hint_lists_the_moves_the_roll_state_allows_when_it_allows_some(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="upload")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="promote")

    assert caught.value.hint == (
        "While a roll is uploaded its files can make these moves: 'rejected' to 'set_aside', "
        "'uploaded' to 'archived'."
    )
    assert snapshot(db_path) == before


def test_the_hint_says_so_when_a_roll_past_review_allows_no_move(
    catalogue: Catalogue,
    roll: Roll,
    shot: Shot,
    db_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No state is like this today. A later state with no moves still gets a true hint."""
    none = {**STAGE_MOVES_BY_ROLL_STATE, RollState.UPLOADED: frozenset[tuple[Stage, Stage]]()}
    monkeypatch.setattr("image_roll.catalogue.store.STAGE_MOVES_BY_ROLL_STATE", none)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="upload")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="promote")

    assert caught.value.hint is not None
    assert "A roll that is uploaded has finished the pipeline" in caught.value.hint
    assert snapshot(db_path) == before


def test_a_rejected_shot_of_an_uploaded_roll_cannot_be_walked_to_promoted(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    """F8: a finished roll's stages are final, so no file is recorded as promoted uncopied."""
    other = next(s for s in catalogue.list_shots(roll.id) if s.id != shot.id)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="promote")
    catalogue.move_shot_files(other.id, Stage.PROMOTED, actor="promote")
    catalogue.move_shot_files(other.id, Stage.UPLOADED, actor="upload")
    catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="upload")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_shot_files(shot.id, Stage.INBOX, actor="probe")
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="probe")

    assert isinstance(caught.value, ImageRollError)
    assert roll.name in caught.value.message
    assert "uploaded" in caught.value.message
    assert "No file of the shot was moved" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before
    assert stages(catalogue, shot.id) == [Stage.REJECTED, Stage.REJECTED]


def test_moving_an_unknown_shot_is_refused(catalogue: Catalogue, db_path: Path) -> None:
    with pytest.raises(UnknownShotError):
        catalogue.move_shot_files(7, Stage.PROMOTED, actor="promote")
    assert snapshot(db_path)["events"] == []


# --- the stage moves of many shots in one transaction (#56) --------------------------------


def trace(catalogue: Catalogue) -> list[str]:
    """Every statement the store's connection runs from now on, in order."""
    statements: list[str] = []
    catalogue._connection.set_trace_callback(statements.append)
    return statements


def begins(statements: list[str]) -> int:
    return sum(1 for statement in statements if statement.startswith("BEGIN"))


def test_move_roll_files_moves_every_shot_in_one_transaction_with_one_event_per_file(
    catalogue: Catalogue, roll: Roll, shot: Shot
) -> None:
    other = next(s for s in catalogue.list_shots(roll.id) if s.id != shot.id)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    files = catalogue.list_files(shot_id=shot.id) + catalogue.list_files(shot_id=other.id)
    earlier = len(catalogue.events())
    statements = trace(catalogue)

    catalogue.move_roll_files(
        roll.id, [(shot.id, Stage.PROMOTED), (other.id, Stage.REJECTED)], actor="promote"
    )

    assert begins(statements) == 1
    assert stages(catalogue, shot.id) == [Stage.PROMOTED, Stage.PROMOTED]
    assert stages(catalogue, other.id) == [Stage.REJECTED]
    events = catalogue.events()[earlier:]
    assert [e.file_id for e in events] == [f.id for f in files]
    assert [(e.action, e.actor, e.roll_id) for e in events] == [
        ("stage_changed", "promote", roll.id)
    ] * 3
    assert [(e.shot_id, e.old, e.new, e.detail) for e in events] == [
        (shot.id, "inbox", "promoted", {}),
        (shot.id, "inbox", "promoted", {}),
        (other.id, "inbox", "rejected", {}),
    ]


def test_a_later_move_of_move_roll_files_sees_the_earlier_ones(
    catalogue: Catalogue, roll: Roll, shot: Shot
) -> None:
    """A kept shot at ``rejected`` goes through the inbox, as promote moves it."""
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="setup")
    earlier = len(catalogue.events())

    catalogue.move_roll_files(
        roll.id, [(shot.id, Stage.INBOX), (shot.id, Stage.PROMOTED)], actor="promote"
    )

    assert stages(catalogue, shot.id) == [Stage.PROMOTED, Stage.PROMOTED]
    moves = [(e.old, e.new) for e in catalogue.events()[earlier:]]
    assert moves == [("rejected", "inbox")] * 2 + [("inbox", "promoted")] * 2


def test_one_illegal_move_in_move_roll_files_moves_no_file_of_the_roll(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    other = next(s for s in catalogue.list_shots(roll.id) if s.id != shot.id)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    execute(db_path, f"UPDATE files SET stage = 'uploaded' WHERE shot_id = {other.id}")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_roll_files(
            roll.id, [(shot.id, Stage.PROMOTED), (other.id, Stage.INBOX)], actor="promote"
        )

    assert "b.jpg" in caught.value.message
    assert "No file of the roll was moved" in caught.value.message
    assert caught.value.hint == "From 'uploaded' a file can move to: archived."
    assert snapshot(db_path) == before
    assert stages(catalogue, shot.id) == [Stage.INBOX, Stage.INBOX]


def test_move_roll_files_leaves_each_retention_stage_to_its_own_method(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    other = next(s for s in catalogue.list_shots(roll.id) if s.id != shot.id)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.move_shot_files(other.id, Stage.REJECTED, actor="setup")
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_roll_files(
            roll.id, [(shot.id, Stage.REJECTED), (other.id, Stage.SET_ASIDE)], actor="promote"
        )

    assert caught.value.hint is not None
    assert "Catalogue.close_roll" in caught.value.hint
    assert snapshot(db_path) == before


def test_move_roll_files_on_a_roll_under_review_moves_nothing(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    before = snapshot(db_path)

    with pytest.raises(IllegalStageMoveError) as caught:
        catalogue.move_roll_files(roll.id, [(shot.id, Stage.PROMOTED)], actor="promote")

    assert caught.value.hint is not None
    assert f"image-roll promote {roll.name}" in caught.value.hint
    assert snapshot(db_path) == before


def test_move_roll_files_with_an_unknown_shot_moves_nothing(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    before = snapshot(db_path)

    with pytest.raises(UnknownShotError):
        catalogue.move_roll_files(
            roll.id, [(shot.id, Stage.PROMOTED), (999, Stage.PROMOTED)], actor="promote"
        )

    assert snapshot(db_path) == before


def test_move_roll_files_with_a_shot_of_another_roll_moves_nothing(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    other_roll = catalogue.create_roll("other", "test", [draft("z")], actor="ingest")
    (z,) = catalogue.list_shots(other_roll.id)
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.set_roll_state(other_roll.id, RollState.APPROVED, actor="promote")
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="another roll"):
        catalogue.move_roll_files(
            roll.id, [(shot.id, Stage.PROMOTED), (z.id, Stage.PROMOTED)], actor="promote"
        )

    assert snapshot(db_path) == before


def test_move_roll_files_leaves_a_shot_already_at_its_stage_alone(
    catalogue: Catalogue, roll: Roll, shot: Shot, db_path: Path
) -> None:
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="setup")
    before = snapshot(db_path)

    catalogue.move_roll_files(roll.id, [(shot.id, Stage.PROMOTED)], actor="promote")
    catalogue.move_roll_files(roll.id, [], actor="promote")

    assert snapshot(db_path) == before


def test_move_roll_files_on_an_unknown_roll_is_refused(catalogue: Catalogue) -> None:
    with pytest.raises(UnknownRollError):
        catalogue.move_roll_files(7, [], actor="promote")


# --- roll states ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new"),
    sorted(m for m in LEGAL_ROLL_MOVES if m[0] != m[1] and m[1] is not RollState.CLOSED),
)
def test_a_legal_roll_move_leaves_exactly_one_event(
    catalogue: Catalogue, roll: Roll, old: RollState, new: RollState
) -> None:
    walk_roll_to(catalogue, roll.id, old)
    earlier = len(catalogue.events(roll_id=roll.id))

    updated = catalogue.set_roll_state(roll.id, new, actor="analysis")

    assert updated.state is new
    assert updated == catalogue.get_roll(roll.name)
    (event,) = catalogue.events(roll_id=roll.id)[earlier:]
    assert (event.action, event.actor) == ("roll_state_changed", "analysis")
    assert (event.roll_id, event.shot_id, event.file_id) == (roll.id, None, None)
    assert (event.old, event.new) == (old.value, new.value)


@pytest.mark.parametrize(("old", "new"), ILLEGAL_ROLL_MOVES)
def test_an_illegal_roll_move_raises_and_writes_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path, old: RollState, new: RollState
) -> None:
    walk_roll_to(catalogue, roll.id, old)
    before = snapshot(db_path)

    with pytest.raises(IllegalRollMoveError) as caught:
        catalogue.set_roll_state(roll.id, new, actor="web")

    assert isinstance(caught.value, ImageRollError)
    assert roll.name in caught.value.message
    assert f"'{old.value}'" in caught.value.message
    assert f"'{new.value}'" in caught.value.message
    assert caught.value.hint is not None
    assert snapshot(db_path) == before


@pytest.mark.parametrize(
    "old", sorted(old for old, new in LEGAL_ROLL_MOVES if new is RollState.CLOSED)
)
def test_set_roll_state_does_not_close_a_roll(
    catalogue: Catalogue, roll: Roll, db_path: Path, old: RollState
) -> None:
    """Closing sets files aside in the same transaction: only ``close_roll`` does it."""
    walk_roll_to(catalogue, roll.id, old)
    before = snapshot(db_path)

    with pytest.raises(IllegalRollMoveError) as caught:
        catalogue.set_roll_state(roll.id, RollState.CLOSED, actor="web")

    assert roll.name in caught.value.message
    assert f"from '{old.value}' to 'closed'" in caught.value.message
    assert caught.value.hint is not None
    assert "Catalogue.close_roll" in caught.value.hint
    assert snapshot(db_path) == before


@pytest.mark.parametrize("state", sorted(RollState))
def test_setting_the_state_a_roll_already_has_changes_and_logs_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: RollState
) -> None:
    walk_roll_to(catalogue, roll.id, state)
    before = snapshot(db_path)

    again = catalogue.set_roll_state(roll.id, state, actor="analysis")

    assert again.state is state
    assert snapshot(db_path) == before


def test_setting_the_state_of_an_unknown_roll_is_refused(catalogue: Catalogue) -> None:
    with pytest.raises(UnknownRollError):
        catalogue.set_roll_state(5, RollState.ANALYSED, actor="analysis")


# --- the event log -------------------------------------------------------------------------


def test_record_event_logs_a_fact_that_changes_no_state(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    before = snapshot(db_path)
    detail = {"path": "DCIM/100_FUJI/DSCF0001.JPG", "sha256": "a" * 64}

    catalogue.record_event("duplicate_skipped", actor="ingest", roll_id=roll.id, detail=detail)
    catalogue.record_event("card_seen", actor="ingest")

    skipped, seen = catalogue.events()[-2:]
    assert (skipped.action, skipped.actor, skipped.roll_id) == (
        "duplicate_skipped",
        "ingest",
        roll.id,
    )
    assert skipped.detail == detail
    assert (skipped.shot_id, skipped.file_id, skipped.old, skipped.new) == (None, None, None, None)
    assert (seen.action, seen.roll_id, seen.detail) == ("card_seen", None, {})
    after = snapshot(db_path)
    assert {table: after[table] for table in ("rolls", "shots", "files")} == {
        table: before[table] for table in ("rolls", "shots", "files")
    }
    assert len(after["events"]) == len(before["events"]) + 2


def test_record_event_for_an_unknown_roll_is_refused(catalogue: Catalogue, db_path: Path) -> None:
    with pytest.raises(UnknownRollError):
        catalogue.record_event("duplicate_skipped", actor="ingest", roll_id=12)
    assert snapshot(db_path)["events"] == []


@pytest.mark.parametrize(
    "action", ["roll_created", "decision_changed", "stage_changed", "roll_state_changed", "", " "]
)
def test_record_event_cannot_claim_a_state_change(
    catalogue: Catalogue, roll: Roll, db_path: Path, action: str
) -> None:
    before = snapshot(db_path)
    with pytest.raises(ValueError, match="action"):
        catalogue.record_event(action, actor="ingest", roll_id=roll.id)
    assert snapshot(db_path) == before


@pytest.mark.parametrize(
    "change",
    [
        lambda c, actor: c.create_roll("new", "test", [draft("n")], actor=actor),
        lambda c, actor: c.set_decision(1, Decision.KEEP, actor=actor),
        lambda c, actor: c.move_shot_files(1, Stage.PROMOTED, actor=actor),
        lambda c, actor: c.move_roll_files(1, [(1, Stage.PROMOTED)], actor=actor),
        lambda c, actor: c.set_roll_state(1, RollState.ANALYSED, actor=actor),
        lambda c, actor: c.record_event("noted", actor=actor),
    ],
    ids=[
        "create_roll",
        "set_decision",
        "move_shot_files",
        "move_roll_files",
        "set_roll_state",
        "record_event",
    ],
)
@pytest.mark.parametrize("actor", ["", "   "])
def test_every_change_needs_an_actor(
    catalogue: Catalogue,
    roll: Roll,
    db_path: Path,
    change: Callable[[Catalogue, str], object],
    actor: str,
) -> None:
    before = snapshot(db_path)
    with pytest.raises(ValueError, match="actor"):
        change(catalogue, actor)
    assert snapshot(db_path) == before


def test_events_filter_by_roll_shot_and_file_and_come_oldest_first(
    catalogue: Catalogue, roll: Roll, shot: Shot
) -> None:
    other = catalogue.create_roll("other", "test", [draft("z")], actor="ingest")
    (z,) = catalogue.list_shots(other.id)
    catalogue.set_decision(shot.id, Decision.KEEP, actor="web")
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")
    catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="promote")
    catalogue.set_decision(z.id, Decision.KEEP, actor="web")
    raf, jpg = catalogue.list_files(shot_id=shot.id)

    everything = catalogue.events()
    assert [e.id for e in everything] == sorted(e.id for e in everything)
    assert [e.action for e in everything] == [
        "roll_created",
        "roll_created",
        "decision_changed",
        "roll_state_changed",
        "stage_changed",
        "stage_changed",
        "decision_changed",
    ]
    assert [e.action for e in catalogue.events(roll_id=roll.id)] == [
        "roll_created",
        "decision_changed",
        "roll_state_changed",
        "stage_changed",
        "stage_changed",
    ]
    assert [e.action for e in catalogue.events(shot_id=shot.id)] == [
        "decision_changed",
        "stage_changed",
        "stage_changed",
    ]
    assert [e.file_id for e in catalogue.events(file_id=jpg.id)] == [jpg.id]
    assert [e.file_id for e in catalogue.events(shot_id=shot.id, file_id=raf.id)] == [raf.id]
    assert catalogue.events(roll_id=other.id, shot_id=shot.id) == []


# --- sharing the database with another process ---------------------------------------------


def test_a_write_while_another_process_holds_the_lock_is_reported_as_busy(db_path: Path) -> None:
    with Catalogue.open(db_path, timeout=0.05) as catalogue:
        with closing(sqlite3.connect(db_path, autocommit=True)) as other:
            other.execute("BEGIN IMMEDIATE")

            with pytest.raises(db.CatalogueBusyError) as caught:
                catalogue.create_roll("r", "test", [draft("a")], actor="ingest")

            other.execute("ROLLBACK")

        assert str(db_path) in caught.value.message
        assert caught.value.hint is not None
        assert catalogue.create_roll("r", "test", [draft("a")], actor="ingest").name == "r"


def test_a_commit_blocked_by_a_reader_rolls_back_and_leaves_the_store_usable(db_path: Path) -> None:
    with Catalogue.open(db_path, timeout=0.05) as catalogue:
        catalogue.create_roll("first", "test", [draft("a"), draft("b")], actor="ingest")
        before = snapshot(db_path)
        with closing(sqlite3.connect(db_path, autocommit=True)) as other:
            reader = other.execute("SELECT * FROM files")
            reader.fetchone()  # a half-read query holds a shared lock

            with pytest.raises(db.CatalogueBusyError):
                catalogue.create_roll("second", "test", [draft("c")], actor="ingest")

            reader.close()

        assert snapshot(db_path) == before
        assert (
            catalogue.create_roll("second", "test", [draft("c")], actor="ingest").name == "second"
        )


def test_a_read_while_another_process_holds_the_database_is_reported_as_busy(db_path: Path) -> None:
    with Catalogue.open(db_path, timeout=0.05) as catalogue:
        with closing(sqlite3.connect(db_path, autocommit=True)) as other:
            other.execute("BEGIN EXCLUSIVE")

            with pytest.raises(db.CatalogueBusyError):
                catalogue.list_rolls()

            other.execute("ROLLBACK")

        assert catalogue.list_rolls() == []


def test_a_database_fault_that_is_not_a_lock_is_not_reported_as_busy(
    catalogue: Catalogue, db_path: Path
) -> None:
    execute(db_path, "ALTER TABLE rolls RENAME TO gone")

    with pytest.raises(sqlite3.OperationalError, match="no such table") as caught:
        catalogue.list_rolls()

    assert not isinstance(caught.value, ImageRollError)


def test_a_failure_after_which_sqlite_rolled_back_by_itself_keeps_its_own_error(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    execute(
        db_path,
        "CREATE TRIGGER gives_up BEFORE INSERT ON events WHEN NEW.action = 'noted' "
        "BEGIN SELECT RAISE(ROLLBACK, 'the disk is full'); END",
    )
    before = snapshot(db_path)

    with pytest.raises(sqlite3.IntegrityError, match="the disk is full"):
        catalogue.record_event("noted", actor="ingest", roll_id=roll.id)

    assert snapshot(db_path) == before
    catalogue.record_event("seen", actor="ingest")
    assert catalogue.events()[-1].action == "seen"


# --- a disk or a database that refuses the write -------------------------------------------


def test_a_full_disk_is_an_error_with_a_hint_and_writes_nothing(db_path: Path) -> None:
    with Catalogue.open(db_path) as catalogue:
        catalogue.create_roll("first", "test", [draft("a")], actor="ingest")
        before = snapshot(db_path)
        # SQLite answers exactly as it does on a full disk once the file may not grow.
        connection = catalogue._connection
        pages = connection.execute("PRAGMA page_count").fetchone()[0]
        connection.execute(f"PRAGMA max_page_count = {pages}")
        many = [
            draft(f"shot-{number}", scanned(f"DCIM/{'x' * 200}-{number}.jpg"))
            for number in range(400)
        ]

        with pytest.raises(db.CatalogueFullError) as caught:
            catalogue.create_roll("second", "test", many, actor="ingest")

        error = caught.value
        assert isinstance(error, ImageRollError)
        assert str(db_path) in error.message
        assert "full" in error.message
        assert error.hint is not None
        assert "Free space" in error.hint
        assert isinstance(error.__cause__, sqlite3.OperationalError)
        assert "database or disk is full" in str(error.__cause__)
        assert snapshot(db_path) == before

        # With room again, the same store carries on.
        connection.execute("PRAGMA max_page_count = 1073741823")
        assert catalogue.create_roll("second", "test", many, actor="ingest").name == "second"


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_a_database_that_refuses_writes_is_an_error_with_a_hint(db_path: Path) -> None:
    Catalogue.open(db_path).close()
    db_path.chmod(0o444)
    try:
        with Catalogue.open(db_path) as catalogue:
            assert catalogue.list_rolls() == []  # reading still works

            with pytest.raises(db.CatalogueReadOnlyError) as caught:
                catalogue.create_roll("r", "test", [draft("a")], actor="ingest")
    finally:
        db_path.chmod(0o644)

    error = caught.value
    assert isinstance(error, ImageRollError)
    assert str(db_path) in error.message
    assert "read-only" in error.message
    assert error.hint is not None
    assert isinstance(error.__cause__, sqlite3.OperationalError)
    assert "readonly" in str(error.__cause__)


def test_the_kept_raws_are_the_first_of_each_kept_shot_under_review(catalogue: Catalogue) -> None:
    """The Edit view opens the first RAW file of a shot that has two."""
    first = scanned("A.RAF", kind=FileKind.RAW, format="raf")
    second = scanned("A.DNG", kind=FileKind.RAW, format="dng")
    two = draft("A", first, second, scanned("A.JPG"), shape=ShotShape.RAW_RENDERED)
    jpg = draft("B", scanned("B.JPG"), shape=ShotShape.RENDERED)
    roll = catalogue.create_roll("2026-12-09_x_01", "x", [two, jpg, raw_plus_jpeg("C")], actor="t")
    shots = {shot.key: shot.id for shot in catalogue.list_shots(roll.id)}
    for key in "AB":
        catalogue.set_decision(shots[key], Decision.KEEP, actor="t")
    stored = [f for f in catalogue.list_files(shot_id=shots["A"]) if f.kind is FileKind.RAW]
    assert catalogue.kept_raws() == [KeptRaw(roll.name, shots["A"], stored[0].sha256)]
    assert stored[0].sha256 != stored[1].sha256


def test_the_edited_raws_are_those_that_an_edit_reads_the_newest_edit_first(
    catalogue: Catalogue, db_path: Path
) -> None:
    alone = draft("D", scanned("D.RAF", kind=FileKind.RAW, format="raf"), shape=ShotShape.RAW)
    jpg = draft("E", scanned("E.JPG"), shape=ShotShape.RENDERED)
    pairs = [raw_plus_jpeg(key) for key in "ABC"]
    roll = catalogue.create_roll("2026-12-09_x_01", "x", [*pairs, alone, jpg], actor="t")
    shots = {shot.key: shot.id for shot in catalogue.list_shots(roll.id)}
    raws = {
        key: next(
            KeptRaw(roll.name, shot, each.sha256)
            for each in catalogue.list_files(shot_id=shot)
            if each.kind is FileKind.RAW
        )
        for key, shot in shots.items()
        if key != "E"
    }

    def save(key: str, edit: Edit | None) -> None:
        before = version_of(catalogue.edit_of(shots[key]))
        catalogue.set_edit(shots[key], edit, made_on=before, actor="t", action="t")

    assert catalogue.edited_raws() == []
    save("A", Edit(exposure=1))
    save("B", Edit(straighten=1))  # It reads the JPG.
    save("C", Edit(preset="Warm"))
    save("D", Edit(straighten=1))  # It has no JPG to read.
    save("E", Edit(exposure=1))  # And this one no RAW.
    assert catalogue.edited_raws() == [raws["D"], raws["C"], raws["A"]]
    save("A", Edit(exposure=2))
    save("D", None)
    assert catalogue.edited_raws() == [raws["A"], raws["C"]]
    # An edit that nobody can read is no reason to prepare anything, and keeps no other out.
    with closing(sqlite3.connect(db_path)) as plain, plain:
        plain.execute(
            "UPDATE edits SET document = '{\"exposure\": 999}' WHERE sha256 = ?",
            (raws["A"].sha256,),
        )
    assert catalogue.edited_raws() == [raws["C"]]
    catalogue.approve_roll(roll.id, lambda _: [], actor="t")
    assert catalogue.edited_raws() == []


def test_what_can_be_edited_is_told_and_refused_as_a_save_is(catalogue: Catalogue) -> None:
    video = draft("V", scanned("V.MOV", kind=FileKind.VIDEO, format="mov"), shape=ShotShape.VIDEO)
    roll = catalogue.create_roll("2026-12-09_x_01", "x", [raw_plus_jpeg("A"), video], actor="t")
    shots = {shot.key: shot.id for shot in catalogue.list_shots(roll.id)}
    found = catalogue.editable(shots["A"])
    assert found.raw is not None and found.rendered is not None
    with pytest.raises(NoEditPossibleError):
        catalogue.editable(shots["V"])
    catalogue.approve_roll(roll.id, lambda _: [], actor="t")
    with pytest.raises(RollNotReviewableError):
        catalogue.editable(shots["A"])
