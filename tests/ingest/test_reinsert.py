"""A card inserted again after its roll is finished (ADR-0008 §4, ``docs/ingest.md`` §3.2).

A finished roll has left the inbox: its kept files are in ``library/``, its
rejected files in ``_rejected/<roll>/`` and later nowhere, and its rows may
have left the live tables. The same card must import nothing, whichever of
these has happened, and must never be skipped when a kept file's copy is gone.
"""

from __future__ import annotations

import argparse
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue.models import FileKind, RetiredFile, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.ingest import cli as ingest_cli
from image_roll.ingest import run as run_module
from image_roll.ingest.errors import MissingCopyError
from image_roll.ingest.run import DUPLICATE_SKIPPED, IngestResult, Known, ingest
from image_roll.upload import close as close_module
from image_roll.upload.close import close_roll
from tests.ingest.support import (
    ROLL,
    Crash,
    delete_set_aside,
    entries,
    events,
    files_of,
    finish_roll,
    lock,
    retire,
    rolls,
    unlock,
)
from tests.support.rolls import Card, make_card, tree_snapshot

#: The shots left undecided, so not kept: a pair with a sidecar, a video and a lone sidecar.
NOT_KEPT = ("DCIM/100MEDIA/IMG_0005", "DCIM/100MEDIA/IMG_0012", "DCIM/101MEDIA/IMG_0099")
NOT_KEPT_FILES = 5
A_KEPT_FILE = "DCIM/100MEDIA/IMG_0009.JPG"
A_FILE_NOT_KEPT = "DCIM/100MEDIA/IMG_0012.MP4"


def run(card: Card, settings: Settings) -> IngestResult:
    return ingest(card.root, settings, reader=card.metadata_reader)


def library_place(settings: Settings, rel_path: str) -> Path:
    """Where the archive put one kept file of ``ROLL``."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        (record,) = [
            each
            for each in catalogue.list_files(roll_id=catalogue.get_roll(ROLL).id)
            if str(each.rel_path) == rel_path
        ]
    assert record.library_path is not None
    return settings.library / record.library_path


def assert_nothing_imported(
    card: Card, settings: Settings, result: IngestResult, *, kept: int, rejected: int
) -> None:
    """Acceptance criterion 3: no roll, nothing copied, every file skipped and counted."""
    assert result.roll is None
    assert result.roll_path is None
    assert result.files_copied == 0
    assert result.files_found == len(card.files)
    assert len(result.duplicates) == len(card.files)
    assert (result.already_kept, result.already_rejected) == (kept, rejected)
    assert Counter(duplicate.known for duplicate in result.duplicates) == Counter(
        {Known.KEPT: kept, Known.REJECTED: rejected}
    )
    assert result.rolls_missing == ()
    assert result.warnings == ()
    assert entries(settings.inbox) == [".incoming"]
    assert entries(settings.incoming) == []


# --- the same card, after each step of a roll's end ----------------------------------------


@pytest.mark.parametrize("after", ["the close", "the deletion", "the retirement"])
def test_the_same_card_imports_nothing_once_its_roll_is_finished(
    after: str, card: Card, dataset: Settings
) -> None:
    """Acceptance criterion 3: after the close, after the sweep deleted the set-aside files, and
    after the roll left the live tables."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    if after != "the close":
        assert delete_set_aside(dataset, ROLL) == NOT_KEPT_FILES
        assert not (dataset.rejected / ROLL).exists()
    if after == "the retirement":
        retire(dataset, ROLL)
        assert rolls(dataset) == []
    before = tree_snapshot(card.root)
    library = tree_snapshot(dataset.library)
    logged = len(events(dataset, DUPLICATE_SKIPPED))

    result = run(card, dataset)

    kept = len(card.files) - NOT_KEPT_FILES
    assert_nothing_imported(card, dataset, result, kept=kept, rejected=NOT_KEPT_FILES)
    assert tree_snapshot(card.root) == before
    assert tree_snapshot(dataset.library) == library
    assert len(rolls(dataset)) == (0 if after == "the retirement" else 1)
    reasons = Counter(
        event.detail["reason"] for event in events(dataset, DUPLICATE_SKIPPED)[logged:]
    )
    assert reasons == Counter({"already_kept": kept, "already_rejected": NOT_KEPT_FILES})
    by_path = {str(duplicate.rel_path): duplicate.known for duplicate in result.duplicates}
    assert by_path[A_KEPT_FILE] is Known.KEPT
    assert by_path[A_FILE_NOT_KEPT] is Known.REJECTED
    # A sidecar goes the way of its shot, although its content is never de-duplicated.
    assert by_path["DCIM/100MEDIA/IMG_0005.xmp"] is Known.REJECTED
    assert by_path["DCIM/100MEDIA/IMG_0008.RAF.xmp"] is Known.KEPT


