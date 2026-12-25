"""Close: the last step for a roll, and the only one that removes a file from an inbox roll.

The rule every test here leans on: a kept file's inbox copy goes only after its
``library/`` copy has read back with the catalogue's checksum in the same run,
every kept file is read back before the first one goes, and a file not kept is
never deleted, only moved with its folder to ``_rejected/<roll>/``.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import stat
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue import store
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileKind,
    FileRecord,
    RollState,
    ScannedFile,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import STAGE_CHANGED, Catalogue, ClockBehindError, UnknownRollError
from image_roll.config import Settings
from image_roll.upload import close
from image_roll.upload.archive import archive_roll, library_file
from image_roll.upload.close import (
    ACTOR,
    ROLL_CLOSED,
    CloseError,
    CloseStatus,
    close_roll,
    set_aside_file,
    set_aside_folder,
)
from tests.promote.rolls import MTIME, Crash, make_read_only, snapshot, tree
from tests.upload.test_archive import (
    EXPECTED,
    ROLL,
    SPECS,
    Spec,
    Uploaded,
    expected_library,
    final_files,
    uploaded_roll,
)

REJECT_PATH = "DCIM/100TEST/IMG_0005.JPG"
FIRST_KEEPER = "DCIM/100TEST/IMG_0001.JPG"
#: The kept file the close reads back last: the catalogue lists it last.
LAST_KEEPER = "MISC/notes.bin"

ALL_KEPT: tuple[Spec, ...] = tuple(spec for spec in SPECS if not spec.not_kept)


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


def archived_roll(
    settings: Settings, catalogue: Catalogue, name: str = ROLL, specs: Sequence[Spec] = SPECS
) -> Uploaded:
    """A roll as upload and the archive leave it: keepers in the library, the inbox roll whole."""
    built = uploaded_roll(settings, catalogue, name, specs)
    archive_roll(catalogue, settings, name)
    return built


@pytest.fixture
def archived(settings: Settings, catalogue: Catalogue) -> Uploaded:
    return archived_roll(settings, catalogue)


def nothing_kept_roll(settings: Settings, catalogue: Catalogue, name: str = ROLL) -> Uploaded:
    """A roll with no shot kept, and that confirmed, as promote leaves it."""
    specs = [Spec(spec.key, spec.shape, spec.files, spec.taken, not_kept=True) for spec in SPECS]
    built = uploaded_roll_before_upload(settings, catalogue, name, specs)
    for shot in built.shots.values():
        catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="test")
    roll = catalogue.set_roll_state(built.roll.id, RollState.NOTHING_KEPT, actor="test")
    return Uploaded(roll=roll, shots=built.shots, contents=built.contents, kept=frozenset())


def uploaded_roll_before_upload(
    settings: Settings,
    catalogue: Catalogue,
    name: str,
    specs: Sequence[Spec],
    *,
    approve: bool = True,
) -> Uploaded:
    """A roll in the inbox with nothing promoted yet: approved, or still under review."""
    inbox = settings.inbox / name
    contents: dict[str, bytes] = {}
    drafts: list[ShotDraft] = []
    for spec in specs:
        scanned: list[ScannedFile] = []
        for path, kind, file_format in spec.files:
            content = contents[path] = f"{name}:{path}:".encode() + bytes(range(256))
            target = inbox.joinpath(*PurePosixPath(path).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            os.utime(target, (MTIME, MTIME))
            scanned.append(
                ScannedFile(
                    rel_path=PurePosixPath(path),
                    size=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    kind=kind,
                    format=file_format,
                )
            )
        drafts.append(
            ShotDraft(key=spec.key, shape=spec.shape, files=tuple(scanned), capture_time=spec.taken)
        )
    make_read_only(inbox)
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    shots = {shot.key: shot for shot in catalogue.list_shots(roll.id)}
    if approve:
        roll = catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
    return Uploaded(roll=roll, shots=shots, contents=contents, kept=frozenset())


def records(catalogue: Catalogue, built: Uploaded) -> dict[str, FileRecord]:
    return {str(r.rel_path): r for r in catalogue.list_files(roll_id=built.roll.id)}


def rejects_of(built: Uploaded) -> dict[str, bytes]:
    return {path: content for path, content in built.contents.items() if path not in built.kept}


def assert_closed(
    settings: Settings,
    catalogue: Catalogue,
    built: Uploaded,
    *,
    library: dict[str, bytes] | None = None,
) -> None:
    """Acceptance criterion 2: the inbox roll is gone, ``_rejected/<roll>`` holds exactly the
    files not kept and the library exactly the keepers, every one with its bytes."""
    assert not os.path.lexists(settings.inbox / built.name)
    aside = settings.rejected / built.name
    assert tree(aside) == rejects_of(built)
    assert aside.is_dir() is bool(rejects_of(built))
    assert final_files(settings) == (expected_library(built) if library is None else library)
    for path, record in records(catalogue, built).items():
        if path in built.kept:
            assert record.stage is Stage.ARCHIVED, path
            assert record.set_aside_at is None
        else:
            assert record.stage is Stage.SET_ASIDE, path
            assert record.set_aside_at is not None
    assert catalogue.get_roll(built.name).state is RollState.CLOSED


def assert_nothing_lost(settings: Settings, built: Uploaded) -> None:
    """At any instant: every keeper whole in the library, every file not kept whole in one place."""
    assert final_files(settings) == expected_library(built)
    inbox = tree(settings.inbox / built.name)
    aside = tree(settings.rejected / built.name)
    for path, content in rejects_of(built).items():
        assert [inbox.get(path), aside.get(path)].count(content) == 1, path
    for path, content in {**inbox, **aside}.items():
        assert built.contents[path] == content, path  # no file was changed


# --- a whole roll --------------------------------------------------------------------------


def test_close_removes_the_keepers_inbox_copies_and_sets_the_other_files_aside(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    """Acceptance criterion 2."""
    before = datetime.now(UTC)

    result = close_roll(catalogue, settings, ROLL)

    assert_closed(settings, catalogue, archived)
    assert result.status is CloseStatus.CLOSED
    assert result.roll_name == ROLL
    assert result.keepers_verified == 7
    assert result.inbox_copies_removed == 7
    assert result.files_set_aside == 1
    assert result.set_aside_path == settings.rejected / ROLL
    assert result.unlisted == ()
    assert result.rejects_missing == ()
    assert result.warnings == ()
    assert f"Closed roll '{ROLL}'" in result.message
    assert "7 kept files" in result.message
    assert str(settings.rejected / ROLL) in result.message
    assert f"{REJECT_RETENTION.days} days" in result.message
    set_aside = records(catalogue, archived)[REJECT_PATH].set_aside_at
    assert set_aside is not None and set_aside >= before
    assert (set_aside + REJECT_RETENTION).date().isoformat() in result.message


def test_close_reads_each_library_copy_past_the_cache_before_it_removes_an_original(
    settings: Settings, catalogue: Catalogue, archived: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read answered from memory would not show that the NAS holds the photo (#73)."""
    originals = [settings.inbox / ROLL / path for path in archived.kept]
    in_library = {
        library_file(settings, record).stat().st_ino
        for record in records(catalogue, archived).values()
        if record.library_path is not None
    }
    dropped: set[int] = set()

    def fadvise(descriptor: int, offset: int, length: int, advice: int) -> None:
        if all(original.exists() for original in originals):
            dropped.add(os.fstat(descriptor).st_ino)

    monkeypatch.setattr(os, "posix_fadvise", fadvise, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)

    close_roll(catalogue, settings, ROLL)

    assert len(in_library) == len(originals) == 7
    assert in_library <= dropped
    assert not any(original.exists() for original in originals)


