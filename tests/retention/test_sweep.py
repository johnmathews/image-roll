"""The retention sweep: the only code that deletes a photo for good.

What every test here leans on: the sweep deletes a file only when
``Catalogue.deletable_files`` named it, the file is a regular file inside
``_rejected/<roll>/`` reached through no link, and its size and SHA-256 are the
catalogue's. Anything else is left and reported. ``conftest.py`` checks around
every sweep that ``library/`` and the open inbox rolls are untouched.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

import pytest

from image_roll.catalogue.models import REJECT_RETENTION, RetiredOutcome, RollState, Stage
from image_roll.catalogue.store import Catalogue, ClockBehindError, UnknownRollError
from image_roll.config import Settings
from image_roll.preview_cache import cache_file
from image_roll.retention import sweep as sweep_module
from image_roll.retention.sweep import ACTOR, Outcome, SweepError
from image_roll.upload.archive import library_file
from image_roll.upload.close import set_aside_file, set_aside_folder
from tests.catalogue.test_store import execute
from tests.promote.rolls import LIVE_PHOTO, OTHER, RAW_ONLY, VIDEO, Crash, build_roll, tree
from tests.retention.conftest import (
    NOT_KEPT_PATHS,
    Clock,
    Guard,
    MakeRoll,
    set_aside_at,
    stages,
    whole_tree,
)

ROLL = "2026-12-01_test_01"
SECOND = "2026-12-02_test_01"
DAY = timedelta(days=1)


def due(catalogue: Catalogue, clock: Clock, built_roll: object) -> None:
    """Move the clock to the first moment the roll's set-aside files may be deleted."""
    clock.set(set_aside_at(catalogue, built_roll) + REJECT_RETENTION)  # type: ignore[arg-type]


def rejected_tree(settings: Settings) -> dict[str, bytes]:
    return tree(settings.rejected)


# --- criterion 1: day 13 and day 14 --------------------------------------------------------


def test_nothing_is_deleted_before_the_fourteen_days_are_up(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    aside = set_aside_at(catalogue, built)
    before = whole_tree(settings.rejected)
    assert sorted(rejected_tree(settings)) == [f"{ROLL}/{path}" for path in NOT_KEPT_PATHS]

    for moment in (aside + 13 * DAY, aside + REJECT_RETENTION - timedelta(microseconds=1)):
        clock.set(moment)
        result = sweep_module.sweep(catalogue, settings, clock=lambda: clock.now)

        assert result.ok
        assert result.files == ()
        assert result.retired == ()
        assert [(each.roll, each.files) for each in result.waiting] == [(ROLL, 2)]
        assert result.waiting[0].due == aside + REJECT_RETENTION
        assert whole_tree(settings.rejected) == before
        assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}


def test_at_fourteen_days_exactly_the_set_aside_files_are_deleted_and_the_roll_retired(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    open_roll = build_roll(settings, catalogue, SECOND)  # under review, never touched
    library = tree(settings.library)
    exactly = set_aside_at(catalogue, built) + REJECT_RETENTION

    result = sweep_module.sweep(catalogue, settings, clock=lambda: exactly)

    assert result.ok and not result.dry_run
    assert result.now == exactly
    assert [(each.name, each.outcome) for each in result.files] == [
        (f"{ROLL}/{path}", Outcome.DELETED) for path in NOT_KEPT_PATHS
    ]
    assert result.bytes_deleted == sum(len(built.contents[path]) for path in NOT_KEPT_PATHS)
    assert (len(result.deleted), result.missing, result.left) == (2, (), ())
    # The files are gone, their folders with them, and nothing else is.
    assert not set_aside_folder(settings, ROLL).exists()
    assert result.folders_removed == (set_aside_folder(settings, ROLL),)
    assert settings.rejected.is_dir()
    assert tree(settings.library) == library
    # The roll is retired: each set-aside file on record as deleted, each keeper as archived.
    assert result.retired == (ROLL,)
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)
    [retired] = catalogue.list_retired_rolls()
    assert (retired.name, retired.outcome) == (ROLL, RetiredOutcome.FINISHED)
    assert (retired.files_archived, retired.files_deleted) == (len(built.contents) - 2, 2)
    assert catalogue.get_roll(SECOND).state is RollState.INGESTED
    assert len(catalogue.list_files(roll_id=open_roll.roll.id)) == len(open_roll.contents)


def test_a_retired_rolls_previews_and_renders_go_with_it(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    keeper = hashlib.sha256(built.contents["DCIM/100TEST/IMG_0002.DNG"]).hexdigest()
    mine = cache_file(settings, "renders-v1", ROLL, keeper, "darktable.tif")
    unfinished = mine.with_name(f".{keeper}.darktable.part.tif")
    others = cache_file(settings, "renders-v1", SECOND, keeper, "darktable.tif")
    outside = cache_file(settings, "renders-v1", "outside", keeper, "darktable.tif")
    for path in (mine, unfinished, others, outside):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"a render")

    sweep_module.sweep(catalogue, settings)
    assert mine.exists(), "the roll is closed and not retired yet"
    clock.set(set_aside_at(catalogue, built) + REJECT_RETENTION)
    dry = sweep_module.sweep(catalogue, settings, dry_run=True)
    assert dry.retired == (ROLL,) and mine.exists()
    result = sweep_module.sweep(catalogue, settings)

    assert result.ok and result.retired == (ROLL,)
    assert not mine.parent.exists()
    assert others.exists() and outside.exists()