@pytest.mark.parametrize("after", ["the close", "the deletion", "the retirement"])
def test_the_command_exits_zero_and_says_how_many_were_kept_and_how_many_were_not(
    after: str,
    card: Card,
    dataset: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    if after != "the close":
        delete_set_aside(dataset, ROLL)
    if after == "the retirement":
        retire(dataset, ROLL)
    parser = argparse.ArgumentParser(prog="image-roll")
    ingest_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["ingest", str(card.root)])

    assert args.handler(args, dataset) == 0

    captured = capsys.readouterr()
    kept = len(card.files) - NOT_KEPT_FILES
    assert captured.out.splitlines() == [
        f"Nothing new on {card.root}: every file ({len(card.files)}) is already in the "
        "catalogue. No roll was made.",
        f"  duplicates skipped     {len(card.files)}",
        f"    {kept} files already kept, {NOT_KEPT_FILES} already set aside or deleted: "
        "not imported again.",
        "  housekeeping left out  0",
        "  not copied             0",
    ]
    assert captured.err == ""


def test_a_roll_with_nothing_kept_is_known_and_discarded_from_the_close_on(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=[shot.key for shot in card.expected_shots])

    result = run(card, dataset)

    assert_nothing_imported(card, dataset, result, kept=0, rejected=len(card.files))


def test_a_set_aside_file_is_skipped_whatever_the_disk_holds(card: Card, dataset: Settings) -> None:
    """Set aside on purpose: its copy in ``_rejected`` may be gone by hand, and no run stops."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    unlock(dataset.rejected / ROLL)
    shutil.rmtree(dataset.rejected / ROLL)

    result = run(card, dataset)

    assert_nothing_imported(
        card, dataset, result, kept=len(card.files) - NOT_KEPT_FILES, rejected=NOT_KEPT_FILES
    )


def test_a_new_file_beside_finished_ones_makes_a_roll_of_itself_alone(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    unlock(card.root)
    card.path("DCIM/102MEDIA").mkdir()
    card.path("DCIM/102MEDIA/NEW.BIN").write_bytes(b"a file the catalogue has never seen")
    lock(card.root)

    result = run(card, dataset)

    assert result.roll is not None
    assert result.files_copied == 1
    assert [str(record.rel_path) for record in files_of(dataset, result.roll)] == [
        "DCIM/102MEDIA/NEW.BIN"
    ]
    assert len(result.duplicates) == len(card.files)
    assert result.already_rejected == NOT_KEPT_FILES


def test_an_archived_roll_that_is_not_closed_yet_counts_as_kept(
    card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT, close=False)

    result = run(card, dataset)

    # The rejects are still at stage ``rejected`` in the inbox: plain duplicates.
    assert result.roll is None
    assert result.already_kept == len(card.files) - NOT_KEPT_FILES
    assert result.already_rejected == 0
    assert Counter(d.known for d in result.duplicates)[Known.CATALOGUED] == NOT_KEPT_FILES
    assert result.warnings == ()


# --- a kept file whose copy is gone --------------------------------------------------------


@pytest.mark.parametrize("damage", ["removed", "cut short", "a folder"])
@pytest.mark.parametrize("retired", [False, True])
def test_a_kept_file_whose_library_copy_is_gone_stops_the_run_and_is_never_skipped(
    damage: str, retired: bool, card: Card, dataset: Settings
) -> None:
    """The card may hold the only copy outside Immich: no skip, no import, nothing copied."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    victim = library_place(dataset, A_KEPT_FILE)
    if retired:
        delete_set_aside(dataset, ROLL)
        retire(dataset, ROLL)
    victim.chmod(0o644)
    if damage == "cut short":
        victim.write_bytes(victim.read_bytes()[:10])
    else:
        victim.unlink()
    if damage == "a folder":
        victim.mkdir()
    before = tree_snapshot(card.root)
    logged = len(events(dataset, DUPLICATE_SKIPPED))

    with pytest.raises(MissingCopyError) as caught:
        run(card, dataset)

    error = caught.value
    assert "1 of its files" in error.message
    assert f"{ROLL}/{A_KEPT_FILE}" in error.message
    assert str(victim) in error.message  # its place under library/
    assert "Nothing was copied and no file was skipped" in error.message
    assert error.hint is not None
    assert "do not format" in error.hint
    assert str(dataset.library) in error.hint
    assert str(card.path(A_KEPT_FILE)) in error.hint  # the copy to restore it from
    assert entries(dataset.inbox) == [".incoming"]
    assert entries(dataset.incoming) == []
    assert len(events(dataset, DUPLICATE_SKIPPED)) == logged
    assert tree_snapshot(card.root) == before
    assert len(rolls(dataset)) == (0 if retired else 1)