def test_a_file_not_kept_keeps_its_bytes_mode_and_time_and_only_its_folder_moves(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    original = settings.inbox / ROLL / REJECT_PATH
    before = original.lstat()

    close_roll(catalogue, settings, ROLL)

    moved = set_aside_file(settings, ROLL, PurePosixPath(REJECT_PATH))
    assert moved == settings.rejected / ROLL / REJECT_PATH
    assert set_aside_folder(settings, ROLL) == settings.rejected / ROLL
    after = moved.lstat()
    assert (after.st_ino, after.st_mtime_ns, after.st_mode) == (
        before.st_ino,
        before.st_mtime_ns,
        before.st_mode,
    )
    assert stat.S_IMODE(after.st_mode) & 0o222 == 0  # still read-only, as ingest left it
    # Its folders can be written to by their owner: a rescue by hand and the sweep need that.
    for folder in (moved.parent, moved.parent.parent, settings.rejected / ROLL):
        assert stat.S_IMODE(folder.stat().st_mode) & 0o200


def test_close_logs_each_set_aside_and_one_roll_closed_event(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    close_roll(catalogue, settings, ROLL)

    events = catalogue.events(roll_id=archived.roll.id)
    moved = [e for e in events if e.action == STAGE_CHANGED and e.new == Stage.SET_ASIDE.value]
    assert [(e.actor, e.old) for e in moved] == [(ACTOR, "rejected")]
    assert moved[0].file_id == records(catalogue, archived)[REJECT_PATH].id
    (closed,) = [e for e in events if e.action == ROLL_CLOSED]
    assert closed.actor == ACTOR
    assert dict(closed.detail) == {
        "keepers_verified": 7,
        "inbox_copies_removed": 7,
        "files_set_aside": 1,
        "set_aside": str(settings.rejected / ROLL),
        "rejects_missing": [],
        "unlisted": [],
        "previews_removed": 0,
    }
    assert events[-1] is closed


def test_closing_a_closed_roll_changes_nothing(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    close_roll(catalogue, settings, ROLL)
    disk = snapshot(settings.library), snapshot(settings.rejected)
    events = len(catalogue.events())

    result = close_roll(catalogue, settings, ROLL)

    assert result.status is CloseStatus.ALREADY_CLOSED
    assert "already closed" in result.message
    assert "Nothing was changed" in result.message
    assert (snapshot(settings.library), snapshot(settings.rejected)) == disk
    assert len(catalogue.events()) == events


def test_only_the_closed_rolls_folder_changes_in_the_inbox(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    other = "2026-12-03_test_01"
    archived_roll(settings, catalogue, other)
    other_before = snapshot(settings.inbox / other)
    inbox_mode = settings.inbox.stat().st_mode

    close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox / other) == other_before
    assert settings.inbox.stat().st_mode == inbox_mode
    assert sorted(path.name for path in settings.inbox.iterdir()) == [".incoming", other]
    assert catalogue.get_roll(other).state is RollState.UPLOADED


# --- the library copy is what allows a removal ---------------------------------------------


def damage(path: Path, how: str) -> None:
    content = path.read_bytes()
    if how == "missing":
        path.unlink()
    elif how == "truncated":
        path.write_bytes(content[:-1])
    elif how == "a folder":
        path.unlink()
        path.mkdir()
    else:  # the same size, other bytes: only a read finds it
        path.write_bytes(bytes(byte ^ 0xFF for byte in content))


@pytest.mark.parametrize("how", ["flipped", "truncated", "missing", "a folder"])
@pytest.mark.parametrize("which", [FIRST_KEEPER, LAST_KEEPER])
def test_a_library_copy_that_fails_its_check_stops_the_close_with_the_inbox_whole(
    settings: Settings, catalogue: Catalogue, archived: Uploaded, how: str, which: str
) -> None:
    """Acceptance criterion 1. Every keeper is checked before the first inbox copy goes, so
    the last one failing leaves the first one's inbox copy in place too."""
    target = settings.library / EXPECTED[which]
    damage(target, how)
    inbox_before = snapshot(settings.inbox)
    library_before = snapshot(settings.library)
    stages_before = {path: record.stage for path, record in records(catalogue, archived).items()}
    events = len(catalogue.events())

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox_before  # whole: bytes, modes and times
    assert snapshot(settings.library) == library_before  # not even made read-only
    assert not os.path.lexists(settings.rejected / ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert {p: r.stage for p, r in records(catalogue, archived).items()} == stages_before
    assert len(catalogue.events()) == events
    message, hint = caught.value.message, caught.value.hint or ""
    assert message.startswith(f"Couldn't close roll '{ROLL}'")
    assert which in message  # the file, by its path in the roll
    assert str(target) in message  # and where its library copy should be
    assert "No file was removed" in message
    # Which copies are intact, and what to do.
    assert str(settings.inbox / ROLL / which) in hint
    assert "matches the catalogue's checksum" in hint
    assert f"image-roll close {ROLL}" in hint


def test_a_failed_check_on_a_rerun_says_the_inbox_copy_is_already_gone(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run that stopped after it removed inbox copies, then a library file that went bad."""
    with monkeypatch.context() as patch:
        crash_at(patch, close, "_remove_empty_folders", after=False)
        with pytest.raises(Crash):
            close_roll(catalogue, settings, ROLL)
    target = settings.library / EXPECTED[FIRST_KEEPER]
    target.chmod(0o644)
    damage(target, "flipped")
    inbox_before = snapshot(settings.inbox)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox_before
    assert not os.path.lexists(settings.rejected / ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    hint = caught.value.hint or ""
    assert "an earlier close removed it" in hint
    assert "Immich" in hint and "snapshot" in hint


def test_a_file_is_removed_only_when_its_row_is_archived(
    settings: Settings, catalogue: Catalogue
) -> None:
    """A roll whose archive did not finish: one file is still ``uploaded``. Nothing is touched."""
    built = uploaded_roll(settings, catalogue)
    inbox_before = snapshot(settings.inbox)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox_before
    assert not os.path.lexists(settings.rejected / ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert "7 of its files are neither archived nor at stage 'rejected'" in caught.value.message
    assert FIRST_KEEPER in caught.value.message
    assert "Nothing was changed" in caught.value.message
    assert f"image-roll archive {ROLL}" in (caught.value.hint or "")
    assert built.kept


@pytest.mark.parametrize("state", [RollState.INGESTED, RollState.APPROVED])
def test_a_roll_whose_upload_is_not_recorded_is_refused(
    settings: Settings, catalogue: Catalogue, state: RollState
) -> None:
    built = uploaded_roll_before_upload(
        settings, catalogue, ROLL, SPECS, approve=state is RollState.APPROVED
    )
    inbox_before = snapshot(settings.inbox)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, built.name)

    assert snapshot(settings.inbox) == inbox_before
    assert f"its state is '{state}'" in caught.value.message
    assert "Nothing was changed" in caught.value.message
    assert caught.value.hint


def test_an_unknown_roll_is_the_catalogues_own_error(
    settings: Settings, catalogue: Catalogue
) -> None:
    with pytest.raises(UnknownRollError):
        close_roll(catalogue, settings, "2026-01-01_none_01")


# --- crash points --------------------------------------------------------------------------


def crash_at(
    patch: pytest.MonkeyPatch, target: Any, name: str, *, after: bool, call: int = 1
) -> None:
    """Kill the run just before or just after the ``call``-th use of ``target.name``."""
    original: Callable[..., Any] = getattr(target, name)
    seen = 0

    def step(*args: Any, **kwargs: Any) -> Any:
        nonlocal seen
        seen += 1
        if seen == call and not after:
            raise Crash
        result = original(*args, **kwargs)
        if seen == call and after:
            raise Crash
        return result

    patch.setattr(target, name, step)


#: Each crash point of ``docs/promote-upload.md`` §14.2: where the run dies, how many kept
#: files the inbox roll then still holds, whether the folder has been renamed, and the roll's
#: state.
CRASHES: dict[str, tuple[Any, str, bool, int, int | None, bool, RollState]] = {
    "after every keeper read back": (
        close,
        "_verify_keepers",
        True,
        1,
        7,
        False,
        RollState.UPLOADED,
    ),
    "after the library was made read-only": (
        close,
        "_protect_library",
        True,
        1,
        7,
        False,
        RollState.UPLOADED,
    ),
    "after the first inbox copy went": (
        close,
        "_remove_inbox_copy",
        True,
        1,
        6,
        False,
        RollState.UPLOADED,
    ),
    "half way through the inbox copies": (
        close,
        "_remove_inbox_copy",
        False,
        5,
        3,
        False,
        RollState.UPLOADED,
    ),
    "after the last inbox copy went": (
        close,
        "_remove_empty_folders",
        False,
        1,
        0,
        False,
        RollState.UPLOADED,
    ),
    "after the empty folders went": (
        close,
        "_remove_empty_folders",
        True,
        1,
        0,
        False,
        RollState.UPLOADED,
    ),
    "after the rename": (close, "_move_aside", True, 1, None, True, RollState.UPLOADED),
    "after the previews went": (close, "_drop_previews", True, 1, None, True, RollState.UPLOADED),
    "after the catalogue closed the roll": (
        Catalogue,
        "close_roll",
        True,
        1,
        None,
        True,
        RollState.CLOSED,
    ),
}


@pytest.mark.parametrize("point", list(CRASHES))
def test_a_crash_at_each_step_loses_nothing_and_a_rerun_finishes(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
    point: str,
) -> None:
    target, name, after, call, keepers_left, renamed, state = CRASHES[point]
    with monkeypatch.context() as patch:
        crash_at(patch, target, name, after=after, call=call)
        with pytest.raises(Crash):
            close_roll(catalogue, settings, ROLL)

    # What the crash left: every file's bytes are compared.
    assert_nothing_lost(settings, archived)
    inbox = tree(settings.inbox / ROLL)
    assert (settings.rejected / ROLL).is_dir() is renamed
    assert (settings.inbox / ROLL).is_dir() is not renamed
    if keepers_left is not None:
        assert len(set(inbox) & archived.kept) == keepers_left
        assert REJECT_PATH in inbox
    assert catalogue.get_roll(ROLL).state is state

    result = close_roll(catalogue, settings, ROLL)

    assert_closed(settings, catalogue, archived)
    if state is RollState.CLOSED:
        assert result.status is CloseStatus.ALREADY_CLOSED
    else:
        assert result.status is CloseStatus.CLOSED
        assert result.keepers_verified == 7  # read back again, whatever the first run did
        assert result.inbox_copies_removed == (keepers_left or 0)
        assert result.files_set_aside == 1
    set_asides = [
        event
        for event in catalogue.events(roll_id=archived.roll.id)
        if event.new == Stage.SET_ASIDE.value
    ]
    assert len(set_asides) == 1  # set aside once, and logged once


def test_a_rerun_reads_every_keeper_back_before_it_removes_what_is_left(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first run removed one inbox copy. The library then lost another file's copy."""
    with monkeypatch.context() as patch:
        crash_at(patch, close, "_remove_inbox_copy", after=True)
        with pytest.raises(Crash):
            close_roll(catalogue, settings, ROLL)
    (settings.library / EXPECTED[LAST_KEEPER]).unlink()
    inbox_before = snapshot(settings.inbox)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox_before
    assert (settings.inbox / ROLL / LAST_KEEPER).read_bytes() == archived.contents[LAST_KEEPER]
    assert LAST_KEEPER in caught.value.message
    assert "No file was removed" in caught.value.message


# --- rolls of other shapes -----------------------------------------------------------------


def test_a_roll_with_every_shot_kept_loses_its_folder_and_sets_nothing_aside(
    settings: Settings, catalogue: Catalogue
) -> None:
    built = archived_roll(settings, catalogue, specs=ALL_KEPT)

    result = close_roll(catalogue, settings, ROLL)

    assert_closed(settings, catalogue, built)
    assert not os.path.lexists(settings.rejected / ROLL)
    assert result.files_set_aside == 0
    assert result.set_aside_path is None
    assert result.inbox_copies_removed == 7
    assert "Nothing was set aside" in result.message
    assert "_rejected" not in result.message


def test_a_roll_with_nothing_kept_moves_whole_to_the_set_aside_folder(
    settings: Settings, catalogue: Catalogue
) -> None:
    built = nothing_kept_roll(settings, catalogue)
    inbox_before = snapshot(settings.inbox / ROLL)

    result = close_roll(catalogue, settings, ROLL)

    assert_closed(settings, catalogue, built, library={})
    moved = snapshot(settings.rejected / ROLL)
    assert {path: entry[2] for path, entry in moved.items()} == {
        path: entry[2] for path, entry in inbox_before.items()
    }
    assert result.keepers_verified == 0
    assert result.inbox_copies_removed == 0
    assert result.files_set_aside == 8
    assert tree(settings.library) == {}
    assert "Its 8 files not kept were set aside" in result.message


def test_a_keep_all_roll_sets_nothing_aside_whatever_its_decisions_say(
    settings: Settings, catalogue: Catalogue
) -> None:
    """Acceptance criterion 4: the close reads a file's stage, never the shot's decision."""
    specs = [
        Spec(spec.key, spec.shape, spec.files, spec.taken, kept_undecided=True) for spec in SPECS
    ]
    built = archived_roll(settings, catalogue, specs=specs)
    assert {shot.decision for shot in catalogue.list_shots(built.roll.id)} == {Decision.UNDECIDED}
    places = {**EXPECTED, REJECT_PATH: "2026/12/01/IMG_0005.JPG"}
    library = {places[path]: content for path, content in built.contents.items()}

    result = close_roll(catalogue, settings, ROLL)

    assert not os.path.lexists(settings.inbox / ROLL)
    assert not os.path.lexists(settings.rejected / ROLL)
    assert final_files(settings) == library
    assert {record.stage for record in records(catalogue, built).values()} == {Stage.ARCHIVED}
    assert all(record.set_aside_at is None for record in records(catalogue, built).values())
    assert {shot.decision for shot in catalogue.list_shots(built.roll.id)} == {Decision.UNDECIDED}
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert result.files_set_aside == 0
    assert result.inbox_copies_removed == 8
    assert catalogue.deletable_files(datetime.now(UTC) + timedelta(days=400)) == ()


def test_two_rows_that_share_one_library_file_both_lose_their_inbox_copy(
    settings: Settings, catalogue: Catalogue
) -> None:
    """Two sidecars of one name and day with the same bytes are one file in the library."""
    name = "2026-12-05_test_01"
    sidecar = b"<xmp rating=5/>"
    files = {
        "DCIM/100TEST/A.JPG": (b"first picture", FileKind.RENDERED, "jpeg"),
        "DCIM/100TEST/A.xmp": (sidecar, FileKind.SIDECAR, "xmp"),
        "DCIM/101TEST/A.JPG": (b"second picture", FileKind.RENDERED, "jpeg"),
        "DCIM/101TEST/A.xmp": (sidecar, FileKind.SIDECAR, "xmp"),
    }
    drafts = []
    for folder in ("DCIM/100TEST", "DCIM/101TEST"):
        scanned = []
        for path, (content, kind, file_format) in files.items():
            if not path.startswith(folder):
                continue
            for root in (settings.inbox, settings.done):
                target = root / name / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            scanned.append(
                ScannedFile(
                    rel_path=PurePosixPath(path),
                    size=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    kind=kind,
                    format=file_format,
                )
            )
        drafts.append(ShotDraft(key=f"{folder}/A", shape=ShotShape.RENDERED, files=tuple(scanned)))
    make_read_only(settings.inbox / name)
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
    for shot in catalogue.list_shots(roll.id):
        catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="test")
        catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="test")
    catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="test")
    archive_roll(catalogue, settings, name)
    rows = catalogue.list_files(roll_id=roll.id)
    sidecars = [record for record in rows if record.kind is FileKind.SIDECAR]
    assert len({record.library_path for record in sidecars}) == 1  # one file, two rows
    library_before = tree(settings.library)

    result = close_roll(catalogue, settings, name)

    assert not os.path.lexists(settings.inbox / name)
    assert not os.path.lexists(settings.rejected / name)
    assert tree(settings.library) == library_before
    assert result.keepers_verified == 4
    assert result.inbox_copies_removed == 4
    assert catalogue.get_roll(name).state is RollState.CLOSED


# --- what else is in the folder ------------------------------------------------------------


def add_to_roll(settings: Settings, name: str, content: bytes = b"a stranger") -> Path:
    """Put a file the catalogue does not list into the read-only inbox roll."""
    folder = settings.inbox / ROLL / "DCIM/100TEST"
    folder.chmod(0o755)
    stray = folder / name
    stray.write_bytes(content)
    folder.chmod(0o555)
    return stray


def test_a_file_the_catalogue_does_not_list_goes_along_and_is_named(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    add_to_roll(settings, "notes.txt")

    result = close_roll(catalogue, settings, ROLL)

    assert tree(settings.rejected / ROLL) == {
        **rejects_of(archived),
        "DCIM/100TEST/notes.txt": b"a stranger",
    }
    assert result.unlisted == ("DCIM/100TEST/notes.txt",)
    assert "DCIM/100TEST/notes.txt" in result.message
    assert "does not list" in result.message
    (closed,) = [e for e in catalogue.events() if e.action == ROLL_CLOSED]
    assert closed.detail["unlisted"] == ["DCIM/100TEST/notes.txt"]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert result.files_set_aside == 1


def test_an_unlisted_file_is_kept_even_when_every_shot_of_the_roll_is_kept(
    settings: Settings, catalogue: Catalogue
) -> None:
    built = archived_roll(settings, catalogue, specs=ALL_KEPT)
    add_to_roll(settings, "notes.txt")

    result = close_roll(catalogue, settings, ROLL)

    assert not os.path.lexists(settings.inbox / ROLL)
    assert tree(settings.rejected / ROLL) == {"DCIM/100TEST/notes.txt": b"a stranger"}
    assert final_files(settings) == expected_library(built)
    assert result.unlisted == ("DCIM/100TEST/notes.txt",)
    assert result.files_set_aside == 0
    assert result.set_aside_path == settings.rejected / ROLL
    assert str(settings.rejected / ROLL) in result.message
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_something_that_is_no_regular_file_at_a_keepers_path_is_left_and_named(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    folder = settings.inbox / ROLL / "DCIM/100TEST"
    folder.chmod(0o755)
    (folder / "IMG_0001.JPG").unlink()
    (folder / "IMG_0001.JPG").symlink_to(folder / "IMG_0001.RAF")
    folder.chmod(0o555)

    result = close_roll(catalogue, settings, ROLL)

    assert (settings.rejected / ROLL / FIRST_KEEPER).is_symlink()
    assert result.unlisted == (FIRST_KEEPER,)
    assert result.inbox_copies_removed == 6
    assert final_files(settings) == expected_library(archived)


def test_a_file_not_kept_missing_from_the_roll_is_named_and_does_not_stop_the_close(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    folder = settings.inbox / ROLL / "DCIM/100TEST"
    folder.chmod(0o755)
    (folder / "IMG_0005.JPG").unlink()
    folder.chmod(0o555)

    result = close_roll(catalogue, settings, ROLL)

    assert result.rejects_missing == (REJECT_PATH,)
    assert REJECT_PATH in result.message
    assert "missing" in result.message
    assert not os.path.lexists(settings.inbox / ROLL)
    assert not os.path.lexists(settings.rejected / ROLL)
    assert final_files(settings) == expected_library(archived)
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert records(catalogue, archived)[REJECT_PATH].stage is Stage.SET_ASIDE
    (closed,) = [e for e in catalogue.events() if e.action == ROLL_CLOSED]
    assert closed.detail["rejects_missing"] == [REJECT_PATH]


# --- a folder already at _rejected/<roll> --------------------------------------------------


def test_a_foreign_folder_at_the_set_aside_name_stops_the_close_before_anything_is_removed(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    foreign = settings.rejected / ROLL
    (foreign / "DCIM").mkdir(parents=True)
    (foreign / "DCIM/other.jpg").write_bytes(b"someone else's")
    before = snapshot(settings.inbox), snapshot(settings.rejected), snapshot(settings.library)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert (snapshot(settings.inbox), snapshot(settings.rejected), snapshot(settings.library)) == (
        before
    )
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert str(foreign) in caught.value.message
    assert str(settings.inbox / ROLL) in caught.value.message
    assert "Nothing was changed" in caught.value.message
    assert "Move" in (caught.value.hint or "")
    assert f"image-roll close {ROLL}" in (caught.value.hint or "")


def test_an_empty_folder_at_the_set_aside_name_is_not_taken_over_either(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    (settings.rejected / ROLL).mkdir()
    inbox_before = snapshot(settings.inbox)

    with pytest.raises(CloseError):
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox_before
    assert list((settings.rejected / ROLL).iterdir()) == []


def lose_the_inbox_roll(settings: Settings) -> None:
    folder = settings.inbox / ROLL
    for current, _, _ in os.walk(folder):
        Path(current).chmod(0o755)
    folder.rename(settings.photos_root / "lost")


def test_with_the_inbox_roll_gone_a_folder_that_is_not_the_rolls_is_refused(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    lose_the_inbox_roll(settings)
    foreign = settings.rejected / ROLL
    target = foreign / REJECT_PATH
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x" * len(archived.contents[REJECT_PATH]))  # right place, right size
    before = snapshot(settings.rejected)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.rejected) == before
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert records(catalogue, archived)[REJECT_PATH].stage is Stage.REJECTED
    assert str(foreign) in caught.value.message
    assert "none of the roll's files not kept" in caught.value.message
    assert str(settings.inbox / ROLL) in (caught.value.hint or "")


def test_a_set_aside_folder_that_holds_a_kept_file_is_not_this_closes_own(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    """The close renames only once every kept file is out, so this folder is not its work."""
    lose_the_inbox_roll(settings)
    (settings.photos_root / "lost").rename(settings.rejected / ROLL)
    before = snapshot(settings.rejected)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert snapshot(settings.rejected) == before
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert "a kept file" in caught.value.message
    assert FIRST_KEEPER in caught.value.message


def test_with_both_folders_gone_a_roll_with_files_not_kept_is_refused(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    lose_the_inbox_roll(settings)

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert records(catalogue, archived)[REJECT_PATH].stage is Stage.REJECTED
    assert "is missing" in caught.value.message
    assert str(settings.inbox / ROLL) in caught.value.message
    assert "snapshot" in (caught.value.hint or "")
    assert final_files(settings) == expected_library(archived)


def test_with_the_inbox_roll_gone_a_roll_with_every_shot_kept_still_closes(
    settings: Settings, catalogue: Catalogue
) -> None:
    built = archived_roll(settings, catalogue, specs=ALL_KEPT)
    lose_the_inbox_roll(settings)
    foreign = settings.rejected / ROLL
    foreign.mkdir()
    (foreign / "other.txt").write_bytes(b"not the roll's")

    result = close_roll(catalogue, settings, ROLL)

    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert tree(foreign) == {"other.txt": b"not the roll's"}  # not touched, not claimed
    assert result.set_aside_path is None
    assert result.inbox_copies_removed == 0
    assert final_files(settings) == expected_library(built)


@pytest.mark.parametrize("what", ["a file", "a link"])
def test_an_inbox_entry_that_is_no_folder_is_refused(
    settings: Settings, catalogue: Catalogue, archived: Uploaded, what: str
) -> None:
    lose_the_inbox_roll(settings)
    if what == "a file":
        (settings.inbox / ROLL).write_bytes(b"not a folder")
    else:
        (settings.inbox / ROLL).symlink_to(settings.photos_root / "lost")

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert "is not a folder" in caught.value.message
    assert tree(settings.photos_root / "lost") == archived.contents
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED


# --- the library becomes read-only ---------------------------------------------------------


def test_close_makes_the_rolls_library_files_read_only_and_nothing_else(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    other = archived_roll(settings, catalogue, "2026-12-03_test_01")
    theirs = [
        library_file(settings, record)
        for record in records(catalogue, other).values()
        if record.library_path is not None
    ]
    assert all(stat.S_IMODE(path.stat().st_mode) & 0o200 for path in theirs)
    contents = tree(settings.library)

    result = close_roll(catalogue, settings, ROLL)

    for path in EXPECTED.values():
        mode = stat.S_IMODE((settings.library / path).stat().st_mode)
        assert mode & 0o222 == 0, path
        assert mode & 0o444, path
    assert all(stat.S_IMODE(path.stat().st_mode) & 0o200 for path in theirs)
    # The day folders stay writable: the next roll of that day adds its files.
    assert stat.S_IMODE((settings.library / "2026/12/01").stat().st_mode) & 0o200
    assert tree(settings.library) == contents
    assert result.warnings == ()


@pytest.mark.parametrize("answer", ["refuses", "ignores"])
def test_a_file_system_that_will_not_make_the_library_read_only_is_a_warning(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
) -> None:
    real = os.chmod

    def chmod(path: Any, mode: int, **kwargs: Any) -> None:
        if not Path(path).is_relative_to(settings.library):
            real(path, mode, **kwargs)
        elif answer == "refuses":
            raise PermissionError(errno.EPERM, "Operation not permitted", str(path))

    monkeypatch.setattr(os, "chmod", chmod)

    result = close_roll(catalogue, settings, ROLL)

    assert_closed(settings, catalogue, archived)
    (warning,) = result.warnings
    assert "could not be made read-only" in warning
    assert str(settings.library) in warning
    assert ROLL in warning


# --- previews ------------------------------------------------------------------------------


def test_close_drops_the_previews_of_the_files_not_kept_and_keeps_the_keepers(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    rows = records(catalogue, archived)
    reject, keeper = rows[REJECT_PATH], rows[FIRST_KEEPER]
    other = archived_roll(settings, catalogue, "2026-12-03_test_01")
    others_reject = records(catalogue, other)[REJECT_PATH]
    made: dict[tuple[str, str], list[Path]] = {}
    for roll, record in ((ROLL, reject), (ROLL, keeper), (other.name, others_reject)):
        for size in ProxySize:
            path = cache_path(settings, roll, record.sha256, size)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"a proxy")
            made.setdefault((roll, record.sha256), []).append(path)

    result = close_roll(catalogue, settings, ROLL)

    assert [path.exists() for path in made[ROLL, reject.sha256]] == [False, False]
    assert [path.exists() for path in made[ROLL, keeper.sha256]] == [True, True]
    assert [path.exists() for path in made[other.name, others_reject.sha256]] == [True, True]
    assert result.previews_removed == 2
    (closed,) = [e for e in catalogue.events() if e.action == ROLL_CLOSED]
    assert closed.detail["previews_removed"] == 2


def test_the_preview_folder_of_a_roll_with_nothing_kept_goes_with_its_last_preview(
    settings: Settings, catalogue: Catalogue
) -> None:
    built = nothing_kept_roll(settings, catalogue)
    record = records(catalogue, built)[REJECT_PATH]
    path = cache_path(settings, ROLL, record.sha256, ProxySize.THUMBNAIL)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"a proxy")

    result = close_roll(catalogue, settings, ROLL)

    assert not path.parent.exists()
    assert settings.previews.is_dir()
    assert result.previews_removed == 1


def test_close_drops_cached_files_in_subfolders_and_under_every_name_of_a_file_not_kept(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    rows = records(catalogue, archived)
    reject, keeper = rows[REJECT_PATH].sha256, rows[FIRST_KEEPER].sha256
    folder = settings.previews / "renders-v1" / ROLL

    def made(sha256: str) -> list[Path]:
        paths = [
            folder / f"{sha256}-9f8e7d.tif",
            folder / "9f8e7d" / f"{sha256}.tif",
            folder / sha256 / "9f8e7d.tif",
        ]
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"a render")
        return paths

    gone, kept = made(reject), made(keeper)

    result = close_roll(catalogue, settings, ROLL)

    assert [path.exists() for path in gone] == [False] * 3
    assert [path.exists() for path in kept] == [True] * 3
    assert result.previews_removed == 3


@pytest.mark.parametrize("where", ["lost+found", f"v1/{ROLL}/renders", f"v1/{ROLL}"])
def test_a_cache_folder_that_cannot_be_read_never_stops_the_close_and_is_named(
    settings: Settings, catalogue: Catalogue, archived: Uploaded, where: str
) -> None:
    record = records(catalogue, archived)[REJECT_PATH]
    path = cache_path(settings, ROLL, record.sha256, ProxySize.PREVIEW)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"a proxy")
    closed_off = settings.previews / where
    closed_off.mkdir(parents=True, exist_ok=True)
    closed_off.chmod(0)
    try:
        result = close_roll(catalogue, settings, ROLL)
    finally:
        closed_off.chmod(0o700)

    assert_closed(settings, catalogue, archived)
    (warning,) = result.warnings
    assert str(closed_off) in warning
    assert "Permission denied" in warning
    # What can be read is still cleaned up.
    assert result.previews_removed == (0 if closed_off == path.parent else 1)


def test_a_cached_file_that_cannot_be_removed_never_stops_the_close_and_is_named(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    record = records(catalogue, archived)[REJECT_PATH]
    path = cache_path(settings, ROLL, record.sha256, ProxySize.PREVIEW)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"a proxy")
    path.parent.chmod(0o500)
    try:
        result = close_roll(catalogue, settings, ROLL)
    finally:
        path.parent.chmod(0o700)

    assert_closed(settings, catalogue, archived)
    (warning,) = result.warnings
    assert str(path) in warning


# --- failures on the way -------------------------------------------------------------------


def test_a_removal_the_file_system_refuses_stops_the_close_and_says_what_is_intact(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(path: Path) -> None:
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    with monkeypatch.context() as patch:
        patch.setattr(close, "_remove_inbox_copy", refuse)
        with pytest.raises(CloseError) as caught:
            close_roll(catalogue, settings, ROLL)

    assert_nothing_lost(settings, archived)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert "Permission denied" in caught.value.message
    hint = caught.value.hint or ""
    assert str(settings.library) in hint
    assert "Every kept file" in hint
    assert f"image-roll close {ROLL}" in hint

    close_roll(catalogue, settings, ROLL)
    assert_closed(settings, catalogue, archived)


def test_an_inbox_and_a_set_aside_folder_on_two_file_systems_stop_the_close(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def rename(source: Any, target: Any) -> None:
        raise OSError(errno.EXDEV, "Cross-device link", str(source))

    with monkeypatch.context() as patch:
        patch.setattr(os, "rename", rename)
        with pytest.raises(CloseError) as caught:
            close_roll(catalogue, settings, ROLL)

    assert_nothing_lost(settings, archived)
    assert (settings.inbox / ROLL / REJECT_PATH).is_file()
    assert not os.path.lexists(settings.rejected / ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert "Cross-device link" in caught.value.message
    assert "one file system" in (caught.value.hint or "")


def test_a_clock_that_went_backwards_stops_before_the_catalogue_and_a_rerun_finishes(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(store, "_now", lambda: datetime(2020, 1, 1, tzinfo=UTC))
        with pytest.raises(ClockBehindError):
            close_roll(catalogue, settings, ROLL)

    assert_nothing_lost(settings, archived)
    assert (settings.rejected / ROLL).is_dir()
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert records(catalogue, archived)[REJECT_PATH].set_aside_at is None  # no retention yet

    close_roll(catalogue, settings, ROLL)
    assert_closed(settings, catalogue, archived)


def test_close_holds_the_archives_lock_while_it_works(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held: list[bool] = []
    original = close._verify_keepers

    def verify(*args: Any, **kwargs: Any) -> Any:
        descriptor = os.open(settings.archive_lock, os.O_RDWR)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            held.append(True)
        else:
            held.append(False)
        finally:
            os.close(descriptor)
        return original(*args, **kwargs)

    monkeypatch.setattr(close, "_verify_keepers", verify)

    close_roll(catalogue, settings, ROLL)

    assert held == [True]


# --- the corners ---------------------------------------------------------------------------


@pytest.mark.parametrize("inbox_copy", ["other bytes", "unreadable"])
def test_a_failed_check_says_when_the_inbox_copy_cannot_be_trusted_either(
    settings: Settings, catalogue: Catalogue, archived: Uploaded, inbox_copy: str
) -> None:
    if inbox_copy == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads a file whatever its mode")
    damage(settings.library / EXPECTED[FIRST_KEEPER], "flipped")
    copy = settings.inbox / ROLL / FIRST_KEEPER
    if inbox_copy == "unreadable":
        copy.chmod(0o000)
    else:
        copy.chmod(0o644)
        damage(copy, "flipped")
        copy.chmod(0o444)
    inbox_before = {path: entry[:2] for path, entry in snapshot_of_modes(settings.inbox).items()}

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    hint = caught.value.hint or ""
    assert str(copy) in hint
    assert "does not match the catalogue's checksum either" in hint
    assert "Immich holds the uploaded copy" in hint
    assert snapshot_of_modes(settings.inbox) == inbox_before
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    copy.chmod(0o444)


def snapshot_of_modes(root: Path) -> dict[str, tuple[int, int]]:
    """Every path under ``root`` with its mode and modification time, read without opening."""
    return {
        str(path.relative_to(root)): (path.lstat().st_mode, path.lstat().st_mtime_ns)
        for path in sorted([root, *root.rglob("*")])
    }


def test_a_file_not_kept_of_another_size_is_named_as_missing(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    reject = settings.inbox / ROLL / REJECT_PATH
    reject.chmod(0o644)
    reject.write_bytes(b"cut short")
    reject.chmod(0o444)

    result = close_roll(catalogue, settings, ROLL)

    assert result.rejects_missing == (REJECT_PATH,)
    # Not deleted: what was there went along, and is named as not the catalogue's file.
    assert (settings.rejected / ROLL / REJECT_PATH).read_bytes() == b"cut short"
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_folder_that_cannot_be_removed_stops_the_close_with_nothing_lost(
    settings: Settings,
    catalogue: Catalogue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = archived_roll(settings, catalogue, specs=ALL_KEPT)

    def refuse(self: Path) -> None:
        raise PermissionError(errno.EACCES, "Permission denied", str(self))

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rmdir", refuse)
        with pytest.raises(CloseError) as caught:
            close_roll(catalogue, settings, ROLL)

    assert "Permission denied" in caught.value.message
    assert final_files(settings) == expected_library(built)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED

    close_roll(catalogue, settings, ROLL)
    assert_closed(settings, catalogue, built)


def test_a_folder_that_appears_at_the_set_aside_name_during_the_close_is_not_replaced(
    settings: Settings,
    catalogue: Catalogue,
    archived: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``rename`` would replace an empty folder without a word. The close looks first."""
    real = close._remove_empty_folders

    def and_a_stranger_arrives(inbox: Path) -> None:
        real(inbox)
        (settings.rejected / ROLL).mkdir(parents=True)

    with monkeypatch.context() as patch:
        patch.setattr(close, "_remove_empty_folders", and_a_stranger_arrives)
        with pytest.raises(CloseError) as caught:
            close_roll(catalogue, settings, ROLL)

    assert "File exists" in caught.value.message
    assert list((settings.rejected / ROLL).iterdir()) == []
    assert_nothing_lost(settings, archived)
    assert (settings.inbox / ROLL / REJECT_PATH).is_file()
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED


def test_a_renamed_folder_that_lost_a_file_not_kept_is_still_the_rolls_own(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One of the roll's files not kept, whole, is enough to know the folder."""
    built = nothing_kept_roll(settings, catalogue)
    with monkeypatch.context() as patch:
        crash_at(patch, close, "_move_aside", after=True)
        with pytest.raises(Crash):
            close_roll(catalogue, settings, ROLL)
    first = min(built.contents)
    (settings.rejected / ROLL / first).unlink()

    result = close_roll(catalogue, settings, ROLL)

    assert result.status is CloseStatus.CLOSED
    assert result.rejects_missing == (first,)
    assert result.files_set_aside == 8
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_folder_whose_file_not_kept_has_another_size_is_not_the_rolls_own(
    settings: Settings, catalogue: Catalogue, archived: Uploaded
) -> None:
    lose_the_inbox_roll(settings)
    target = settings.rejected / ROLL / REJECT_PATH
    target.parent.mkdir(parents=True)
    target.write_bytes(b"short")

    with pytest.raises(CloseError) as caught:
        close_roll(catalogue, settings, ROLL)

    assert "none of the roll's files not kept" in caught.value.message
    assert target.read_bytes() == b"short"
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