def test_a_render_that_cannot_be_removed_is_reported_and_the_roll_retires(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, tmp_path: Path
) -> None:
    built = closed_roll()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    linked = settings.previews / "renders-v1"
    linked.symlink_to(elsewhere)
    clock.set(set_aside_at(catalogue, built) + REJECT_RETENTION)

    result = sweep_module.sweep(catalogue, settings)

    assert result.retired == (ROLL,)
    assert not result.ok
    assert any(str(linked) in problem for problem in result.problems)
    assert elsewhere.is_dir()


def test_the_sweep_reads_each_file_past_the_cache_before_it_deletes_it(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    clock.set(set_aside_at(catalogue, built) + REJECT_RETENTION)
    due = {(settings.rejected / ROLL / path).stat().st_ino for path in NOT_KEPT_PATHS}
    dropped: set[int] = set()

    def fadvise(descriptor: int, offset: int, length: int, advice: int) -> None:
        dropped.add(os.fstat(descriptor).st_ino)

    monkeypatch.setattr(os, "posix_fadvise", fadvise, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)

    result = sweep_module.sweep(catalogue, settings, clock=lambda: clock.now)

    assert result.ok
    assert len(due) == 2
    assert due <= dropped
    assert rejected_tree(settings) == {}


def test_each_deletion_is_logged_by_the_sweep_before_the_roll_retires(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)
    monkeypatch.setattr(Catalogue, "retire_roll", lambda *args, **kwargs: 1 / 0)

    with pytest.raises(ZeroDivisionError):
        sweep_module.sweep(catalogue, settings)

    deletions = [
        event
        for event in catalogue.events(roll_id=built.roll.id)
        if event.new == Stage.DELETED.value
    ]
    assert [event.actor for event in deletions] == [ACTOR, ACTOR]
    assert [event.old for event in deletions] == [Stage.SET_ASIDE.value] * 2


def test_two_rolls_and_only_the_one_that_is_due_loses_its_set_aside_files(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    first = closed_roll(ROLL)
    clock.advance(5 * DAY)
    second = closed_roll(SECOND)
    kept = {name: data for name, data in rejected_tree(settings).items() if name.startswith(SECOND)}
    due(catalogue, clock, first)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert {each.roll for each in result.files} == {ROLL}
    assert result.retired == (ROLL,)
    assert rejected_tree(settings) == kept
    assert [(each.roll, each.files) for each in result.waiting] == [(SECOND, 2)]
    assert set(stages(catalogue, second).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}

    due(catalogue, clock, second)
    again = sweep_module.sweep(catalogue, settings)

    assert {each.roll for each in again.files} == {SECOND}
    assert again.retired == (SECOND,)
    assert rejected_tree(settings) == {}
    assert {roll.name for roll in catalogue.list_retired_rolls()} == {ROLL, SECOND}


def test_the_catalogue_is_asked_once_with_one_time_and_told_the_same_time(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)
    asked: list[datetime] = []
    told: list[datetime] = []
    real_ask, real_tell = Catalogue.deletable_files, Catalogue.mark_deleted

    def ask(self: Catalogue, now: datetime) -> object:
        asked.append(now)
        return real_ask(self, now)

    def tell(self: Catalogue, file_id: int, *, now: datetime, actor: str) -> object:
        told.append(now)
        return real_tell(self, file_id, now=now, actor=actor)

    monkeypatch.setattr(Catalogue, "deletable_files", ask)
    monkeypatch.setattr(Catalogue, "mark_deleted", tell)

    result = sweep_module.sweep(catalogue, settings)

    assert len(asked) == 1
    assert told == asked * 2
    assert result.now == asked[0]


def test_the_sweep_holds_the_library_lock_while_it_deletes(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)
    held: list[bool] = []
    real = Catalogue.mark_deleted

    def tell(self: Catalogue, file_id: int, *, now: datetime, actor: str) -> object:
        descriptor = os.open(settings.archive_lock, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.append(False)
        except BlockingIOError:
            held.append(True)
        finally:
            os.close(descriptor)
        return real(self, file_id, now=now, actor=actor)

    monkeypatch.setattr(Catalogue, "mark_deleted", tell)

    sweep_module.sweep(catalogue, settings)

    assert held == [True, True]


# --- criterion 2: what is left and reported ------------------------------------------------


@pytest.mark.parametrize("change", ["same size", "longer", "empty"])
def test_a_file_whose_content_is_not_the_catalogues_is_left_and_reported(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, change: str
) -> None:
    built = closed_roll()
    video, other = (set_aside_file(settings, ROLL, PurePosixPath(p)) for p in NOT_KEPT_PATHS)
    original = video.read_bytes()
    changed = {
        "same size": bytes(reversed(original)),
        "longer": original + b"!",
        "empty": b"",
    }[change]
    video.chmod(0o644)
    video.write_bytes(changed)
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    assert not result.ok
    [left] = result.left
    assert (left.name, left.outcome) == (f"{ROLL}/{NOT_KEPT_PATHS[0]}", Outcome.LEFT)
    assert ("checksum" if change == "same size" else "bytes") in left.reason
    assert video.read_bytes() == changed  # left exactly as it was found
    assert not other.exists()  # the next file still went
    assert [each.name for each in result.deleted] == [f"{ROLL}/{NOT_KEPT_PATHS[1]}"]
    assert stages(catalogue, built)[NOT_KEPT_PATHS[0]] is Stage.SET_ASIDE
    assert stages(catalogue, built)[NOT_KEPT_PATHS[1]] is Stage.DELETED
    assert result.retired == ()
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_file_the_catalogue_does_not_list_is_never_deleted_and_its_folder_is_named(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    folder = set_aside_folder(settings, ROLL)
    (folder / "DCIM/100TEST/notes.txt").write_text("found on the card later")
    (folder / "MISC/deeper").mkdir()
    (folder / "MISC/deeper/IMG_9999.JPG").write_bytes(b"not catalogued")
    elsewhere = settings.rejected / "no-such-roll"
    elsewhere.mkdir()
    (elsewhere / "MOV_0005.MP4").write_bytes(built.contents[NOT_KEPT_PATHS[0]])
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok  # nothing that should have gone was left
    assert len(result.deleted) == 2
    assert rejected_tree(settings) == {
        f"{ROLL}/DCIM/100TEST/notes.txt": b"found on the card later",
        f"{ROLL}/MISC/deeper/IMG_9999.JPG": b"not catalogued",
        "no-such-roll/MOV_0005.MP4": built.contents[NOT_KEPT_PATHS[0]],
    }
    assert result.folders_removed == ()
    by_folder = {each.folder: each.names for each in result.strays}
    assert by_folder == {
        folder: ("DCIM/100TEST/notes.txt", "MISC/deeper/IMG_9999.JPG"),
        elsewhere: ("MOV_0005.MP4",),
    }
    # The catalogue's files are all accounted for, so the roll retires all the same.
    assert result.retired == (ROLL,)
    report = "\n".join(sweep_module.report(result))
    assert str(folder) in report and "notes.txt" in report and str(elsewhere) in report

    # The folders are named again on every later run, and still nothing is deleted.
    later = sweep_module.sweep(catalogue, settings)
    assert {each.folder for each in later.strays} == {folder, elsewhere}
    assert len(rejected_tree(settings)) == 3


def test_a_file_already_gone_from_disk_is_recorded_as_deleted_and_counted_apart(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, tmp_path: Path
) -> None:
    """A reject rescued by hand: moved out of ``_rejected/`` within the 14 days."""
    built = closed_roll()
    rescued = tmp_path / "rescued.mp4"
    shutil.move(set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[0])), rescued)
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert [each.name for each in result.missing] == [f"{ROLL}/{NOT_KEPT_PATHS[0]}"]
    assert [each.name for each in result.deleted] == [f"{ROLL}/{NOT_KEPT_PATHS[1]}"]
    assert result.bytes_deleted == len(built.contents[NOT_KEPT_PATHS[1]])
    assert rescued.read_bytes() == built.contents[NOT_KEPT_PATHS[0]]
    assert result.retired == (ROLL,)
    assert not set_aside_folder(settings, ROLL).exists()
    summary = sweep_module.summary(result)
    assert "deleted 1 file" in summary and "1 file was already gone" in summary
    # The retired record says deleted, so the rescued file is not imported by a later ingest.
    [retired] = catalogue.list_retired_rolls()
    assert retired.files_deleted == 2


def test_a_roll_whose_folder_is_absent_has_nothing_recorded_until_the_folder_is_put_back(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """An empty ``_rejected/`` with due files is what an unmounted dataset looks like when the
    layout exists on the disk underneath. Nothing may be recorded as gone on that evidence."""
    built = closed_roll()
    other = closed_roll(SECOND)
    shutil.rmtree(set_aside_folder(settings, ROLL))
    clock.advance(REJECT_RETENTION + DAY)
    before = stages(catalogue, built)

    for dry_run in (True, False):
        result = sweep_module.sweep(catalogue, settings, dry_run=dry_run)

        assert not result.ok
        assert result.folders_missing == (ROLL,)
        assert (len(result.missing), len(result.left)) == (0, 2)
        assert {each.roll for each in result.left} == {ROLL}
        assert all("does not exist" in each.reason for each in result.left)
        assert ROLL not in result.retired
        assert stages(catalogue, built) == before
        text = "\n".join(sweep_module.report(result))
        assert f"Roll {ROLL}: 2 files are due" in text
        assert "may not be mounted" in text
        assert f"mkdir {set_aside_folder(settings, ROLL)}" in text
        assert "1 roll has no folder in _rejected/" in sweep_module.summary(result)
    # The other roll, whose folder is there, was swept as usual by the real run.
    assert result.retired == (SECOND,) and len(result.deleted) == 2
    assert catalogue.events()[-1].action == "roll_retired"
    assert other.roll.name == SECOND

    # A person confirms the files are gone by putting the empty folder back.
    set_aside_folder(settings, ROLL).mkdir()
    again = sweep_module.sweep(catalogue, settings)

    assert again.ok and again.folders_missing == ()
    assert (len(again.missing), len(again.deleted)) == (2, 0)
    assert again.retired == (ROLL,)
    assert not set_aside_folder(settings, ROLL).exists()


def test_an_emptied_roll_folder_is_kept_until_its_files_are_recorded(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """Every set-aside file rescued by hand before its day: the sweep must not tidy the roll's
    folder away, or the files could never be recorded as gone."""
    built = closed_roll()
    for path in NOT_KEPT_PATHS:
        set_aside_file(settings, ROLL, PurePosixPath(path)).unlink()
    clock.advance(DAY)

    early = sweep_module.sweep(catalogue, settings)

    assert early.ok and early.files == () and early.folders_removed == ()
    assert set_aside_folder(settings, ROLL).is_dir()

    due(catalogue, clock, built)
    result = sweep_module.sweep(catalogue, settings)

    assert result.ok and len(result.missing) == 2 and result.retired == (ROLL,)
    assert result.folders_removed == (set_aside_folder(settings, ROLL),)


def test_a_missing_set_aside_folder_stops_the_sweep_and_records_nothing(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """A dataset that is not mounted must not turn every set-aside file into a recorded deletion."""
    built = closed_roll()
    settings.rejected.rename(settings.photos_root / "_rejected.unmounted")
    due(catalogue, clock, built)

    with pytest.raises(SweepError) as stopped:
        sweep_module.sweep(catalogue, settings)

    assert str(settings.rejected) in stopped.value.message
    assert stopped.value.hint is not None and "mounted" in stopped.value.hint
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}
    assert catalogue.list_retired_rolls() == []


# --- an unreadable folder (#62) ----------------------------------------------------------


def stale_at(monkeypatch: pytest.MonkeyPatch, path: Path, *, call: str = "lstat") -> None:
    """``os.<call>`` of ``path`` fails as a stale NFS handle does. Other paths read as usual."""
    real = getattr(os, call)

    def stale(target: str | os.PathLike[str], *args: object, **kwargs: object) -> os.stat_result:
        if Path(target) == path:
            raise OSError(errno.ESTALE, os.strerror(errno.ESTALE), os.fspath(target))
        result: os.stat_result = real(target, *args, **kwargs)
        return result

    monkeypatch.setattr(os, call, stale)


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_roll_folder_that_cannot_be_read_stops_the_sweep_and_never_counts_as_gone(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    dry_run: bool,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)
    before = whole_tree(settings.rejected)
    stale_at(monkeypatch, set_aside_folder(settings, ROLL))

    with pytest.raises(SweepError) as stopped:
        sweep_module.sweep(catalogue, settings, dry_run=dry_run)

    assert str(set_aside_folder(settings, ROLL)) in stopped.value.message
    assert os.strerror(errno.ESTALE) in stopped.value.message
    assert "Nothing was deleted and nothing was recorded" in stopped.value.message
    assert stopped.value.hint is not None and "mounted" in stopped.value.hint
    monkeypatch.undo()
    assert whole_tree(settings.rejected) == before
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}
    assert catalogue.list_retired_rolls() == []


def test_a_rejected_folder_that_cannot_be_read_stops_the_sweep_when_files_are_due(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)
    stale_at(monkeypatch, settings.rejected, call="stat")

    with pytest.raises(SweepError) as stopped:
        sweep_module.sweep(catalogue, settings)

    assert str(settings.rejected) in stopped.value.message
    assert stopped.value.hint is not None and "mounted" in stopped.value.hint
    monkeypatch.undo()
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}


def test_a_closed_roll_folder_that_cannot_be_read_is_a_listed_problem_and_is_left(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is due yet, so only the tidy reads the folder: the failure is a line, not a crash."""
    closed_roll()
    before = whole_tree(settings.rejected)
    stale_at(monkeypatch, set_aside_folder(settings, ROLL))

    result = sweep_module.sweep(catalogue, settings)

    assert not result.ok
    assert result.files == () and result.folders_removed == () and result.retired == ()
    [problem] = result.problems
    assert str(set_aside_folder(settings, ROLL)) in problem
    assert "could not be read" in problem and os.strerror(errno.ESTALE) in problem
    assert "mounted" in problem
    assert problem in sweep_module.report(result)
    assert "1 folder could not be read or tidied" in sweep_module.summary(result)
    monkeypatch.undo()
    assert whole_tree(settings.rejected) == before


def test_a_rejected_folder_that_cannot_be_read_is_a_listed_problem_when_nothing_is_due(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed_roll()
    before = whole_tree(settings.rejected)
    stale_at(monkeypatch, settings.rejected, call="stat")

    result = sweep_module.sweep(catalogue, settings)

    assert not result.ok and result.strays == ()
    [problem] = result.problems
    assert str(settings.rejected) in problem and "could not be read" in problem
    assert "not searched" in problem
    monkeypatch.undo()
    assert whole_tree(settings.rejected) == before


# --- links ---------------------------------------------------------------------------------


@pytest.mark.parametrize("where", ["the file", "its folder", "the roll folder"])
def test_a_link_in_place_of_a_file_or_a_folder_is_refused_and_its_target_untouched(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    tmp_path: Path,
    where: str,
) -> None:
    """The link's target holds the very bytes the catalogue expects. It still stays."""
    built = closed_roll()
    victim = PurePosixPath(NOT_KEPT_PATHS[0])
    path = set_aside_file(settings, ROLL, victim)
    replaced = {
        "the file": path,
        "its folder": path.parent,
        "the roll folder": set_aside_folder(settings, ROLL),
    }[where]
    outside = tmp_path / "outside" / replaced.name
    outside.parent.mkdir()
    shutil.move(replaced, outside)
    replaced.symlink_to(outside, target_is_directory=outside.is_dir())
    assert path.read_bytes() == built.contents[str(victim)]  # reads fine through the link
    precious = tree(tmp_path / "outside")
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    assert not result.ok
    assert tree(tmp_path / "outside") == precious
    assert replaced.is_symlink()
    refused = {each.name: each.reason for each in result.left}
    assert f"{ROLL}/{victim}" in refused
    assert "link" in refused[f"{ROLL}/{victim}"]
    assert stages(catalogue, built)[str(victim)] is Stage.SET_ASIDE
    assert result.retired == ()
    if where == "the file":
        # The other set-aside file, in a real folder, still went.
        assert [each.name for each in result.deleted] == [f"{ROLL}/{NOT_KEPT_PATHS[1]}"]
    if where == "the roll folder":
        assert result.deleted == ()


def test_a_catalogue_path_that_climbs_out_of_the_roll_folder_is_refused(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """A state the store never produces: the sweep checks the path all the same."""
    built = closed_roll()
    record = next(
        each
        for each in catalogue.list_files(roll_id=built.roll.id)
        if str(each.rel_path) == NOT_KEPT_PATHS[1]
    )
    target = settings.rejected / "another" / "notes.bin"
    target.parent.mkdir()
    target.write_bytes(built.contents[NOT_KEPT_PATHS[1]])
    execute(
        settings.catalogue_db,
        f"UPDATE files SET rel_path = '../another/notes.bin' WHERE id = {record.id}",
    )
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    assert not result.ok
    assert target.read_bytes() == built.contents[NOT_KEPT_PATHS[1]]
    [left] = result.left
    assert "does not stay inside" in left.reason
    assert [each.name for each in result.deleted] == [f"{ROLL}/{NOT_KEPT_PATHS[0]}"]


# --- failures and crashes ------------------------------------------------------------------


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a file from a read-only folder")
def test_a_file_that_cannot_be_removed_is_reported_and_the_next_one_still_goes(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    video = set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[0]))
    video.parent.chmod(0o555)
    due(catalogue, clock, built)
    try:
        result = sweep_module.sweep(catalogue, settings)
    finally:
        video.parent.chmod(0o755)

    assert not result.ok
    assert video.read_bytes() == built.contents[NOT_KEPT_PATHS[0]]
    [left] = result.left
    assert left.name == f"{ROLL}/{NOT_KEPT_PATHS[0]}" and "could not be removed" in left.reason
    assert [each.name for each in result.deleted] == [f"{ROLL}/{NOT_KEPT_PATHS[1]}"]
    assert result.retired == ()

    # Once the cause is fixed, the next run finishes the roll.
    again = sweep_module.sweep(catalogue, settings)
    assert again.ok and again.retired == (ROLL,)
    assert not set_aside_folder(settings, ROLL).exists()


def test_a_crash_between_the_unlink_and_the_record_is_finished_by_the_next_run(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)

    def killed(self: Catalogue, file_id: int, *, now: datetime, actor: str) -> None:
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(Catalogue, "mark_deleted", killed)
        with pytest.raises(Crash):
            sweep_module.sweep(catalogue, settings)

    # The first file is gone from disk and the catalogue still says set aside.
    assert sorted(rejected_tree(settings)) == [f"{ROLL}/{NOT_KEPT_PATHS[1]}"]
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert [each.name for each in result.missing] == [f"{ROLL}/{NOT_KEPT_PATHS[0]}"]
    assert [each.name for each in result.deleted] == [f"{ROLL}/{NOT_KEPT_PATHS[1]}"]
    assert result.retired == (ROLL,)
    assert not set_aside_folder(settings, ROLL).exists()


def test_a_crash_before_the_roll_is_retired_is_finished_by_the_next_run(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)

    def killed(self: Catalogue, roll_id: int, *, actor: str) -> None:
        raise Crash

    with monkeypatch.context() as patched:
        patched.setattr(Catalogue, "retire_roll", killed)
        with pytest.raises(Crash):
            sweep_module.sweep(catalogue, settings)
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.DELETED}
    # The tidy ran before the crash: the roll's folder is gone and the roll is still live.
    assert not set_aside_folder(settings, ROLL).exists()

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok and result.files == () and result.retired == (ROLL,)
    assert result.folders_missing == ()


# --- criterion 4: a dry run ----------------------------------------------------------------


def test_a_dry_run_changes_no_byte_and_lists_what_the_real_run_then_deletes(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, guard: Guard
) -> None:
    built = closed_roll(ROLL)
    closed_roll(SECOND, keep_all=True)
    waiting = closed_roll("2026-12-03_test_01", close=False)  # uploaded and archived
    build_roll(settings, catalogue, "2026-12-04_test_01")  # under review
    (set_aside_folder(settings, ROLL) / "stray.txt").write_text("not catalogued")
    set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[1])).unlink()
    due(catalogue, clock, built)
    settings.archive_lock.unlink(missing_ok=True)
    before = whole_tree(settings.photos_root)
    catalogue_bytes = settings.catalogue_db.read_bytes()

    dry = sweep_module.sweep(catalogue, settings, dry_run=True)

    assert whole_tree(settings.photos_root) == before
    assert settings.catalogue_db.read_bytes() == catalogue_bytes
    assert dry.dry_run and dry.ok
    assert dry.closed == () and dry.closable == (waiting.name,)
    assert [(each.name, each.outcome) for each in dry.files] == [
        (f"{ROLL}/{NOT_KEPT_PATHS[0]}", Outcome.DELETED),
        (f"{ROLL}/{NOT_KEPT_PATHS[1]}", Outcome.MISSING),
    ]
    assert dry.retired == (ROLL, SECOND)
    assert catalogue.get_roll(waiting.name).state is RollState.UPLOADED
    assert catalogue.list_retired_rolls() == []

    real = sweep_module.sweep(catalogue, settings)

    assert [(each.name, each.outcome, each.size) for each in real.files] == [
        (each.name, each.outcome, each.size) for each in dry.files
    ]
    assert real.retired == dry.retired
    assert [each.roll_name for each in real.closed] == list(dry.closable)
    listed = [
        [line for line in sweep_module.report(result) if line.startswith("  ")]
        for result in (dry, real)
    ]
    assert listed[0] == listed[1] != []
    assert "Would delete" in "\n".join(sweep_module.report(dry))
    assert guard.runs == 2