def test_an_archived_file_still_in_the_inbox_is_skipped_although_its_library_copy_is_gone(
    card: Card, dataset: Settings
) -> None:
    """Before the close the inbox copy is still there, so the card does not hold the last one."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT, close=False)
    library_place(dataset, A_KEPT_FILE).unlink()

    result = run(card, dataset)

    assert result.roll is None
    assert len(result.duplicates) == len(card.files)


def test_the_hint_followed_lets_the_next_run_skip_the_card(card: Card, dataset: Settings) -> None:
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    victim = library_place(dataset, A_KEPT_FILE)
    victim.unlink()
    with pytest.raises(MissingCopyError):
        run(card, dataset)

    shutil.copyfile(card.path(A_KEPT_FILE), victim)
    result = run(card, dataset)

    assert_nothing_imported(
        card, dataset, result, kept=len(card.files) - NOT_KEPT_FILES, rejected=NOT_KEPT_FILES
    )


# --- a fate ingest does not know -----------------------------------------------------------


def test_a_retired_file_with_a_fate_ingest_does_not_know_is_imported_again(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A roll backed out before approval will carry a fate of its own. Until ingest knows a
    fate, it treats the file as not known: importing twice loses nothing, skipping could."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=[shot.key for shot in card.expected_shots])
    delete_set_aside(dataset, ROLL)
    retire(dataset, ROLL)
    real = Catalogue.retired_copies

    def with_a_new_fate(self: Catalogue, checksums: object) -> dict[str, tuple[RetiredFile, ...]]:
        found = real(self, checksums)  # type: ignore[arg-type]
        return {
            sha256: tuple(replace(copy, fate="removed") for copy in copies)  # type: ignore[arg-type]
            for sha256, copies in found.items()
        }

    monkeypatch.setattr(Catalogue, "retired_copies", with_a_new_fate)

    result = run(card, dataset)

    assert result.roll is not None
    assert result.roll.name == "2026-12-11_ec-1_02"  # the retired name stays taken
    assert result.files_copied == len(card.files)
    assert result.duplicates == ()
    assert tree_snapshot(dataset.inbox / result.roll.name) == tree_snapshot(card.root)


# --- rolls without an inbox folder ---------------------------------------------------------


def test_a_closed_roll_is_not_reported_as_missing_by_another_cards_run(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    other = make_card(tmp_path / "other", seed=1)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    assert result.roll is not None
    assert result.rolls_missing == ()
    assert result.warnings == ()


@pytest.mark.parametrize("step", ["_move_aside", "_drop_previews"])
def test_a_roll_whose_close_stopped_after_the_rename_gets_a_warning_of_its_own(
    step: str, card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its folder is at ``_rejected/<roll>`` and the catalogue still says ``rejected``."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT, close=False)
    real = getattr(close_module, step)

    def then_die(*args: object) -> None:
        real(*args)
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(close_module, step, then_die)
        with Catalogue.open(dataset.catalogue_db) as catalogue, pytest.raises(Crash):
            close_roll(catalogue, dataset, ROLL)
    assert not (dataset.inbox / ROLL).exists()
    assert rolls(dataset)[0].state is RollState.UPLOADED

    result = run(card, dataset)

    # Nothing is lost, so nothing is "missing": the files not kept are where the close put them.
    assert result.roll is None
    assert len(result.duplicates) == len(card.files)
    assert result.already_kept == len(card.files) - NOT_KEPT_FILES
    assert Counter(d.known for d in result.duplicates)[Known.CATALOGUED] == NOT_KEPT_FILES
    assert result.rolls_missing == ()
    [warning] = result.warnings
    assert f"image-roll close {ROLL}" in warning
    assert "did not finish" in warning
    assert "missing" not in warning


def test_a_roll_with_every_shot_kept_whose_close_stopped_is_not_missing_either(
    card: Card, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(card, dataset)
    finish_roll(dataset, ROLL, close=False)
    real = close_module._remove_empty_folders

    def then_die(inbox: Path) -> None:
        real(inbox)
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(close_module, "_remove_empty_folders", then_die)
        with Catalogue.open(dataset.catalogue_db) as catalogue, pytest.raises(Crash):
            close_roll(catalogue, dataset, ROLL)
    assert not (dataset.inbox / ROLL).exists()
    assert not (dataset.rejected / ROLL).exists()

    result = run(card, dataset)

    assert result.roll is None
    assert result.already_kept == len(card.files)
    assert result.rolls_missing == ()
    [warning] = result.warnings
    assert f"image-roll close {ROLL}" in warning


def test_an_uploaded_roll_whose_folder_is_gone_with_its_files_not_kept_is_still_missing(
    card: Card, dataset: Settings
) -> None:
    """Archived, not closed, and the inbox folder lost: the files not kept are nowhere."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT, close=False)
    unlock(dataset.inbox / ROLL)
    shutil.rmtree(dataset.inbox / ROLL)

    with pytest.raises(MissingCopyError) as caught:
        run(card, dataset)

    assert f"{NOT_KEPT_FILES} of its files" in caught.value.message
    assert f"{ROLL}/{A_FILE_NOT_KEPT}" in caught.value.message


