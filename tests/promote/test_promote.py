"""Promote: kept shots reach the outbox, the inbox is untouched, a crash is recoverable."""

from __future__ import annotations

import errno
import fcntl
import logging
import os
import sqlite3
import stat
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.models import (
    REJECT_RETENTION,
    REVIEWABLE_ROLL_STATES,
    Decision,
    RollState,
    Stage,
)
from image_roll.catalogue.store import (
    ROLL_STATE_CHANGED,
    STAGE_CHANGED,
    Catalogue,
    IllegalStageMoveError,
    RollNotReviewableError,
    UnknownRollError,
)
from image_roll.config import Settings
from image_roll.promote import promote as promote_module
from image_roll.promote.promote import (
    ACTOR,
    FAILED_MARKER,
    NUDGE_PREFIX,
    READY_MARKER,
    UPLOADING_MARKER,
    CopyVerificationError,
    NoShotKeptError,
    OutboxConflictError,
    PromoteError,
    PromoteRunningError,
    PromoteStatus,
    ShotsKeptError,
    SourceChangedError,
    promote_roll,
)
from image_roll.upload.immich_go import scan_outbox
from tests.promote.rolls import (
    LIVE_PHOTO,
    MTIME,
    OTHER,
    RAW_ONLY,
    RAW_RENDERED,
    RENDERED_ONLY,
    ROLL,
    VIDEO,
    BuiltRoll,
    Crash,
    build_roll,
    outbox_snapshot,
    snapshot,
    stages,
    tree,
)
from tests.support.decisions import keep_all_but, store_old_reject

ALL_SHOTS = (RAW_RENDERED, RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO, VIDEO, OTHER)


def set_stage_behind_the_store(settings: Settings, shot_id: int, stage: Stage) -> None:
    """Put a shot's files at a stage the store refuses to give them while the roll is in review."""
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as connection:
        connection.execute("UPDATE files SET stage = ? WHERE shot_id = ?", (stage.value, shot_id))


def clear(catalogue: Catalogue, built: BuiltRoll, *keys: str) -> None:
    """Put shots back to undecided: promote does not keep them."""
    for key in keys:
        catalogue.set_decision(built.shots[key].id, Decision.UNDECIDED, actor="test")


def keep(catalogue: Catalogue, built: BuiltRoll, *keys: str) -> None:
    for key in keys:
        catalogue.set_decision(built.shots[key].id, Decision.KEEP, actor="test")


def outbox_files(settings: Settings, built: BuiltRoll) -> dict[str, bytes]:
    """The roll's files in the outbox, markers left out."""
    found = tree(settings.outbox / built.name)
    return {path: content for path, content in found.items() if path != READY_MARKER}


def expected(built: BuiltRoll, *keys: str) -> dict[str, bytes]:
    return {path: built.contents[path] for path in built.paths_of(*keys)}


def outbox_entries(settings: Settings) -> list[str]:
    """What sits directly in ``20_outbox``."""
    return sorted(path.name for path in settings.outbox.iterdir())


def assert_outbox_matches_decisions(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, *, keep_all: bool = False
) -> None:
    """The invariant of a finished promote.

    The roll is approved, so its decisions are the ones it was approved with. The
    outbox holds exactly the shots that are marked keep, every file's stage
    agrees with its shot's decision, and ``READY`` is there.
    """
    assert catalogue.get_roll(built.name).state is RollState.APPROVED
    shots = catalogue.list_shots(built.roll.id)
    kept = [shot.key for shot in shots if keep_all or shot.decision is Decision.KEEP]
    assert outbox_files(settings, built) == expected(built, *kept)
    now = stages(catalogue, built)
    promoted = built.paths_of(*kept)
    assert {path for path, stage in now.items() if stage is Stage.PROMOTED} == promoted
    assert {path for path, stage in now.items() if stage is Stage.REJECTED} == (
        set(built.contents) - promoted
    )
    assert (settings.outbox / built.name / READY_MARKER).is_file()
    assert list(settings.staging.iterdir()) == []
    assert not settings.promote_lock(built.name).exists()