def test_a_dry_run_checks_each_file_as_the_real_run_does(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    video = set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[0]))
    video.chmod(0o644)
    video.write_bytes(bytes(reversed(video.read_bytes())))
    due(catalogue, clock, built)
    before = whole_tree(settings.photos_root)

    dry = sweep_module.sweep(catalogue, settings, dry_run=True)

    assert whole_tree(settings.photos_root) == before
    assert not dry.ok
    assert [each.name for each in dry.left] == [f"{ROLL}/{NOT_KEPT_PATHS[0]}"]
    assert dry.retired == ()


# --- criterion 5: the clock ----------------------------------------------------------------


def test_a_clock_earlier_than_the_newest_event_stops_the_sweep_before_anything_changes(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll(ROLL)
    waiting = closed_roll(SECOND, close=False)
    newest = catalogue.newest_recorded_time()
    assert newest is not None
    clock.set(newest - timedelta(days=30))
    before = whole_tree(settings.photos_root)

    for dry_run in (True, False):
        with pytest.raises(ClockBehindError) as refused:
            sweep_module.sweep(catalogue, settings, dry_run=dry_run)

        assert "the clock reads" in refused.value.message
        assert refused.value.hint is not None and "timedatectl" in refused.value.hint
        assert whole_tree(settings.photos_root) == before
    assert catalogue.get_roll(waiting.name).state is RollState.UPLOADED
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}


