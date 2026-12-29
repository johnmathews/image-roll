"""``image-roll bring-back``: the photos a closed roll did not keep, under review again.

Every roll here is closed by the real promote, archive and close. What must hold: no byte
changes, no sweep deletes a photo that came back, the kept photos stay where they are, and
a run that stops half way is finished by the next one.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest

from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.analysis_models import (
    AnalysisGroupDraft,
    GroupKind,
    ShotAnalysisDraft,
    SignalValue,
    Suggestion,
)
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileFate,
    RetiredOutcome,
    RollState,
    Stage,
)
from image_roll.catalogue.store import (
    Catalogue,
    DuplicateRollError,
    RollNotReturnableError,
    UnknownRollError,
)
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.errors import MissingCopyError
from image_roll.ingest.run import ingest
from image_roll.promote.promote import promote_roll
from image_roll.retention import bring_back as module
from image_roll.retention import cli as retention_cli
from image_roll.retention import sweep as sweep_module
from image_roll.retention.bring_back import ACTOR, BringBackError, bring_back
from image_roll.retention.remove import RollBusyError, plan_removal, remove_roll
from image_roll.upload.archive import library_lock
from image_roll.upload.close import CloseError, close_roll
from tests.ingest.support import finish_roll
from tests.promote.rolls import (
    OTHER,
    RAW_ONLY,
    RAW_RENDERED,
    SHOTS,
    VIDEO,
    Crash,
    build_roll,
    snapshot,
    tree,
)
from tests.retention.conftest import NOT_KEPT, NOT_KEPT_PATHS, Clock, MakeRoll, whole_tree
from tests.support.rolls import Card

OLD = "2026-12-01_test_01"
NEW = "2026-12-01_test_02"
EVERY_SHOT = tuple(key for key, _, _ in SHOTS)


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    retention_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


def after_the_retention(clock: Clock) -> None:
    clock.advance(REJECT_RETENTION + timedelta(days=1))


def test_the_photos_not_kept_become_a_new_roll_and_no_byte_changes(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    built = closed_roll(OLD)
    # Whoever closed the roll had viewed them.
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE shots SET viewed = 1")
    library = tree(settings.library)
    aside = tree(settings.rejected / OLD)
    preview = cache_path(settings, OLD, "a" * 64, ProxySize.PREVIEW)
    preview.parent.mkdir(parents=True, exist_ok=True)
    preview.write_bytes(b"jpeg")

    done = bring_back(catalogue, settings, OLD)

    assert (done.roll.name, done.roll.state) == (NEW, RollState.INGESTED)
    assert (done.shots, done.files, done.warnings) == (2, 2, ())
    assert done.folder == settings.inbox / NEW
    assert tree(done.folder) == aside
    assert {path: aside[path] for path in NOT_KEPT_PATHS} == {
        path: built.contents[path] for path in NOT_KEPT_PATHS
    }
    # Read-only again, as ingest leaves a roll.
    assert not any(mode & 0o222 for mode, _, _ in snapshot(done.folder).values())
    assert not (settings.rejected / OLD).exists()
    assert tree(settings.library) == library
    assert not preview.exists()

    assert catalogue.get_roll(NEW) == done.roll
    shots = catalogue.list_shots(done.roll.id)
    assert {shot.key for shot in shots} == set(NOT_KEPT)
    assert {(shot.decision, shot.viewed) for shot in shots} == {(Decision.UNDECIDED, False)}
    files = catalogue.list_files(roll_id=done.roll.id)
    assert {str(record.rel_path) for record in files} == set(NOT_KEPT_PATHS)
    assert {(record.stage, record.set_aside_at) for record in files} == {(Stage.INBOX, None)}


def test_the_old_roll_retires_with_its_kept_files_and_every_change_is_logged(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    built = closed_roll(OLD)
    kept = [
        record
        for record in catalogue.list_files(roll_id=built.roll.id)
        if record.stage is Stage.ARCHIVED
    ]

    new = bring_back(catalogue, settings, OLD).roll

    with pytest.raises(UnknownRollError):
        catalogue.get_roll(OLD)
    (retired,) = catalogue.list_retired_rolls()
    assert (retired.name, retired.outcome) == (OLD, RetiredOutcome.FINISHED)
    assert (retired.shots, retired.files_archived, retired.files_deleted) == (4, len(kept), 0)
    copies = catalogue.retired_copies(record.sha256 for record in kept)
    assert {(each.fate, each.library_path) for found in copies.values() for each in found} == {
        (FileFate.ARCHIVED, record.library_path) for record in kept
    }
    first, *moves = catalogue.events(roll_id=new.id)
    assert (first.action, first.actor) == ("roll_brought_back", ACTOR)
    assert first.detail == {"from": OLD, "shots": 2, "files": 2}
    assert [(each.action, each.old, each.new) for each in moves] == [
        ("stage_changed", "set_aside", "inbox")
    ] * 2


def test_no_later_sweep_deletes_a_photo_that_came_back(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    closed_roll(OLD)
    bring_back(catalogue, settings, OLD)
    before = snapshot(settings.inbox / NEW)
    after_the_retention(clock)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok and result.files == ()
    assert snapshot(settings.inbox / NEW) == before


def test_the_new_roll_goes_through_the_whole_pipeline_and_can_come_back_again(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll(OLD)
    bring_back(catalogue, settings, OLD)
    finish_roll(settings, NEW, not_kept=(OTHER,))
    assert built.contents["DCIM/100TEST/MOV_0005.MP4"] in tree(settings.library).values()

    again = bring_back(catalogue, settings, NEW)

    assert again.roll.name == "2026-12-01_test_03"
    assert set(tree(again.folder)) == {"MISC/notes.bin"}
    finish_roll(settings, again.roll.name, not_kept=(OTHER,))
    after_the_retention(clock)
    result = sweep_module.sweep(catalogue, settings)
    assert result.ok and len(result.deleted) == 1
    assert catalogue.list_rolls() == []


def test_a_roll_with_nothing_kept_comes_back_whole(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    built = closed_roll(OLD, not_kept=EVERY_SHOT)

    done = bring_back(catalogue, settings, OLD)

    assert tree(done.folder) == built.contents
    assert done.shots == len(EVERY_SHOT)


def test_the_roll_that_came_back_can_be_removed_like_any_other(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    """The old roll's events named these shots. None is left to hold their rows."""
    closed_roll(OLD)
    new = bring_back(catalogue, settings, OLD).roll

    catalogue.remove_roll(new.id, actor="test")

    assert catalogue.list_rolls() == []


