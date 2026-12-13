"""A card with a ``DCIM`` folder is ingested through that folder only (``docs/ingest.md`` §2.1).

The files are made up. The layout is the one a camera card has: the pictures in
``DCIM``, and the camera's own logs, index databases and firmware folder beside it.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
from pathlib import Path, PurePosixPath

import pytest

from image_roll.config import Settings
from image_roll.ingest import cli as ingest_cli
from image_roll.ingest.run import IngestResult, ingest
from tests.ingest.support import entries, files_of, lock, rolls, unlock
from tests.support.rolls import FakeMetadataReader, tree_snapshot

CARD_FILES: dict[str, bytes] = {
    "DCIM/100_CAM/DSC00001.JPG": b"jpeg one",
    "DCIM/100_CAM/DSC00001.RAF": b"raw one",
    "DCIM/100_CAM/DSC00002.MOV": b"movie two",
    "ACTIVITY/26120600.LOG": b"log of the first day",
    "FFDB/FFDB_CAM_0001.db": b"index database",
    "FFDB/FFXFER.DAT": b"transfer data",
    "UPD/CAM/.keep": b"",
}
DCIM_PATHS = {
    PurePosixPath("DCIM/100_CAM/DSC00001.JPG"),
    PurePosixPath("DCIM/100_CAM/DSC00001.RAF"),
    PurePosixPath("DCIM/100_CAM/DSC00002.MOV"),
}


def make_folder(root: Path, files: Mapping[str, bytes]) -> Path:
    """A read-only folder of plain files, as a card is mounted."""
    for rel_path, data in files.items():
        path = root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    lock(root)
    return root


def add(root: Path, rel_path: str, data: bytes) -> None:
    unlock(root)
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    lock(root)


def run(root: Path, settings: Settings) -> IngestResult:
    return ingest(root, settings, reader=FakeMetadataReader())


def summary(root: Path, settings: Settings, capsys: pytest.CaptureFixture[str]) -> list[str]:
    parser = argparse.ArgumentParser(prog="image-roll")
    ingest_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["ingest", str(root)])
    args.handler(args, settings)
    return capsys.readouterr().out.splitlines()


def test_a_card_with_dcim_makes_a_roll_of_the_dcim_files_only(
    tmp_path: Path, dataset: Settings
) -> None:
    card = make_folder(tmp_path / "card", CARD_FILES)
    before = tree_snapshot(card)

    result = run(card, dataset)

    assert result.roll is not None
    assert {record.rel_path for record in files_of(dataset)} == DCIM_PATHS
    assert result.files_found == len(DCIM_PATHS)
    assert result.files_copied == len(DCIM_PATHS)
    assert result.outside_dcim == (
        PurePosixPath("ACTIVITY"),
        PurePosixPath("FFDB"),
        PurePosixPath("UPD"),
    )
    assert tree_snapshot(card) == before


def test_the_summary_counts_the_entries_left_out_and_names_the_first_five(
    tmp_path: Path, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    card = make_folder(tmp_path / "card", CARD_FILES)

    lines = summary(card, dataset, capsys)

    assert "  left out beside DCIM   3 (ACTIVITY, FFDB, UPD)" in lines


def test_a_long_list_of_entries_left_out_is_cut_short(
    tmp_path: Path, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    extra = {f"EXTRA{number}/file.bin": b"x%d" % number for number in range(7)}
    card = make_folder(tmp_path / "card", {**CARD_FILES, **extra})

    lines = summary(card, dataset, capsys)

    assert (
        "  left out beside DCIM   10 (ACTIVITY, EXTRA0, EXTRA1, EXTRA2, EXTRA3 and 5 more)"
    ) in lines


def test_a_card_without_anything_beside_dcim_prints_no_such_line(
    tmp_path: Path, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    card = make_folder(tmp_path / "card", {"DCIM/100_CAM/DSC00001.JPG": b"jpeg one"})

    lines = summary(card, dataset, capsys)

    assert not any("beside DCIM" in line for line in lines)


def test_a_new_log_beside_dcim_imports_nothing_and_makes_no_roll(
    tmp_path: Path, dataset: Settings
) -> None:
    card = make_folder(tmp_path / "card", CARD_FILES)
    first = run(card, dataset)
    assert first.roll is not None
    add(card, "ACTIVITY/26120700.LOG", b"log of the second day")

    second = run(card, dataset)

    assert second.roll is None
    assert second.files_copied == 0
    assert len(second.duplicates) == len(DCIM_PATHS)
    assert [roll.name for roll in rolls(dataset)] == [first.roll.name]
    assert entries(dataset.incoming) == []


def test_dcim_is_found_in_any_letter_case_and_the_prefix_is_kept(
    tmp_path: Path, dataset: Settings
) -> None:
    card = make_folder(
        tmp_path / "card",
        {"dcim/100_CAM/dsc00001.jpg": b"jpeg one", "activity/26120600.log": b"log"},
    )

    result = run(card, dataset)

    assert {record.rel_path for record in files_of(dataset)} == {
        PurePosixPath("dcim/100_CAM/dsc00001.jpg")
    }
    assert result.outside_dcim == (PurePosixPath("activity"),)


def test_housekeeping_beside_dcim_stays_in_the_housekeeping_count(
    tmp_path: Path, dataset: Settings
) -> None:
    card = make_folder(tmp_path / "card", {**CARD_FILES, ".Trashes/501/gone.jpg": b"trash"})

    result = run(card, dataset)

    assert result.housekeeping == (PurePosixPath(".Trashes"),)
    assert PurePosixPath(".Trashes") not in result.outside_dcim


def test_a_folder_with_no_dcim_is_ingested_whole(tmp_path: Path, dataset: Settings) -> None:
    folder = make_folder(
        tmp_path / "export",
        {"2026/one.heic": b"one", "2026/two.mov": b"two", "notes/readme.txt": b"notes"},
    )

    result = run(folder, dataset)

    assert result.outside_dcim == ()
    assert {str(record.rel_path) for record in files_of(dataset)} == {
        "2026/one.heic",
        "2026/two.mov",
        "notes/readme.txt",
    }


def test_a_dcim_that_is_not_at_the_top_does_not_narrow_the_walk(
    tmp_path: Path, dataset: Settings
) -> None:
    folder = make_folder(
        tmp_path / "backup", {"old/DCIM/100_CAM/one.jpg": b"one", "other/two.jpg": b"two"}
    )

    result = run(folder, dataset)

    assert result.outside_dcim == ()
    assert len(files_of(dataset)) == 2


def test_a_dcim_that_is_a_file_does_not_narrow_the_walk(tmp_path: Path, dataset: Settings) -> None:
    folder = make_folder(tmp_path / "odd", {"DCIM": b"a file", "other/two.jpg": b"two"})

    result = run(folder, dataset)

    assert result.outside_dcim == ()
    assert len(files_of(dataset)) == 2
