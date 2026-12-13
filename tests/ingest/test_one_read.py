"""Ingest reads a card file once (ADR-0015, ``docs/ingest.md`` §3.3 and §5).

A new file is read once, during the copy, and its copy is read back while the
next file is copied. A file whose path and size match a catalogued file is read
before the copy and written only when its content is new, so a card inserted
again is read once and nothing is written to the dataset.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from types import TracebackType
from typing import BinaryIO

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.ingest import copy as copy_module
from image_roll.ingest import run as run_module
from image_roll.ingest.copy import OnChunk
from image_roll.ingest.errors import DestinationError, MissingCopyError
from image_roll.ingest.run import DUPLICATE_SKIPPED, IngestResult, Known, ingest
from image_roll.progress.record import Phase
from image_roll.progress.writer import Progress
from tests.ingest.support import (
    ROLL,
    delete_set_aside,
    entries,
    events,
    files_under,
    finish_roll,
    folder_times,
    lock,
    retire,
    rolls,
    unlock,
)
from tests.support.rolls import Card, FakeMetadataReader, tree_snapshot

#: A lone JPEG on the synthetic card: no sidecar comes along with it.
LONE_JPEG = PurePosixPath("DCIM/100MEDIA/IMG_0009.JPG")
#: The shots left undecided, so not kept, when a test takes the card's roll to its end.
NOT_KEPT = ("DCIM/100MEDIA/IMG_0005", "DCIM/100MEDIA/IMG_0012", "DCIM/101MEDIA/IMG_0099")


def run(card: Card, settings: Settings, **options: object) -> IngestResult:
    return ingest(card.root, settings, reader=card.metadata_reader, **options)  # type: ignore[arg-type]


class _Counted:
    """A source file's handle that adds every byte read to a count."""

    def __init__(self, handle: BinaryIO, count: Counter[PurePosixPath], rel: PurePosixPath) -> None:
        self._handle = handle
        self._count = count
        self._rel = rel

    def __enter__(self) -> _Counted:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._handle.close()

    def fileno(self) -> int:
        return self._handle.fileno()

    def read(self, size: int) -> bytes:
        chunk = self._handle.read(size)
        self._count[self._rel] += len(chunk)
        return chunk


