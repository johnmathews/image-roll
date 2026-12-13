"""An ingest reports its progress (``docs/ingest.md`` §9) and is never held up by it."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from image_roll.config import Settings
from image_roll.ingest import cli as ingest_cli
from image_roll.ingest import copy as copy_module
from image_roll.ingest import run as run_module
from image_roll.ingest.errors import SourceError, VerificationError
from image_roll.ingest.run import ingest
from image_roll.progress.record import RunKind
from image_roll.progress.writer import ProgressWriter
from tests.ingest.support import lock, unlock
from tests.progress.support import START, only_record
from tests.support.rolls import Card


class Watching:
    """A clock that moves 1.5 seconds at every look, so that every update is written.

    At every look it also reads the progress file, so the test sees each record a
    write left before the next one replaced it.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.now = START
        self.seen: list[dict[str, Any]] = []

    def __call__(self) -> datetime:
        self.look()
        self.now += timedelta(seconds=1.5)
        return self.now

    def look(self) -> None:
        for path in self.folder.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if not self.seen or self.seen[-1] != data:
                self.seen.append(data)


def watched_writer(settings: Settings, card: Card) -> tuple[ProgressWriter, Watching]:
    clock = Watching(settings.progress_dir)
    writer = ProgressWriter(
        settings.progress_dir,
        RunKind.INGEST,
        source_path=card.root,
        source_label="card",
        clock=clock,
    )
    return writer, clock


def card_bytes(card: Card) -> int:
    return sum(card.path(file.rel_path).stat().st_size for file in card.files)


def phases(seen: list[dict[str, Any]]) -> list[str]:
    order: list[str] = []
    for data in seen:
        if not order or order[-1] != data["phase"]:
            order.append(data["phase"])
    return order


