"""``ingest/run.py``: a card or folder becomes a verified, catalogued, read-only roll."""

from __future__ import annotations

import errno
import os
import shutil
import signal
import subprocess
import sys
import threading
from collections import Counter, namedtuple
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import BinaryIO

import pytest

import image_roll.ingest
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileKind,
    FileMetadata,
    Roll,
    RollState,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue, DuplicateChecksumError
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.ingest import copy as copy_module
from image_roll.ingest import run as run_module
from image_roll.ingest.copy import UNFINISHED_SUFFIX, OnChunk
from image_roll.ingest.errors import (
    DestinationError,
    DestinationFullError,
    InterruptedRollError,
    MissingCopyError,
    SourceError,
    SourceNameError,
    SourceReadError,
    VerificationError,
)
from image_roll.ingest.run import (
    DUPLICATE_SKIPPED,
    IngestResult,
    Repair,
    format_size,
    ingest,
    is_housekeeping,
    source_slug,
)
from tests.catalogue.test_formats import camera_names_in
from tests.ingest.support import (
    FILE_MODE,
    FOLDER_MODE,
    ROLL,
    Crash,
    FailingReader,
    crash,
    entries,
    events,
    files_of,
    files_under,
    folder_times,
    lock,
    modes,
    rolls,
    shots_of,
    unlock,
)
from tests.support.rolls import (
    CAMERA_MAKE,
    CAMERA_MODEL,
    Card,
    FakeMetadataReader,
    make_card,
    tree_snapshot,
    write_jpeg,
)

INGEST_DIR = Path(image_roll.ingest.__file__).parent

unprivileged = pytest.mark.skipif(
    os.geteuid() == 0, reason="root ignores file modes, so nothing is refused"
)


def run(card: Card, settings: Settings, **options: object) -> IngestResult:
    """Ingest the card with its own fake metadata reader."""
    return ingest(card.root, settings, reader=card.metadata_reader, **options)  # type: ignore[arg-type]


def add_files(card: Card, files: Mapping[str, bytes]) -> None:
    """Write extra files onto the card and make it read-only again."""
    unlock(card.root)
    for rel_path, data in files.items():
        path = card.path(rel_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    lock(card.root)


def plain_folder(root: Path, files: Mapping[str, bytes]) -> Path:
    """A read-only source folder of plain files."""
    for rel_path, data in files.items():
        path = root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    root.mkdir(parents=True, exist_ok=True)
    lock(root)
    return root


def assert_nothing_ingested(settings: Settings) -> None:
    """No roll folder in the inbox and no row in the catalogue."""
    assert entries(settings.inbox) == [".incoming"]
    assert rolls(settings) == []
    assert files_of(settings) == []
    assert events(settings) == []


# --- criterion 1: every file copied byte for byte, catalogued and grouped -------------------


def test_ingest_copies_every_file_byte_for_byte_and_catalogues_it(
    card: Card, dataset: Settings
) -> None:
    result = run(card, dataset)

    assert result.roll is not None
    assert result.roll.name == ROLL
    assert result.roll.source == "ec-1"
    assert result.roll_path == dataset.inbox / ROLL
    # Same paths, sizes, checksums and modification times as on the card.
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)

    [roll] = rolls(dataset)
    assert (roll.name, roll.source, roll.state) == (ROLL, "ec-1", RollState.INGESTED)
    records = files_of(dataset, roll)
    on_card = tree_snapshot(card.root)
    assert {record.rel_path for record in records} == set(card.rel_paths)
    for record in records:
        size, digest, _ = on_card[record.rel_path.as_posix()]
        assert (record.size, record.sha256, record.stage) == (size, digest, Stage.INBOX)
        assert (dataset.inbox / roll.name / record.rel_path).is_file()
    # The folder holds exactly the files the catalogue lists.
    assert files_under(dataset.inbox / ROLL) == {record.rel_path for record in records}
    assert entries(dataset.incoming) == []


def test_ingest_reports_what_it_did(card: Card, dataset: Settings) -> None:
    result = run(card, dataset)

    shapes = Counter(shot.shape for shot in card.expected_shots)
    assert result.source == card.root
    assert result.files_found == len(card.files)
    assert result.files_copied == len(card.files)
    assert result.bytes_copied == sum(size for size, _, _ in tree_snapshot(card.root).values())
    assert dict(result.shots_by_shape) == dict(shapes)
    assert result.shots == len(card.expected_shots)
    assert result.videos == shapes[ShotShape.VIDEO] == 2
    assert result.duplicates == ()
    assert result.housekeeping == ()
    assert result.not_copied == ()
    assert result.finished == ()
    assert result.leftovers_removed == ()
    assert result.leftovers_kept == ()
    assert result.warnings == ()


@pytest.mark.parametrize("shape", list(ShotShape))
def test_ingest_groups_every_shot_shape_as_the_card_expects(
    shape: ShotShape, card: Card, dataset: Settings
) -> None:
    run(card, dataset)

    [roll] = rolls(dataset)
    expected = {shot.key: shot for shot in card.shots_of(shape)}
    assert expected, f"the card has no {shape} shot, so this proves nothing"
    catalogued = {shot.key: shot for shot in shots_of(dataset, roll) if shot.shape is shape}
    assert set(catalogued) == set(expected)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        for key, shot in catalogued.items():
            records = catalogue.list_files(shot_id=shot.id)
            assert {record.rel_path for record in records} == expected[key].rel_paths
            assert records[0].rel_path == expected[key].primary
            assert shot.decision is Decision.UNDECIDED


def test_every_file_lands_in_exactly_one_shot_and_keeps_its_metadata(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)

    [roll] = rolls(dataset)
    assert [shot.key for shot in shots_of(dataset, roll)] == [
        shot.key for shot in card.expected_shots
    ]
    by_path = {record.rel_path: record for record in files_of(dataset, roll)}
    assert len(by_path) == len(card.files)
    for file in card.files:
        record = by_path[file.rel_path]
        assert (record.kind, record.format, record.metadata) == (
            file.kind,
            file.format,
            file.metadata,
        )


def test_ingest_reads_metadata_from_the_copies_and_never_from_the_source(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)

    read = [path for call in card.metadata_reader.calls for path in call]
    assert len(read) == len(card.files)
    assert all(path.is_relative_to(dataset.incoming) for path in read)


def test_the_roll_is_logged_as_created_by_ingest(card: Card, dataset: Settings) -> None:
    run(card, dataset)

    [event] = events(dataset, "roll_created")
    assert event.actor == "ingest"
    assert event.detail == {
        "source": "ec-1",
        "shots": len(card.expected_shots),
        "files": len(card.files),
    }


# --- criterion 2: the source is never touched ----------------------------------------------


def test_ingest_leaves_a_read_only_source_untouched(card: Card, dataset: Settings) -> None:
    add_files(card, {".DS_Store": b"finder", "DCIM/100MEDIA/COPY.JPG": b"x"})
    before = (tree_snapshot(card.root), modes(card.root), folder_times(card.root))
    assert before[1]["DCIM/100MEDIA"] == FOLDER_MODE  # the card really is read-only

    run(card, dataset)
    run(card, dataset)  # a second run, which only reads and skips

    assert (tree_snapshot(card.root), modes(card.root), folder_times(card.root)) == before


# --- criterion 3: duplicates ---------------------------------------------------------------


def test_a_second_ingest_of_the_same_card_makes_no_roll_and_logs_every_skip(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)

    again = run(card, dataset)

    assert again.roll is None
    assert again.roll_path is None
    assert again.files_copied == 0
    assert again.files_found == len(card.files)
    assert {duplicate.rel_path for duplicate in again.duplicates} == set(card.rel_paths)
    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    assert entries(dataset.inbox) == [".incoming", ROLL]
    assert entries(dataset.incoming) == []
    on_card = tree_snapshot(card.root)
    skipped = events(dataset, DUPLICATE_SKIPPED)
    assert len(skipped) == len(card.files)
    for event in skipped:
        assert event.actor == "ingest"
        assert event.roll_id is None
        assert event.detail["sha256"] == on_card[event.detail["path"]][1]
        assert event.detail["reason"] == "already_catalogued"
        assert event.detail["source"] == str(card.root)
    assert {event.detail["path"] for event in skipped} == set(on_card)