def crash_in(
    monkeypatch: pytest.MonkeyPatch, target: object, name: str, *, on_call: int = 1
) -> None:
    """Make the ``on_call``-th call of ``target.name`` die. Earlier calls run as usual."""
    real = getattr(target, name)
    calls = 0

    def dying(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == on_call:
            raise Crash(f"{name} call {calls}")
        return real(*args, **kwargs)

    monkeypatch.setattr(target, name, dying)


def trace(catalogue: Catalogue) -> list[str]:
    """Every statement the store's connection runs from now on, in order."""
    statements: list[str] = []
    catalogue._connection.set_trace_callback(statements.append)
    return statements


def stage_transactions(statements: list[str]) -> int:
    """How many of the traced transactions change a file's stage."""
    count, moving = 0, False
    for statement in statements:
        if statement.startswith("BEGIN"):
            moving = False
        elif statement.startswith("UPDATE files SET stage") and not moving:
            moving = True
            count += 1
    return count


# --- what reaches the outbox ---------------------------------------------------------------


def test_promote_copies_exactly_the_kept_shots_files(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    kept = (RAW_RENDERED, RENDERED_ONLY, LIVE_PHOTO, OTHER)
    keep(catalogue, built, *kept)  # RAW_ONLY and VIDEO stay undecided

    result = promote_roll(catalogue, settings, ROLL)

    assert outbox_files(settings, built) == expected(built, *kept)
    assert "DCIM/100TEST/IMG_0001.RAF.xmp" in outbox_files(settings, built)  # the sidecar
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    assert result.status is PromoteStatus.PROMOTED
    assert result.outbox_path == settings.outbox / ROLL
    assert (result.shots_promoted, result.shots_not_kept, result.files_promoted) == (4, 2, 7)
    assert result.roll.state is RollState.APPROVED
    assert outbox_entries(settings) == [".staging", ROLL]
    assert list(settings.staging.iterdir()) == []


def test_a_roll_with_every_shot_marked_keep_is_promoted_whole(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    result = promote_roll(catalogue, settings, ROLL)

    assert outbox_files(settings, kept_roll) == kept_roll.contents
    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}
    assert "Every shot is kept." in result.message


def test_shots_not_kept_go_to_stage_rejected_and_their_files_stay_in_the_inbox(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    """Undecided is not kept, whether the shot was never touched or its keep was cleared."""
    clear(catalogue, kept_roll, RAW_RENDERED, VIDEO)

    promote_roll(catalogue, settings, ROLL)

    now = stages(catalogue, kept_roll)
    not_kept = kept_roll.paths_of(RAW_RENDERED, VIDEO)
    assert {path for path, stage in now.items() if stage is Stage.REJECTED} == not_kept
    assert {path for path, stage in now.items() if stage is Stage.PROMOTED} == (
        set(kept_roll.contents) - not_kept
    )
    for path in not_kept:
        assert (settings.inbox / ROLL / path).read_bytes() == kept_roll.contents[path]
        assert not (settings.outbox / ROLL / path).exists()
    assert list(settings.rejected.iterdir()) == []


def test_keep_all_promotes_every_shot_whatever_its_decision(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    clear(catalogue, kept_roll, RAW_RENDERED, VIDEO)
    store_old_reject(settings, kept_roll.shots[OTHER].id)

    result = promote_roll(catalogue, settings, ROLL, keep_all=True)

    assert outbox_files(settings, kept_roll) == kept_roll.contents
    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}
    assert (result.shots_promoted, result.shots_not_kept) == (6, 0)


def test_the_inbox_is_identical_after_promote(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    clear(catalogue, kept_roll, RAW_ONLY)
    before = snapshot(settings.inbox)
    assert len(before) == 15  # the inbox, .incoming, the roll's four folders and nine files

    promote_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == before
    assert len(outbox_files(settings, kept_roll)) == 8  # and the promote did copy


def test_outbox_copies_are_writable_and_keep_their_modification_time(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    source = settings.inbox / ROLL / "DCIM/100TEST/IMG_0001.RAF"
    assert not source.stat().st_mode & stat.S_IWUSR  # the original is read-only

    promote_roll(catalogue, settings, ROLL)

    folder = settings.outbox / ROLL
    for path in [folder, *folder.rglob("*")]:
        assert path.stat().st_mode & stat.S_IWUSR, f"{path} is not writable"
    assert (folder / "DCIM/100TEST/IMG_0001.RAF").stat().st_mtime == MTIME
    # The folder can move on to 30_done and be removed like any other.
    folder.rename(settings.done / ROLL)


# --- READY and the catalogue ---------------------------------------------------------------


def test_ready_is_written_last(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, VIDEO)
    seen: dict[str, Any] = {}
    real = promote_module._write_ready

    def spy(*args: Any, **kwargs: Any) -> None:
        seen["ready_before"] = (settings.outbox / ROLL / READY_MARKER).exists()
        seen["files"] = outbox_files(settings, kept_roll)
        seen["state"] = catalogue.get_roll(ROLL).state
        seen["stages"] = stages(catalogue, kept_roll)
        seen["events"] = len(catalogue.events(roll_id=kept_roll.roll.id))
        real(*args, **kwargs)

    monkeypatch.setattr(promote_module, "_write_ready", spy)

    promote_roll(catalogue, settings, ROLL)

    kept = (RAW_RENDERED, RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO, OTHER)
    assert seen["ready_before"] is False
    assert seen["files"] == expected(kept_roll, *kept)
    assert seen["state"] is RollState.APPROVED
    assert Stage.INBOX not in seen["stages"].values()
    assert seen["events"] == len(catalogue.events(roll_id=kept_roll.roll.id))  # nothing after READY
    assert (settings.outbox / ROLL / READY_MARKER).is_file()


def spy_on_nudge(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> list[tuple[Path, bool]]:
    """Record each nudge of the outbox: the folder nudged and whether ``READY`` existed."""
    calls: list[tuple[Path, bool]] = []
    real = promote_module._nudge_outbox

    def spy(outbox: Path) -> None:
        calls.append((outbox, (settings.outbox / ROLL / READY_MARKER).is_file()))
        real(outbox)

    monkeypatch.setattr(promote_module, "_nudge_outbox", spy)
    return calls


def spy_on_nudge_files(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> list[Path]:
    """Record each file a nudge makes. Its creation is the event the path unit sees."""
    made: list[Path] = []
    real = tempfile.mkstemp

    def spy(*args: Any, **kwargs: Any) -> tuple[int, str]:
        descriptor, name = real(*args, **kwargs)
        assert (settings.outbox / ROLL / READY_MARKER).is_file()  # READY comes first
        made.append(Path(name))
        return descriptor, name

    monkeypatch.setattr(tempfile, "mkstemp", spy)
    return made


def test_a_dot_file_is_made_and_removed_in_the_outbox_after_ready_is_written(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = spy_on_nudge(monkeypatch, settings)
    made = spy_on_nudge_files(monkeypatch, settings)

    promote_roll(catalogue, settings, ROLL)

    # The path unit watches 20_outbox/ itself, so READY needs an event there after it (#43):
    # a file created in it raises IN_CREATE.
    assert calls == [(settings.outbox, True)]
    [nudge] = made
    assert nudge.parent == settings.outbox
    assert nudge.name.startswith(NUDGE_PREFIX)
    assert not nudge.exists()
    assert outbox_entries(settings) == [".staging", ROLL]


def test_a_nudge_leaves_the_outbox_as_it_was(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[str] = []
    real = tempfile.mkstemp

    def spy(*args: Any, **kwargs: Any) -> tuple[int, str]:
        descriptor, name = real(*args, **kwargs)
        made.append(name)
        return descriptor, name

    monkeypatch.setattr(tempfile, "mkstemp", spy)
    before = outbox_entries(settings)

    promote_module._nudge_outbox(settings.outbox)

    assert len(made) == 1
    assert outbox_entries(settings) == before


def test_a_nudge_that_cannot_make_its_file_does_not_fail_the_promote_and_is_logged(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refused(*args: Any, **kwargs: Any) -> tuple[int, str]:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(tempfile, "mkstemp", refused)

    with caplog.at_level(logging.WARNING, logger="image_roll.promote"):
        result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    [record] = caplog.records
    assert str(settings.outbox) in record.getMessage()
    assert "Permission denied" in record.getMessage()
    assert "image-roll-upload.timer" in record.getMessage()


def test_a_nudge_file_left_behind_is_logged_and_harmless(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    real = Path.unlink

    def refused_for_the_nudge(path: Path, missing_ok: bool = False) -> None:
        if path.name.startswith(NUDGE_PREFIX):
            raise PermissionError(errno.EACCES, "Permission denied")
        real(path, missing_ok=missing_ok)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refused_for_the_nudge)
        with caplog.at_level(logging.WARNING, logger="image_roll.promote"):
            result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    [left] = [path for path in settings.outbox.iterdir() if path.name.startswith(NUDGE_PREFIX)]
    [record] = caplog.records
    assert str(left) in record.getMessage()
    # Every reader of the outbox passes over a dot file: the roll is ready, nothing is skipped.
    scan = scan_outbox(settings)
    assert (scan.ready, scan.skipped) == ((ROLL,), ())
    assert promote_roll(catalogue, settings, ROLL).status is PromoteStatus.ALREADY_PROMOTED


def test_a_rerun_on_a_roll_that_holds_ready_nudges_the_outbox_again(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A crash between READY and the nudge leaves READY that the path unit has not seen.
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_nudge_outbox")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    events_before = len(catalogue.events())
    calls = spy_on_nudge(monkeypatch, settings)
    made = spy_on_nudge_files(monkeypatch, settings)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert calls == [(settings.outbox, True)]
    [nudge] = made
    assert nudge.parent == settings.outbox
    assert not nudge.exists()
    assert len(catalogue.events()) == events_before  # the nudge changes nothing else


@pytest.mark.parametrize("marker", [FAILED_MARKER, UPLOADING_MARKER])
def test_a_rerun_on_a_roll_that_holds_another_marker_does_not_nudge(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    marker: str,
) -> None:
    promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / marker)
    calls = spy_on_nudge(monkeypatch, settings)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert calls == []


def test_every_stage_change_and_the_approval_are_in_the_event_log(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    clear(catalogue, kept_roll, LIVE_PHOTO)
    before = len(catalogue.events())

    promote_roll(catalogue, settings, ROLL)

    events = catalogue.events()[before:]
    assert ACTOR == "promote"
    assert {event.actor for event in events} == {ACTOR}
    changes = {
        event.file_id: (event.old, event.new) for event in events if event.action == STAGE_CHANGED
    }
    records = catalogue.list_files(roll_id=kept_roll.roll.id)
    assert len([event for event in events if event.action == STAGE_CHANGED]) == len(records)
    for record in records:
        target = "rejected" if record.shot_id == kept_roll.shots[LIVE_PHOTO].id else "promoted"
        assert changes[record.id] == ("inbox", target)
    states = [(e.old, e.new) for e in events if e.action == ROLL_STATE_CHANGED]
    assert states == [("ingested", "approved")]
    summary = [event for event in events if event.action == "roll_promoted"]
    assert len(summary) == 1
    assert summary[0].detail == {
        "shots_promoted": 5,
        "shots_not_kept": 1,
        "files": 7,
        "keep_all": False,
        "outbox": str(settings.outbox / ROLL),
        "sidecars_written": 0,
        "stars_not_sent": [],
    }


def test_an_analysed_roll_is_promoted_too(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    catalogue.set_roll_state(kept_roll.roll.id, RollState.ANALYSED, actor="test")

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED


def approved_with_a_kept_shot_at_rejected(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An approved roll whose promote stopped before the rename, with ``RAW_ONLY`` at rejected."""
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_publish")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    set_stage_behind_the_store(settings, built.shots[RAW_ONLY].id, Stage.REJECTED)


def test_a_kept_shot_whose_files_were_at_stage_rejected_is_promoted_through_the_inbox(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Promote never leaves this on an approved roll. A rerun still copes with it."""
    shot = kept_roll.shots[RAW_ONLY]
    approved_with_a_kept_shot_at_rejected(settings, catalogue, kept_roll, monkeypatch)

    promote_roll(catalogue, settings, ROLL)

    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}
    moves = [
        (event.old, event.new)
        for event in catalogue.events(shot_id=shot.id)
        if event.action == STAGE_CHANGED
    ]
    assert moves == [("rejected", "inbox"), ("inbox", "promoted")]
    assert "DCIM/100TEST/IMG_0002.DNG" in outbox_files(settings, kept_roll)


def test_the_stage_changes_of_an_approval_are_one_transaction(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A commit per shot locked the review app's reads out once per shot (#56)."""
    clear(catalogue, kept_roll, VIDEO, OTHER)
    approved_with_a_kept_shot_at_rejected(settings, catalogue, kept_roll, monkeypatch)
    before = len(catalogue.events())
    statements = trace(catalogue)

    promote_roll(catalogue, settings, ROLL)

    assert stage_transactions(statements) == 1
    changed = [e for e in catalogue.events()[before:] if e.action == STAGE_CHANGED]
    assert len(changed) == len(kept_roll.contents) + len(kept_roll.paths_of(RAW_ONLY))
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


def test_the_stage_changes_of_a_roll_with_nothing_kept_are_one_transaction(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    clear(catalogue, kept_roll, *ALL_SHOTS)
    statements = trace(catalogue)

    promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert stage_transactions(statements) == 1
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}


# --- a source that changed -----------------------------------------------------------------


def test_a_source_file_that_no_longer_matches_its_checksum_stops_the_promote(
    settings: Settings, catalogue: Catalogue
) -> None:
    changed = "DCIM/100TEST/IMG_0004.MOV"
    built = build_roll(settings, catalogue, changed_on_disk=[changed])
    keep_all_but(catalogue, built.roll.id)
    before = snapshot(settings.inbox)

    with pytest.raises(SourceChangedError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert changed in caught.value.message
    assert "checksum" in caught.value.message
    assert caught.value.hint
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}
    assert snapshot(settings.inbox) == before


def test_a_source_file_that_is_missing_stops_the_promote(
    settings: Settings, catalogue: Catalogue
) -> None:
    missing = "DCIM/100TEST/IMG_0003.HEIC"
    built = build_roll(settings, catalogue, missing_on_disk=[missing])
    keep_all_but(catalogue, built.roll.id)

    with pytest.raises(SourceChangedError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert missing in caught.value.message
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}


def test_a_changed_file_of_a_shot_that_is_not_kept_does_not_stop_the_promote(
    settings: Settings, catalogue: Catalogue
) -> None:
    built = build_roll(settings, catalogue, changed_on_disk=["DCIM/100TEST/MOV_0005.MP4"])
    keep_all_but(catalogue, built.roll.id, (VIDEO,))

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert len(outbox_files(settings, built)) == 8
    assert "DCIM/100TEST/MOV_0005.MP4" not in outbox_files(settings, built)
    assert (settings.outbox / ROLL / READY_MARKER).is_file()


def test_each_copy_is_flushed_and_then_read_back_past_the_cache(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The kernel drops only pages that are flushed, so the order matters (#73)."""
    steps: list[tuple[str, int]] = []
    real_fsync = os.fsync

    def fsync(descriptor: int) -> None:
        steps.append(("flush", os.fstat(descriptor).st_ino))
        real_fsync(descriptor)

    def fadvise(descriptor: int, offset: int, length: int, advice: int) -> None:
        steps.append(("drop", os.fstat(descriptor).st_ino))

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "posix_fadvise", fadvise, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)

    promote_roll(catalogue, settings, ROLL)

    outbox = settings.outbox / ROLL
    copies = [(outbox / path).stat().st_ino for path in outbox_files(settings, kept_roll)]
    assert copies
    for inode in copies:
        assert ("flush", inode) in steps
        assert steps.index(("flush", inode)) < steps.index(("drop", inode))


def test_a_copy_that_does_not_read_back_the_same_stops_the_promote(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = promote_module._sha256_of
    target = "IMG_0002.DNG"

    def lying(path: Path) -> str:
        return "0" * 64 if path.name == target else real(path)

    monkeypatch.setattr(promote_module, "_sha256_of", lying)

    with pytest.raises(CopyVerificationError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert target in caught.value.message
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}


def test_a_staging_folder_that_cannot_be_written_is_an_error_message(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    settings.staging.rmdir()
    settings.staging.write_text("a file where the staging folder belongs")

    with pytest.raises(PromoteError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert str(settings.staging) in caught.value.message
    assert caught.value.hint
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED


# --- crash points --------------------------------------------------------------------------


def test_a_crash_after_the_approval_before_the_rename_leaves_the_outbox_empty_and_a_rerun_succeeds(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, OTHER)
    before = snapshot(settings.inbox)
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_publish")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)

    assert outbox_entries(settings) == [".staging"]
    assert (settings.staging / ROLL).is_dir()  # the copy the crash left behind
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED  # decisions are frozen
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    kept = (RAW_RENDERED, RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO, VIDEO)
    assert outbox_files(settings, kept_roll) == expected(kept_roll, *kept)
    assert (settings.outbox / ROLL / READY_MARKER).is_file()
    assert list(settings.staging.iterdir()) == []
    assert snapshot(settings.inbox) == before


def test_a_crash_while_copying_leaves_a_partial_staging_folder_that_a_rerun_replaces(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_copy_verified", on_call=3)
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    stale = settings.staging / ROLL
    assert len(tree(stale)) == 2
    (stale / "left-by-the-crash.tmp").write_bytes(b"half a file")
    assert outbox_entries(settings) == [".staging"]

    promote_roll(catalogue, settings, ROLL)

    assert outbox_files(settings, kept_roll) == kept_roll.contents


def test_a_crash_before_the_approval_leaves_the_roll_in_review_and_a_rerun_uses_the_decisions_then(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "approve_roll")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL, keep_all=True)
    assert outbox_entries(settings) == [".staging"]  # nothing reaches the outbox before approval
    assert len(tree(settings.staging / ROLL)) == len(kept_roll.contents)
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}
    # The roll is still under review, so the owner changes a decision before the rerun.
    clear(catalogue, kept_roll, RAW_RENDERED)

    # The rerun does not keep all, and the crashed run's wish to keep all does not outlive it.
    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (5, 1)
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    assert RAW_RENDERED not in {
        shot.key
        for shot in catalogue.list_shots(kept_roll.roll.id)
        if shot.decision is Decision.KEEP
    }
    restarted = [e for e in catalogue.events() if e.action == "promote_restarted"]
    assert [event.detail for event in restarted] == [{"cleared": ["staging"]}]


def test_an_unmarked_outbox_folder_of_the_rolls_own_files_is_replaced_while_the_roll_is_in_review(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    """A leftover no promote makes any more: a copy in the outbox of a roll not yet approved."""
    folder = settings.outbox / ROLL
    (folder / "DCIM/100TEST").mkdir(parents=True)
    (folder / "DCIM/100TEST/IMG_0001.JPG").write_bytes(b"a stale copy")
    clear(catalogue, kept_roll, RAW_RENDERED)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    restarted = [e for e in catalogue.events() if e.action == "promote_restarted"]
    assert [event.detail for event in restarted] == [{"cleared": ["outbox"]}]


def test_a_crash_among_the_stage_changes_leaves_none_made_and_a_rerun_makes_them_all(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, VIDEO, OTHER)
    approved = len(catalogue.events())
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "_move_shot", on_call=3)
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    assert not (folder / READY_MARKER).exists()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    # One transaction makes every stage change, so a crash among them leaves none made.
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}
    assert STAGE_CHANGED not in [event.action for event in catalogue.events()[approved:]]
    files_before = outbox_files(settings, kept_roll)

    # The rerun asks for something else. What reached the outbox decides.
    result = promote_roll(catalogue, settings, ROLL, keep_all=True)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (4, 2)
    assert outbox_files(settings, kept_roll) == files_before
    now = stages(catalogue, kept_roll)
    not_kept = kept_roll.paths_of(VIDEO, OTHER)
    assert {path for path, stage in now.items() if stage is Stage.REJECTED} == not_kept
    assert {path for path, stage in now.items() if stage is Stage.PROMOTED} == (
        set(kept_roll.contents) - not_kept
    )
    assert (folder / READY_MARKER).is_file()
    changed = [event for event in catalogue.events() if event.action == STAGE_CHANGED]
    assert len(changed) == len(kept_roll.contents)  # one change per file, none repeated


def test_a_crash_between_the_catalogue_changes_and_ready_is_finished_by_a_rerun(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_write_ready")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    assert not (folder / READY_MARKER).exists()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}
    events_before = len(catalogue.events())

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert result.outbox_path == folder
    assert (folder / READY_MARKER).is_file()
    assert outbox_files(settings, kept_roll) == kept_roll.contents
    new = [event.action for event in catalogue.events()[events_before:]]
    assert new == ["roll_promoted"]


def test_an_approved_roll_with_part_of_a_shot_in_the_outbox_is_copied_again_from_the_inbox(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, OTHER)
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_write_ready")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    (settings.outbox / ROLL / "DCIM/100TEST/IMG_0004.MOV").unlink()
    before = snapshot(settings.inbox)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    restarted = [e for e in catalogue.events() if e.action == "promote_restarted"]
    assert [event.detail for event in restarted] == [{"cleared": ["outbox"]}]
    changed = [event for event in catalogue.events() if event.action == STAGE_CHANGED]
    assert len(changed) == len(kept_roll.contents)  # one change per file, none repeated
    assert snapshot(settings.inbox) == before


def test_an_approved_roll_with_a_damaged_copy_in_the_outbox_is_copied_again_from_the_inbox(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file that is present is not enough: it has to read back with its checksum."""
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "move_roll_files")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    (settings.outbox / ROLL / "DCIM/100TEST/IMG_0002.DNG").write_bytes(b"cut short by a power cut")

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


def test_an_approved_roll_whose_outbox_folder_holds_a_shot_not_kept_is_refused_and_left_alone(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Promote never copies a shot that is not kept, so it will not guess how one got there."""
    clear(catalogue, kept_roll, VIDEO)
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_write_ready")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    (folder / "DCIM/100TEST/MOV_0005.MP4").write_bytes(
        kept_roll.contents["DCIM/100TEST/MOV_0005.MP4"]
    )
    before = snapshot(folder)

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "MOV_0005.MP4" in caught.value.message
    assert "a shot that was not kept" in caught.value.message
    assert caught.value.hint
    assert snapshot(folder) == before
    assert not (folder / READY_MARKER).exists()


def test_an_approved_roll_whose_outbox_folder_holds_a_file_that_is_not_the_rolls_is_refused(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_write_ready")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    (folder / "DCIM/100TEST/IMG_0001.JPG").unlink()  # incomplete, so a rerun would rebuild it
    (folder / "wedding.jpg").write_bytes(b"not ours to delete")
    before = snapshot(folder)

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "wedding.jpg" in caught.value.message
    assert snapshot(folder) == before
    assert not (folder / READY_MARKER).exists()


def test_a_file_removed_from_the_outbox_before_ready_stops_the_promote_and_a_rerun_repairs_it(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = promote_module._publish

    def publish_then_lose_a_file(staged: Path, folder: Path) -> None:
        real(staged, folder)
        (folder / "MISC/notes.bin").unlink()

    with monkeypatch.context() as patch:
        patch.setattr(promote_module, "_publish", publish_then_lose_a_file)
        with pytest.raises(OutboxConflictError) as caught:
            promote_roll(catalogue, settings, ROLL)

    assert "MISC/notes.bin" in caught.value.message
    assert f"image-roll promote {ROLL}" in (caught.value.hint or "")
    assert not (settings.outbox / ROLL / READY_MARKER).exists()
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}  # no stage moved on a guess

    promote_roll(catalogue, settings, ROLL)

    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


# --- decisions are frozen at the approval, and the outbox follows them ----------------------


def test_a_decision_changed_while_the_copy_runs_is_what_reaches_the_outbox(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The review API accepts a decision until the roll is approved. Promote must honour it."""
    clear(catalogue, kept_roll, RAW_RENDERED)
    keep(catalogue, kept_roll, RAW_ONLY)
    before = snapshot(settings.inbox)
    real = promote_module._sync_tree
    changed: list[bool] = []

    def owner_changes_their_mind(root: Path) -> None:
        if not changed:  # the first copy has finished and the roll is not approved yet
            changed.append(True)
            with Catalogue.open(settings.catalogue_db) as other:
                other.set_decision(kept_roll.shots[RAW_RENDERED].id, Decision.KEEP, actor="web")
                other.set_decision(kept_roll.shots[RAW_ONLY].id, Decision.UNDECIDED, actor="web")
        real(root)

    monkeypatch.setattr(promote_module, "_sync_tree", owner_changes_their_mind)

    result = promote_roll(catalogue, settings, ROLL)

    assert changed
    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept, result.files_promoted) == (5, 1, 8)
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    now = stages(catalogue, kept_roll)
    assert {now[path] for path in kept_roll.paths_of(RAW_RENDERED)} == {Stage.PROMOTED}
    assert {now[path] for path in kept_roll.paths_of(RAW_ONLY)} == {Stage.REJECTED}
    assert "DCIM/100TEST/IMG_0002.DNG" not in outbox_files(settings, kept_roll)
    assert snapshot(settings.inbox) == before


def test_every_keep_cleared_while_the_copy_runs_stops_at_approved_until_it_is_confirmed(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F2: the check before the copy cannot see this, so the approved roll waits for a yes."""
    real = promote_module._sync_tree

    def clear_every_keep(root: Path) -> None:
        with Catalogue.open(settings.catalogue_db) as other:
            for shot in kept_roll.shots.values():
                other.set_decision(shot.id, Decision.UNDECIDED, actor="web")
        monkeypatch.setattr(promote_module, "_sync_tree", real)
        real(root)

    monkeypatch.setattr(promote_module, "_sync_tree", clear_every_keep)
    before = snapshot(settings.inbox)

    with pytest.raises(NoShotKeptError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert caught.value.approved is True
    assert "no shot of its 6 shots is marked keep" in caught.value.message
    assert "The last keep was cleared while promote was copying" in caught.value.message
    assert "approved already" in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll promote {ROLL} --keep-nothing" in caught.value.hint
    assert str(settings.inbox / ROLL) in caught.value.hint
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []

    with pytest.raises(NoShotKeptError):
        promote_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED

    result = promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert outbox_entries(settings) == [".staging"]
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}
    assert snapshot(settings.inbox) == before


def test_a_decision_is_refused_from_the_approval_on_so_the_outbox_stays_true(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, VIDEO)
    real = promote_module._publish
    refused: list[RollNotReviewableError] = []

    def too_late(staged: Path, folder: Path) -> None:
        with Catalogue.open(settings.catalogue_db) as other:
            try:
                other.set_decision(kept_roll.shots[VIDEO].id, Decision.KEEP, actor="web")
            except RollNotReviewableError as error:
                refused.append(error)
        real(staged, folder)

    monkeypatch.setattr(promote_module, "_publish", too_late)

    promote_roll(catalogue, settings, ROLL)

    assert len(refused) == 1
    assert catalogue.get_shot(kept_roll.shots[VIDEO].id).decision is Decision.UNDECIDED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


#: Every point between "approved" and "READY written" at which a promote can die: the
#: object to patch, the function, and which call of it dies.
CRASH_POINTS: tuple[tuple[str, str, str, int], ...] = (
    ("right after the approval", "catalogue", "list_shots", 3),
    ("before the rename into the outbox", "promote", "_publish", 1),
    ("after the rename, before any stage change", "catalogue", "move_roll_files", 1),
    ("among the stage changes of kept shots", "catalogue", "_move_shot", 3),
    ("between the kept shots and the others", "catalogue", "_move_shot", 5),
    ("before the roll_promoted event", "catalogue", "record_event", 1),
    ("before READY", "promote", "_write_ready", 1),
)


@pytest.mark.parametrize("keep_all", [False, True], ids=["decisions", "keep-all"])
@pytest.mark.parametrize(
    ("where", "what", "call"),
    [point[1:] for point in CRASH_POINTS],
    ids=[point[0] for point in CRASH_POINTS],
)
def test_a_crash_at_any_point_after_the_approval_is_finished_correctly_by_a_rerun(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
    what: str,
    call: int,
    keep_all: bool,
) -> None:
    clear(catalogue, kept_roll, VIDEO, OTHER)
    before = snapshot(settings.inbox)
    target = Catalogue if where == "catalogue" else promote_module
    with monkeypatch.context() as patch:
        crash_in(patch, target, what, on_call=call)
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL, keep_all=keep_all)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert not (settings.outbox / ROLL / READY_MARKER).exists()
    assert not settings.promote_lock(ROLL).exists()  # the lock does not outlive the run

    # The rerun asks for the opposite. What the roll was approved with decides.
    result = promote_roll(catalogue, settings, ROLL, keep_all=not keep_all)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == ((6, 0) if keep_all else (4, 2))
    assert_outbox_matches_decisions(settings, catalogue, kept_roll, keep_all=keep_all)
    changed = [event for event in catalogue.events() if event.action == STAGE_CHANGED]
    assert len(changed) == len(kept_roll.contents)  # one change per file, none repeated
    promoted = [e for e in catalogue.events() if e.action == "roll_promoted"]
    assert promoted[-1].detail["keep_all"] is keep_all
    assert snapshot(settings.inbox) == before
    again = promote_roll(catalogue, settings, ROLL)
    assert again.status is PromoteStatus.ALREADY_PROMOTED


def test_a_crash_in_the_second_copy_after_a_decision_changed_is_finished_by_a_rerun(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, RAW_RENDERED)
    real_sync = promote_module._sync_tree

    def owner_changes_their_mind(root: Path) -> None:
        with Catalogue.open(settings.catalogue_db) as other:
            other.set_decision(kept_roll.shots[RAW_RENDERED].id, Decision.KEEP, actor="web")
            other.set_decision(kept_roll.shots[LIVE_PHOTO].id, Decision.UNDECIDED, actor="web")
        real_sync(root)

    with monkeypatch.context() as patch:
        patch.setattr(promote_module, "_sync_tree", owner_changes_their_mind)
        # The first copy makes six files. The second copy dies on its third.
        crash_in(patch, promote_module, "_copy_verified", on_call=9)
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert outbox_entries(settings) == [".staging"]

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    assert "DCIM/100TEST/IMG_0001.RAF" in outbox_files(settings, kept_roll)
    assert "DCIM/100TEST/IMG_0004.MOV" not in outbox_files(settings, kept_roll)


def test_a_source_file_that_fails_after_the_approval_leaves_the_roll_approved_and_says_so(
    settings: Settings,
    catalogue: Catalogue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a shot kept during the copy is read after the approval. Its error must not lie."""
    changed = "DCIM/100TEST/IMG_0002.DNG"
    built = build_roll(settings, catalogue, changed_on_disk=[changed])
    keep_all_but(catalogue, built.roll.id, (RAW_ONLY,))
    real = promote_module._sync_tree

    def keep_it_after_all(root: Path) -> None:
        with Catalogue.open(settings.catalogue_db) as other:
            other.set_decision(built.shots[RAW_ONLY].id, Decision.KEEP, actor="web")
        monkeypatch.setattr(promote_module, "_sync_tree", real)
        real(root)

    monkeypatch.setattr(promote_module, "_sync_tree", keep_it_after_all)

    with pytest.raises(SourceChangedError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert changed in caught.value.message
    assert "approved" in caught.value.message
    assert "clear" not in (caught.value.hint or "")  # that way out is closed now
    assert f"image-roll promote {ROLL}" in (caught.value.hint or "")
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}


# --- one promote of a roll at a time --------------------------------------------------------


def test_a_second_promote_while_one_runs_is_refused_and_changes_nothing(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = promote_module._publish
    second: list[PromoteRunningError] = []

    def promote_again_meanwhile(staged: Path, folder: Path) -> None:
        staged_before = snapshot(staged)
        with Catalogue.open(settings.catalogue_db) as other:
            try:
                promote_roll(other, settings, ROLL, keep_all=True)
            except PromoteRunningError as error:
                second.append(error)
        assert snapshot(staged) == staged_before  # the first run's copy is untouched
        real(staged, folder)

    monkeypatch.setattr(promote_module, "_publish", promote_again_meanwhile)
    clear(catalogue, kept_roll, VIDEO)

    result = promote_roll(catalogue, settings, ROLL)

    assert len(second) == 1
    assert ROLL in second[0].message
    assert "running" in second[0].message
    assert second[0].hint
    assert result.status is PromoteStatus.PROMOTED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


def test_a_lock_file_left_by_a_promote_that_died_does_not_block_the_next(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    settings.promote_lock(ROLL).write_text("")  # the file outlives a killed process, the lock not

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert not settings.promote_lock(ROLL).exists()


def test_a_lock_file_that_cannot_be_made_is_an_error_message(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    settings.promote_lock(ROLL).mkdir()

    with pytest.raises(PromoteError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert str(settings.promote_lock(ROLL)) in caught.value.message
    assert caught.value.hint
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert outbox_entries(settings) == [".staging"]


def test_a_lock_that_the_system_refuses_is_an_error_message(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not every file system has locks. Promote must not run without one."""

    def no_locks(descriptor: int, operation: int) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(fcntl, "flock", no_locks)

    with pytest.raises(PromoteError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "No locks available" in caught.value.message
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert outbox_entries(settings) == [".staging"]


def test_a_lock_file_removed_by_the_last_holder_as_it_is_locked_is_taken_again(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lock on a file that is gone keeps nobody out, so promote locks the file that is there."""
    real_flock = fcntl.flock
    locked: list[int] = []

    def flock(descriptor: int, operation: int) -> None:
        real_flock(descriptor, operation)
        locked.append(descriptor)
        if len(locked) == 1:
            settings.promote_lock(ROLL).unlink()  # the promote before this one, on its way out

    monkeypatch.setattr(fcntl, "flock", flock)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert len(locked) == 2
    assert not settings.promote_lock(ROLL).exists()


def test_a_copy_in_the_outbox_that_cannot_be_read_counts_as_missing_and_is_copied_again(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "move_roll_files")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    unreadable = settings.outbox / ROLL / "DCIM/100TEST/IMG_0002.DNG"
    unreadable.unlink()
    unreadable.mkdir()  # opening it for reading fails, whoever runs the tests

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


# --- run twice, and states promote leaves alone --------------------------------------------


def test_promoting_twice_changes_nothing_the_second_time(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    clear(catalogue, kept_roll, VIDEO)
    promote_roll(catalogue, settings, ROLL)
    outbox_before = outbox_snapshot(settings)
    events_before = len(catalogue.events())
    inbox_before = snapshot(settings.inbox)

    result = promote_roll(catalogue, settings, ROLL, keep_all=True)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert result.outbox_path == settings.outbox / ROLL
    assert "already" in result.message
    assert ROLL in result.message
    assert outbox_snapshot(settings) == outbox_before
    assert len(catalogue.events()) == events_before
    assert snapshot(settings.inbox) == inbox_before


@pytest.mark.parametrize("marker", [UPLOADING_MARKER, FAILED_MARKER])
def test_a_roll_being_uploaded_or_failed_is_already_promoted(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll, marker: str
) -> None:
    promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / marker)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert marker in result.message
    assert not (folder / READY_MARKER).exists()


def test_an_uploaded_roll_is_left_alone(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    promote_roll(catalogue, settings, ROLL)
    (settings.outbox / ROLL).rename(settings.done / ROLL)
    catalogue.set_roll_state(kept_roll.roll.id, RollState.UPLOADED, actor="test")
    events_before = len(catalogue.events())

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert result.outbox_path is None
    assert "uploaded" in result.message
    assert outbox_entries(settings) == [".staging"]
    assert len(catalogue.events()) == events_before


def test_an_approved_roll_whose_folder_is_already_in_done_is_left_to_upload(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    promote_roll(catalogue, settings, ROLL)
    (settings.outbox / ROLL).rename(settings.done / ROLL)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert f"image-roll upload {ROLL}" in result.message
    assert outbox_entries(settings) == [".staging"]


def test_an_approved_roll_with_no_folder_anywhere_is_refused(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    promote_roll(catalogue, settings, ROLL)
    (settings.outbox / ROLL).rename(settings.photos_root / "moved-away-by-hand")

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert str(settings.outbox / ROLL) in caught.value.message
    assert caught.value.hint
    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}


@pytest.mark.parametrize("marker", [READY_MARKER, UPLOADING_MARKER, FAILED_MARKER])
def test_a_marked_outbox_folder_for_a_roll_still_under_review_is_refused_and_kept(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll, marker: str
) -> None:
    folder = settings.outbox / ROLL
    folder.mkdir()
    (folder / marker).write_text("put here by something else")
    (folder / "photo.jpg").write_bytes(b"not ours to delete")

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert marker in caught.value.message
    assert caught.value.hint
    assert (folder / "photo.jpg").read_bytes() == b"not ours to delete"
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED


def test_an_unmarked_outbox_folder_holding_a_file_that_is_not_the_rolls_is_refused_and_kept(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    """Promote clears only its own leftovers. A folder with anything else in it is not one."""
    folder = settings.outbox / ROLL
    (folder / "DCIM/100TEST").mkdir(parents=True)
    (folder / "DCIM/100TEST/IMG_0002.DNG").write_bytes(b"looks like a leftover copy")
    (folder / "wedding.jpg").write_bytes(b"not ours to delete")
    before = snapshot(folder)

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "wedding.jpg" in caught.value.message
    assert caught.value.hint
    assert snapshot(folder) == before
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}


def test_a_file_where_the_rolls_outbox_folder_belongs_is_refused(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    (settings.outbox / ROLL).write_text("a file, where promote wants a folder")

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert str(settings.outbox / ROLL) in caught.value.message
    assert (settings.outbox / ROLL).read_text() == "a file, where promote wants a folder"


def test_an_unknown_roll_is_an_error_that_lists_the_rolls(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    with pytest.raises(UnknownRollError) as caught:
        promote_roll(catalogue, settings, "2026-01-01_nothing_01")

    assert "2026-01-01_nothing_01" in caught.value.message
    assert caught.value.hint is not None
    assert ROLL in caught.value.hint


# --- nothing to upload ---------------------------------------------------------------------


@pytest.mark.parametrize("how", ["never touched", "every keep cleared", "an old reject"])
def test_a_roll_with_no_shot_marked_keep_is_refused_until_keep_nothing_confirms_it(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, how: str
) -> None:
    """F2: a roll with no kept shot is never closed, or recorded as uploaded, unasked."""
    if how == "every keep cleared":
        keep_all_but(catalogue, built.roll.id)
        clear(catalogue, built, *ALL_SHOTS)
    if how == "an old reject":
        store_old_reject(settings, built.shots[VIDEO].id, built.shots[OTHER].id)
    before = snapshot(settings.inbox)
    events_before = len(catalogue.events())

    with pytest.raises(NoShotKeptError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert (caught.value.shots, caught.value.approved) == (6, False)
    assert ROLL in caught.value.message
    assert "no shot of its 6 shots is marked keep" in caught.value.message
    assert f"set aside and deleted {REJECT_RETENTION.days} days later" in caught.value.message
    assert "Nothing was changed" in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll promote {ROLL} --keep-nothing" in caught.value.hint
    assert f"image-roll promote {ROLL} --keep-all" in caught.value.hint
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}
    assert len(catalogue.events()) == events_before
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert not settings.promote_lock(ROLL).exists()
    assert snapshot(settings.inbox) == before
    # The roll is still under review: keeping one shot makes it an ordinary promote.
    keep(catalogue, built, VIDEO)
    assert promote_roll(catalogue, settings, ROLL).status is PromoteStatus.PROMOTED


@pytest.mark.parametrize("option", ["plain", "keep_all", "keep_nothing"])
def test_a_closed_roll_is_left_alone(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll, option: str
) -> None:
    """A closed roll has no inbox folder. Promote must not take it for a roll to finish."""
    clear(catalogue, kept_roll, *ALL_SHOTS)
    promote_roll(catalogue, settings, ROLL, keep_nothing=True)
    catalogue.close_roll(kept_roll.roll.id, actor="test")
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    events_before = len(catalogue.events())
    disk_before = snapshot(settings.inbox), tree(settings.outbox)

    result = promote_roll(
        catalogue,
        settings,
        ROLL,
        keep_all=option == "keep_all",
        keep_nothing=option == "keep_nothing",
    )

    assert result.status is PromoteStatus.ALREADY_PROMOTED
    assert result.outbox_path is None
    assert "is closed" in result.message
    assert "Nothing was changed" in result.message
    assert len(catalogue.events()) == events_before
    assert (snapshot(settings.inbox), tree(settings.outbox)) == disk_before
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_keep_nothing_records_that_nothing_is_kept_and_leaves_no_outbox_folder(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    clear(catalogue, kept_roll, *ALL_SHOTS)
    before = snapshot(settings.inbox)

    result = promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert result.outbox_path is None
    assert (result.shots_promoted, result.shots_not_kept, result.files_promoted) == (0, 6, 0)
    assert "no shot is marked keep (6 shots not kept)" in result.message
    assert "stage 'rejected'" in result.message
    # What becomes of the files, with the number of days from the one constant.
    assert "stay in the inbox until the roll is closed" in result.message
    assert str(settings.rejected / ROLL) in result.message
    assert f"deleted {REJECT_RETENTION.days} days later" in result.message
    assert f"image-roll close {ROLL}" in result.message
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}
    events = catalogue.events(roll_id=kept_roll.roll.id)
    approving = [event for event in events if event.action == promote_module.APPROVING]
    assert [event.detail for event in approving] == [
        {"keep_all": False, "keep_nothing": True, "undecided": "not_kept"}
    ]
    facts = [event for event in events if event.action == "nothing_to_upload"]
    assert [(event.actor, event.detail) for event in facts] == [
        (ACTOR, {"shots_not_kept": 6, "keep_nothing": True})
    ]
    states = [(e.old, e.new) for e in events if e.action == ROLL_STATE_CHANGED]
    assert states == [("ingested", "approved"), ("approved", "nothing_kept")]
    assert snapshot(settings.inbox) == before

    again = promote_roll(catalogue, settings, ROLL)
    assert again.status is PromoteStatus.ALREADY_PROMOTED
    assert "nothing to upload" in again.message
    assert "Nothing was changed" in again.message
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert snapshot(settings.inbox) == before


@pytest.mark.parametrize("keys", [(VIDEO,), ALL_SHOTS[1:]], ids=["one kept", "one not kept"])
def test_keep_nothing_on_a_roll_with_a_kept_shot_is_refused_and_clears_no_keep(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll, keys: tuple[str, ...]
) -> None:
    """The flag confirms the decisions. It never makes one: a keep stays a keep."""
    clear(catalogue, kept_roll, *(key for key in ALL_SHOTS if key not in keys))
    kept = len(keys)
    events_before = len(catalogue.events())

    with pytest.raises(ShotsKeptError) as caught:
        promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    said = "1 of its 6 shots is marked keep" if kept == 1 else "5 of its 6 shots are marked keep"
    assert said in caught.value.message
    assert "--keep-nothing" in caught.value.message
    assert sum(s.decision is Decision.KEEP for s in catalogue.list_shots(kept_roll.roll.id)) == kept
    assert "Nothing was changed" in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll promote {ROLL}" in caught.value.hint
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert len(catalogue.events()) == events_before
    assert outbox_entries(settings) == [".staging"]


def test_keep_all_with_keep_nothing_is_a_fault_in_the_caller(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    with pytest.raises(ValueError, match="contradict"):
        promote_roll(catalogue, settings, ROLL, keep_all=True, keep_nothing=True)
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED


def test_a_roll_with_no_shots_is_refused_until_keep_nothing_confirms_it(
    settings: Settings, catalogue: Catalogue
) -> None:
    build_roll(settings, catalogue, shots=[])

    with pytest.raises(NoShotKeptError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "it has no shots" in caught.value.message
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED

    result = promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert "it has no shots" in result.message
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert outbox_entries(settings) == [".staging"]


def test_a_crash_in_the_nothing_kept_case_is_finished_by_a_rerun_that_needs_no_flag(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The confirmation is in the log with the approval, so the rerun does not ask again."""
    clear(catalogue, kept_roll, *ALL_SHOTS)
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "_move_shot", on_call=4)
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL, keep_nothing=True)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}
    assert outbox_entries(settings) == [".staging"]
    changed = [event for event in catalogue.events() if event.action == STAGE_CHANGED]
    assert len(changed) == len(kept_roll.contents)  # one change per file, none repeated


def test_a_nothing_kept_roll_that_stopped_with_its_files_at_rejected_is_finished_by_a_rerun(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Why an approved roll's restart takes files at ``rejected``: this crash leaves them (#28)."""
    clear(catalogue, kept_roll, *ALL_SHOTS)
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "set_roll_state")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL, keep_nothing=True)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}
    assert outbox_entries(settings) == [".staging"]

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}


def test_a_nothing_kept_rerun_clears_the_staging_folder_an_earlier_crash_left(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        crash_in(patch, Catalogue, "approve_roll")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    assert (settings.staging / ROLL).is_dir()
    clear(catalogue, kept_roll, *ALL_SHOTS)

    result = promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []


def test_a_shot_kept_while_a_keep_nothing_promote_runs_is_promoted(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``keep_nothing`` only confirms: it never drops a shot that is kept when the roll freezes."""
    clear(catalogue, kept_roll, *ALL_SHOTS)
    real = promote_module._sync_tree

    def keep_one(root: Path) -> None:
        with Catalogue.open(settings.catalogue_db) as other:
            other.set_decision(kept_roll.shots[VIDEO].id, Decision.KEEP, actor="web")
        monkeypatch.setattr(promote_module, "_sync_tree", real)
        real(root)

    monkeypatch.setattr(promote_module, "_sync_tree", keep_one)

    result = promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (1, 5)
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


def test_keep_nothing_on_an_approved_roll_with_kept_shots_finishes_the_promote_as_it_was(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, VIDEO)
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_publish")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED

    result = promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (5, 1)
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


def test_a_roll_with_nothing_kept_stays_so_whatever_promote_is_asked(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    """F8 from promote's side: a closed roll is not reopened by any flag."""
    clear(catalogue, kept_roll, *ALL_SHOTS)
    promote_roll(catalogue, settings, ROLL, keep_nothing=True)
    events_before = len(catalogue.events())

    again = promote_roll(catalogue, settings, ROLL, keep_all=True)

    assert again.status is PromoteStatus.ALREADY_PROMOTED
    assert set(stages(catalogue, kept_roll).values()) == {Stage.REJECTED}
    assert len(catalogue.events()) == events_before


@pytest.mark.parametrize("state", sorted(REVIEWABLE_ROLL_STATES))
def test_the_store_moves_no_file_to_rejected_while_its_roll_is_under_review(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll, state: RollState
) -> None:
    """The state promote refuses below can't come from the catalogue (#28)."""
    if state is not RollState.INGESTED:
        catalogue.set_roll_state(kept_roll.roll.id, state, actor="test")
    shot = kept_roll.shots[VIDEO]

    with pytest.raises(IllegalStageMoveError):
        catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="test")
    with pytest.raises(IllegalStageMoveError):
        catalogue.move_roll_files(kept_roll.roll.id, [(shot.id, Stage.REJECTED)], actor="test")

    assert set(stages(catalogue, kept_roll).values()) == {Stage.INBOX}


@pytest.mark.parametrize("stage", [Stage.PROMOTED, Stage.REJECTED])
def test_a_file_already_past_the_inbox_in_a_roll_under_review_is_refused_before_any_change(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll, stage: Stage
) -> None:
    """Promote never produces this state. It refuses it before it copies anything."""
    set_stage_behind_the_store(settings, kept_roll.shots[VIDEO].id, stage)
    events_before = len(catalogue.events())

    with pytest.raises(PromoteError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "MOV_0005.MP4" in caught.value.message
    assert f"at stage '{stage.value}'" in caught.value.message
    assert caught.value.hint
    assert outbox_entries(settings) == [".staging"]
    assert list(settings.staging.iterdir()) == []
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert len(catalogue.events()) == events_before