def test_an_uploaded_roll_that_is_not_archived_and_has_no_folder_is_missing(
    tmp_path: Path, card: Card, dataset: Settings
) -> None:
    """Not a close that stopped: its kept files are not in the library yet."""
    run(card, dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        roll = catalogue.get_roll(ROLL)
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
        for shot in catalogue.list_shots(roll.id):
            catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="test")
            catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="test")
        catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="test")
    unlock(dataset.inbox / ROLL)
    shutil.rmtree(dataset.inbox / ROLL)
    other = make_card(tmp_path / "other", seed=1)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    assert result.rolls_missing == (ROLL,)
    [warning] = result.warnings
    assert "missing from the dataset" in warning


# --- leftovers under .incoming -------------------------------------------------------------


def leftover(settings: Settings, card: Card, rel_path: str) -> Path:
    """A folder an interrupted run left under ``.incoming``, holding a copy of one card file."""
    folder = settings.incoming / "ingest-leftover"
    target = folder / rel_path
    target.parent.mkdir(parents=True)
    shutil.copyfile(card.path(rel_path), target)
    return folder


@pytest.mark.parametrize("rel_path", [A_KEPT_FILE, A_FILE_NOT_KEPT])
def test_a_leftover_copy_of_a_file_that_is_on_the_dataset_elsewhere_is_removed(
    rel_path: str, tmp_path: Path, card: Card, dataset: Settings
) -> None:
    """The other copy is in ``library/`` for a kept file and in ``_rejected/`` for a reject."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    folder = leftover(dataset, card, rel_path)
    other = make_card(tmp_path / "other", seed=1)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    assert result.leftovers_removed == (folder,)
    assert not folder.exists()


@pytest.mark.parametrize("gone", ["deleted", "retired", "retired keeper", "library copy lost"])
def test_a_leftover_copy_is_kept_when_no_other_copy_is_found_on_disk(
    gone: str, tmp_path: Path, card: Card, dataset: Settings
) -> None:
    """The sweep removes a copy only when it has found another one."""
    run(card, dataset)
    finish_roll(dataset, ROLL, not_kept=NOT_KEPT)
    rel_path = A_KEPT_FILE if "ke" in gone or "library" in gone else A_FILE_NOT_KEPT
    if gone == "library copy lost":
        library_place(dataset, A_KEPT_FILE).unlink()
    else:
        delete_set_aside(dataset, ROLL)
    if gone.startswith("retired"):
        retire(dataset, ROLL)
    folder = leftover(dataset, card, rel_path)
    other = make_card(tmp_path / "other", seed=1)

    result = ingest(other.root, dataset, reader=other.metadata_reader)

    assert result.leftovers_removed == ()
    [kept] = result.leftovers_kept
    assert kept.path == folder
    assert (folder / rel_path).read_bytes() == card.path(rel_path).read_bytes()
    assert rel_path in kept.reason
    assert ROLL in kept.reason
    if gone == "library copy lost":
        assert "library" in kept.reason
        assert "do not remove it" in kept.advice
    elif gone == "retired keeper":
        # A second copy of a kept file. The sweep still leaves the decision to a person.
        assert "was kept" in kept.reason
        assert "by hand" in kept.advice
    else:
        assert "was not kept" in kept.reason
        assert "by hand" in kept.advice


def test_the_kinds_of_the_files_not_kept_are_what_the_tests_assume(card: Card) -> None:
    """Pins the fixture: five files in the shots not kept, two of them sidecars."""
    not_kept = [
        file
        for shot in card.expected_shots
        if shot.key in NOT_KEPT
        for file in card.files
        if file.rel_path in shot.rel_paths
    ]
    assert len(not_kept) == NOT_KEPT_FILES
    assert sum(file.kind is FileKind.SIDECAR for file in not_kept) == 2
    assert Stage.SET_ASIDE.value == "set_aside"