def test_a_card_with_some_new_files_gets_a_roll_of_only_the_new_ones(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    new = {
        "DCIM/102MEDIA/IMG_0100.JPG": datetime(2026, 12, 13, 9, 0, 0),
        "DCIM/102MEDIA/IMG_0101.JPG": datetime(2026, 12, 13, 9, 5, 0),
    }
    unlock(card.root)
    for rel_path, taken in new.items():
        metadata = FileMetadata(capture_time=taken, make=CAMERA_MAKE, model=CAMERA_MODEL)
        write_jpeg(card.path(rel_path), seed=rel_path, metadata=metadata)
        card.metadata_reader.add(rel_path, metadata)
    lock(card.root)

    result = run(card, dataset)

    assert result.roll is not None
    assert result.roll.name == "2026-12-13_ec-1_01"
    assert result.files_copied == 2
    assert len(result.duplicates) == len(card.files)
    assert files_under(dataset.inbox / result.roll.name) == {PurePosixPath(rel) for rel in new}
    assert {record.rel_path for record in files_of(dataset, result.roll)} == {
        PurePosixPath(rel) for rel in new
    }
    assert [roll.name for roll in rolls(dataset)] == [ROLL, "2026-12-13_ec-1_01"]
    skipped = events(dataset, DUPLICATE_SKIPPED)
    assert len(skipped) == len(card.files)
    assert {event.roll_id for event in skipped} == {result.roll.id}


def test_two_identical_files_on_one_card_are_catalogued_once_and_the_repeat_is_named(
    card: Card, dataset: Settings
) -> None:
    original = PurePosixPath("DCIM/100MEDIA/IMG_0009.JPG")
    repeat = PurePosixPath("DCIM/101MEDIA/COPY_OF_0009.JPG")
    add_files(card, {repeat.as_posix(): card.path(original).read_bytes()})

    result = run(card, dataset)

    assert result.roll is not None
    assert result.files_copied == len(card.files)
    [duplicate] = result.duplicates
    assert (duplicate.rel_path, duplicate.same_as) == (repeat, original)
    assert files_under(dataset.inbox / ROLL) == set(card.rel_paths)
    assert {record.rel_path for record in files_of(dataset, result.roll)} == set(card.rel_paths)
    [event] = events(dataset, DUPLICATE_SKIPPED)
    assert event.roll_id == result.roll.id
    assert event.detail == {
        "path": repeat.as_posix(),
        "sha256": duplicate.sha256,
        "reason": "repeated_on_source",
        "same_as": original.as_posix(),
        "source": str(card.root),
    }


#: What a rating tool writes beside every photo it marks the same way: the same bytes each time.
SAME_SIDECAR = b"<x:xmpmeta><rdf:RDF><rdf:Description xmp:Rating='5'/></rdf:RDF></x:xmpmeta>\n"


def sidecars_by_shot(settings: Settings, roll: Roll) -> dict[str, list[str]]:
    """The names of the sidecars in each shot of a roll, by shot key."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return {
            shot.key: [
                record.rel_path.name
                for record in catalogue.list_files(shot_id=shot.id)
                if record.kind is FileKind.SIDECAR
            ]
            for shot in catalogue.list_shots(roll.id)
        }


def test_two_sidecars_with_the_same_bytes_each_stay_with_their_shot(
    card: Card, dataset: Settings
) -> None:
    add_files(
        card,
        {"DCIM/100MEDIA/IMG_0006.xmp": SAME_SIDECAR, "DCIM/100MEDIA/IMG_0009.xmp": SAME_SIDECAR},
    )

    result = run(card, dataset)

    assert result.roll is not None
    assert result.duplicates == ()
    assert result.files_copied == len(card.files) + 2
    sidecars = sidecars_by_shot(dataset, result.roll)
    assert sidecars["DCIM/100MEDIA/IMG_0006"] == ["IMG_0006.xmp"]
    assert sidecars["DCIM/100MEDIA/IMG_0009"] == ["IMG_0009.xmp"]
    assert (dataset.inbox / ROLL / "DCIM/100MEDIA/IMG_0009.xmp").read_bytes() == SAME_SIDECAR

    # A second insert of the same card skips them like every other file and adds no row.
    rows = len(files_of(dataset))

    again = run(card, dataset)

    assert again.roll is None
    assert len(again.duplicates) == len(card.files) + 2
    assert len(files_of(dataset)) == rows == len(card.files) + 2
    assert [roll.name for roll in rolls(dataset)] == [ROLL]


def test_a_sidecar_the_catalogue_holds_still_comes_along_with_a_new_photo(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    """Another card: the same sidecar bytes at the same path, beside a photo that is new."""
    add_files(card, {"DCIM/100MEDIA/IMG_0009.xmp": SAME_SIDECAR})
    run(card, dataset)
    other = make_card(tmp_path / "other", seed=1)
    (other.root / "DCIM/100MEDIA/IMG_0009.xmp").write_bytes(SAME_SIDECAR)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    assert result.roll is not None
    assert result.duplicates == ()
    assert sidecars_by_shot(dataset, result.roll)["DCIM/100MEDIA/IMG_0009"] == ["IMG_0009.xmp"]

    rows = len(files_of(dataset))

    again = ingest(other.root, dataset, reader=other.metadata_reader)

    assert again.roll is None
    assert len(again.duplicates) == len(other.files) + 1
    assert len(files_of(dataset)) == rows


@pytest.mark.parametrize("new_photo", [b"another photo", b"a photograph"])
def test_an_aae_with_the_letter_o_the_catalogue_holds_comes_along_with_a_new_photo(
    tmp_path: Path, dataset: Settings, new_photo: bytes
) -> None:
    """One rule decides whose sidecar it is, here and in the grouping (``docs/shots.md`` §1).

    The second photo has the path and the size of the first, or its path alone, so it is
    judged by the check before the copy and by the one after it.
    """
    names = "DCIM/100MEDIA/IMG_0009.HEIC", "DCIM/100MEDIA/IMG_O0009.aae"
    sources = [
        plain_folder(tmp_path / name, dict(zip(names, (photo, SAME_SIDECAR), strict=True)))
        for name, photo in (("first", b"a first shot"), ("second", new_photo))
    ]
    ingest(sources[0], dataset, reader=FakeMetadataReader())

    result = ingest(sources[1], dataset, reader=FakeMetadataReader())

    assert result.roll is not None
    assert result.duplicates == ()
    assert sidecars_by_shot(dataset, result.roll) == {"DCIM/100MEDIA/IMG_0009": ["IMG_O0009.aae"]}

    again = ingest(sources[1], dataset, reader=FakeMetadataReader())

    assert again.roll is None
    assert len(again.duplicates) == 2


@pytest.mark.parametrize("new_photo", [b"another photo", b"a photograph"])
def test_an_aae_of_a_known_photo_named_with_the_letter_o_stays_skipped_beside_a_new_photo(
    tmp_path: Path, dataset: Settings, new_photo: bytes
) -> None:
    """``IMG_O0009.aae`` belongs to ``IMG_O0009.HEIC`` where that is on the source."""
    folder = "DCIM/100MEDIA"
    known = {f"{folder}/IMG_O0009.HEIC": b"the O photo", f"{folder}/IMG_O0009.aae": SAME_SIDECAR}
    first = plain_folder(tmp_path / "first", {**known, f"{folder}/IMG_0009.HEIC": b"a first shot"})
    second = plain_folder(tmp_path / "second", {**known, f"{folder}/IMG_0009.HEIC": new_photo})
    ingest(first, dataset, reader=FakeMetadataReader())

    result = ingest(second, dataset, reader=FakeMetadataReader())

    assert result.roll is not None
    assert {duplicate.rel_path.name for duplicate in result.duplicates} == {
        "IMG_O0009.HEIC",
        "IMG_O0009.aae",
    }
    assert sidecars_by_shot(dataset, result.roll) == {f"{folder}/IMG_0009": []}


def test_an_empty_folder_makes_no_roll(tmp_path: Path, dataset: Settings) -> None:
    empty = plain_folder(tmp_path / "empty", {})

    result = ingest(empty, dataset, reader=FakeMetadataReader())

    assert result.roll is None
    assert result.files_found == 0
    assert result.duplicates == ()
    assert_nothing_ingested(dataset)
    assert entries(dataset.incoming) == []


# --- what is left out ----------------------------------------------------------------------


def test_housekeeping_files_are_left_out_and_counted(card: Card, dataset: Settings) -> None:
    add_files(
        card,
        {
            ".DS_Store": b"finder",
            "DCIM/100MEDIA/.DS_Store": b"finder again",
            "DCIM/100MEDIA/._IMG_0001.JPG": b"resource fork",
            "DCIM/101MEDIA/Thumbs.db": b"thumbnails",
            ".Trashes/501/deleted.jpg": b"in the trash",
            "System Volume Information/IndexerVolumeGuid": b"guid",
        },
    )

    result = run(card, dataset)

    assert set(result.housekeeping) == {
        PurePosixPath(".DS_Store"),
        PurePosixPath("DCIM/100MEDIA/.DS_Store"),
        PurePosixPath("DCIM/100MEDIA/._IMG_0001.JPG"),
        PurePosixPath("DCIM/101MEDIA/Thumbs.db"),
        PurePosixPath(".Trashes"),
        PurePosixPath("System Volume Information"),
    }
    assert result.files_copied == len(card.files)
    assert result.not_copied == ()
    assert files_under(dataset.inbox / ROLL) == set(card.rel_paths)
    assert {record.rel_path for record in files_of(dataset)} == set(card.rel_paths)


@pytest.mark.parametrize(
    ("name", "is_file", "expected"),
    [
        (".DS_Store", True, True),
        (".ds_store", True, True),
        ("._IMG_0001.JPG", True, True),
        ("Thumbs.db", True, True),
        ("THUMBS.DB", True, True),
        ("ehthumbs.db", True, True),
        ("desktop.ini", True, True),
        (".metadata_never_index", True, True),
        (".Trashes", False, True),
        (".Trashes", True, True),
        (".Trash-1000", False, True),
        (".Spotlight-V100", False, True),
        (".fseventsd", False, True),
        (".TemporaryItems", False, True),
        (".DocumentRevisions-V100", False, True),
        ("System Volume Information", False, True),
        ("$RECYCLE.BIN", False, True),
        # Everything else is ingested, however odd it looks.
        ("IMG_0001.JPG", True, False),
        ("DS_Store", True, False),
        (".DS_Store.jpg", True, False),
        ("._", True, False),
        ("._folder", False, False),
        (".hidden", True, False),
        (".Trash-me", False, False),
        ("Thumbs.db.bak", True, False),
        ("DCIM", False, False),
        ("MISC", False, False),
        ("INDEX.DAT", True, False),
    ],
)
def test_the_housekeeping_list_is_short_and_exact(name: str, is_file: bool, expected: bool) -> None:
    assert is_housekeeping(name, is_file=is_file) is expected


def test_an_unknown_file_is_ingested_never_dropped(card: Card, dataset: Settings) -> None:
    unknown = {
        "DCIM/MISC/INDEX.DAT": b"the camera's own index",
        "DCIM/CAMERA_SETTINGS": b"no extension at all",
        "DCIM/.hidden_note": b"a dot-file that is no housekeeping",
        "DCIM/100MEDIA/._": b"too short to be a resource fork",
    }
    add_files(card, unknown)

    result = run(card, dataset)

    assert result.housekeeping == ()
    assert result.files_copied == len(card.files) + len(unknown)
    by_path = {record.rel_path: record for record in files_of(dataset)}
    for rel_path, data in unknown.items():
        record = by_path[PurePosixPath(rel_path)]
        assert record.kind is FileKind.OTHER
        assert (dataset.inbox / ROLL / rel_path).read_bytes() == data
    assert result.shots_by_shape[ShotShape.OTHER] == 2 + len(unknown)


def test_symlinks_and_special_files_are_named_and_never_copied(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.jpg").write_bytes(b"not on the card")
    unlock(card.root)
    card.path("DCIM/100MEDIA/LINK.JPG").symlink_to(card.path("DCIM/100MEDIA/IMG_0009.JPG"))
    card.path("elsewhere").symlink_to(outside, target_is_directory=True)
    card.path("DCIM/dangling").symlink_to(tmp_path / "nowhere")
    os.mkfifo(card.path("DCIM/pipe"))
    lock(card.root)

    result = run(card, dataset)

    reasons = {entry.rel_path.as_posix(): entry.reason for entry in result.not_copied}
    assert set(reasons) == {"DCIM/100MEDIA/LINK.JPG", "elsewhere", "DCIM/dangling", "DCIM/pipe"}
    assert "symbolic link" in reasons["DCIM/100MEDIA/LINK.JPG"]
    assert "symbolic link" in reasons["elsewhere"]
    assert "symbolic link" in reasons["DCIM/dangling"]
    assert "special file" in reasons["DCIM/pipe"]
    assert result.files_copied == len(card.files)
    assert files_under(dataset.inbox / ROLL) == set(card.rel_paths)
    assert not any(path.is_symlink() for path in (dataset.inbox / ROLL).rglob("*"))
    assert {record.rel_path for record in files_of(dataset)} == set(card.rel_paths)


def test_a_name_that_is_not_text_is_named_and_never_copied(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A name with bytes that are not UTF-8 cannot go into the catalogue."""
    # Python shows the byte 0xE9 in a file name as the stand-in character U+DCE9.
    assert run_module._is_text("IMG_0009.JPG")
    assert run_module._is_text("café-カメラ.jpg")
    assert not run_module._is_text("caf\udce9.jpg")
    assert run_module._printable("DCIM/caf\udce9.jpg") == "DCIM/caf\\udce9.jpg"
    assert run_module._printable("DCIM/café.jpg") == "DCIM/café.jpg"
    # The test machine's filesystem may refuse such a name, so two real names stand in.
    monkeypatch.setattr(
        run_module, "_is_text", lambda name: name not in {"IMG_0009.JPG", "101MEDIA"}
    )

    result = run(card, dataset)

    reasons = {entry.rel_path.as_posix(): entry.reason for entry in result.not_copied}
    assert set(reasons) == {"DCIM/100MEDIA/IMG_0009.JPG", "DCIM/101MEDIA"}
    assert all("not valid UTF-8" in reason for reason in reasons.values())
    kept = {
        rel_path
        for rel_path in card.rel_paths
        if rel_path.name != "IMG_0009.JPG" and "101MEDIA" not in rel_path.parts
    }
    assert files_under(dataset.inbox / ROLL) == kept
    assert {record.rel_path for record in files_of(dataset)} == kept


# --- the roll name -------------------------------------------------------------------------


def test_source_option_names_the_roll(card: Card, dataset: Settings) -> None:
    result = run(card, dataset, source_name="holiday-2026")

    assert result.roll is not None
    assert result.roll.name == "2026-12-11_holiday-2026_01"
    assert result.roll.source == "holiday-2026"
    assert (dataset.inbox / "2026-12-11_holiday-2026_01").is_dir()


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("", "it is empty"),
        ("X100", "a roll name cannot carry 'X'"),
        ("two words", "a roll name cannot carry ' '"),
        ("under_score", "a roll name cannot carry '_'"),
        ("slash/y", "a roll name cannot carry '/'"),
        ("dot.ted.", "a roll name cannot carry '.'"),
        ("é!", "a roll name cannot carry '!', 'é'"),
        ("-leading", "it starts with a hyphen"),
        ("a" * 41, "it is 41 characters long and the limit is 40"),
    ],
)
def test_an_unusable_source_name_is_refused_before_anything_is_read(
    name: str, why: str, card: Card, dataset: Settings
) -> None:
    with pytest.raises(SourceNameError) as caught:
        run(card, dataset, source_name=name)

    assert repr(name) in caught.value.message
    assert why in caught.value.message
    assert caught.value.hint
    assert "lower-case letters, digits and hyphens" in caught.value.hint
    assert card.metadata_reader.calls == []
    assert_nothing_ingested(dataset)