def test_a_clock_far_ahead_is_not_caught(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """Pinned so the limit is on record: only time sync on the host guards against it."""
    closed_roll()
    clock.advance(timedelta(days=4000))

    result = sweep_module.sweep(catalogue, settings)

    assert len(result.deleted) == 2


# --- closing first -------------------------------------------------------------------------


def test_the_sweep_first_closes_every_roll_that_can_be_closed(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    uploaded = closed_roll(ROLL, close=False)
    nothing_kept = closed_roll(
        SECOND,
        not_kept=(*uploaded.shots,),
        close=False,
    )
    under_review = build_roll(settings, catalogue, "2026-12-03_test_01")
    assert catalogue.get_roll(SECOND).state is RollState.NOTHING_KEPT

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert [each.roll_name for each in result.closed] == [ROLL, SECOND]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert catalogue.get_roll(SECOND).state is RollState.CLOSED
    assert catalogue.get_roll(under_review.name).state is RollState.INGESTED
    # Closed a moment ago: nothing is due, and nothing was deleted.
    assert result.files == () and result.retired == ()
    assert len(rejected_tree(settings)) == 2 + len(nothing_kept.contents)

    # A roll with nothing kept loses every file 14 days after the sweep closed it.
    due(catalogue, clock, nothing_kept)
    later = sweep_module.sweep(catalogue, settings)

    assert later.ok
    assert len(later.deleted) == 2 + len(nothing_kept.contents)
    assert later.retired == (ROLL, SECOND)
    assert rejected_tree(settings) == {}
    retired = {each.name: each for each in catalogue.list_retired_rolls()}
    assert retired[SECOND].files_archived == 0
    assert retired[SECOND].files_deleted == len(nothing_kept.contents)


def test_a_roll_promoted_with_keep_everything_loses_nothing_and_retires(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """No shot of it is marked keep. The sweep reads stages, and every file is archived."""
    built = closed_roll(keep_all=True)
    library = tree(settings.library)
    assert len(library) == len(built.contents)
    clock.advance(REJECT_RETENTION + DAY)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert result.files == ()
    assert result.retired == (ROLL,)
    assert tree(settings.library) == library
    [retired] = catalogue.list_retired_rolls()
    assert (retired.files_archived, retired.files_deleted) == (len(built.contents), 0)


def test_what_a_close_warns_about_is_in_the_sweeps_output(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, tmp_path: Path
) -> None:
    """The sweep runs on a timer, so its log is the only place a person can see it."""
    closed_roll(ROLL, close=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    linked = settings.previews / "linked"
    linked.parent.mkdir(parents=True, exist_ok=True)
    linked.symlink_to(elsewhere)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    [closed] = result.closed
    assert closed.warnings
    lines = sweep_module.report(result)
    assert [line for line in lines if str(linked) in line] == [
        f"Warning: {warning}" for warning in closed.warnings
    ]


def test_a_close_that_fails_is_reported_and_the_sweep_goes_on(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    done = closed_roll(ROLL)
    stuck = closed_roll(SECOND, close=False)
    kept = next(
        record
        for record in catalogue.list_files(roll_id=stuck.roll.id)
        if record.stage is Stage.ARCHIVED
    )
    copy = library_file(settings, kept)
    copy.chmod(0o644)
    damaged = copy.read_bytes()[:-1] + b"?"
    inbox = tree(settings.inbox / SECOND)
    due(catalogue, clock, done)
    # The guard compares library/ before and after the sweep, so damage it before.
    copy.write_bytes(damaged)

    result = sweep_module.sweep(catalogue, settings)

    assert not result.ok
    assert result.closed == ()
    [failed] = result.close_failed
    assert failed.roll == SECOND and copy.name in failed.error
    assert tree(settings.inbox / SECOND) == inbox
    assert catalogue.get_roll(SECOND).state is RollState.UPLOADED
    # The roll that was due still lost its set-aside files and retired.
    assert len(result.deleted) == 2 and result.retired == (ROLL,)
    assert "could not be closed" in sweep_module.summary(result)


def test_an_unclosed_rolls_files_not_kept_are_never_candidates(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    """A close that stopped after the rename: the folder is in ``_rejected/`` and the
    catalogue still says ``rejected``. The sweep's close finishes it, and the 14 days
    count from then."""
    built = closed_roll(close=False)
    (settings.inbox / ROLL).chmod(0o755)
    for record in catalogue.list_files(roll_id=built.roll.id):
        if record.stage is Stage.ARCHIVED:
            path = settings.inbox / ROLL / record.rel_path
            path.parent.chmod(0o755)
            path.unlink()
    (settings.inbox / ROLL / "DCIM").chmod(0o755)
    (settings.inbox / ROLL).rename(settings.rejected / ROLL)
    clock.advance(REJECT_RETENTION * 3)
    before = rejected_tree(settings)

    result = sweep_module.sweep(catalogue, settings)

    assert [each.roll_name for each in result.closed] == [ROLL]
    assert result.files == ()
    assert rejected_tree(settings) == before
    assert set_aside_at(catalogue, built) > clock.now - DAY


def test_a_roll_under_review_and_an_approved_roll_are_left_alone(
    settings: Settings, catalogue: Catalogue, clock: Clock
) -> None:
    review = build_roll(settings, catalogue, ROLL)
    approved = build_roll(settings, catalogue, SECOND)
    catalogue.set_roll_state(approved.roll.id, RollState.APPROVED, actor="test")
    for key in (VIDEO, OTHER, RAW_ONLY, LIVE_PHOTO):
        catalogue.move_shot_files(approved.shots[key].id, Stage.REJECTED, actor="test")
    clock.advance(REJECT_RETENTION * 2)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert (result.closed, result.files, result.retired) == ((), (), ())
    assert catalogue.get_roll(review.name).state is RollState.INGESTED
    assert catalogue.get_roll(approved.name).state is RollState.APPROVED


# --- things in the way, and failures the sweep reports and survives -------------------------


@pytest.mark.parametrize("what", ["a folder", "a pipe"])
def test_something_that_is_no_regular_file_in_place_of_a_file_is_left(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock, what: str
) -> None:
    built = closed_roll()
    video = set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[0]))
    video.unlink()
    if what == "a folder":
        video.mkdir()
        (video / "inside.bin").write_bytes(b"not listed")
    else:
        os.mkfifo(video)
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    [left] = result.left
    assert "is not a regular file" in left.reason
    assert video.exists() and result.retired == ()
    if what == "a folder":
        assert (video / "inside.bin").read_bytes() == b"not listed"


def test_a_file_in_place_of_a_folder_on_the_way_is_left(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    video = set_aside_file(settings, ROLL, PurePosixPath(NOT_KEPT_PATHS[0]))
    shutil.rmtree(video.parent)
    video.parent.write_bytes(b"a file where the folder was")
    due(catalogue, clock, built)

    result = sweep_module.sweep(catalogue, settings)

    [left] = result.left
    assert "is not a folder" in left.reason
    assert video.parent.read_bytes() == b"a file where the folder was"
    assert [stray.names for stray in result.strays] == [("DCIM/100TEST",)]


def test_a_deletion_the_catalogue_refuses_to_record_is_reported_and_the_next_run_records_it(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)

    def refuses(self: Catalogue, file_id: int, *, now: datetime, actor: str) -> None:
        raise SweepError("The catalogue is busy.", hint="Try again.")

    with monkeypatch.context() as patched:
        patched.setattr(Catalogue, "mark_deleted", refuses)
        result = sweep_module.sweep(catalogue, settings)

    assert not result.ok and len(result.left) == 2 and result.retired == ()
    for left in result.left:
        assert "It was removed from disk, and the catalogue could not record the deletion" in (
            left.reason
        )
        assert "The catalogue is busy." in left.reason
    assert rejected_tree(settings) == {}
    assert set(stages(catalogue, built).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}

    again = sweep_module.sweep(catalogue, settings)

    assert again.ok and len(again.missing) == 2 and again.retired == (ROLL,)


def test_a_roll_that_cannot_be_retired_is_reported_and_the_others_still_retire(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = closed_roll()
    closed_roll(SECOND)
    clock.advance(REJECT_RETENTION + DAY)
    real = Catalogue.retire_roll

    def fails_once(self: Catalogue, roll_id: int, *, actor: str) -> object:
        if roll_id == first.roll.id:
            raise SweepError("The roll could not be retired.", hint="Try again.")
        return real(self, roll_id, actor=actor)

    with monkeypatch.context() as patched:
        patched.setattr(Catalogue, "retire_roll", fails_once)
        result = sweep_module.sweep(catalogue, settings)

    assert not result.ok
    assert result.retired == (SECOND,)
    [failure] = result.retire_failed
    assert failure.roll == ROLL
    assert failure.error == "The roll could not be retired.\n  Try again."  # message and hint
    assert "1 roll could not be retired" in sweep_module.summary(result)
    assert any(
        line.startswith(f"Could not retire roll {ROLL}:") for line in sweep_module.report(result)
    )

    assert sweep_module.sweep(catalogue, settings).retired == (ROLL,)


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a folder from a read-only folder")
def test_an_empty_folder_that_cannot_be_removed_is_reported_and_the_roll_still_retires(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, clock: Clock
) -> None:
    built = closed_roll()
    due(catalogue, clock, built)
    settings.rejected.chmod(0o555)
    try:
        result = sweep_module.sweep(catalogue, settings)
    finally:
        settings.rejected.chmod(0o755)

    assert not result.ok
    assert len(result.deleted) == 2 and result.retired == (ROLL,)
    [problem] = result.problems
    assert str(set_aside_folder(settings, ROLL)) in problem and "could not be removed" in problem
    assert "1 folder could not be read or tidied" in sweep_module.summary(result)
    # The roll has left the catalogue, so its empty folder is reported from then on.
    again = sweep_module.sweep(catalogue, settings)
    assert again.ok
    assert [(stray.folder, stray.names) for stray in again.strays] == [
        (set_aside_folder(settings, ROLL), ())
    ]


def test_a_file_or_a_link_directly_in_the_set_aside_folder_is_reported_and_left(
    settings: Settings, catalogue: Catalogue, closed_roll: MakeRoll, tmp_path: Path
) -> None:
    closed_roll()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.bin").write_bytes(b"keep")
    (settings.rejected / "note.txt").write_text("mine")
    (settings.rejected / "link").symlink_to(outside, target_is_directory=True)

    result = sweep_module.sweep(catalogue, settings)

    assert result.ok
    assert sorted(stray.folder.name for stray in result.strays) == ["link", "note.txt"]
    assert (settings.rejected / "note.txt").read_text() == "mine"
    assert (outside / "keep.bin").read_bytes() == b"keep"
    assert any(
        "belongs to no roll in the catalogue" in line for line in sweep_module.report(result)
    )