class SourceReads:
    """Every open of a file under ``root``, and the bytes read from it, by relative path."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.opens: Counter[PurePosixPath] = Counter()
        self.bytes: Counter[PurePosixPath] = Counter()
        real = copy_module._open_source

        def counting(path: Path) -> BinaryIO | _Counted:
            handle = real(path)
            if not Path(path).is_relative_to(root):
                return handle
            rel = PurePosixPath(Path(path).relative_to(root).as_posix())
            self.opens[rel] += 1
            return _Counted(handle, self.bytes, rel)

        monkeypatch.setattr(copy_module, "_open_source", counting)


def copies_written(monkeypatch: pytest.MonkeyPatch, work_root: Path) -> list[PurePosixPath]:
    """The path in the roll of every copy ingest starts to write, in order."""
    written: list[PurePosixPath] = []
    real = copy_module._reserve

    def reserving(destination: Path, unfinished: Path) -> None:
        # ``<incoming>/<work folder>/<rel_path>``
        written.append(PurePosixPath(*destination.relative_to(work_root).parts[1:]))
        real(destination, unfinished)

    monkeypatch.setattr(copy_module, "_reserve", reserving)
    return written


def sizes_of(card: Card) -> Counter[PurePosixPath]:
    return Counter({file.rel_path: card.path(file.rel_path).stat().st_size for file in card.files})


def change_bytes_keep_size(card: Card, rel_path: PurePosixPath) -> None:
    """Give a card file other bytes of the same length, so path and size still match."""
    unlock(card.root)
    data = bytearray(card.path(rel_path).read_bytes())
    data[len(data) // 2] ^= 0xFF
    card.path(rel_path).write_bytes(bytes(data))
    lock(card.root)


def plain_folder(root: Path, files: dict[str, bytes]) -> Path:
    for rel_path, data in files.items():
        (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (root / rel_path).write_bytes(data)
    lock(root)
    return root


# --- criterion 1: a new card's files are each read once ------------------------------------


def test_a_new_cards_files_are_each_read_once_from_the_source(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads = SourceReads(card.root, monkeypatch)

    result = run(card, dataset)

    assert result.roll is not None
    assert reads.opens == Counter(dict.fromkeys(card.rel_paths, 1))
    assert reads.bytes == sizes_of(card)
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)


def test_the_read_back_of_a_copy_runs_while_the_next_file_is_copied(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    second_copy_started = threading.Event()
    overlapped: list[bool] = []
    real_write, real_read_back = copy_module._write_copy, copy_module._read_back
    writes: list[Path] = []

    def write(source: Path, destination: Path, on_chunk: OnChunk | None = None) -> tuple[str, int]:
        writes.append(source)
        if len(writes) == 2:
            second_copy_started.set()
        return real_write(source, destination, on_chunk)

    def read_back(path: Path, on_chunk: OnChunk | None = None) -> str:
        if not overlapped:
            # The first file's read-back waits for the second file's copy to begin. Run one
            # after the other, the second copy never begins and the wait runs out.
            overlapped.append(second_copy_started.wait(timeout=5))
        return real_read_back(path, on_chunk)

    monkeypatch.setattr(copy_module, "_write_copy", write)
    monkeypatch.setattr(copy_module, "_read_back", read_back)

    result = run(card, dataset)

    assert overlapped == [True]
    assert result.roll is not None
    assert tree_snapshot(dataset.inbox / ROLL) == tree_snapshot(card.root)


def test_a_read_back_runs_in_a_thread_of_its_own_and_the_run_stays_alive_while_it_waits(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    last = max(card.rel_paths, key=PurePosixPath.as_posix)
    real_read_back = copy_module._read_back
    threads: set[str] = set()

    def slow_read_back(path: Path, on_chunk: OnChunk | None = None) -> str:
        threads.add(threading.current_thread().name)
        if path.name.startswith(last.name):
            time.sleep(0.3)
        return real_read_back(path, on_chunk)

    class Ticks(Progress):
        def __init__(self) -> None:
            self.now: Phase | None = None
            self.ticks: Counter[Phase | None] = Counter()

        def phase(self, phase: Phase, **counts: object) -> None:
            self.now = phase

        def tick(self) -> None:
            self.ticks[self.now] += 1

    monkeypatch.setattr(copy_module, "_read_back", slow_read_back)
    monkeypatch.setattr(run_module, "READ_BACK_TICK", 0.02)
    progress = Ticks()

    result = run(card, dataset, progress=progress)

    assert result.roll is not None
    assert threading.current_thread().name not in threads
    assert progress.ticks[Phase.COPYING] >= 5


# --- criterion 2: a card inserted again is read and nothing is written ---------------------


def test_a_card_inserted_again_is_read_once_and_nothing_is_written(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(card, dataset)
    before = folder_times(dataset.inbox)
    inbox = tree_snapshot(dataset.inbox)
    written = copies_written(monkeypatch, dataset.incoming)
    reads = SourceReads(card.root, monkeypatch)

    again = run(card, dataset)

    assert again.roll is None
    assert again.files_copied == 0
    assert len(again.duplicates) == len(card.files)
    assert written == []
    assert folder_times(dataset.inbox) == before
    assert tree_snapshot(dataset.inbox) == inbox
    assert reads.opens == Counter(dict.fromkeys(card.rel_paths, 1))
    assert [roll.name for roll in rolls(dataset)] == [ROLL]


def test_a_card_inserted_again_after_its_roll_is_retired_writes_nothing(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The retired roll's files are matched by path and size from ``retired_files``."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    delete_set_aside(dataset, ROLL)
    retire(dataset, ROLL)
    before = folder_times(dataset.inbox)
    library = tree_snapshot(dataset.library)
    written = copies_written(monkeypatch, dataset.incoming)
    reads = SourceReads(card.root, monkeypatch)

    again = run(card, dataset)

    assert again.roll is None
    assert {duplicate.known for duplicate in again.duplicates} == {Known.KEPT, Known.REJECTED}
    assert written == []
    assert folder_times(dataset.inbox) == before
    assert tree_snapshot(dataset.library) == library
    assert reads.opens == Counter(dict.fromkeys(card.rel_paths, 1))
    assert rolls(dataset) == []


def test_a_file_that_matches_by_path_and_size_but_not_by_content_is_copied(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(card, dataset)
    change_bytes_keep_size(card, LONE_JPEG)
    written = copies_written(monkeypatch, dataset.incoming)
    reads = SourceReads(card.root, monkeypatch)

    result = run(card, dataset)

    assert result.roll is not None
    assert files_under(dataset.inbox / result.roll.name) == {LONE_JPEG}
    assert (dataset.inbox / result.roll.name / LONE_JPEG).read_bytes() == card.path(
        LONE_JPEG
    ).read_bytes()
    assert written == [LONE_JPEG]
    # Read by the check, then by the copy. Every other file once, by the check.
    assert reads.opens == Counter(dict.fromkeys(card.rel_paths, 1)) + Counter({LONE_JPEG: 1})
    assert len(result.duplicates) == len(card.files) - 1


def test_a_known_file_whose_size_cannot_be_looked_up_is_copied_then_found_known(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lookup only chooses what to read first: a file it cannot size is copied, and the
    checksum still finds it known. It costs a write, never a file."""
    run(card, dataset)
    unsized = card.path(LONE_JPEG)
    real_lstat = Path.lstat

    def lstat(self: Path) -> os.stat_result:
        if self == unsized:
            raise PermissionError(13, "Permission denied")
        return real_lstat(self)

    monkeypatch.setattr(Path, "lstat", lstat)
    written = copies_written(monkeypatch, dataset.incoming)

    again = run(card, dataset)

    assert written == [LONE_JPEG]
    assert again.roll is None
    assert len(again.duplicates) == len(card.files)
    assert entries(dataset.incoming) == []