def test_the_counter_takes_the_next_number_for_the_same_date_and_source(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    second = make_card(tmp_path / "second-card", seed=1)
    third = make_card(tmp_path / "third-card", seed=2)

    names = [
        run(each, dataset).roll.name  # type: ignore[union-attr]
        for each in (card, second, third)
    ]

    assert names == [ROLL, "2026-12-11_ec-1_02", "2026-12-11_ec-1_03"]
    assert entries(dataset.inbox) == [".incoming", *names]
    assert tree_snapshot(dataset.inbox / names[1]) == tree_snapshot(second.root)


def test_the_counter_skips_a_name_taken_by_a_folder_the_catalogue_does_not_know(
    card: Card, dataset: Settings
) -> None:
    (dataset.inbox / ROLL).mkdir()
    (dataset.inbox / "2026-12-11_ec-1_07").mkdir()
    (dataset.inbox / "2026-12-11_other_09").mkdir()

    result = run(card, dataset)

    assert result.roll is not None
    assert result.roll.name == "2026-12-11_ec-1_08"
    assert entries(dataset.inbox / ROLL) == []


def test_the_counter_skips_the_name_of_a_retired_roll(
    tmp_path: Path, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A finished roll has left the catalogue and the inbox. Its name stays taken: the
    preview cache, ``_rejected`` and the retired record are keyed by it."""
    first = run(card, dataset).roll
    assert first is not None
    assert first.name == ROLL
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(first.id, RollState.APPROVED, actor="promote")
        for shot in catalogue.list_shots(first.id):
            catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="promote")
        catalogue.set_roll_state(first.id, RollState.NOTHING_KEPT, actor="promote")
        catalogue.close_roll(first.id, actor="close")
        later = datetime.now(UTC) + REJECT_RETENTION + timedelta(days=1)
        for each in catalogue.deletable_files(later):
            catalogue.mark_deleted(each.file_id, now=later, actor="sweep")
        catalogue.retire_roll(first.id, actor="sweep")
        assert catalogue.list_rolls() == []
    for parent, _, _ in os.walk(dataset.inbox / ROLL):
        Path(parent).chmod(0o755)
    shutil.rmtree(dataset.inbox / ROLL)
    assert entries(dataset.inbox) == [".incoming"]
    second = make_card(tmp_path / "second-card", seed=1)
    real = Catalogue.create_roll
    tried: list[str] = []

    def noting_the_name(
        self: Catalogue, name: str, source: str, shots: Sequence[ShotDraft], *, actor: str
    ) -> Roll:
        tried.append(name)
        return real(self, name, source, shots, actor=actor)

    monkeypatch.setattr(Catalogue, "create_roll", noting_the_name)

    result = run(second, dataset)

    # The retired name is never offered to the catalogue, which would refuse it.
    assert tried == ["2026-12-11_ec-1_02"]
    assert result.roll is not None
    assert result.roll.name == "2026-12-11_ec-1_02"
    assert entries(dataset.inbox) == [".incoming", "2026-12-11_ec-1_02"]
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        assert [retired.name for retired in catalogue.list_retired_rolls()] == [ROLL]
        assert [roll.name for roll in catalogue.list_rolls()] == ["2026-12-11_ec-1_02"]


def test_a_roll_with_no_capture_times_is_dated_by_the_day_of_the_run(
    tmp_path: Path, dataset: Settings
) -> None:
    folder = plain_folder(tmp_path / "scans", {"a/one.jpg": b"one", "b/two.tif": b"two"})

    result = ingest(folder, dataset, reader=FakeMetadataReader(), today=date(2027, 1, 5))

    assert result.roll is not None
    assert result.roll.name == "2027-01-05_unknown_01"
    assert result.roll.source == "unknown"
    assert files_under(dataset.inbox / result.roll.name) == {
        PurePosixPath("a/one.jpg"),
        PurePosixPath("b/two.tif"),
    }


def test_the_date_of_the_run_defaults_to_today(tmp_path: Path, dataset: Settings) -> None:
    folder = plain_folder(tmp_path / "scans", {"one.jpg": b"one"})

    result = ingest(folder, dataset, reader=FakeMetadataReader())

    assert result.roll is not None
    assert result.roll.name == f"{date.today().isoformat()}_unknown_01"


@pytest.mark.parametrize(
    ("models", "expected"),
    [
        (["Zeta 9", "Zeta 9", "Alpha 1"], "zeta-9"),
        (["Zeta 9", "Alpha 1"], "alpha-1"),  # a tie resolves alphabetically
        (["Zeta 9", None, None], "zeta-9"),  # files that name no model do not vote
        ([None, None], "unknown"),
    ],
)
def test_the_source_is_a_slug_of_the_commonest_model(
    models: Sequence[str | None], expected: str, tmp_path: Path, dataset: Settings
) -> None:
    reader = FakeMetadataReader()
    files: dict[str, bytes] = {}
    for number, model in enumerate(models):
        files[f"shot{number}.jpg"] = f"picture {number}".encode()
        reader.add(f"shot{number}.jpg", FileMetadata(model=model))
    folder = plain_folder(tmp_path / "mixed", files)

    result = ingest(folder, dataset, reader=reader, today=date(2027, 1, 5))

    assert result.roll is not None
    assert result.roll.name == f"2027-01-05_{expected}_01"


@pytest.mark.parametrize(
    ("model", "slug"),
    [
        ("EC-1", "ec-1"),
        ("Example Phone 15 Pro", "example-phone-15-pro"),
        ("  MODEL__7 (Mark II)  ", "model-7-mark-ii"),
        ("Caméra Zoé", "camera-zoe"),
        ("カメラ", "unknown"),
        ("---", "unknown"),
        ("", "unknown"),
        (None, "unknown"),
        ("A" * 60, "a" * 40),
        ("abc " * 20, "abc-abc-abc-abc-abc-abc-abc-abc-abc-abc"),
    ],
)
def test_source_slug(model: str | None, slug: str) -> None:
    assert source_slug(model) == slug


@pytest.mark.parametrize(
    ("count", "text"),
    [
        (0, "0 bytes"),
        (999, "999 bytes"),
        (1000, "1.0 kB"),
        (81_340, "81.3 kB"),
        (5_250_000, "5.2 MB"),
        (64_000_000_000, "64.0 GB"),
        (2_500_000_000_000, "2.5 TB"),
    ],
)
def test_format_size(count: int, text: str) -> None:
    assert format_size(count) == text


@pytest.mark.parametrize("module", sorted(path.name for path in INGEST_DIR.glob("*.py")))
def test_no_camera_make_or_model_appears_in_ingest_code(module: str) -> None:
    """README rule 3: ingest names no camera. The source slug comes from the files."""
    assert camera_names_in((INGEST_DIR / module).read_text(encoding="utf-8")) == []


# --- criterion 6: the roll is read-only ----------------------------------------------------


@unprivileged
def test_the_roll_folder_and_everything_in_it_is_read_only(card: Card, dataset: Settings) -> None:
    result = run(card, dataset)

    assert result.roll_path is not None
    found = modes(result.roll_path)
    assert set(found) == {".", "DCIM", "DCIM/100MEDIA", "DCIM/101MEDIA", *tree_snapshot(card.root)}
    for rel_path, mode in found.items():
        is_folder = (result.roll_path / rel_path).is_dir()
        assert mode == (FOLDER_MODE if is_folder else FILE_MODE), rel_path
    with pytest.raises(PermissionError):
        (result.roll_path / "new.jpg").write_bytes(b"added later")
    with pytest.raises(PermissionError):
        (result.roll_path / "DCIM/100MEDIA/IMG_0009.JPG").open("ab")
    with pytest.raises(PermissionError):
        (result.roll_path / "DCIM/100MEDIA/IMG_0009.JPG").unlink()


def test_a_filesystem_that_ignores_modes_is_a_warning(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "chmod", lambda self, mode: None)

    result = run(card, dataset)

    assert result.roll is not None
    [warning] = result.warnings
    assert ROLL in warning
    assert "read-only" in warning

    # Every later run tries again, says so again, and claims no repair it did not make.
    again = run(card, dataset)

    assert again.finished == ()
    assert again.warnings == (warning,)


def refuse_chmod_under(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A filesystem that answers ``chmod`` with an error, as some network mounts do."""
    real = Path.chmod

    def refused(self: Path, mode: int, *, follow_symlinks: bool = True) -> None:
        if folder in self.parents:
            raise PermissionError(errno.EPERM, "Operation not permitted", str(self))
        real(self, mode, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "chmod", refused)


def test_a_filesystem_that_refuses_chmod_is_a_warning_and_no_later_ingest_is_stopped(
    tmp_path: Path, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    repeat = "DCIM/101MEDIA/COPY_OF_0009.JPG"
    add_files(card, {repeat: card.path("DCIM/100MEDIA/IMG_0009.JPG").read_bytes()})
    refuse_chmod_under(dataset.inbox, monkeypatch)

    result = run(card, dataset)

    # The roll is complete: the run says so, warns, and logs the skip it made.
    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == {
        rel_path: entry
        for rel_path, entry in tree_snapshot(card.root).items()
        if rel_path != repeat
    }
    [warning] = result.warnings
    assert ROLL in warning
    assert "read-only" in warning
    assert [event.detail["path"] for event in events(dataset, DUPLICATE_SKIPPED)] == [repeat]

    # The next card is read and ingested, with the same warning for the first roll.
    other = make_card(tmp_path / "other", seed=1)

    second = ingest(other.root, dataset, reader=other.metadata_reader)

    assert second.roll is not None
    assert tree_snapshot(dataset.inbox / second.roll.name) == tree_snapshot(other.root)
    assert second.finished == ()
    assert len(second.warnings) == 2
    assert second.warnings[0] == warning


def test_an_interrupted_roll_on_a_filesystem_that_ignores_modes_is_moved_with_a_warning(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    monkeypatch.setattr(Path, "chmod", lambda self, mode: None)

    result = run(card, dataset)

    [finished] = result.finished
    assert (finished.name, finished.repair) == (roll.name, Repair.MOVED)
    assert finished.path == dataset.inbox / roll.name
    assert len(result.warnings) == 1
    assert tree_snapshot(dataset.inbox / roll.name) == tree_snapshot(card.root)


# --- criterion 4: a copy that fails verification -------------------------------------------


def corrupt_copies_of(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Flip a byte of the copy of ``name`` after it is written and before it is verified."""
    real = copy_module._write_copy

    def write_then_corrupt(
        source: Path, destination: Path, on_chunk: OnChunk | None = None
    ) -> tuple[str, int]:
        result = real(source, destination, on_chunk)
        if source.name == name:
            data = bytearray(destination.read_bytes())
            data[len(data) // 2] ^= 0xFF
            destination.write_bytes(data)
        return result

    monkeypatch.setattr(copy_module, "_write_copy", write_then_corrupt)


def test_a_copy_that_fails_verification_aborts_and_leaves_no_roll_and_no_rows(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = tree_snapshot(card.root)
    with monkeypatch.context() as patch:
        corrupt_copies_of(patch, "IMG_0008.RAF")

        with pytest.raises(VerificationError) as caught:
            run(card, dataset)

    assert str(card.path("DCIM/100MEDIA/IMG_0008.RAF")) in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)
    # The copies made before the failure stay under .incoming. The bad copy is gone.
    [work] = entries(dataset.incoming)
    left = files_under(dataset.incoming / work)
    assert left
    assert left < set(card.rel_paths)
    assert PurePosixPath("DCIM/100MEDIA/IMG_0008.RAF") not in left
    # The file copied while the bad copy was read back is gone too: no unfinished copy is left.
    assert not [path for path in left if copy_module.is_unfinished(path.name)]
    assert not [
        path
        for path in (dataset.incoming / work).rglob("*")
        if copy_module.is_unfinished(path.name)
    ]
    assert str(dataset.incoming / work) in caught.value.hint
    assert tree_snapshot(card.root) == before

    # The same ingest again, with nothing in its way, completes and clears the leftover.
    result = run(card, dataset)

    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == before
    assert result.leftovers_removed == (dataset.incoming / work,)
    assert entries(dataset.incoming) == []


def test_a_failed_verification_of_the_first_file_leaves_no_work_folder(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = min(card.rel_paths, key=PurePosixPath.as_posix)
    corrupt_copies_of(monkeypatch, first.name)

    with pytest.raises(VerificationError) as caught:
        run(card, dataset)

    assert str(card.path(first)) in caught.value.message
    assert entries(dataset.incoming) == []
    assert_nothing_ingested(dataset)


# --- criterion 5 and the crash points ------------------------------------------------------


def pull_card_while_copying(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """The one read of ``name``, the copy's, fails partway."""
    real = copy_module._open_source
    opened: Counter[str] = Counter()

    def open_source(path: Path) -> BinaryIO | FailingReader:
        opened[path.name] += 1
        handle = real(path)
        if path.name == name and opened[path.name] == 1:
            return FailingReader(handle, good_reads=0)
        return handle

    monkeypatch.setattr(copy_module, "_open_source", open_source)


def test_a_read_failure_during_the_copy_leaves_a_partial_folder_under_incoming_only(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = tree_snapshot(card.root)
    with monkeypatch.context() as patch:
        pull_card_while_copying(patch, "IMG_0006.RAF")

        with pytest.raises(SourceReadError) as caught:
            run(card, dataset)

    assert str(card.path("DCIM/100MEDIA/IMG_0006.RAF")) in caught.value.message
    assert "Input/output error" in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)
    [work] = entries(dataset.incoming)
    assert work.startswith("ingest-")
    partial = tree_snapshot(dataset.incoming / work)
    assert partial  # some files were copied before the failure
    assert PurePosixPath("DCIM/100MEDIA/IMG_0006.RAF") not in files_under(dataset.incoming / work)
    # Every file in the partial folder is a complete, verified copy.
    assert all(before[rel_path] == entry for rel_path, entry in partial.items())

    # The next run for the same source completes.
    result = run(card, dataset)

    assert result.roll is not None
    assert result.roll.name == ROLL
    assert result.files_copied == len(card.files)
    assert tree_snapshot(dataset.inbox / ROLL) == before
    assert {record.rel_path for record in files_of(dataset)} == set(card.rel_paths)
    assert result.leftovers_removed == (dataset.incoming / work,)
    assert entries(dataset.incoming) == []
    assert tree_snapshot(card.root) == before


def test_a_run_killed_during_the_copy_leaves_a_partial_folder_and_the_next_run_completes(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = copy_module.start_copy
    copied: list[Path] = []

    def killed_at_the_tenth_file(
        source: Path,
        destination: Path,
        *,
        sha256: str | None = None,
        on_chunk: OnChunk | None = None,
    ) -> copy_module.Unverified:
        if len(copied) == 9:
            raise Crash
        copied.append(destination)
        return real(source, destination, sha256=sha256, on_chunk=on_chunk)

    with monkeypatch.context() as patch:
        patch.setattr("image_roll.ingest.run.start_copy", killed_at_the_tenth_file)
        with pytest.raises(Crash):
            run(card, dataset)

    assert_nothing_ingested(dataset)
    [work] = entries(dataset.incoming)
    assert len(files_under(dataset.incoming / work)) == 9

    result = run(card, dataset)

    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)
    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    assert entries(dataset.incoming) == []


def test_a_truncated_file_left_by_a_killed_run_is_never_taken_for_a_copy(
    card: Card, dataset: Settings
) -> None:
    killed = dataset.incoming / "ingest-killed"
    whole = PurePosixPath("DCIM/100MEDIA/IMG_0001.JPG")
    cut = PurePosixPath("DCIM/100MEDIA/IMG_0001.RAF")
    (killed / whole).parent.mkdir(parents=True)
    (killed / whole).write_bytes(card.path(whole).read_bytes())
    (killed / cut).write_bytes(card.path(cut).read_bytes()[:700])

    result = run(card, dataset)

    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)
    # The leftover holds bytes the catalogue does not know, so it is kept and named.
    [leftover] = result.leftovers_kept
    assert leftover.path == killed
    assert cut.as_posix() in leftover.reason
    assert result.leftovers_removed == ()
    assert (killed / cut).stat().st_size == 700
    assert (killed / whole).is_file()


def test_a_copy_left_unfinished_by_a_killed_run_is_removed_with_its_leftover(
    card: Card, dataset: Settings
) -> None:
    killed = dataset.incoming / "ingest-killed"
    whole = PurePosixPath("DCIM/100MEDIA/IMG_0001.JPG")
    cut = PurePosixPath("DCIM/100MEDIA/IMG_0001.RAF")
    (killed / whole).parent.mkdir(parents=True)
    (killed / whole).write_bytes(card.path(whole).read_bytes())
    (killed / f"{cut}{UNFINISHED_SUFFIX}").write_bytes(card.path(cut).read_bytes()[:700])

    result = run(card, dataset)

    # The unfinished file counts as no copy at all: it neither keeps the folder nor is ingested.
    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)
    assert result.leftovers_removed == (killed,)
    assert result.leftovers_kept == ()
    assert not killed.exists()


def test_ingesting_a_leftover_never_catalogues_an_unfinished_copy(
    card: Card, dataset: Settings
) -> None:
    """The advice for a kept leftover, followed: only whole files become part of a roll."""
    dead = dataset.incoming / "ingest-dead"
    unfinished = PurePosixPath(f"DCIM/HALF.JPG{UNFINISHED_SUFFIX}")
    (dead / "DCIM").mkdir(parents=True)
    (dead / "DCIM" / "ONLY_COPY.JPG").write_bytes(b"the only copy of this photo")
    (dead / unfinished).write_bytes(b"half a pho")

    result = ingest(dead, dataset, reader=FakeMetadataReader(), today=date(2027, 1, 5))

    assert result.roll is not None
    assert (result.files_found, result.files_copied) == (1, 1)
    [left] = result.not_copied
    assert left.rel_path == unfinished
    assert "unfinished" in left.reason
    assert [record.rel_path for record in files_of(dataset)] == [
        PurePosixPath("DCIM/ONLY_COPY.JPG")
    ]
    assert files_under(dataset.inbox / result.roll.name) == {PurePosixPath("DCIM/ONLY_COPY.JPG")}
    assert (dead / unfinished).read_bytes() == b"half a pho"  # this run's source is never touched

    later = run(card, dataset)

    assert later.leftovers_removed == (dead,)


def test_a_leftover_that_holds_only_an_unfinished_copy_is_kept_and_never_offered_for_ingest(
    card: Card, dataset: Settings
) -> None:
    starting = dataset.incoming / "ingest-starting"
    (starting / "DCIM").mkdir(parents=True)
    (starting / "DCIM" / f"IMG_0001.JPG{UNFINISHED_SUFFIX}").write_bytes(b"half a pho")

    result = run(card, dataset)

    # A run that is copying its first file looks the same, so the folder stays.
    assert result.leftovers_removed == ()
    [kept] = result.leftovers_kept
    assert kept.path == starting
    assert "unfinished" in kept.reason
    assert "image-roll ingest" not in kept.advice
    assert (starting / "DCIM" / f"IMG_0001.JPG{UNFINISHED_SUFFIX}").is_file()


#: An ingest in a process of its own that kills itself while it writes one file. Arguments:
#: the source, the dataset, and the name of the file to die in.
_KILLED_RUN = """
import os, signal, sys
from pathlib import Path
from image_roll.config import Settings
from image_roll.ingest import copy
from image_roll.ingest.run import ingest

source, dataset, victim = sys.argv[1:]
copy.CHUNK = 256
real_open = Path.open


class DiesHalfway:
    def __init__(self, handle):
        self._handle = handle

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._handle.close()

    def __getattr__(self, name):
        return getattr(self._handle, name)

    def write(self, chunk):
        self._handle.write(chunk)
        if self._handle.tell() >= 512:
            self._handle.flush()
            os.kill(os.getpid(), signal.SIGKILL)


def opened(self, mode="r", *args, **kwargs):
    handle = real_open(self, mode, *args, **kwargs)
    return DiesHalfway(handle) if mode == "wb" and self.name.startswith(victim) else handle


Path.open = opened
ingest(Path(source), Settings(photos_root=Path(dataset)), reader=object())
"""


def test_a_run_killed_for_real_in_the_middle_of_a_file_leaves_no_file_that_passes_for_whole(
    card: Card, dataset: Settings
) -> None:
    """SIGKILL: no handler and no cleanup runs, in a process of its own."""
    victim = PurePosixPath("DCIM/100MEDIA/IMG_0006.RAF")

    killed = subprocess.run(
        [sys.executable, "-c", _KILLED_RUN, str(card.root), str(dataset.photos_root), victim.name],
        capture_output=True,
        check=False,
    )

    assert killed.returncode == -signal.SIGKILL, killed.stderr.decode()
    assert_nothing_ingested(dataset)
    [work] = entries(dataset.incoming)
    on_card = tree_snapshot(card.root)
    left = tree_snapshot(dataset.incoming / work)
    cut = f"{victim}{UNFINISHED_SUFFIX}"
    assert 0 < left[cut][0] < on_card[victim.as_posix()][0]  # the file was cut short
    assert victim.as_posix() not in left
    # Every file that carries a whole name is a whole, verified copy. Beside the cut file
    # there can be one more unfinished copy: the file before it, killed while read back.
    whole = {path: entry for path, entry in left.items() if not copy_module.is_unfinished(path)}
    assert all(on_card[rel_path] == entry for rel_path, entry in whole.items())
    assert len(left) - len(whole) in (1, 2)

    result = run(card, dataset)

    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == on_card
    assert result.leftovers_removed == (dataset.incoming / work,)
    assert {record.rel_path: record.size for record in files_of(dataset)} == {
        PurePosixPath(rel_path): size for rel_path, (size, _, _) in on_card.items()
    }


def test_a_leftover_whose_files_are_all_catalogued_is_removed(
    card: Card, dataset: Settings
) -> None:
    old = dataset.incoming / "ingest-old"
    for rel_path in card.rel_paths[:5]:
        (old / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (old / rel_path).write_bytes(card.path(rel_path).read_bytes())

    result = run(card, dataset)

    assert result.leftovers_removed == (old,)
    assert result.leftovers_kept == ()
    assert not old.exists()


def test_a_leftover_with_no_file_in_it_is_left_alone(card: Card, dataset: Settings) -> None:
    starting = dataset.incoming / "ingest-starting"
    (starting / "DCIM").mkdir(parents=True)
    (dataset.incoming / "a-stray-file").write_bytes(b"not a folder")

    result = run(card, dataset)

    assert result.leftovers_removed == ()
    assert result.leftovers_kept == ()
    assert (starting / "DCIM").is_dir()
    assert (dataset.incoming / "a-stray-file").read_bytes() == b"not a folder"


def test_ingesting_a_leftover_folder_rescues_its_files_and_never_deletes_the_source(
    card: Card, dataset: Settings
) -> None:
    """A card died halfway: the verified copies under .incoming are the only ones left."""
    dead = dataset.incoming / "ingest-dead"
    (dead / "DCIM").mkdir(parents=True)
    (dead / "DCIM" / "ONLY_COPY.JPG").write_bytes(b"the only copy of this photo")

    result = ingest(dead, dataset, reader=FakeMetadataReader(), today=date(2027, 1, 5))

    assert result.roll is not None
    rescued = dataset.inbox / result.roll.name / "DCIM" / "ONLY_COPY.JPG"
    assert rescued.read_bytes() == b"the only copy of this photo"
    # The folder was this run's source, so this run leaves it where it is.
    assert (dead / "DCIM" / "ONLY_COPY.JPG").is_file()
    assert result.leftovers_removed == ()
    [kept] = result.leftovers_kept
    assert kept.path == dead

    # A later run sees that every file in it is catalogued and removes it.
    later = run(card, dataset)

    assert later.leftovers_removed == (dead,)
    assert not dead.exists()


def test_a_crash_before_the_catalogue_write_leaves_no_rows_and_the_next_run_makes_the_roll(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "create_roll", crash)
        with pytest.raises(Crash):
            run(card, dataset)

    assert_nothing_ingested(dataset)
    assert entries(dataset.incoming) == [ROLL]  # complete, named, and not catalogued

    result = run(card, dataset)

    assert result.roll is not None
    assert result.roll.name == "2026-12-11_ec-1_02"  # the old folder still held the first name
    assert tree_snapshot(dataset.inbox / result.roll.name) == tree_snapshot(card.root)
    assert result.leftovers_removed == (dataset.incoming / ROLL,)
    assert entries(dataset.incoming) == []
    assert entries(dataset.inbox) == [".incoming", "2026-12-11_ec-1_02"]


def test_a_crash_between_the_catalogue_write_and_the_rename_is_finished_by_the_next_run(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_move_into_inbox", crash)
        with pytest.raises(Crash):
            run(card, dataset)

    # Catalogued, and every catalogued file exists under .incoming/<roll>. Nothing in the inbox.
    [roll] = rolls(dataset)
    assert roll.name == ROLL
    assert entries(dataset.inbox) == [".incoming"]
    assert files_under(dataset.incoming / ROLL) == {
        record.rel_path for record in files_of(dataset, roll)
    }

    result = run(card, dataset)

    assert result.roll is None  # nothing new: the card's files are all catalogued
    [finished] = result.finished
    assert (finished.name, finished.repair) == (ROLL, Repair.MOVED)
    assert (finished.shots, finished.videos) == (len(card.expected_shots), 2)
    assert [each.name for each in rolls(dataset)] == [ROLL]
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)
    assert files_under(dataset.inbox / ROLL) == {
        record.rel_path for record in files_of(dataset, roll)
    }
    assert set(modes(dataset.inbox / ROLL).values()) == {FILE_MODE, FOLDER_MODE}
    assert entries(dataset.incoming) == []
    assert entries(dataset.inbox) == [".incoming", ROLL]

    assert run(card, dataset).finished == ()  # and there is nothing left to finish


def test_a_crash_before_the_roll_is_read_only_is_repaired_by_the_next_run(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_make_read_only", crash)
        with pytest.raises(Crash):
            run(card, dataset)

    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    assert modes(dataset.inbox / ROLL)["."] & 0o222  # complete, in the inbox, still writable

    result = run(card, dataset)

    assert result.roll is None
    [finished] = result.finished
    assert (finished.name, finished.repair) == (ROLL, Repair.MADE_READ_ONLY)
    assert set(modes(dataset.inbox / ROLL).values()) == {FILE_MODE, FOLDER_MODE}
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)

    assert run(card, dataset).finished == ()


def test_a_roll_past_review_is_not_looked_at_again(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_make_read_only", crash)
        with pytest.raises(Crash):
            run(card, dataset)
    [roll] = rolls(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")

    assert run(card, dataset).finished == ()


def interrupted_before_the_rename(
    card: Card, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> Roll:
    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_move_into_inbox", crash)
        with pytest.raises(Crash):
            run(card, settings)
    [roll] = rolls(settings)
    return roll


def test_an_interrupted_roll_that_lost_a_file_is_not_moved(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    (dataset.incoming / roll.name / "DCIM/101MEDIA/DATA0001.BIN").unlink()

    with pytest.raises(InterruptedRollError) as caught:
        run(card, dataset)

    assert roll.name in caught.value.message
    assert "DCIM/101MEDIA/DATA0001.BIN" in caught.value.message
    assert caught.value.hint
    assert entries(dataset.inbox) == [".incoming"]
    assert entries(dataset.incoming) == [roll.name]


def test_an_interrupted_roll_with_a_file_the_catalogue_does_not_list_is_not_moved(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    (dataset.incoming / roll.name / "DCIM" / "stray.jpg").write_bytes(b"who put this here")

    with pytest.raises(InterruptedRollError) as caught:
        run(card, dataset)

    assert "DCIM/stray.jpg" in caught.value.message
    assert entries(dataset.inbox) == [".incoming"]


def test_an_interrupted_roll_with_a_file_of_the_wrong_size_is_not_moved(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    with (dataset.incoming / roll.name / "DCIM/100MEDIA/IMG_0012.MP4").open("ab") as handle:
        handle.write(b"extra bytes")

    with pytest.raises(InterruptedRollError) as caught:
        run(card, dataset)

    assert "DCIM/100MEDIA/IMG_0012.MP4" in caught.value.message
    assert entries(dataset.inbox) == [".incoming"]


def test_an_interrupted_roll_is_not_moved_over_a_folder_already_in_the_inbox(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    (dataset.inbox / roll.name).mkdir()
    (dataset.inbox / roll.name / "someone-elses.jpg").write_bytes(b"in the way")

    with pytest.raises(InterruptedRollError) as caught:
        run(card, dataset)

    assert str(dataset.inbox / roll.name) in caught.value.message
    assert entries(dataset.inbox / roll.name) == ["someone-elses.jpg"]
    assert len(files_under(dataset.incoming / roll.name)) == len(card.files)


def test_an_interrupted_roll_is_finished_whatever_state_the_roll_is_in(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Analysis may have run on the catalogue rows before the folder reached the inbox."""
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.ANALYSED, actor="test")

    result = run(card, dataset)

    assert [(finished.name, finished.repair) for finished in result.finished] == [
        (roll.name, Repair.MOVED)
    ]
    assert tree_snapshot(dataset.inbox / roll.name) == tree_snapshot(card.root)


def test_an_interrupted_roll_with_many_differences_names_the_first_few(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roll = interrupted_before_the_rename(card, dataset, monkeypatch)
    for rel_path in card.rel_paths[:5]:
        (dataset.incoming / roll.name / rel_path).unlink()

    with pytest.raises(InterruptedRollError) as caught:
        run(card, dataset)

    assert f"{card.rel_paths[0]} is missing" in caught.value.message
    assert f"{card.rel_paths[2]} is missing and 2 more" in caught.value.message
    assert str(card.rel_paths[3]) not in caught.value.message


def test_moving_a_roll_that_another_run_already_moved_is_not_an_error(tmp_path: Path) -> None:
    final = tmp_path / "00_inbox" / ROLL
    final.mkdir(parents=True)
    (final / "IMG_0001.JPG").write_bytes(b"already here")

    run_module._move_into_inbox(tmp_path / "00_inbox" / ".incoming" / ROLL, final)

    assert entries(final) == ["IMG_0001.JPG"]


def test_a_roll_that_cannot_be_moved_into_the_inbox_says_where_its_files_are(
    tmp_path: Path,
) -> None:
    pending = tmp_path / "00_inbox" / ".incoming" / ROLL
    final = tmp_path / "00_inbox" / ROLL
    for folder in (pending, final):
        folder.mkdir(parents=True)
        (folder / "IMG_0001.JPG").write_bytes(b"a file")

    with pytest.raises(InterruptedRollError) as caught:
        run_module._move_into_inbox(pending, final)

    assert ROLL in caught.value.message
    assert str(pending) in caught.value.message
    assert caught.value.hint is not None
    assert str(final) in caught.value.hint
    assert entries(pending) == ["IMG_0001.JPG"]


def test_a_work_folder_changed_before_the_catalogue_write_stops_the_run(
    card: Card, dataset: Settings
) -> None:
    class MeddlingReader:
        """Reads metadata, and deletes one copy and adds a stray file while it is at it."""

        def read(self, paths: Sequence[Path]) -> dict[Path, FileMetadata]:
            victim = next(path for path in paths if path.name == "IMG_0012.MP4")
            victim.unlink()
            (victim.parent / "stray.jpg").write_bytes(b"not from the card")
            return card.metadata_reader.read(paths)

    with pytest.raises(DestinationError) as caught:
        ingest(card.root, dataset, reader=MeddlingReader())

    assert "DCIM/100MEDIA/IMG_0012.MP4 is missing" in caught.value.message
    assert "DCIM/100MEDIA/stray.jpg is not one of the roll's files" in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)


@unprivileged
def test_a_dataset_that_refuses_a_work_folder_is_a_destination_error(
    card: Card, dataset: Settings
) -> None:
    dataset.incoming.chmod(0o555)
    try:
        with pytest.raises(DestinationError) as caught:
            run(card, dataset)
    finally:
        dataset.incoming.chmod(0o755)

    assert str(dataset.incoming) in caught.value.message
    assert "Permission denied" in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)


def test_a_leftover_holding_a_link_is_kept(card: Card, dataset: Settings) -> None:
    odd = dataset.incoming / "ingest-odd"
    odd.mkdir()
    (odd / "IMG_0009.JPG").write_bytes(card.path("DCIM/100MEDIA/IMG_0009.JPG").read_bytes())
    (odd / "link-to-a-folder").symlink_to(card.root, target_is_directory=True)

    result = run(card, dataset)

    [kept] = result.leftovers_kept
    assert (kept.path, kept.reason) == (odd, "link-to-a-folder is not in the catalogue")
    assert (odd / "IMG_0009.JPG").is_file()


@unprivileged
def test_a_leftover_with_a_file_that_cannot_be_read_is_kept(card: Card, dataset: Settings) -> None:
    closed = dataset.incoming / "ingest-closed"
    closed.mkdir()
    (closed / "IMG_0009.JPG").write_bytes(card.path("DCIM/100MEDIA/IMG_0009.JPG").read_bytes())
    (closed / "IMG_0009.JPG").chmod(0)

    result = run(card, dataset)

    [kept] = result.leftovers_kept
    assert (kept.path, kept.reason) == (closed, "IMG_0009.JPG is not in the catalogue")
    assert result.roll is not None  # the run itself succeeded


@unprivileged
def test_a_redundant_leftover_that_cannot_be_removed_is_reported_and_the_run_succeeds(
    card: Card, dataset: Settings
) -> None:
    stuck = dataset.incoming / "ingest-stuck"
    (stuck / "DCIM").mkdir(parents=True)
    (stuck / "DCIM" / "IMG_0009.JPG").write_bytes(
        card.path("DCIM/100MEDIA/IMG_0009.JPG").read_bytes()
    )
    (stuck / "DCIM").chmod(0o555)
    try:
        result = run(card, dataset)
    finally:
        (stuck / "DCIM").chmod(0o755)

    assert result.roll is not None
    assert result.leftovers_removed == ()
    [kept] = result.leftovers_kept
    assert kept.path == stuck
    assert "could not be removed" in kept.reason
    assert "safe to remove by hand" in kept.advice


# --- a catalogued file must be on the dataset before a run relies on it --------------------


def remove_roll_folder(settings: Settings, name: str) -> None:
    """Take a roll's folder off the dataset and keep its rows, as a snapshot rollback does."""
    unlock(settings.inbox / name)
    shutil.rmtree(settings.inbox / name)


def lost_its_name(card: Card, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A roll is catalogued, and the rename to its name did not last: its only copies sit
    under a work name, where nothing in the catalogue points."""
    roll = interrupted_before_the_rename(card, settings, monkeypatch)
    lost = settings.incoming / "ingest-lostname"
    (settings.incoming / roll.name).rename(lost)
    return lost


def test_a_card_whose_catalogued_copies_are_gone_stops_the_run_and_skips_nothing(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    remove_roll_folder(dataset, ROLL)
    before = tree_snapshot(card.root)

    with pytest.raises(MissingCopyError) as caught:
        run(card, dataset)

    error = caught.value
    assert str(card.root) in error.message
    assert f"{len(card.files)} of its files" in error.message
    assert f"roll {ROLL}" in error.message
    assert "missing from the dataset" in error.message
    assert error.hint is not None
    assert "do not format" in error.hint
    assert str(dataset.inbox / ROLL) in error.hint
    # Nothing was copied, no file was skipped as a duplicate and no roll was made.
    assert entries(dataset.inbox) == [".incoming"]
    assert entries(dataset.incoming) == []
    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    assert events(dataset, DUPLICATE_SKIPPED) == []
    assert tree_snapshot(card.root) == before


@pytest.mark.parametrize("damage", ["removed", "cut short"])
def test_one_catalogued_copy_that_is_gone_or_cut_short_stops_the_run_before_any_copy(
    damage: str, card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    victim = dataset.inbox / ROLL / "DCIM/100MEDIA/IMG_0009.JPG"
    unlock(dataset.inbox / ROLL)
    if damage == "removed":
        victim.unlink()
    else:
        victim.write_bytes(victim.read_bytes()[:10])
    lock(dataset.inbox / ROLL)
    add_files(card, {"DCIM/102MEDIA/NEW.BIN": b"a file the catalogue has never seen"})
    inbox = tree_snapshot(dataset.inbox)

    with pytest.raises(MissingCopyError) as caught:
        run(card, dataset)

    assert "1 of its files" in caught.value.message
    assert f"{ROLL}/DCIM/100MEDIA/IMG_0009.JPG" in caught.value.message
    # The card's new file waits too: a roll from this card would make the card look done.
    assert tree_snapshot(dataset.inbox) == inbox
    assert entries(dataset.incoming) == []
    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    assert events(dataset, DUPLICATE_SKIPPED) == []


def test_a_leftover_that_holds_a_catalogued_rolls_only_copies_is_never_removed(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    lost = lost_its_name(card, dataset, monkeypatch)
    before = tree_snapshot(lost)
    assert before == tree_snapshot(card.root)

    with pytest.raises(MissingCopyError) as caught:
        run(card, dataset)

    assert f"roll {ROLL}" in caught.value.message
    assert caught.value.hint is not None
    assert str(dataset.incoming / ROLL) in caught.value.hint
    assert tree_snapshot(lost) == before
    assert entries(dataset.inbox) == [".incoming"]

    # The hint, followed: under the roll's own name the folder is checked and finished.
    lost.rename(dataset.incoming / ROLL)

    result = run(card, dataset)

    assert [(finished.name, finished.repair) for finished in result.finished] == [
        (ROLL, Repair.MOVED)
    ]
    assert result.roll is None
    assert tree_snapshot(dataset.inbox / ROLL) == before


def test_another_cards_run_keeps_such_a_leftover_and_says_which_roll_is_missing(
    tmp_path: Path, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    lost = lost_its_name(card, dataset, monkeypatch)
    before = tree_snapshot(lost)
    other = make_card(tmp_path / "other", seed=1)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    # The other card shares no file with the missing roll, so it is ingested in full.
    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / result.roll.name) == tree_snapshot(other.root)
    assert result.leftovers_removed == ()
    [kept] = result.leftovers_kept
    assert kept.path == lost
    assert f"roll {ROLL}" in kept.reason
    assert "missing" in kept.reason
    assert str(dataset.incoming / ROLL) in kept.advice
    assert tree_snapshot(lost) == before
    assert result.rolls_missing == (ROLL,)
    [warning] = result.warnings
    assert ROLL in warning
    assert "missing from the dataset" in warning


def test_a_roll_removed_by_hand_is_named_on_every_run_and_stops_no_other_card(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    remove_roll_folder(dataset, ROLL)
    other = make_card(tmp_path / "other", seed=1)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    assert result.roll is not None
    assert result.files_copied == len(other.files)
    assert result.rolls_missing == (ROLL,)
    [warning] = result.warnings
    assert str(dataset.inbox / ROLL) in warning

    again = ingest(other.root, dataset, reader=other.metadata_reader)

    assert again.roll is None
    assert again.rolls_missing == (ROLL,)


def test_a_copy_in_the_rolls_pending_folder_counts_while_another_run_finishes_it(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    interrupted_before_the_rename(card, dataset, monkeypatch)
    # Another run is between its catalogue write and its rename: this run leaves the roll alone.
    monkeypatch.setattr(run_module, "_finish_interrupted", lambda settings, catalogue: ([], [], []))

    result = run(card, dataset)

    assert result.roll is None
    assert len(result.duplicates) == len(card.files)
    assert len(files_under(dataset.incoming / ROLL)) == len(card.files)


@pytest.mark.parametrize("stage", [Stage.REJECTED, Stage.PROMOTED, Stage.UPLOADED])
def test_a_second_ingest_skips_files_at_every_stage_while_the_roll_is_in_the_inbox(
    stage: Stage, card: Card, dataset: Settings
) -> None:
    first = run(card, dataset)
    assert first.roll is not None
    route = (Stage.PROMOTED, Stage.UPLOADED) if stage is Stage.UPLOADED else (stage,)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        # A file's stage changes only while its roll is approved.
        catalogue.set_roll_state(first.roll.id, RollState.APPROVED, actor="test")
        for shot in catalogue.list_shots(first.roll.id):
            for step in route:
                catalogue.move_shot_files(shot.id, step, actor="test")

    again = run(card, dataset)

    assert again.roll is None
    assert len(again.duplicates) == len(card.files)
    assert again.rolls_missing == ()
    assert again.warnings == ()


# --- two runs at once ----------------------------------------------------------------------


def test_two_runs_at_once_use_separate_work_folders_and_both_finish(
    tmp_path: Path, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cards = {
        "run-a": make_card(tmp_path / "card-a", seed=1),
        "run-b": make_card(tmp_path / "card-b", seed=2),
    }
    both_copying = threading.Barrier(2, timeout=30)
    work_folders: dict[str, set[str]] = {}
    real = copy_module.start_copy

    def meet_then_copy(
        source: Path,
        destination: Path,
        *,
        sha256: str | None = None,
        on_chunk: OnChunk | None = None,
    ) -> copy_module.Unverified:
        name = threading.current_thread().name
        if name not in work_folders:
            work_folders[name] = set()
            both_copying.wait()  # neither run copies until both have a work folder
        work_folders[name].add(destination.relative_to(dataset.incoming).parts[0])
        return real(source, destination, sha256=sha256, on_chunk=on_chunk)

    monkeypatch.setattr("image_roll.ingest.run.start_copy", meet_then_copy)
    results: dict[str, IngestResult] = {}
    failures: list[BaseException] = []

    def one_run(name: str) -> None:
        try:
            results[name] = run(cards[name], dataset)
        except BaseException as error:
            failures.append(error)

    threads = [threading.Thread(target=one_run, args=(name,), name=name) for name in cards]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert failures == []
    assert len(work_folders["run-a"]) == len(work_folders["run-b"]) == 1
    assert work_folders["run-a"].isdisjoint(work_folders["run-b"])
    names = {name: result.roll.name for name, result in results.items() if result.roll}
    assert sorted(names.values()) == ["2026-12-11_ec-1_01", "2026-12-11_ec-1_02"]
    for name, roll_name in names.items():
        assert tree_snapshot(dataset.inbox / roll_name) == tree_snapshot(cards[name].root)
    assert entries(dataset.incoming) == []
    assert len(files_of(dataset)) == 2 * len(cards["run-a"].files)


def test_a_roll_name_taken_in_the_catalogue_meanwhile_gets_the_next_counter(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Catalogue.create_roll
    calls: list[str] = []

    def another_run_wins_the_name(
        self: Catalogue, name: str, source: str, shots: Sequence[ShotDraft], *, actor: str
    ) -> Roll:
        calls.append(name)
        if len(calls) == 1:
            with Catalogue.open(dataset.catalogue_db) as other:
                real(other, name, source, [], actor="another-run")
        return real(self, name, source, shots, actor=actor)

    monkeypatch.setattr(Catalogue, "create_roll", another_run_wins_the_name)

    result = run(card, dataset)

    assert calls == [ROLL, "2026-12-11_ec-1_02"]
    assert result.roll is not None
    assert result.roll.name == "2026-12-11_ec-1_02"
    assert tree_snapshot(dataset.inbox / "2026-12-11_ec-1_02") == tree_snapshot(card.root)
    assert entries(dataset.incoming) == []
    assert not (dataset.inbox / ROLL).exists()


def test_a_roll_name_taken_under_incoming_meanwhile_gets_the_next_counter(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = run_module._next_roll_name
    taken: list[str] = []

    def another_run_claims_it_first(*args: object, **kwargs: object) -> str:
        name: str = real(*args, **kwargs)  # type: ignore[arg-type]
        if not taken:
            taken.append(name)
            (dataset.incoming / name).mkdir()
            (dataset.incoming / name / "theirs.jpg").write_bytes(b"another run's file")
        return name

    monkeypatch.setattr(run_module, "_next_roll_name", another_run_claims_it_first)

    result = run(card, dataset)

    assert taken == [ROLL]
    assert result.roll is not None
    assert result.roll.name == "2026-12-11_ec-1_02"
    assert tree_snapshot(dataset.inbox / "2026-12-11_ec-1_02") == tree_snapshot(card.root)
    # The other run's folder was not touched.
    assert entries(dataset.incoming / ROLL) == ["theirs.jpg"]
    assert [kept.path for kept in result.leftovers_kept] == [dataset.incoming / ROLL]


def test_a_roll_name_that_is_never_free_stops_the_run_with_the_copies_kept(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "NAME_ATTEMPTS", 3)
    real = Catalogue.create_roll

    def always_taken(
        self: Catalogue, name: str, source: str, shots: Sequence[ShotDraft], *, actor: str
    ) -> Roll:
        with Catalogue.open(dataset.catalogue_db) as other:
            real(other, name, source, [], actor="another-run")
        return real(self, name, source, shots, actor=actor)

    monkeypatch.setattr(Catalogue, "create_roll", always_taken)

    with pytest.raises(DestinationError) as caught:
        run(card, dataset)

    assert "roll name" in caught.value.message
    assert caught.value.hint
    [work] = entries(dataset.incoming)
    assert len(files_under(dataset.incoming / work)) == len(card.files)
    assert files_of(dataset) == []


def test_a_file_catalogued_by_another_run_meanwhile_fails_safely_and_a_rerun_completes(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Catalogue.create_roll
    taken: list[ShotDraft] = []

    def another_run_has_one_shot(
        self: Catalogue, name: str, source: str, shots: Sequence[ShotDraft], *, actor: str
    ) -> Roll:
        if not taken:
            taken.append(shots[0])
            # The other run has copied its files, catalogued them, and not yet renamed.
            for scanned in shots[0].files:
                theirs = dataset.incoming / "2026-12-11_twin_01" / scanned.rel_path
                theirs.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(card.path(scanned.rel_path), theirs)
            with Catalogue.open(dataset.catalogue_db) as other:
                real(other, "2026-12-11_twin_01", "twin", [shots[0]], actor="another-run")
        return real(self, name, source, shots, actor=actor)

    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "create_roll", another_run_has_one_shot)
        with pytest.raises(DuplicateChecksumError) as caught:
            run(card, dataset)

    assert caught.value.hint is not None
    assert "Run the ingest again" in caught.value.hint
    assert [roll.name for roll in rolls(dataset)] == ["2026-12-11_twin_01"]
    assert entries(dataset.inbox) == [".incoming"]

    result = run(card, dataset)

    theirs = {scanned.rel_path for scanned in taken[0].files}
    assert [finished.name for finished in result.finished] == ["2026-12-11_twin_01"]
    assert result.roll is not None
    assert files_under(dataset.inbox / result.roll.name) == set(card.rel_paths) - theirs
    assert {duplicate.rel_path for duplicate in result.duplicates} == theirs
    assert entries(dataset.incoming) == []


# --- errors a person can meet --------------------------------------------------------------


def test_a_source_that_does_not_exist_is_an_error_with_a_hint(
    tmp_path: Path, dataset: Settings
) -> None:
    with pytest.raises(SourceError) as caught:
        ingest(tmp_path / "no-card-here", dataset, reader=FakeMetadataReader())

    assert str(tmp_path / "no-card-here") in caught.value.message
    assert "no such folder" in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)


def test_a_source_that_is_a_file_is_an_error(card: Card, dataset: Settings) -> None:
    with pytest.raises(SourceError) as caught:
        ingest(card.path("DCIM/100MEDIA/IMG_0009.JPG"), dataset, reader=card.metadata_reader)

    assert "not a folder" in caught.value.message
    assert caught.value.hint


@unprivileged
def test_a_source_folder_that_cannot_be_read_is_an_error(tmp_path: Path, dataset: Settings) -> None:
    closed = tmp_path / "closed"
    closed.mkdir()
    closed.chmod(0)
    try:
        with pytest.raises(SourceError) as caught:
            ingest(closed, dataset, reader=FakeMetadataReader())
    finally:
        closed.chmod(0o755)

    assert str(closed) in caught.value.message
    assert "cannot be read" in caught.value.message
    assert caught.value.hint


def test_a_source_that_holds_the_dataset_is_refused(card: Card, dataset: Settings) -> None:
    with pytest.raises(SourceError) as caught:
        ingest(dataset.photos_root.parent, dataset, reader=card.metadata_reader)

    assert str(dataset.photos_root) in caught.value.message
    assert "inside it" in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)


def test_a_dataset_that_is_not_set_up_is_an_error_that_names_init(
    card: Card, tmp_path: Path
) -> None:
    unmounted = Settings(photos_root=tmp_path / "not-mounted")

    with pytest.raises(DestinationError) as caught:
        run(card, unmounted)

    assert str(unmounted.incoming) in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll init" in caught.value.hint
    assert not unmounted.photos_root.exists()  # nothing was created on the wrong disk


def test_a_dataset_without_a_catalogue_is_an_error_that_names_init(
    card: Card, settings: Settings
) -> None:
    with pytest.raises(DestinationError) as caught:
        run(card, settings)

    assert str(settings.catalogue_db) in caught.value.message
    assert caught.value.hint is not None
    assert "image-roll init" in caught.value.hint
    assert not settings.catalogue_db.exists()


@unprivileged
def test_a_file_that_cannot_be_read_stops_the_run_and_the_copies_before_it_wait(
    card: Card, dataset: Settings
) -> None:
    """A new file is read once, by the copy (ADR-0015), so the run stops there."""
    locked = card.path("DCIM/100MEDIA/IMG_0007.RAF")
    locked.chmod(0)

    with pytest.raises(SourceReadError) as caught:
        run(card, dataset)

    assert str(locked) in caught.value.message
    assert caught.value.hint
    assert_nothing_ingested(dataset)
    [work] = entries(dataset.incoming)
    assert str(dataset.incoming / work) in caught.value.hint
    left = tree_snapshot(dataset.incoming / work)
    assert left
    assert "DCIM/100MEDIA/IMG_0007.RAF" not in left
    # Readable again, the card is ingested whole and the copies of the failed run go.
    locked.chmod(FILE_MODE)
    on_card = tree_snapshot(card.root)
    assert all(on_card[rel_path] == entry for rel_path, entry in left.items())

    result = run(card, dataset)

    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)
    assert result.leftovers_removed == (dataset.incoming / work,)


@unprivileged
def test_a_known_file_that_cannot_be_read_stops_the_run_before_anything_is_copied(
    card: Card, dataset: Settings
) -> None:
    """A card inserted again: its files are read before the copy (``docs/ingest.md`` §3.3)."""
    run(card, dataset)
    add_files(card, {"DCIM/102MEDIA/NEW.BIN": b"a file the catalogue has never seen"})
    locked = card.path("DCIM/100MEDIA/IMG_0007.RAF")
    locked.chmod(0)

    with pytest.raises(SourceReadError) as caught:
        run(card, dataset)

    assert str(locked) in caught.value.message
    assert entries(dataset.incoming) == []
    assert [roll.name for roll in rolls(dataset)] == [ROLL]


@unprivileged
def test_a_folder_that_cannot_be_read_stops_the_run_and_is_never_skipped(
    card: Card, dataset: Settings
) -> None:
    closed = card.path("DCIM/101MEDIA")
    closed.chmod(0)
    try:
        with pytest.raises(SourceReadError) as caught:
            run(card, dataset)
    finally:
        closed.chmod(FOLDER_MODE)

    assert str(closed) in caught.value.message
    assert caught.value.hint
    assert entries(dataset.incoming) == []
    assert_nothing_ingested(dataset)


def test_new_files_that_do_not_fit_stop_the_run_before_the_copy(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = namedtuple("usage", "total used free")
    asked: list[Path] = []

    def nearly_full(path: Path) -> object:
        asked.append(Path(path))
        return usage(total=10_000_000, used=9_990_000, free=10_000)

    monkeypatch.setattr(shutil, "disk_usage", nearly_full)

    with pytest.raises(DestinationFullError) as caught:
        run(card, dataset)

    assert asked == [dataset.incoming]
    assert "10.0 kB is free" in caught.value.message
    needed = sum(size for size, _, _ in tree_snapshot(card.root).values())
    assert f"{needed / 1000:.1f} kB" in caught.value.message
    assert str(dataset.photos_root) in caught.value.message
    assert caught.value.hint
    assert entries(dataset.incoming) == []
    assert_nothing_ingested(dataset)


def test_a_missing_exiftool_stops_the_run_before_anything_is_copied(
    card: Card, dataset: Settings, tmp_path: Path
) -> None:
    settings = replace(dataset, exiftool=str(tmp_path / "no-such-exiftool"))

    with pytest.raises(ImageRollError) as caught:
        ingest(card.root, settings)

    assert "no-such-exiftool" in caught.value.message
    assert caught.value.hint is not None
    assert "IMAGE_ROLL_EXIFTOOL" in caught.value.hint
    assert entries(dataset.incoming) == []
    assert_nothing_ingested(dataset)


def test_a_reader_that_fails_after_the_copy_leaves_the_copies_and_no_rows(
    card: Card, dataset: Settings
) -> None:
    class BrokenReader:
        def read(self, paths: Sequence[Path]) -> dict[Path, FileMetadata]:
            raise ImageRollError("Couldn't read file metadata: exiftool stopped.", hint="Retry.")

    with pytest.raises(ImageRollError) as caught:
        ingest(card.root, dataset, reader=BrokenReader())

    assert "exiftool stopped" in caught.value.message
    assert_nothing_ingested(dataset)
    [work] = entries(dataset.incoming)
    assert len(files_under(dataset.incoming / work)) == len(card.files)

    result = run(card, dataset)

    assert result.roll is not None
    assert result.leftovers_removed == (dataset.incoming / work,)


def test_a_write_failure_during_the_copy_names_the_file_and_the_partial_folder(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = copy_module._write_copy

    def disk_fills_up(
        source: Path, destination: Path, on_chunk: OnChunk | None = None
    ) -> tuple[str, int]:
        if source.name == "IMG_0004.JPG":
            raise DestinationError(
                f"Couldn't write {destination}: No space left on device.", hint="Free space."
            )
        return real(source, destination, on_chunk)

    monkeypatch.setattr(copy_module, "_write_copy", disk_fills_up)

    with pytest.raises(DestinationError) as caught:
        run(card, dataset)

    [work] = entries(dataset.incoming)
    assert "IMG_0004.JPG" in caught.value.message
    assert caught.value.hint is not None
    assert str(dataset.incoming / work) in caught.value.hint
    assert_nothing_ingested(dataset)


def test_a_disk_that_fills_during_the_first_file_leaves_no_work_folder(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(descriptor: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)

    with pytest.raises(DestinationError) as caught:
        run(card, dataset)

    assert "No space left on device" in caught.value.message
    assert entries(dataset.incoming) == []  # the first file failed, so no folder is left


# --- the real metadata reader --------------------------------------------------------------


@pytest.mark.requires_exiftool
def test_ingest_with_the_real_exiftool_reader(card: Card, dataset: Settings) -> None:
    settings = replace(dataset, exiftool=os.environ.get("IMAGE_ROLL_EXIFTOOL", "exiftool"))

    result = ingest(card.root, settings)

    assert result.roll is not None
    assert result.roll.name == ROLL  # the date and the model come from the files' own EXIF
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)
    by_path = {record.rel_path: record for record in files_of(dataset, result.roll)}
    assert set(by_path) == set(card.rel_paths)
    for file in card.files:
        if file.format not in {"jpeg", "heic"}:
            continue  # the card's RAW and video files are fake bytes with no metadata
        read = by_path[file.rel_path].metadata
        assert (read.capture_time, read.make, read.model) == (
            file.metadata.capture_time,
            file.metadata.make,
            file.metadata.model,
        ), file.rel_path
        assert (read.width, read.height) == (file.metadata.width, file.metadata.height)
    # Every file is in exactly one shot, and a RAW still pairs with its rendered file.
    shots = shots_of(dataset, result.roll)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        grouped = [
            record.rel_path for shot in shots for record in catalogue.list_files(shot_id=shot.id)
        ]
    assert sorted(grouped) == sorted(card.rel_paths)
    pair = next(shot for shot in shots if shot.key == "DCIM/100MEDIA/IMG_0001")
    assert pair.shape is ShotShape.RAW_RENDERED
    assert (pair.make, pair.model) == (CAMERA_MAKE, CAMERA_MODEL)


def test_the_sweep_never_removes_a_roll_another_run_catalogued_after_it_listed_the_rolls(
    tmp_path: Path, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two runs at once: B lists the rolls, A commits its roll, B sweeps before A's rename."""

    class Killed(BaseException):
        pass

    def die(pending: Path, final: Path) -> None:
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_move_into_inbox", die)
        with pytest.raises(Killed):
            run(card, dataset)
    pending = dataset.incoming / ROLL
    before = tree_snapshot(pending)
    assert before == tree_snapshot(card.root)
    other = tmp_path / "other-card"
    other.mkdir()

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        # What run B read before run A's commit.
        monkeypatch.setattr(catalogue, "list_rolls", list)
        removed, kept = run_module._sweep_leftovers(dataset, catalogue, other)

    assert removed == []
    assert tree_snapshot(pending) == before
    [leftover] = kept
    assert leftover.path == pending
    assert f"roll {ROLL}" in leftover.reason