def test_a_card_with_the_photos_makes_no_second_copy(
    settings: Settings, catalogue: Catalogue, card: Card
) -> None:
    ingest(card.root, settings, reader=card.metadata_reader)
    (roll,) = catalogue.list_rolls()
    left_out = catalogue.list_shots(roll.id)[0].key
    finish_roll(settings, roll.name, not_kept=(left_out,))
    bring_back(catalogue, settings, roll.name)

    again = ingest(card.root, settings, reader=card.metadata_reader)

    assert again.roll is None
    assert len(catalogue.list_rolls()) == 1


# --- refused, with nothing changed ---------------------------------------------------------


def test_rolls_that_cannot_come_back_are_refused(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    kept_all = closed_roll("2026-12-01_kept_01", keep_all=True).name
    not_closed = closed_roll("2026-12-01_open_01", close=False).name
    partly = closed_roll("2026-12-01_part_01").roll
    after_the_retention(clock)
    due = next(each for each in catalogue.deletable_files(clock()) if each.roll_id == partly.id)
    catalogue.mark_deleted(due.file_id, now=clock(), actor="test")
    before = whole_tree(settings.photos_root)
    events = len(catalogue.events())

    for name, says in (
        (kept_all, "every file of it was kept"),
        (not_closed, "only a closed roll"),
        (partly.name, "already deleted"),
    ):
        with pytest.raises(RollNotReturnableError, match=says) as caught:
            bring_back(catalogue, settings, name)
        assert "Nothing was changed" in caught.value.message
        assert caught.value.hint
    with pytest.raises(UnknownRollError):
        bring_back(catalogue, settings, "2026-12-01_none_01")

    assert whole_tree(settings.photos_root) == before
    assert len(catalogue.events()) == events


@pytest.mark.parametrize(
    ("damage", "says"),
    [
        ("no folder", "is not there"),
        ("a link", "is not there"),
        ("a missing file", "is missing"),
        ("a shorter file", "bytes where"),
        ("a stranger", "is not one of the roll's files"),
    ],
)
def test_a_folder_that_is_not_what_the_catalogue_lists_is_refused(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, damage: str, says: str
) -> None:
    built = closed_roll(OLD)
    aside = settings.rejected / OLD
    victim = aside / NOT_KEPT_PATHS[0]
    if damage == "no folder":
        aside.rename(settings.photos_root / "elsewhere")
    elif damage == "a link":
        aside.rename(settings.photos_root / "elsewhere")
        aside.symlink_to(settings.photos_root / "elsewhere")
    elif damage == "a missing file":
        victim.unlink()
    elif damage == "a shorter file":
        victim.chmod(0o644)
        victim.write_bytes(b"short")
    else:
        (aside / "stranger.txt").write_bytes(b"not ours")
    events = len(catalogue.events())

    with pytest.raises(BringBackError, match=says) as caught:
        bring_back(catalogue, settings, OLD)

    assert "Nothing was changed" in caught.value.message
    assert catalogue.get_roll(OLD).id == built.roll.id
    assert len(catalogue.events()) == events
    assert not (settings.inbox / NEW).exists()


def test_a_name_that_is_taken_changes_nothing(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    built = closed_roll(OLD)
    other = closed_roll("2026-12-02_test_01", close=False)
    files = catalogue.list_files(roll_id=built.roll.id)

    for taken in (OLD, other.name):
        with pytest.raises(DuplicateRollError):
            catalogue.bring_back_roll(built.roll.id, taken, actor="test")

    assert catalogue.get_roll(OLD).state is RollState.CLOSED
    assert catalogue.list_files(roll_id=built.roll.id) == files


# --- a run that stops half way -------------------------------------------------------------


def test_a_run_that_stops_before_the_folder_moves_is_finished_by_the_next(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    card: Card,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    closed_roll(OLD)
    aside = tree(settings.rejected / OLD)

    def crash(*_: object) -> None:
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(module, "_move_back", crash)
        with pytest.raises(Crash):
            bring_back(catalogue, settings, OLD)
    assert catalogue.get_roll(NEW).state is RollState.INGESTED
    assert not (settings.inbox / NEW).exists()

    # Neither a sweep after the 14 days nor an ingest touches the folder that waits.
    after_the_retention(clock)
    assert sweep_module.sweep(catalogue, settings).files == ()
    warned = ingest(card.root, settings, reader=card.metadata_reader).warnings
    assert any(f"image-roll bring-back {OLD}" in each for each in warned)
    assert tree(settings.rejected / OLD) == aside

    assert run(["bring-back", OLD, "--yes"], settings) == 0

    assert "An earlier run" in capsys.readouterr().out
    assert tree(settings.inbox / NEW) == aside
    assert not (settings.rejected / OLD).exists()


@pytest.fixture
def half_way(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """A bring-back that died after the catalogue's change. Returns the folder that waits."""
    closed_roll(OLD)

    def crash(*_: object) -> None:
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(module, "_move_back", crash)
        with pytest.raises(Crash):
            bring_back(catalogue, settings, OLD)
    return settings.rejected / OLD


@pytest.mark.parametrize("dry_run", [True, False])
def test_the_sweep_says_that_a_folder_that_waits_holds_the_only_copies(
    settings: Settings, catalogue: Catalogue, half_way: Path, dry_run: bool
) -> None:
    before = tree(half_way)

    lines = sweep_module.report(sweep_module.sweep(catalogue, settings, dry_run=dry_run))

    (said,) = [line for line in lines if str(half_way) in line]
    assert NEW in said and f"image-roll bring-back {OLD}" in said and "Leave them" in said
    assert "remove" not in said
    assert tree(half_way) == before


def test_a_roll_whose_folder_waits_is_not_removed(
    settings: Settings, catalogue: Catalogue, half_way: Path
) -> None:
    for attempt in (plan_removal, remove_roll):
        with pytest.raises(RollBusyError) as caught:
            attempt(catalogue, settings, NEW)
        assert caught.value.hint and f"image-roll bring-back {OLD}" in caught.value.hint
    assert catalogue.get_roll(NEW).state is RollState.INGESTED

    bring_back(catalogue, settings, OLD)
    assert remove_roll(catalogue, settings, NEW).folder == settings.inbox / NEW


def test_a_folder_put_at_the_new_place_hides_nothing(
    settings: Settings, catalogue: Catalogue, half_way: Path
) -> None:
    (settings.inbox / NEW).mkdir()

    lines = sweep_module.report(sweep_module.sweep(catalogue, settings))

    assert any("only copies" in line and str(half_way) in line for line in lines)
    with pytest.raises(RollBusyError):
        remove_roll(catalogue, settings, NEW)


def test_a_folder_that_was_moved_away_by_hand_is_not_reported_as_back(
    settings: Settings, catalogue: Catalogue, half_way: Path
) -> None:
    half_way.rename(settings.photos_root / "elsewhere")
    with pytest.raises(BringBackError, match="is not there"):
        bring_back(catalogue, settings, OLD)
    (settings.inbox / NEW).mkdir()
    with pytest.raises(BringBackError, match="is missing"):
        bring_back(catalogue, settings, OLD)


def test_an_old_folder_put_back_later_is_not_taken_for_a_roll_that_closed(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    """Somebody restores ``_rejected/<old>`` from a snapshot after the new roll had closed."""
    closed_roll(OLD)
    bring_back(catalogue, settings, OLD)
    finish_roll(settings, NEW, not_kept=EVERY_SHOT)
    restored = settings.rejected / OLD
    shutil.copytree(settings.rejected / NEW, restored)
    before = tree(restored)

    with pytest.raises(BringBackError, match="already brought back"):
        bring_back(catalogue, settings, OLD)
    lines = sweep_module.report(sweep_module.sweep(catalogue, settings))

    assert not any("only copies" in line for line in lines)
    assert tree(restored) == before and not (settings.inbox / NEW).exists()


@pytest.mark.parametrize("stray", [False, True])
def test_the_close_offers_the_command_only_when_it_would_work(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, stray: bool
) -> None:
    closed_roll(OLD, close=False)
    if stray:
        (settings.inbox / OLD).chmod(0o755)
        (settings.inbox / OLD / "stranger.txt").write_bytes(b"not ours")

    message = close_roll(catalogue, settings, OLD).message

    assert (f"image-roll bring-back {OLD}" in message) is not stray
    assert ("copy it out" in message) is stray


def test_a_roll_approved_while_its_folder_waited_is_finished_and_closes(
    settings: Settings,
    catalogue: Catalogue,
    half_way: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = tree(half_way)
    promote_roll(catalogue, settings, NEW, keep_nothing=True)
    with pytest.raises(CloseError):
        close_roll(catalogue, settings, NEW)

    assert run(["bring-back", OLD, "--yes"], settings) == 0
    said = capsys.readouterr().out
    assert "no longer deletes" not in said and "analyse" not in said
    assert f"image-roll bring-back {NEW}" in said
    close_roll(catalogue, settings, NEW)

    assert tree(settings.rejected / NEW) == before
    with pytest.raises(BringBackError, match="already brought back"):
        bring_back(catalogue, settings, OLD)


def test_a_card_whose_photos_wait_is_told_how_to_finish(
    settings: Settings, catalogue: Catalogue, card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    ingest(card.root, settings, reader=card.metadata_reader)
    (roll,) = catalogue.list_rolls()
    finish_roll(settings, roll.name, not_kept=(catalogue.list_shots(roll.id)[0].key,))
    with monkeypatch.context() as patch:
        patch.setattr(module, "_move_back", lambda *_: (_ for _ in ()).throw(Crash()))
        with pytest.raises(Crash):
            bring_back(catalogue, settings, roll.name)

    with pytest.raises(MissingCopyError) as caught:
        ingest(card.root, settings, reader=card.metadata_reader)

    assert caught.value.hint and f"image-roll bring-back {roll.name}" in caught.value.hint
    assert "snapshot" not in caught.value.hint


def test_a_folder_that_changed_while_it_waited_is_not_moved(
    settings: Settings, catalogue: Catalogue, half_way: Path
) -> None:
    (half_way / "stranger.txt").write_bytes(b"not ours")

    with pytest.raises(BringBackError, match="is not one of the roll's files"):
        bring_back(catalogue, settings, OLD)

    assert half_way.is_dir() and not (settings.inbox / NEW).exists()


def test_a_run_that_stops_after_the_move_is_tidied_by_the_next(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_roll(OLD)

    def crash(_: Path) -> bool:
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(module, "make_read_only", crash)
        with pytest.raises(Crash):
            bring_back(catalogue, settings, OLD)
    preview = cache_path(settings, OLD, "a" * 64, ProxySize.PREVIEW)
    preview.parent.mkdir(parents=True, exist_ok=True)
    preview.write_bytes(b"jpeg")

    for _ in range(2):
        done = bring_back(catalogue, settings, OLD)
        assert done.roll.name == NEW
        assert not any(mode & 0o222 for mode, _, _ in snapshot(done.folder).values())
        assert not preview.exists()


@pytest.mark.parametrize("stops_at", ["_log_stage", "_retire"])
def test_a_failure_inside_the_catalogues_change_leaves_the_old_roll_whole(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
    stops_at: str,
) -> None:
    built = closed_roll(OLD)
    before = "\n".join(catalogue._connection.iterdump())

    def crash(*_: object, **__: object) -> None:
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(catalogue, stops_at, crash)
        with pytest.raises(Crash):
            bring_back(catalogue, settings, OLD)

    assert "\n".join(catalogue._connection.iterdump()) == before
    assert catalogue.get_roll(OLD).id == built.roll.id
    assert set(tree(settings.rejected / OLD)) == set(NOT_KEPT_PATHS)


def test_it_waits_for_a_sweep_and_then_looks_again(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sweep that held the lock deleted the photos: what was true before it is not now."""
    closed_roll(OLD)
    after_the_retention(clock)
    real = library_lock

    @contextlib.contextmanager
    def after_a_sweep(used: Settings) -> Iterator[None]:
        sweep_module.sweep(catalogue, used)
        with real(used):
            yield

    monkeypatch.setattr(module, "library_lock", after_a_sweep)

    with pytest.raises(UnknownRollError):
        bring_back(catalogue, settings, OLD)

    assert catalogue.list_rolls() == []


def test_the_folder_moves_only_while_the_lock_is_held(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_roll(OLD)
    real = module._move_back
    refused: list[bool] = []

    def moves(aside: Path, final: Path, name: str) -> None:
        with settings.archive_lock.open("w") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                refused.append(True)
        real(aside, final, name)

    monkeypatch.setattr(module, "_move_back", moves)
    bring_back(catalogue, settings, OLD)
    assert refused == [True]


def test_a_folder_that_cannot_move_is_named_and_the_command_finishes_it_later(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_roll(OLD)

    def refuses(self: Path, target: Path) -> Path:
        raise PermissionError(13, "Permission denied")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", refuses)
        with pytest.raises(BringBackError) as caught:
            bring_back(catalogue, settings, OLD)
    assert str(settings.rejected / OLD) in caught.value.message
    assert caught.value.hint and f"image-roll bring-back {OLD}" in caught.value.hint

    assert bring_back(catalogue, settings, OLD).folder.is_dir()


def test_a_folder_already_in_the_inbox_is_never_replaced(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_roll(OLD)
    (settings.inbox / NEW).mkdir()
    monkeypatch.setattr(module, "next_roll_name", lambda *_: NEW)

    with pytest.raises(BringBackError, match="already exists"):
        bring_back(catalogue, settings, OLD)

    assert set(tree(settings.rejected / OLD)) == set(NOT_KEPT_PATHS)


# --- the command ---------------------------------------------------------------------------


def test_the_command_asks_first_and_says_what_it_did(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    closed_roll(OLD)
    before = whole_tree(settings.photos_root)
    monkeypatch.setattr("builtins.input", lambda _: "no")

    assert run(["bring-back", OLD], settings) == 1

    out = capsys.readouterr().out
    assert "2 shots, 2 files" in out and "4 kept shots stay" in out
    assert "Nothing was changed." in out
    assert whole_tree(settings.photos_root) == before

    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert run(["bring-back", OLD], settings) == 0
    out = capsys.readouterr().out
    assert NEW in out and f"image-roll analyse {NEW}" in out


def test_the_command_with_no_terminal_changes_nothing_and_names_yes(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_roll(OLD)

    def closed(_: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)
    with pytest.raises(ImageRollError) as caught:
        run(["bring-back", OLD], settings)

    assert caught.value.hint and "--yes" in caught.value.hint
    assert catalogue.get_roll(OLD).state is RollState.CLOSED


def test_an_analysed_roll_comes_back_without_its_old_analysis(
    settings: Settings, catalogue: Catalogue
) -> None:
    """One group holds a kept shot and one that was not: neither may stop the change."""
    built = build_roll(settings, catalogue, OLD)
    pair = tuple(
        ShotAnalysisDraft(
            shot_id=built.shots[key].id,
            source_file_id=catalogue.list_files(shot_id=built.shots[key].id)[0].id,
            suggestion=Suggestion.NONE,
            signals=(SignalValue(name="sharpness", value=1.0, score=0.5),),
        )
        for key in (RAW_RENDERED, RAW_ONLY)
    )
    catalogue.replace_roll_analysis(
        built.roll.id, [AnalysisGroupDraft(kind=GroupKind.BURST, shots=pair)]
    )
    finish_roll(settings, OLD, not_kept=(RAW_ONLY,))
    assert catalogue.get_shot_analysis(built.shots[RAW_ONLY].id) is not None

    new = bring_back(catalogue, settings, OLD).roll

    assert {shot.id for shot in catalogue.list_shots(new.id)} == {built.shots[RAW_ONLY].id}
    assert catalogue.get_shot_analysis(built.shots[RAW_ONLY].id) is None
    assert catalogue.list_analysis_groups(new.id) == []


def test_an_edit_and_an_old_reject_decision(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll
) -> None:
    """An edit belongs to the photo's checksum, so it is there again. A ``reject`` of an
    earlier release comes back as undecided."""
    built = closed_roll(OLD, not_kept=(RAW_RENDERED, VIDEO))
    raw = hashlib.sha256(built.contents["DCIM/100TEST/IMG_0001.RAF"]).hexdigest()
    connection = catalogue._connection
    connection.execute(
        "INSERT INTO edits (sha256, document, changed_at, changed_by) VALUES (?, '{}', 'x', 'y')",
        (raw,),
    )
    connection.execute(
        "UPDATE shots SET decision = 'reject' WHERE id = ?", (built.shots[VIDEO].id,)
    )

    new = bring_back(catalogue, settings, OLD).roll

    assert connection.execute("SELECT count(*) FROM edits WHERE sha256 = ?", (raw,)).fetchone()[0]
    assert {shot.decision for shot in catalogue.list_shots(new.id)} == {Decision.UNDECIDED}