# --- a copied file whose content turns out to be known -------------------------------------


def test_a_copied_file_whose_content_the_catalogue_holds_is_removed_and_counted(
    tmp_path: Path, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same photo under another name and folder: path and size do not match, so it is
    copied in the single read, and only its checksum shows it is known."""
    run(card, dataset)
    export = plain_folder(
        tmp_path / "export",
        {"old/holiday.jpg": card.path(LONE_JPEG).read_bytes(), "new/today.bin": b"new bytes"},
    )
    written = copies_written(monkeypatch, dataset.incoming)

    result = ingest(export, dataset, reader=FakeMetadataReader())

    assert result.roll is not None
    assert written == [PurePosixPath("new/today.bin"), PurePosixPath("old/holiday.jpg")]
    roll_path = dataset.inbox / result.roll.name
    assert files_under(roll_path) == {PurePosixPath("new/today.bin")}
    assert not (roll_path / "old").exists()  # the folder the removed copy left empty goes too
    assert result.files_copied == 1
    [duplicate] = result.duplicates
    assert (duplicate.rel_path, duplicate.known) == (
        PurePosixPath("old/holiday.jpg"),
        Known.CATALOGUED,
    )
    [event] = events(dataset, DUPLICATE_SKIPPED)
    assert (event.roll_id, event.detail["reason"]) == (result.roll.id, "already_catalogued")
    assert entries(dataset.incoming) == []


def test_a_folder_of_known_files_under_new_names_makes_no_roll_and_leaves_no_copy(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    export = plain_folder(
        tmp_path / "export",
        {
            f"renamed/{rel_path.name}.copy": card.path(rel_path).read_bytes()
            for rel_path in card.rel_paths[:4]
        },
    )

    result = ingest(export, dataset, reader=FakeMetadataReader())

    assert result.roll is None
    assert result.files_copied == 0
    assert len(result.duplicates) == 4
    assert entries(dataset.incoming) == []
    assert entries(dataset.inbox) == [".incoming", ROLL]


def test_a_copied_file_whose_catalogued_copy_is_missing_stops_the_run_and_removes_the_copies(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    unlock(dataset.inbox / ROLL)
    shutil.rmtree(dataset.inbox / ROLL)  # the dataset lost the roll, the catalogue did not
    export = plain_folder(
        tmp_path / "export",
        {"old/holiday.jpg": card.path(LONE_JPEG).read_bytes(), "new/today.bin": b"new bytes"},
    )

    with pytest.raises(MissingCopyError) as caught:
        ingest(export, dataset, reader=FakeMetadataReader())

    assert f"{ROLL}/{LONE_JPEG}" in caught.value.message
    assert "The run removed the copies it had made" in caught.value.message
    assert caught.value.hint is not None
    assert "do not format" in caught.value.hint
    assert entries(dataset.incoming) == []
    assert entries(dataset.inbox) == [".incoming"]
    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    assert events(dataset, DUPLICATE_SKIPPED) == []


def test_a_copy_of_a_known_file_that_cannot_be_removed_stops_the_run(
    tmp_path: Path, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(card, dataset)
    export = plain_folder(
        tmp_path / "export",
        {"old/holiday.jpg": card.path(LONE_JPEG).read_bytes(), "new/today.bin": b"new bytes"},
    )
    real_unlink = Path.unlink

    def refused(self: Path, missing_ok: bool = False) -> None:
        if self.name == "holiday.jpg":
            raise PermissionError(13, "Permission denied")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refused)

    with pytest.raises(DestinationError) as caught:
        ingest(export, dataset, reader=FakeMetadataReader())

    assert "holiday.jpg" in caught.value.message
    assert "the copy of a file the catalogue already holds" in caught.value.message
    assert "Permission denied" in caught.value.message
    assert caught.value.hint is not None
    assert [roll.name for roll in rolls(dataset)] == [ROLL]


def test_a_file_the_check_called_known_and_the_catalogue_no_longer_knows_is_copied_too(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The catalogue changed between the check and the end of the copy, for example a roll
    removed meanwhile: the file is copied after the others, and the roll is whole."""
    run(card, dataset)
    change_bytes_keep_size(card, LONE_JPEG)
    unlock(card.root)
    card.path("DCIM/102MEDIA/NEW.BIN").parent.mkdir()
    card.path("DCIM/102MEDIA/NEW.BIN").write_bytes(b"a file the catalogue has never seen")
    lock(card.root)
    real_split = run_module._split_duplicates
    calls: list[int] = []

    def stale_first_answer(
        source: Path, hashed: Sequence[run_module._SourceFile], *args: object, **kwargs: object
    ) -> tuple[list[run_module._SourceFile], list[run_module.Duplicate]]:
        fresh, duplicates = real_split(source, hashed, *args, **kwargs)  # type: ignore[arg-type]
        calls.append(len(calls))
        if len(calls) == 1:
            # What a check saw a moment before the catalogue changed: the file was known.
            stale = [
                run_module.Duplicate(file.rel_path, file.sha256, known=Known.CATALOGUED)
                for file in fresh
            ]
            return [], duplicates + stale
        return fresh, duplicates

    monkeypatch.setattr(run_module, "_split_duplicates", stale_first_answer)
    written = copies_written(monkeypatch, dataset.incoming)

    result = run(card, dataset)

    assert len(calls) == 2
    assert written == [PurePosixPath("DCIM/102MEDIA/NEW.BIN"), LONE_JPEG]
    assert result.roll is not None
    assert files_under(dataset.inbox / result.roll.name) == {
        LONE_JPEG,
        PurePosixPath("DCIM/102MEDIA/NEW.BIN"),
    }
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        assert len(catalogue.list_files(roll_id=result.roll.id)) == 2