def test_an_ingest_moves_through_the_phases_in_order_and_ends_finished(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Small chunks and small metadata batches, so that progress moves inside a file and
    # inside the metadata step, as it does on a real card.
    monkeypatch.setattr(copy_module, "CHUNK", 64)
    monkeypatch.setattr(run_module, "METADATA_BATCH", 3)
    writer, clock = watched_writer(dataset, card)

    result = ingest(card.root, dataset, reader=card.metadata_reader, progress=writer)
    clock.look()

    assert result.roll is not None
    # A new card has no file the catalogue knows, so nothing is checked before the copy.
    assert phases(clock.seen) == ["scanning", "copying", "reading_metadata", "saving", "finished"]
    copied = (result.files_copied, result.bytes_copied)
    assert copied == (len(card.files), card_bytes(card))
    counts = [(d["files_done"], d["bytes_done"]) for d in clock.seen if d["phase"] == "copying"]
    assert counts == sorted(counts), f"the copy went backwards: {counts}"
    assert counts[0] == (0, 0)
    assert counts[-1] == copied
    assert len({nbytes for _, nbytes in counts}) > copied[0] + 1, "counted whole files, not chunks"
    totals = {(d["files_total"], d["bytes_total"]) for d in clock.seen if d["phase"] == "copying"}
    assert totals == {copied}
    reading = [d["files_done"] for d in clock.seen if d["phase"] == "reading_metadata"]
    expected = [*range(0, result.files_copied, 3), result.files_copied]
    assert reading == expected
    final = clock.seen[-1]
    assert final["roll"] == result.roll.name
    assert (final["files_done"], final["files_total"]) == (copied[0], copied[0])
    assert (final["bytes_done"], final["bytes_total"]) == (copied[1], copied[1])
    assert final["source_path"] == str(card.root)
    assert final["ended_at"] is not None
    assert final["error"] is None


def test_while_checking_the_files_it_did_not_match_are_still_to_copy(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check reads the card's known files. The ETA counts them and the new files' copy."""
    monkeypatch.setattr(copy_module, "CHUNK", 64)
    ingest(card.root, dataset, reader=card.metadata_reader)
    new = {"DCIM/102MEDIA/NEW_1.BIN": b"a" * 300, "DCIM/102MEDIA/NEW_2.BIN": b"b" * 500}
    unlock(card.root)
    card.path("DCIM/102MEDIA").mkdir()
    for rel_path, data in new.items():
        card.path(rel_path).write_bytes(data)
    lock(card.root)
    writer, clock = watched_writer(dataset, card)

    result = ingest(card.root, dataset, reader=card.metadata_reader, progress=writer)
    clock.look()

    assert result.files_copied == 2
    assert phases(clock.seen) == [
        "scanning",
        "checking",
        "copying",
        "reading_metadata",
        "saving",
        "finished",
    ]
    checking = [d for d in clock.seen if d["phase"] == "checking"]
    assert {(d["files_total"], d["bytes_total"]) for d in checking} == {
        (len(card.files), card_bytes(card))
    }
    assert {(d["later_files"], d["later_bytes"]) for d in checking} == {(2, 800)}
    counts = [(d["files_done"], d["bytes_done"]) for d in checking]
    assert counts == sorted(counts)
    assert counts[-1] == (len(card.files), card_bytes(card))
    assert len({nbytes for _, nbytes in counts}) > len(card.files) + 1, "counted whole files"
    copying = [d for d in clock.seen if d["phase"] == "copying"]
    assert {(d["files_total"], d["bytes_total"]) for d in copying} == {(2, 800)}
    assert {(d["later_files"], d["later_bytes"]) for d in copying} == {(2, 0)}


def test_a_card_inserted_again_goes_from_checking_to_saving(card: Card, dataset: Settings) -> None:
    ingest(card.root, dataset, reader=card.metadata_reader)
    writer, clock = watched_writer(dataset, card)

    result = ingest(card.root, dataset, reader=card.metadata_reader, progress=writer)
    clock.look()

    assert result.roll is None
    assert phases(clock.seen) == ["scanning", "checking", "saving", "finished"]
    final = clock.seen[-1]
    assert (final["files_done"], final["bytes_done"], final["roll"]) == (0, 0, None)


def test_a_failed_ingest_ends_failed_with_its_message_and_hint(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = copy_module._write_copy

    def write_then_corrupt(source: Path, destination: Path, on_chunk: Any = None) -> Any:
        result = real(source, destination, on_chunk)
        destination.write_bytes(b"not what the card holds")
        return result

    monkeypatch.setattr(copy_module, "_write_copy", write_then_corrupt)
    writer, clock = watched_writer(dataset, card)

    with pytest.raises(VerificationError) as caught:
        ingest(card.root, dataset, reader=card.metadata_reader, progress=writer)
    clock.look()

    final = clock.seen[-1]
    assert final["phase"] == "failed"
    assert final["ended_at"] is not None
    assert final["error"] == {
        "message": caught.value.message,
        "hint": caught.value.hint,
        "phase": "copying",
    }


def test_a_refused_source_ends_failed_in_scanning(tmp_path: Path, dataset: Settings) -> None:
    writer = ProgressWriter(dataset.progress_dir, RunKind.INGEST, source_path=tmp_path / "gone")

    with pytest.raises(SourceError) as caught:
        ingest(tmp_path / "gone", dataset, progress=writer)

    data = only_record(dataset.progress_dir)
    assert data["phase"] == "failed"
    assert data["error"]["message"] == caught.value.message
    assert data["error"]["phase"] == "scanning"


def test_a_progress_folder_that_cannot_be_written_gives_one_warning(
    card: Card, dataset: Settings
) -> None:
    dataset.progress_dir.write_text("a file where the folder should be")
    writer = ProgressWriter(dataset.progress_dir, RunKind.INGEST, source_path=card.root)

    result = ingest(card.root, dataset, reader=card.metadata_reader, progress=writer)

    assert result.roll is not None
    assert result.files_copied == len(card.files)
    warnings = [warning for warning in result.warnings if "progress" in warning]
    assert len(warnings) == 1
    assert warnings[0].startswith(f"Couldn't write this run's progress to {dataset.progress_dir}")


def test_without_a_writer_an_ingest_writes_no_progress(card: Card, dataset: Settings) -> None:
    ingest(card.root, dataset, reader=card.metadata_reader)

    assert not dataset.progress_dir.exists()


# --- the command ---------------------------------------------------------------------------


def run_command(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    ingest_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def test_the_command_reports_its_progress_beside_the_catalogue(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)

    assert run_command(["ingest", str(card.root), "--source", "holiday"], dataset) == 0

    data = only_record(dataset.catalogue_db.parent / "progress")
    assert data["kind"] == "ingest"
    assert data["phase"] == "finished"
    assert data["source_path"] == str(card.root)
    assert data["source_label"] == "holiday"
    assert data["roll"].endswith("_holiday_01")


def test_the_command_labels_a_run_by_its_folder_without_a_source_name(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)

    run_command(["ingest", str(card.root)], dataset)

    assert only_record(dataset.progress_dir)["source_label"] == card.root.name


def test_the_command_prints_the_progress_warning_once(
    card: Card,
    dataset: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)
    dataset.progress_dir.write_text("a file where the folder should be")

    assert run_command(["ingest", str(card.root)], dataset) == 0

    err = capsys.readouterr().err
    assert err.count("warning: Couldn't write this run's progress") == 1
