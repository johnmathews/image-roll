"""When a card may come out, by the card script's mount folder (#41).

``deploy/bin/image-roll-ingest-card`` makes ``/run/image-roll/card-<device>``, mounts the card
there, and after the ingest, whatever its result, unmounts it and removes the folder. ``rmdir``
fails on a folder something is mounted on, so a folder that is gone means the card is unmounted.
Every other answer must be no: a wrong yes makes a person pull a card that is in use.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from image_roll.progress import reader
from image_roll.progress.reader import RunProgress, read_progress
from image_roll.progress.record import Phase, ProgressError, RunKind
from image_roll.progress.writer import save_record
from tests.progress.support import a_record, at

SCRIPT = Path(__file__).parents[2] / "deploy" / "bin" / "image-roll-ingest-card"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "progress"
    path.mkdir()
    return path


@pytest.fixture
def mounts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder the card script makes its mount points in."""
    path = tmp_path / "run-image-roll"
    path.mkdir()
    monkeypatch.setattr(reader, "CARD_MOUNTS", path)
    return path


def an_ingest(source: Path | None, phase: Phase, **changes: Any) -> Any:
    fields: dict[str, Any] = {
        "run_id": "ingest-1",
        "source_path": None if source is None else str(source),
        "phase": phase,
    }
    if phase in (Phase.FINISHED, Phase.FAILED):
        fields |= {"updated_at": at(100), "ended_at": at(100)}
    if phase is Phase.FAILED:
        fields["error"] = ProgressError("It stopped.", None, Phase.COPYING)
    return a_record(**{**fields, **changes})


def an_analysis() -> Any:
    return a_record(
        run_id="analysis-1",
        kind=RunKind.ANALYSIS,
        source_path=None,
        phase=Phase.ANALYSING,
        started_at=at(102),
        updated_at=at(102),
    )


def the_ingest(folder: Path, now: datetime | None = None) -> RunProgress:
    [run] = [
        run
        for run in read_progress(folder, at(103) if now is None else now)
        if run.record.kind is RunKind.INGEST
    ]
    return run


def test_a_failed_ingest_frees_the_card_once_the_script_has_unmounted_it(
    folder: Path, mounts: Path
) -> None:
    card = mounts / "card-sdb1"
    card.mkdir()
    save_record(folder, an_ingest(card, Phase.FAILED))

    # The record is written before the unmount: until then the card is in use.
    assert the_ingest(folder).card_removable is False

    card.rmdir()
    assert the_ingest(folder).card_removable is True


def test_a_card_the_script_could_not_unmount_is_never_free(folder: Path, mounts: Path) -> None:
    # The script goes on to the analysis when the unmount fails, and leaves the folder.
    card = mounts / "card-sdb1"
    card.mkdir()
    save_record(folder, an_ingest(card, Phase.FINISHED))
    save_record(folder, an_analysis())

    assert the_ingest(folder).card_removable is False


@pytest.mark.parametrize("phase", [Phase.SCANNING, Phase.COPYING, Phase.SAVING])
def test_a_run_that_has_not_ended_never_frees_the_card(
    folder: Path, mounts: Path, phase: Phase
) -> None:
    save_record(folder, an_ingest(mounts / "card-sdb1", phase))

    assert the_ingest(folder).card_removable is False
    assert the_ingest(folder, at(3600)).stalled is True
    assert the_ingest(folder, at(3600)).card_removable is False


def test_a_failure_the_app_cannot_see_the_mount_folder_of_says_nothing(
    folder: Path, mounts: Path
) -> None:
    # The app in a container has no /run/image-roll at all: a missing folder proves nothing.
    mounts.rmdir()
    save_record(folder, an_ingest(mounts / "card-sdb1", Phase.FAILED))

    assert the_ingest(folder).card_removable is False


def test_a_failed_ingest_of_any_other_folder_says_nothing(folder: Path, mounts: Path) -> None:
    # A path typed wrong by hand is "missing" too, and says nothing about a card.
    elsewhere = mounts.parent / "no-such-card"
    sources = (elsewhere, mounts, mounts / "other", mounts / "card-sdb1" / "DCIM", None)
    for source in sources:
        save_record(folder, an_ingest(source, Phase.FAILED))

        assert the_ingest(folder).card_removable is False, source


@pytest.mark.parametrize("phase", [Phase.SCANNING, Phase.COPYING, Phase.FINISHED, Phase.FAILED])
def test_only_the_scripts_own_card_is_one_it_unmounts(
    folder: Path, mounts: Path, phase: Phase
) -> None:
    """The app needs it from the start: during a copy ``card_removable`` is no for every card."""
    save_record(folder, an_ingest(mounts / "card-sdb1", phase))
    assert the_ingest(folder).card_unmounts is True

    by_hand = (Path("/mnt/card"), mounts / "card-sdb1" / "DCIM", mounts / "other", mounts, None)
    for source in by_hand:
        save_record(folder, an_ingest(source, phase))

        assert the_ingest(folder).card_unmounts is False, source


@pytest.mark.parametrize("seen", [True, False])
def test_an_ingest_of_any_other_path_is_not_freed_by_an_analysis(
    folder: Path, mounts: Path, seen: bool
) -> None:
    # Only the card script unmounts between the two, and only what it mounted itself.
    sources = (
        Path("/mnt/card"),
        mounts / "card-sdb1" / "DCIM",
        mounts / "card-sdb1" / "..",
        mounts / "other",
        mounts,
        None,
    )
    if not seen:
        mounts.rmdir()
    save_record(folder, an_analysis())
    for source in sources:
        save_record(folder, an_ingest(source, Phase.FINISHED))

        assert the_ingest(folder).card_removable is False, source


def test_the_scripts_card_is_freed_by_an_analysis_where_its_folder_cannot_be_seen(
    folder: Path, mounts: Path
) -> None:
    mounts.rmdir()
    save_record(folder, an_ingest(mounts / "card-sdb1", Phase.FINISHED))
    assert the_ingest(folder).card_removable is False

    save_record(folder, an_analysis())
    assert the_ingest(folder).card_removable is True


def test_a_mount_folder_that_cannot_be_looked_at_says_nothing(
    folder: Path, mounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = mounts / "card-sdb1"
    save_record(folder, an_ingest(card, Phase.FAILED))
    real = os.lstat

    def refuse(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if Path(path) == card:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", refuse)

    assert the_ingest(folder).card_removable is False


def test_the_card_script_mounts_where_the_reader_looks_and_removes_the_folder() -> None:
    script = SCRIPT.read_text(encoding="utf-8")

    assert f'mount_point="{reader.CARD_MOUNTS}/{reader.CARD_PREFIX}${{device_name}}"' in script
    # Unmounted first, then removed: rmdir refuses a folder that is still mounted on.
    assert re.search(r'umount "\$mount_point".*rmdir "\$mount_point"', script, re.DOTALL)
    # Released before the script gives up on a failed ingest.
    assert script.index("\nunmount\n") < script.index('if [ "$ingest_status" -ne 0 ]')
