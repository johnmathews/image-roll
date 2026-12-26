"""Upload: one roll through a fake immich-go, judged by exit code and log (ADR-0006)."""

from __future__ import annotations

import hashlib
import json
import os
import socket
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.catalogue.db import busy_error
from image_roll.catalogue.models import (
    FileKind,
    RollState,
    ScannedFile,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import (
    ROLL_STATE_CHANGED,
    STAGE_CHANGED,
    Catalogue,
    UnknownRollError,
)
from image_roll.config import ENV_IMMICH_API_KEY, ENV_IMMICH_GO, ENV_IMMICH_SERVER, Settings
from image_roll.errors import ImageRollError
from image_roll.promote import promote as promote_module
from image_roll.promote.promote import promote_roll
from image_roll.upload import archive, close, immich_check, immich_go
from image_roll.upload.immich_go import (
    ACTOR,
    FAILED_MARKER,
    READY_MARKER,
    UPLOADED_MARKER,
    UPLOADING_MARKER,
    UploadError,
    UploadFailedError,
    UploadSkippedError,
    UploadStatus,
    build_command,
    fail_ready_rolls,
    scan_log,
    scan_outbox,
    upload_roll,
)
from tests.promote.rolls import (
    VIDEO,
    BuiltRoll,
    Crash,
    build_roll,
    snapshot,
    stages,
    tree,
)
from tests.support.decisions import keep_all_but
from tests.upload.conftest import API_KEY, SERVER, FakeImmichGo, promoted_roll

ROLL = "2026-12-01_test_01"


def markers(folder: Path) -> list[str]:
    return sorted(name for name in immich_go.MARKERS if (folder / name).exists())


def actions(catalogue: Catalogue, built: BuiltRoll, *, since: int = 0) -> list[str]:
    return [event.action for event in catalogue.events(roll_id=built.roll.id)[since:]]


def logs(settings: Settings) -> list[Path]:
    folder = settings.outbox / ".logs"
    return sorted(folder.iterdir()) if folder.is_dir() else []


@dataclass(frozen=True, slots=True)
class Left:
    """What an upload left behind at the moment the archive of its roll began."""

    #: The marker files in ``30_done/<roll>/``.
    markers: list[str]
    #: Every file in ``30_done/<roll>/`` with its bytes.
    done: dict[str, bytes]
    #: Each file's stage by its path inside the roll.
    stages: dict[str, Stage]


@pytest.fixture
def left(monkeypatch: pytest.MonkeyPatch) -> list[Left]:
    """One entry per archive that started: what the upload itself did, before any file moved on.

    The archive empties ``30_done/<roll>/`` and removes it, so a test about the upload
    looks here for the folder as the upload left it.
    """
    seen: list[Left] = []
    real = archive.archive_roll

    def spy(catalogue: Catalogue, settings: Settings, roll_name: str) -> archive.ArchiveResult:
        roll = catalogue.get_roll(roll_name)
        seen.append(
            Left(
                markers=markers(settings.done / roll_name),
                done=tree(settings.done / roll_name),
                stages={
                    str(record.rel_path): record.stage
                    for record in catalogue.list_files(roll_id=roll.id)
                },
            )
        )
        return real(catalogue, settings, roll_name)

    monkeypatch.setattr(immich_go, "archive_roll", spy)
    return seen


type Snapshot = dict[str, tuple[int, int, bytes | None]]


@pytest.fixture
def before_close(monkeypatch: pytest.MonkeyPatch) -> list[Snapshot]:
    """One entry per close that started: the whole inbox as upload and archive left it.

    The close is the only step that changes an inbox roll (ADR-0010). A test that proves
    the steps before it leave the inbox alone compares with this.
    """
    seen: list[Snapshot] = []
    real = close.close_roll

    def spy(catalogue: Catalogue, settings: Settings, roll_name: str) -> close.CloseResult:
        seen.append(snapshot(settings.inbox))
        return real(catalogue, settings, roll_name)

    monkeypatch.setattr(immich_go, "close_roll", spy)
    return seen


def assert_closed_on_disk(settings: Settings, built: BuiltRoll) -> None:
    """The inbox roll is gone and ``_rejected/<roll>`` holds exactly the files not kept."""
    assert not os.path.lexists(settings.inbox / built.name)
    rejected = built.paths_of(VIDEO)
    assert tree(settings.rejected / built.name) == {path: built.contents[path] for path in rejected}


def uploaded_and_not_archived(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Upload ``ROLL`` and die before its archive: roll ``uploaded``, folder whole in 30_done."""

    def dying(catalogue: Catalogue, settings: Settings, roll_name: str) -> archive.ArchiveResult:
        raise Crash("before the archive")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "archive_roll", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert (settings.done / ROLL).is_dir()


#: What the real immich-go 0.32.0 logged against Immich 3.4.2 on 2026-12-13 for a text file of
#: the roll, as the fake writes it: it skipped the file and exited 0.
SKIPPED = ("WARN", "discovered unknown file", f"{ROLL}:MISC/notes.bin", "useless file")
#: What the catalogue keeps of that entry, and how the summary names the file.
SKIP_REASON = "discovered unknown file: useless file"
NAMED = f"MISC/notes.bin ({SKIP_REASON})"


def not_in_immich(catalogue: Catalogue, built: BuiltRoll) -> dict[str, str]:
    """The roll's files the catalogue records as not in Immich, with what the log said."""
    return {
        str(record.rel_path): record.not_in_immich
        for record in catalogue.list_files(roll_id=built.roll.id)
        if record.not_in_immich is not None
    }


def upload_succeeded(catalogue: Catalogue) -> dict[str, Any]:
    (detail,) = [dict(e.detail) for e in catalogue.events() if e.action == "upload_succeeded"]
    return detail


def everything_shown(capsys: pytest.CaptureFixture[str], catalogue: Catalogue, *more: str) -> str:
    """Every text a person or a later reader could see: output, events and ``more``."""
    captured = capsys.readouterr()
    events = json.dumps(
        [[event.action, event.old, event.new, dict(event.detail)] for event in catalogue.events()]
    )
    return "\n".join([captured.out, captured.err, events, *more])


# --- a successful upload -------------------------------------------------------------------


def test_a_clean_upload_moves_the_roll_to_done_and_its_files_to_uploaded(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    left: list[Left],
    before_close: list[Snapshot],
) -> None:
    promoted = {path for path, stage in stages(catalogue, ready).items() if stage is Stage.PROMOTED}
    inbox_before = snapshot(settings.inbox)

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert ROLL in result.message
    assert not (settings.outbox / ROLL).exists()
    # What the upload left in 30_done, before the archive moved it on (§13).
    (upload,) = left
    assert upload.done == {path: ready.contents[path] for path in promoted}  # and no marker
    assert upload.markers == []
    assert {path for path, stage in upload.stages.items() if stage is Stage.UPLOADED} == promoted
    assert {upload.stages[path] for path in ready.paths_of(VIDEO)} == {Stage.REJECTED}
    now = stages(catalogue, ready)
    assert {path for path, stage in now.items() if stage is Stage.ARCHIVED} == promoted
    assert {now[path] for path in ready.paths_of(VIDEO)} == {Stage.SET_ASIDE}
    assert str(settings.library) in result.message
    assert not (settings.done / ROLL).exists()
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    # The upload and the archive left the inbox as it was. Only the close changed it.
    assert before_close == [inbox_before]
    assert_closed_on_disk(settings, ready)
    assert len(fake.calls) == 1


def test_the_immich_go_command_line_carries_the_flags_and_the_key_stays_off_it(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    upload_roll(catalogue, settings, ROLL)

    call = fake.calls[0]
    (log,) = logs(settings)
    assert call["argv"] == [
        "upload",
        "from-folder",
        f"--server={SERVER}",
        "--no-ui",
        "--pause-immich-jobs=false",
        "--manage-raw-jpeg=StackCoverJPG",
        f"--tag=image-roll/{ROLL}",
        f"--log-file={log}",
        "--log-type=JSON",
        str(settings.outbox / ROLL),
    ]
    # The key reaches immich-go through the variable v0.32.0 reads for --api-key,
    # so it is not on a command line that `ps` shows to every user.
    assert call["env"]["IMMICH_GO_UPLOAD_API_KEY"] == API_KEY
    assert API_KEY not in " ".join(call["argv"])
    assert call["stdin_is_a_terminal"] is False


def test_build_command_is_the_documented_command_line(settings: Settings, tmp_path: Path) -> None:
    command = build_command(settings, tmp_path / "roll", tmp_path / "a.log", dry_run=True)

    assert command == [
        settings.immich_go,
        "upload",
        "from-folder",
        f"--server={SERVER}",
        "--no-ui",
        "--pause-immich-jobs=false",
        "--manage-raw-jpeg=StackCoverJPG",
        "--tag=image-roll/roll",
        f"--log-file={tmp_path / 'a.log'}",
        "--log-type=JSON",
        "--dry-run",
        str(tmp_path / "roll"),
    ]


def test_every_upload_is_tagged_with_its_roll(settings: Settings, tmp_path: Path) -> None:
    """ADR-0018: one tag per roll, so a roll can be found, or cleared, in Immich."""
    command = build_command(settings, settings.outbox / ROLL, tmp_path / "a.log")

    assert f"--tag=image-roll/{ROLL}" in command
    assert "--dry-run" not in command


def test_ready_is_gone_before_immich_go_starts(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """The fake exits 97 when it sees ``READY``; here it must not, and it records what it saw."""
    assert markers(settings.outbox / ROLL) == [READY_MARKER]

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert fake.calls[0]["markers"] == [UPLOADING_MARKER]


def test_the_log_sits_outside_the_roll_folder(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    left: list[Left],
) -> None:
    result = upload_roll(catalogue, settings, ROLL)

    (log,) = logs(settings)
    assert result.log_path == log
    assert log.parent == settings.outbox / ".logs"
    assert log.name.startswith(f"{ROLL}_")
    assert log.suffix == ".log"
    assert not any(name.endswith(".log") for name in fake.calls[0]["files"])
    assert left[0].done  # the folder as the upload left it
    assert not any(path.endswith(".log") for path in left[0].done)
    assert not any(path.endswith(".log") for path in tree(settings.library))


def test_every_stage_change_of_an_upload_is_in_the_event_log(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    before = len(catalogue.events())
    promoted = [r for r in catalogue.list_files(roll_id=ready.roll.id) if r.stage is Stage.PROMOTED]

    upload_roll(catalogue, settings, ROLL)

    every = catalogue.events()[before:]
    assert ACTOR == "upload"
    assert {event.actor for event in every} == {ACTOR, archive.ACTOR, close.ACTOR}
    # The upload's own events come first and are complete before the archive's begin.
    events = [event for event in every if event.actor == ACTOR]
    assert every[: len(events)] == events
    changes = {e.file_id: (e.old, e.new) for e in events if e.action == STAGE_CHANGED}
    assert changes == {record.id: ("promoted", "uploaded") for record in promoted}
    assert len([e for e in events if e.action == STAGE_CHANGED]) == len(promoted)
    states = [(e.old, e.new) for e in events if e.action == ROLL_STATE_CHANGED]
    assert states == [("approved", "uploaded")]
    (log,) = logs(settings)
    started = [e.detail for e in events if e.action == "upload_started"]
    assert started == [{"log": str(log), "retry": False}]
    succeeded = [e.detail for e in events if e.action == "upload_succeeded"]
    assert succeeded == [
        {
            "log": str(log),
            "warnings": 1,
            "files_not_accepted": 0,
            "files": len(promoted),
            "done": str(settings.done / ROLL),
            "left_out_not_in_roll": [],
            "files_checked": len(promoted) - 1,  # every kept file but the one sidecar
            "not_found_by_checksum": 0,
            "not_in_immich": [],
        }
    ]


def test_the_warning_about_the_marker_file_is_not_a_file_immich_go_did_not_accept(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """The fake logs one WARN for the marker file it finds, as immich-go 0.32.0 did."""
    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert result.warnings == 1
    assert result.files_not_accepted == 0
    assert result.not_in_immich == ()
    assert not_in_immich(catalogue, ready) == {}
    assert "not in Immich" not in result.message
    assert "immich-go logged" not in result.message
    assert str(result.log_path) not in result.message


def test_files_immich_go_did_not_accept_are_in_the_message_and_the_event(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    left: list[Left],
) -> None:
    """The upload still succeeds and the files still go to ``uploaded``: the gap is shown."""
    fake.behave(
        file_events=[
            ("WARN", "discovered unsupported file", f"{ROLL}:MISC/notes.bin"),
            ("WARN", "discarded filtered", "DCIM/100TEST/IMG_0002.DNG"),
            ("WARN", "discarded filtered", "DCIM/100TEST/IMG_0002.DNG"),  # logged twice
            ("INFO", "server has duplicate", "DCIM/100TEST/IMG_0003.HEIC"),
            ("INFO", "discovered sidecar", "DCIM/100TEST/IMG_0001.RAF.xmp"),
        ]
    )
    promoted = [r for r in catalogue.list_files(roll_id=ready.roll.id) if r.stage is Stage.PROMOTED]

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert result.files_not_accepted == 2
    assert result.warnings == 4  # every WARN entry, the marker's included
    assert "2 files are not in Immich" in result.message
    assert result.not_in_immich == ("DCIM/100TEST/IMG_0002.DNG", "MISC/notes.bin")
    assert not_in_immich(catalogue, ready) == {
        "DCIM/100TEST/IMG_0002.DNG": "discarded filtered",
        "MISC/notes.bin": "discovered unsupported file",
    }
    assert str(result.log_path) in result.message
    (detail,) = [e.detail for e in catalogue.events() if e.action == "upload_succeeded"]
    assert detail["files_not_accepted"] == 2
    assert detail["log"] == str(result.log_path)
    assert detail["warnings"] == 4
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert {left[0].stages[str(record.rel_path)] for record in promoted} == {Stage.UPLOADED}
    # The archive keeps the files Immich may lack: the library holds every kept file.
    now = stages(catalogue, ready)
    assert {now[str(record.rel_path)] for record in promoted} == {Stage.ARCHIVED}
    assert (settings.library / DAY / "notes.bin").read_bytes() == ready.contents["MISC/notes.bin"]
    assert (settings.library / DAY / "IMG_0002.DNG").is_file()


def test_one_file_not_accepted_and_another_warning_are_both_named(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(
        file_events=[
            ("WARN", "discovered banned file", "DCIM/100TEST/.DS_Store"),
            ("WARN", "missing metadata", "DCIM/100TEST/IMG_0003.HEIC"),
        ]
    )

    result = upload_roll(catalogue, settings, ROLL)

    assert result.files_not_accepted == 1
    # The roll has no .DS_Store: the name is said, and nothing is recorded for it.
    assert "names 1 file left out that is not a file of this roll: DCIM/100TEST/.DS_Store" in (
        result.message
    )
    assert not_in_immich(catalogue, ready) == {}
    assert "1 other warning" in result.message
    assert result.message.count(str(result.log_path)) == 1


def test_a_dry_run_reports_the_files_immich_go_would_not_accept(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(file_events=[SKIPPED])

    result = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert result.status is UploadStatus.DRY_RUN_PASSED
    assert result.files_not_accepted == 1
    assert result.not_in_immich == ("MISC/notes.bin",)
    assert (
        f"1 file would not be in Immich: immich-go would leave it out of the upload: {NAMED}."
        in (result.message)
    )
    assert str(result.log_path) in result.message
    assert not_in_immich(catalogue, ready) == {}  # a dry run records nothing


# --- files not in Immich (ADR-0014) ---------------------------------------------------------


def test_a_file_immich_go_skips_is_recorded_as_not_in_immich_and_the_roll_closes_as_before(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    left: list[Left],
    before_close: list[Snapshot],
) -> None:
    """W18's real run: immich-go skipped a file and exited 0, and the catalogue said nothing."""
    fake.behave(file_events=[SKIPPED])
    promoted = {path for path, stage in stages(catalogue, ready).items() if stage is Stage.PROMOTED}
    notes = next(r for r in catalogue.list_files(roll_id=ready.roll.id) if r.kind.value == "other")
    inbox_before = snapshot(settings.inbox)

    result = upload_roll(catalogue, settings, ROLL)

    # That one file is not in Immich. Every other file is.
    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": SKIP_REASON}
    assert result.not_in_immich == ("MISC/notes.bin",)
    # Recorded with the upload: the event lists it, and the roll's move follows it.
    events = catalogue.events(roll_id=ready.roll.id)
    (at,) = [index for index, event in enumerate(events) if event.action == "upload_succeeded"]
    assert events[at].detail["not_in_immich"] == [
        {"file_id": notes.id, "path": "MISC/notes.bin", "reason": SKIP_REASON}
    ]
    assert (events[at + 1].action, events[at + 1].old, events[at + 1].new) == (
        ROLL_STATE_CHANGED,
        "approved",
        "uploaded",
    )
    # The roll goes on as before: uploaded, archived, closed.
    assert result.status is UploadStatus.UPLOADED
    (upload,) = left
    assert {upload.stages[path] for path in promoted} == {Stage.UPLOADED}
    now = stages(catalogue, ready)
    assert {now[path] for path in promoted} == {Stage.ARCHIVED}
    assert (settings.library / DAY / "notes.bin").read_bytes() == ready.contents["MISC/notes.bin"]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert before_close == [inbox_before]
    assert_closed_on_disk(settings, ready)
    assert len(fake.calls) == 1


@pytest.mark.parametrize("level", ["INFO", "WARN"])
def test_a_file_immich_go_reports_as_a_duplicate_of_an_immich_asset_is_recorded_as_in_immich(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo, level: str
) -> None:
    """Immich holds that content already, whatever level the entry has."""
    fake.behave(
        file_events=[
            (level, "server has duplicate", f"{ROLL}:DCIM/100TEST/IMG_0003.HEIC"),
            (level, "discarded server better", f"{ROLL}:DCIM/100TEST/IMG_0002.DNG"),
        ]
    )

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert not_in_immich(catalogue, ready) == {}
    assert result.not_in_immich == ()
    assert result.files_not_accepted == 0
    assert "not in Immich" not in result.message
    assert upload_succeeded(catalogue)["not_in_immich"] == []
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_the_markers_immich_go_logs_are_never_files_of_the_roll(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """The fake logs UPLOADING as the real run did. READY and UPLOADED, logged too, are the same."""
    fake.behave(
        file_events=[
            ("WARN", "discovered unknown file", f"{ROLL}:{READY_MARKER}", "useless file"),
            ("WARN", "discovered unknown file", f"{ROLL}:{UPLOADED_MARKER}", "useless file"),
            SKIPPED,
        ]
    )

    result = upload_roll(catalogue, settings, ROLL)

    assert fake.calls[0]["markers"] == [UPLOADING_MARKER]
    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": SKIP_REASON}
    assert upload_succeeded(catalogue)["left_out_not_in_roll"] == []
    assert "not a file of this roll" not in result.message


def test_the_summary_names_the_file_not_in_immich_and_says_what_to_do(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(file_events=[SKIPPED])

    result = upload_roll(catalogue, settings, ROLL)

    assert (
        "1 file is not in Immich: immich-go left it out of the upload, and the catalogue records "
        f"it as not in Immich: {NAMED}. It is in the library with the roll's other kept files. "
        "If it belongs in Immich, upload it from there by hand."
    ) in result.message
    assert f"Its log has the details: {result.log_path}" in result.message


@pytest.mark.parametrize(
    "logged",
    [
        "{roll}:MISC/notes.bin",
        "MISC/notes.bin",
        "{outbox}/{roll}/MISC/notes.bin",
        "{outbox}/{roll}:MISC/notes.bin",
    ],
)
def test_the_file_is_found_however_the_log_names_it(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo, logged: str
) -> None:
    name = logged.format(roll=ROLL, outbox=settings.outbox)
    fake.behave(file_events=[("WARN", "discarded banned", name)])

    upload_roll(catalogue, settings, ROLL)

    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": "discarded banned"}


@pytest.mark.parametrize(
    "stray",
    [
        f"{ROLL}:DCIM/100TEST/Thumbs.db",
        # A bare name is no path in the roll: it is not guessed at.
        "notes.bin",
        # A file of the roll that was not kept, so not in the upload.
        f"{ROLL}:DCIM/100TEST/MOV_0005.MP4",
    ],
)
def test_a_name_the_log_gives_that_is_no_file_of_the_roll_is_said_and_recorded_nowhere(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo, stray: str
) -> None:
    fake.behave(file_events=[("WARN", "discovered banned file", stray)])

    result = upload_roll(catalogue, settings, ROLL)

    assert not_in_immich(catalogue, ready) == {}
    assert result.not_in_immich == ()
    assert (
        f"immich-go's log names 1 file left out that is not a file of this roll: {stray}. "
        "Nothing is recorded for it: compare the log with the roll."
    ) in result.message
    detail = upload_succeeded(catalogue)
    assert (detail["files_not_accepted"], detail["left_out_not_in_roll"]) == (1, [stray])
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def a_roll_of_notes(settings: Settings, catalogue: Catalogue, name: str, count: int) -> BuiltRoll:
    """A roll of ``count`` text files, every one marked keep, promoted and ``READY``."""
    folder = settings.inbox / name
    contents: dict[str, bytes] = {}
    drafts: list[ShotDraft] = []
    for number in range(count):
        path = f"MISC/note_{number:02d}.txt"
        content = f"{name}:{path}".encode()
        contents[path] = content
        (folder / "MISC").mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(content)
        scanned = ScannedFile(
            rel_path=PurePosixPath(path),
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            kind=FileKind.OTHER,
            format="txt",
        )
        drafts.append(ShotDraft(key=path[:-4], shape=ShotShape.OTHER, files=(scanned,)))
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    keep_all_but(catalogue, roll.id)
    promote_roll(catalogue, settings, name)
    shots = {shot.key: shot for shot in catalogue.list_shots(roll.id)}
    return BuiltRoll(roll=roll, shots=shots, contents=contents)


def test_the_summary_names_the_first_ten_files_and_counts_the_rest(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    name = "2026-12-02_notes_01"
    built = a_roll_of_notes(settings, catalogue, name, 12)
    fake.behave(
        roll=name,
        file_events=[
            (
                "WARN",
                "discovered unknown file",
                f"{name}:MISC/note_{number:02d}.txt",
                "useless file",
            )
            for number in range(12)
        ],
    )

    result = upload_roll(catalogue, settings, name)

    assert len(not_in_immich(catalogue, built)) == 12
    assert len(result.not_in_immich) == 12
    named = ", ".join(f"MISC/note_{number:02d}.txt ({SKIP_REASON})" for number in range(10))
    assert (
        "12 files are not in Immich: immich-go left them out of the upload, and the catalogue "
        f"records them as not in Immich: {named} and 2 more. They are in the library with the "
        "roll's other kept files. If one belongs in Immich, upload it from there by hand."
    ) in result.message
    assert "note_10" not in result.message
    assert len(upload_succeeded(catalogue)["not_in_immich"]) == 12


def test_a_run_that_finishes_the_record_takes_the_files_left_out_from_uploaded(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The list a clean run wrote beside its proof, not the log, which is gone by then."""
    fake.behave(file_events=[SKIPPED])

    def dying(folder: Path, done: Path) -> None:
        raise Crash("before the move to done")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "_move_to_done", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert not_in_immich(catalogue, ready) == {}
    (log,) = logs(settings)
    log.unlink()

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 1
    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": SKIP_REASON}
    assert result.not_in_immich == ("MISC/notes.bin",)
    assert NAMED in result.message
    assert upload_succeeded(catalogue)["files_not_accepted"] == 1
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_crash_inside_the_record_marks_nothing_and_the_next_run_records_it(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The marks are written in the transaction that moves the roll to ``uploaded``."""
    fake.behave(file_events=[SKIPPED])

    def dying(*args: object, **kwargs: object) -> None:
        raise Crash("inside the record")

    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "_set_roll_state", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert not_in_immich(catalogue, ready) == {}
    assert not [e for e in catalogue.events() if e.action == "upload_succeeded"]
    assert markers(settings.done / ROLL) == [UPLOADED_MARKER]

    upload_roll(catalogue, settings, ROLL)

    assert len(fake.calls) == 1
    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": SKIP_REASON}
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def uploaded_without_a_list(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """A clean upload that stopped before the move, its ``UPLOADED`` as a release before
    ADR-0014 wrote it: no list of the files left out. Returns the log."""

    def dying(folder: Path, done: Path) -> None:
        raise Crash("before the move to done")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "_move_to_done", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    marker = settings.outbox / ROLL / UPLOADED_MARKER
    lines = marker.read_text().splitlines()
    marker.write_text(
        "".join(
            f"{line}\n" for line in lines if not line.startswith(("Files ", "Left ", "Not in "))
        )
    )
    assert "left out" not in marker.read_text()
    (log,) = logs(settings)
    return log


def test_an_uploaded_marker_with_no_list_is_finished_from_the_log_it_names(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake.behave(file_events=[SKIPPED])
    uploaded_without_a_list(settings, catalogue, monkeypatch)

    result = upload_roll(catalogue, settings, ROLL)

    assert len(fake.calls) == 1
    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": SKIP_REASON}
    assert NAMED in result.message


def test_an_uploaded_marker_with_no_list_and_no_log_says_the_files_left_out_are_not_known(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake.behave(file_events=[SKIPPED])
    uploaded_without_a_list(settings, catalogue, monkeypatch).unlink()

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert not_in_immich(catalogue, ready) == {}
    assert "Which files immich-go left out of the upload is not known" in result.message
    assert "Every kept file but the sidecars was checked in Immich by checksum" in result.message
    assert upload_succeeded(catalogue)["files_not_accepted"] is None
    assert result.files_not_accepted is None  # not known, which is not the same as none
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


# --- the check in Immich by checksum (ADR-0019) ---------------------------------------------

HEIC = "DCIM/100TEST/IMG_0003.HEIC"
DNG = "DCIM/100TEST/IMG_0002.DNG"


def asked(catalogue: Catalogue, built: BuiltRoll, fake: FakeImmichGo) -> list[str]:
    """The roll's files the fake Immich was asked about, by their path in the roll."""
    paths = {str(r.id): str(r.rel_path) for r in catalogue.list_files(roll_id=built.roll.id)}
    return [paths[asset["id"]] for call in fake.immich_calls for asset in call["body"]["assets"]]


def test_a_file_immich_lacks_after_a_clean_upload_is_recorded_as_not_found_by_checksum(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """Acceptance 1 of #34: a clean log, and still not in Immich."""
    fake.behave(not_uploaded=[HEIC])

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert not_in_immich(catalogue, ready) == {HEIC: "not found in Immich by checksum"}
    assert result.not_in_immich == (HEIC,)
    assert (
        "1 file is not in Immich by its checksum, checked after the upload, and the catalogue "
        f"records it as not in Immich: {HEIC} (not found in Immich by checksum). It is in the "
        "library with the roll's other kept files. If it belongs in Immich, upload it from "
        "there by hand."
    ) in result.message
    detail = upload_succeeded(catalogue)
    assert detail["not_found_by_checksum"] == 1
    assert detail["files_checked"] == len(asked(catalogue, ready, fake))
    assert [each["path"] for each in detail["not_in_immich"]] == [HEIC]
    # A kept file like the others: archived, and the roll closes.
    assert (settings.library / DAY / "IMG_0003.HEIC").read_bytes() == ready.contents[HEIC]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_file_immich_holds_only_in_its_trash_is_recorded_as_in_immichs_trash(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """Acceptance 2 of #34: immich-go counts a trashed asset as held (ADR-0018)."""
    fake.behave(trashed=[HEIC])

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert not_in_immich(catalogue, ready) == {HEIC: "in Immich's trash"}
    assert f"{HEIC} (in Immich's trash)" in result.message
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_warning_outside_the_known_messages_no_longer_counts_its_file_as_in_immich(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """Acceptance 4 of #34: a new immich-go skips a file under a message the list lacks."""
    message = "discovered a file this release skips"
    assert message not in immich_go.NOT_ACCEPTED_MESSAGES
    fake.behave(
        file_events=[("WARN", message, f"{ROLL}:{DNG}", "new in this release")],
        not_uploaded=[DNG],
    )

    result = upload_roll(catalogue, settings, ROLL)

    assert result.files_not_accepted == 0  # the log's list does not know the message
    assert "immich-go also logged 1 other warning" in result.message
    assert not_in_immich(catalogue, ready) == {DNG: "not found in Immich by checksum"}
    assert result.not_in_immich == (DNG,)


def test_a_file_immich_go_calls_a_duplicate_is_in_immich_only_when_the_checksums_match(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """immich-go kept the server's copy, which is not these bytes."""
    fake.behave(
        file_events=[("INFO", "discarded server better", f"{ROLL}:{DNG}")], not_uploaded=[DNG]
    )

    upload_roll(catalogue, settings, ROLL)

    assert not_in_immich(catalogue, ready) == {DNG: "not found in Immich by checksum"}


def test_the_check_asks_about_each_kept_file_sent_but_sidecars_and_files_left_out(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(file_events=[SKIPPED])
    records = catalogue.list_files(roll_id=ready.roll.id)
    kept = [r for r in records if r.stage is Stage.PROMOTED]

    upload_roll(catalogue, settings, ROLL)

    expected = [
        str(r.rel_path)
        for r in kept
        if r.kind is not FileKind.SIDECAR and str(r.rel_path) != "MISC/notes.bin"
    ]
    assert sorted(asked(catalogue, ready, fake)) == sorted(expected)
    assert any(r.kind is FileKind.SIDECAR for r in kept)  # the roll has one, not asked about
    (call,) = fake.immich_calls
    assert call["key"] == API_KEY
    by_id = {str(r.id): r for r in records}
    for asset in call["body"]["assets"]:
        content = ready.contents[str(by_id[asset["id"]].rel_path)]
        assert asset["checksum"] == hashlib.sha1(content).hexdigest()
    assert not_in_immich(catalogue, ready) == {"MISC/notes.bin": SKIP_REASON}


def test_a_dry_run_makes_no_check(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert fake.immich_calls == []


@pytest.mark.parametrize("answer", ["500", "silent", "unreachable"])
def test_a_check_that_cannot_run_fails_the_upload_records_nothing_and_says_a_retry_is_safe(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
) -> None:
    """Acceptance 3 of #34."""
    monkeypatch.setattr(immich_check, "TIMEOUT", 0.3)
    down = settings
    if answer == "unreachable":
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        down = replace(settings, immich_server=f"http://127.0.0.1:{port}")
    else:
        fake.immich_answers(answer)

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, down, ROLL)

    error = caught.value
    failed = assert_failed(settings, catalogue, ready, error)
    said = {
        "500": "answered HTTP 500",
        "silent": "did not answer within 0.3 seconds",
        "unreachable": "could not be reached",
    }[answer]
    for text in (error.message, failed):
        assert "the check that Immich holds the uploaded files failed" in text
        assert said in text
        assert "Nothing is recorded as uploaded, and a retry is safe" in text
        assert API_KEY not in text
    assert error.exit_code == 0
    assert not [e for e in catalogue.events() if e.action == "upload_succeeded"]
    assert actions(catalogue, ready)[-1] == "upload_failed"
    assert not_in_immich(catalogue, ready) == {}

    # Once Immich answers, the retry uploads the roll and checks again.
    fake.immich_answers("holdings")
    result = upload_roll(catalogue, settings, ROLL, retry=True)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 2
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_run_that_finishes_the_record_takes_the_checks_findings_from_uploaded(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check ran before the proof was written: a later run does not ask again."""
    fake.behave(not_uploaded=[HEIC])

    def dying(folder: Path, done: Path) -> None:
        raise Crash("before the move to done")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "_move_to_done", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    asked_before = len(fake.immich_calls)
    fake.immich_answers("500")  # a later run would fail if it asked

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.immich_calls) == asked_before
    assert not_in_immich(catalogue, ready) == {HEIC: "not found in Immich by checksum"}
    assert upload_succeeded(catalogue)["not_found_by_checksum"] == 1


def test_an_uploaded_marker_from_before_the_check_is_checked_before_the_record(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The copies in 30_done are checked. A check that cannot run records nothing."""
    fake.behave(not_uploaded=[HEIC])
    uploaded_without_a_list(settings, catalogue, monkeypatch)
    fake.immich_answers("500")
    asked_before = len(fake.immich_calls)

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    error = caught.value
    assert "the check that Immich holds its files failed" in error.message
    assert "answered HTTP 500" in error.message
    assert "Nothing was recorded" in error.message
    assert error.hint is not None
    assert f"image-roll upload {ROLL}" in error.hint
    assert "immich-go does not run again" in error.hint
    assert markers(settings.done / ROLL) == [UPLOADED_MARKER]
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert not [e for e in catalogue.events() if e.action == "upload_succeeded"]

    fake.immich_answers("holdings")
    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 1  # immich-go never ran again
    assert len(fake.immich_calls) > asked_before + 1
    assert not_in_immich(catalogue, ready) == {HEIC: "not found in Immich by checksum"}
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


# --- a failed upload -----------------------------------------------------------------------


def assert_failed(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    error: UploadFailedError,
    *,
    beside: tuple[str, ...] = (),
) -> str:
    """The roll is where a failed upload leaves it. Returns the text of ``FAILED``.

    ``beside`` names the markers expected next to ``FAILED``.
    """
    folder = settings.outbox / built.name
    assert markers(folder) == sorted([FAILED_MARKER, *beside])
    assert not (settings.done / built.name).exists()
    now = stages(catalogue, built)
    assert Stage.UPLOADED not in now.values()
    assert {now[path] for path in built.paths_of(VIDEO)} == {Stage.REJECTED}
    assert Stage.PROMOTED in now.values()
    assert catalogue.get_roll(built.name).state is RollState.APPROVED
    assert error.hint is not None
    assert f"image-roll upload {built.name} --retry" in error.hint
    return (folder / FAILED_MARKER).read_text()


def test_a_non_zero_exit_leaves_the_roll_in_the_outbox_marked_failed(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=3, stderr="first line\ncan't reach the server: connection refused\n")
    files_before = tree(settings.outbox / ROLL)
    del files_before[READY_MARKER]

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    error = caught.value
    failed = assert_failed(settings, catalogue, ready, error)
    (log,) = logs(settings)
    assert error.exit_code == 3
    assert "exited with code 3" in error.message
    assert "can't reach the server: connection refused" in error.message  # immich-go's stderr
    assert error.stderr == "first line\ncan't reach the server: connection refused\n"
    assert error.log_path == log
    assert "exited with code 3" in failed
    assert "exit code: 3" in failed
    assert "can't reach the server: connection refused" in failed
    assert str(log) in failed
    remaining = tree(settings.outbox / ROLL)
    del remaining[FAILED_MARKER]
    assert remaining == files_before
    detail = [e.detail for e in catalogue.events() if e.action == "upload_failed"]
    assert detail == [{"reason": error.reason, "exit_code": 3, "log": str(log)}]


def test_exit_0_with_an_error_entry_in_the_log_is_a_failure(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=0, log="error", log_error="stack creation failed: 500")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    failed = assert_failed(settings, catalogue, ready, caught.value)
    assert caught.value.exit_code == 0
    assert "exited 0" in caught.value.message
    assert "1 error" in caught.value.message
    assert "Can't create stack" in caught.value.message
    assert "stack creation failed: 500" in caught.value.message
    assert "Can't create stack" in failed
    assert "exit code: 0" in failed


@pytest.mark.parametrize(
    ("log", "why"),
    [
        ("severe", "error"),
        ("missing", "no log"),
        ("empty", "empty"),
        ("text", "not a JSON"),
        ("truncated", "not a JSON"),
    ],
)
def test_exit_0_with_a_log_that_cannot_prove_success_is_a_failure(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    log: str,
    why: str,
) -> None:
    fake.behave(exit_code=0, log=log)

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert_failed(settings, catalogue, ready, caught.value)
    assert why in caught.value.message


def test_a_non_zero_exit_fails_even_with_a_clean_log(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=1, log="clean")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert_failed(settings, catalogue, ready, caught.value)
    assert "no output on stderr" in caught.value.message


def test_an_immich_go_killed_by_a_signal_is_a_failure_that_names_the_signal(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=-9, stderr="about to be killed\n")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert_failed(settings, catalogue, ready, caught.value)
    assert "stopped by signal 9" in caught.value.message
    assert "about to be killed" in caught.value.message
    assert caught.value.exit_code == -9


def test_more_error_entries_than_are_quoted_are_still_counted(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(immich_go, "ERRORS_QUOTED", 0)
    fake.behave(log="error")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert "1 error entry" in caught.value.message
    assert "(and 1 more)" in caught.value.message


def test_the_api_key_appears_in_nothing_a_person_can_read(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """immich-go itself repeats the key on stderr and in an error entry. Upload hides it."""
    fake.behave(
        exit_code=2,
        stderr="401 Unauthorized for key {key}\n",
        log="error",
        log_error="rejected api key {key}",
    )

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert fake.calls[0]["env"]["IMMICH_GO_UPLOAD_API_KEY"] == API_KEY  # it did receive the key
    error = caught.value
    failed = (settings.outbox / ROLL / FAILED_MARKER).read_text()
    shown = everything_shown(
        capsys,
        catalogue,
        str(error),
        repr(error),
        error.stderr,
        error.reason,
        failed,
        repr(settings),
    )
    assert API_KEY not in shown
    assert "401 Unauthorized for key ***" in error.message
    assert "401 Unauthorized for key ***" in failed

    fake.behave(exit_code=0, log="error", log_error="rejected api key {key}")
    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL, retry=True)

    failed = (settings.outbox / ROLL / FAILED_MARKER).read_text()
    shown = everything_shown(capsys, catalogue, str(caught.value), caught.value.reason, failed)
    assert API_KEY not in shown
    assert "rejected api key ***" in caught.value.message


def test_a_successful_upload_shows_no_key_either(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake.behave(stderr="warning: key {key} expires soon\n")

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert fake.calls[0]["env"]["IMMICH_GO_UPLOAD_API_KEY"] == API_KEY
    shown = everything_shown(capsys, catalogue, result.message, repr(result))
    assert "upload_succeeded" in shown
    assert API_KEY not in shown


@pytest.mark.parametrize("before_the_cut", [1, 9, len(API_KEY) - 1])
def test_a_key_that_straddles_the_cut_of_a_long_log_entry_leaves_no_part_behind(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    capsys: pytest.CaptureFixture[str],
    before_the_cut: int,
) -> None:
    """An entry is cut to 300 characters. The key is replaced first, so no start of it stays."""
    lead = len("Can't create stack (error: ")
    fake.behave(log="error", log_error="x" * (300 - lead - before_the_cut) + "{key} and more")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    failed = (settings.outbox / ROLL / FAILED_MARKER).read_text()
    shown = everything_shown(
        capsys, catalogue, str(caught.value), caught.value.reason, caught.value.stderr, failed
    )
    assert "upload_failed" in shown
    assert API_KEY[:4] not in shown
    assert "xxxx***" in caught.value.reason or before_the_cut < 3
    scan = scan_log(logs(settings)[0], secret=API_KEY)
    assert all(API_KEY[:4] not in line and len(line) <= 300 for line in scan.errors)
    # Without the key to look for, the same entry would carry its start: the test bites.
    unredacted = scan_log(logs(settings)[0]).errors
    assert any(line.endswith(API_KEY[:before_the_cut]) for line in unredacted)


def test_only_the_end_of_a_long_stderr_is_kept(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=1, stderr="".join(f"line {number}\n" for number in range(1, 501)))

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    kept = caught.value.stderr.splitlines()
    assert len(kept) == immich_go.STDERR_LINES_KEPT
    assert kept[-1] == "line 500"
    failed = (settings.outbox / ROLL / FAILED_MARKER).read_text()
    assert "line 500" in failed
    assert "line 400\n" not in failed  # FAILED holds the last lines only


# --- settings and the binary ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("missing", "named"),
    [
        ({"immich_server": None}, "server"),
        ({"immich_api_key": None}, "API key"),
        ({"immich_server": None, "immich_api_key": None}, "server"),
    ],
)
def test_a_missing_server_or_key_is_an_error_that_names_the_variables(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    missing: dict[str, Any],
    named: str,
) -> None:
    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, replace(settings, **missing), ROLL)

    error = caught.value
    assert named in error.message
    assert error.hint is not None
    assert ENV_IMMICH_SERVER in error.hint
    assert ENV_IMMICH_API_KEY in error.hint
    assert fake.calls == []
    # READY never survives a failed attempt, so the path unit cannot start again.
    failed = assert_failed(settings, catalogue, ready, error)
    assert ENV_IMMICH_SERVER in failed
    assert error.exit_code is None


def test_a_missing_immich_go_binary_is_an_error_with_a_hint(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, tmp_path: Path
) -> None:
    absent = tmp_path / "bin" / "immich-go"

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, replace(settings, immich_go=str(absent)), ROLL)

    error = caught.value
    assert str(absent) in error.message
    assert "start" in error.message
    assert error.hint is not None
    assert ENV_IMMICH_GO in error.hint
    assert "v0.32.0" in error.hint
    assert_failed(settings, catalogue, ready, error)
    assert API_KEY not in str(error)


def test_an_immich_go_that_is_not_executable_is_the_same_error(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, tmp_path: Path
) -> None:
    not_executable = tmp_path / "immich-go"
    not_executable.write_text("not a program")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, replace(settings, immich_go=str(not_executable)), ROLL)

    assert str(not_executable) in caught.value.message
    assert_failed(settings, catalogue, ready, caught.value)


# --- retry ---------------------------------------------------------------------------------


def test_a_failed_roll_is_skipped_without_retry_and_uploaded_with_it(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    left: list[Left],
) -> None:
    fake.behave(exit_code=0, log="error", log_error="stack creation failed: 500")
    with pytest.raises(UploadFailedError):
        upload_roll(catalogue, settings, ROLL)
    fake.behave()  # the cause is fixed
    events_before = len(catalogue.events())

    with pytest.raises(UploadSkippedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    skipped = caught.value
    assert "Skipped" in skipped.message
    assert FAILED_MARKER in skipped.message
    assert "1 error" in skipped.message  # the reason the earlier attempt recorded
    assert skipped.hint is not None
    assert f"image-roll upload {ROLL} --retry" in skipped.hint
    assert len(fake.calls) == 1  # immich-go did not run again
    assert markers(settings.outbox / ROLL) == [FAILED_MARKER]
    assert len(catalogue.events()) == events_before

    result = upload_roll(catalogue, settings, ROLL, retry=True)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 2
    assert fake.calls[1]["markers"] == [UPLOADING_MARKER]
    assert [upload.markers for upload in left] == [[]]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert set(left[0].stages.values()) == {Stage.UPLOADED, Stage.REJECTED}
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}
    started = [e.detail["retry"] for e in catalogue.events() if e.action == "upload_started"]
    assert started == [False, True]


def test_each_attempt_writes_its_own_log_so_old_errors_do_not_fail_a_retry(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """immich-go appends to its log file. A reused file would carry the first attempt's error."""
    fake.behave(log="error")
    with pytest.raises(UploadFailedError):
        upload_roll(catalogue, settings, ROLL)
    fake.behave()

    upload_roll(catalogue, settings, ROLL, retry=True)

    first, second = logs(settings)
    assert '"level": "ERROR"' in first.read_text()
    assert '"level": "ERROR"' not in second.read_text()
    assert fake.calls[0]["argv"] != fake.calls[1]["argv"]


def test_a_stale_uploading_marker_needs_retry_and_the_message_says_why(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / UPLOADING_MARKER)  # an upload died here

    with pytest.raises(UploadSkippedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert UPLOADING_MARKER in caught.value.message
    assert "did not finish" in caught.value.message
    assert "still running" in caught.value.message
    assert caught.value.hint is not None
    assert "--retry" in caught.value.hint
    assert fake.calls == []
    assert markers(folder) == [UPLOADING_MARKER]

    result = upload_roll(catalogue, settings, ROLL, retry=True)

    assert result.status is UploadStatus.UPLOADED
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_retry_on_a_ready_roll_just_uploads_it(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    result = upload_roll(catalogue, settings, ROLL, retry=True)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 1
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    started = [e.detail["retry"] for e in catalogue.events() if e.action == "upload_started"]
    assert started == [False]


# --- run twice, and rolls that are not ready -----------------------------------------------


def test_uploading_twice_changes_nothing_the_second_time(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    upload_roll(catalogue, settings, ROLL)
    done_before = snapshot(settings.done)
    events_before = len(catalogue.events())

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert "already uploaded" in result.message
    assert ROLL in result.message
    assert len(fake.calls) == 1
    assert snapshot(settings.done) == done_before
    assert len(catalogue.events()) == events_before


def test_a_roll_that_is_not_promoted_is_refused_with_the_next_step(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    build_roll(settings, catalogue, ROLL)

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert "not promoted" in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll promote {ROLL}" in caught.value.hint
    assert fake.calls == []


def test_an_unknown_roll_is_an_error(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    with pytest.raises(UnknownRollError) as caught:
        upload_roll(catalogue, settings, "2026-01-01_nothing_01")

    assert "2026-01-01_nothing_01" in caught.value.message
    assert fake.calls == []
    assert markers(settings.outbox / ROLL) == [READY_MARKER]  # another roll is not touched


def test_an_approved_roll_without_a_marker_points_back_to_promote(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    (settings.outbox / ROLL / READY_MARKER).unlink()  # as if promote died before READY

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert READY_MARKER in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll promote {ROLL}" in caught.value.hint
    assert fake.calls == []
    assert markers(settings.outbox / ROLL) == []


def test_an_approved_roll_with_no_folder_anywhere_is_refused(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    (settings.outbox / ROLL).rename(settings.photos_root / "moved-away-by-hand")

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert str(settings.outbox / ROLL) in caught.value.message
    assert caught.value.hint
    assert fake.calls == []


def test_a_roll_with_nothing_to_upload_never_reaches_immich_go(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    build_roll(settings, catalogue, ROLL, shots=[VIDEO])  # its one shot is left undecided
    promote_module.promote_roll(catalogue, settings, ROLL, keep_nothing=True)

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.NOTHING_TO_UPLOAD
    assert fake.calls == []
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_an_uploaded_roll_still_in_the_outbox_is_refused_and_ready_does_not_survive(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """The catalogue and the outbox disagree. Upload does not guess, and it takes READY away."""
    catalogue.set_roll_state(ready.roll.id, RollState.UPLOADED, actor="test")

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert "uploaded" in caught.value.message
    assert str(settings.outbox / ROLL) in caught.value.message
    assert fake.calls == []
    assert markers(settings.outbox / ROLL) == [FAILED_MARKER]
    assert "uploaded" in (settings.outbox / ROLL / FAILED_MARKER).read_text()


# --- the move to done ----------------------------------------------------------------------


def test_a_folder_already_in_done_fails_the_attempt_and_says_what_to_move(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    in_the_way = settings.done / ROLL
    in_the_way.mkdir()
    (in_the_way / "old.jpg").write_bytes(b"from an earlier roll")

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert str(in_the_way) in caught.value.message
    assert "already exists" in caught.value.message
    assert fake.calls == []  # found before immich-go runs
    assert markers(settings.outbox / ROLL) == [FAILED_MARKER]
    assert tree(in_the_way) == {"old.jpg": b"from an earlier roll"}
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert Stage.UPLOADED not in stages(catalogue, ready).values()


def test_a_move_to_done_that_fails_after_a_good_upload_marks_the_roll_failed(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(folder: Path, done: Path) -> None:
        raise PermissionError(13, "Permission denied", str(done))

    monkeypatch.setattr(immich_go, "_move_to_done", refuse)

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL)

    # immich-go ran cleanly, so its proof stays beside FAILED and no retry runs it again.
    assert_failed(settings, catalogue, ready, caught.value, beside=(UPLOADED_MARKER,))
    assert "could not be moved" in caught.value.message
    assert "Permission denied" in caught.value.message
    assert caught.value.hint is not None
    assert str(settings.done) in caught.value.hint
    assert caught.value.exit_code == 0
    assert len(fake.calls) == 1


def test_a_log_folder_that_cannot_be_made_is_an_error_and_ready_does_not_survive(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    (settings.outbox / ".logs").write_text("a file where the log folder belongs")

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert str(settings.outbox / ".logs") in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll upload {ROLL} --retry" in caught.value.hint
    assert fake.calls == []
    assert markers(settings.outbox / ROLL) == [FAILED_MARKER]
    assert ".logs" in (settings.outbox / ROLL / FAILED_MARKER).read_text()


def test_a_roll_name_that_is_a_path_touches_nothing_outside_the_outbox(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    outside = settings.photos_root / "elsewhere"
    outside.mkdir()
    (outside / READY_MARKER).write_text("not a roll of ours")

    for name in ("../elsewhere", ".staging", str(outside)):
        with pytest.raises(UnknownRollError):
            upload_roll(catalogue, settings, name)

    assert markers(outside) == [READY_MARKER]
    assert fake.calls == []


def test_two_attempts_in_the_same_instant_still_get_separate_logs(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frozen = immich_go._now()
    monkeypatch.setattr(immich_go, "_now", lambda: frozen)
    fake.behave(exit_code=1)
    for retry in (False, True, True):
        with pytest.raises(UploadFailedError):
            upload_roll(catalogue, settings, ROLL, retry=retry)

    names = [path.name for path in logs(settings)]
    assert len(set(names)) == 3
    stem = f"{ROLL}_{frozen:%Y%m%dT%H%M%S.%fZ}"
    assert names == [f"{stem}.log", f"{stem}_2.log", f"{stem}_3.log"]


def test_a_crash_after_the_move_to_done_is_finished_without_running_immich_go_again(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    left: list[Left],
) -> None:
    real = Catalogue.move_shot_files
    calls = 0

    def dying(self: Catalogue, shot_id: int, to: Stage, *, actor: str) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise Crash("after the move to done")
        real(self, shot_id, to, actor=actor)

    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "move_shot_files", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert not (settings.outbox / ROLL).exists()
    assert (settings.done / ROLL).is_dir()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert Stage.PROMOTED in stages(catalogue, ready).values()

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert "30_done" in result.message
    assert len(fake.calls) == 1
    assert [upload.markers for upload in left] == [[]]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert set(left[0].stages.values()) == {Stage.UPLOADED, Stage.REJECTED}
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}
    assert tree(settings.library) == in_library(ready)
    changed = [e for e in catalogue.events() if e.action == STAGE_CHANGED and e.new == "uploaded"]
    assert len(changed) == len(ready.contents) - len(ready.paths_of(VIDEO))


def test_the_proof_of_a_clean_run_is_written_before_the_folder_moves(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    left: list[Left],
) -> None:
    real = immich_go._move_to_done
    seen: dict[str, Any] = {}

    def spy(folder: Path, done: Path) -> None:
        seen["markers"] = markers(folder)
        seen["text"] = (folder / UPLOADED_MARKER).read_text()
        seen["state"] = catalogue.get_roll(ROLL).state
        real(folder, done)

    monkeypatch.setattr(immich_go, "_move_to_done", spy)

    upload_roll(catalogue, settings, ROLL)

    (log,) = logs(settings)
    assert seen["markers"] == [UPLOADED_MARKER]
    assert f"immich-go log: {log}\n" in seen["text"]
    assert "exited 0" in seen["text"]
    assert f"image-roll upload {ROLL}" in seen["text"]
    assert seen["state"] is RollState.APPROVED
    # Once the catalogue holds the record, the marker has done its work.
    assert [upload.markers for upload in left] == [[]]


def test_a_crash_between_the_proof_and_the_move_is_finished_without_running_immich_go_again(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    left: list[Left],
) -> None:
    def dying(folder: Path, done: Path) -> None:
        raise Crash("before the move to done")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "_move_to_done", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert markers(settings.outbox / ROLL) == [UPLOADED_MARKER]
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    (log,) = logs(settings)

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert result.log_path == log
    assert len(fake.calls) == 1
    assert not (settings.outbox / ROLL).exists()
    assert [upload.markers for upload in left] == [[]]
    assert len(left[0].done) == 8  # the folder reached 30_done whole
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert set(left[0].stages.values()) == {Stage.UPLOADED, Stage.REJECTED}
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}
    succeeded = [e.detail for e in catalogue.events() if e.action == "upload_succeeded"]
    assert [(d["log"], d["warnings"], d["files_not_accepted"]) for d in succeeded] == [
        (str(log), None, 0)
    ]


def test_a_clean_upload_whose_move_failed_is_finished_by_the_next_run_without_immich_go(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    left: list[Left],
) -> None:
    def refuse(folder: Path, done: Path) -> None:
        raise PermissionError(13, "Permission denied", str(done))

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "_move_to_done", refuse)
        with pytest.raises(UploadFailedError):
            upload_roll(catalogue, settings, ROLL)
    # FAILED says what went wrong. UPLOADED says immich-go need not run again.
    assert markers(settings.outbox / ROLL) == [FAILED_MARKER, UPLOADED_MARKER]

    result = upload_roll(catalogue, settings, ROLL, retry=True)

    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 1
    assert [upload.markers for upload in left] == [[]]
    assert len(left[0].done) == 8
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_finished_upload_with_done_in_the_way_is_refused_and_keeps_its_proof(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / UPLOADED_MARKER)
    (settings.done / ROLL).mkdir()

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert str(settings.done / ROLL) in caught.value.message
    assert "already exists" in caught.value.message
    assert markers(folder) == [UPLOADED_MARKER]
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert fake.calls == []


@pytest.mark.parametrize("marker", [FAILED_MARKER, UPLOADING_MARKER, READY_MARKER, None])
def test_a_folder_in_done_without_the_proof_of_a_clean_run_is_not_recorded_as_uploaded(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    marker: str | None,
) -> None:
    """ADR-0006: only exit 0 with a clean log counts. A folder moved by hand proves nothing."""
    folder = settings.outbox / ROLL
    if marker is None:
        (folder / READY_MARKER).unlink()
    elif marker != READY_MARKER:
        (folder / READY_MARKER).rename(folder / marker)
    done = settings.done / ROLL
    folder.rename(done)  # by hand
    before = snapshot(done)
    events_before = len(catalogue.events())

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert UPLOADED_MARKER in caught.value.message
    assert (marker or "no marker") in caught.value.message
    assert str(done) in caught.value.message
    assert caught.value.hint is not None
    assert f"mv {done} {folder}" in caught.value.hint
    assert snapshot(done) == before  # the FAILED marker included
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert Stage.UPLOADED not in stages(catalogue, ready).values()
    assert len(catalogue.events()) == events_before
    assert fake.calls == []

    # The hint's way out works: back to the outbox, then the command it names.
    done.rename(folder)
    if marker is None:
        assert f"image-roll promote {ROLL}" in caught.value.hint
        promote_module.promote_roll(catalogue, settings, ROLL)
        result = upload_roll(catalogue, settings, ROLL)
    else:
        assert f"image-roll upload {ROLL} --retry" in caught.value.hint
        result = upload_roll(catalogue, settings, ROLL, retry=True)
    assert result.status is UploadStatus.UPLOADED
    assert len(fake.calls) == 1
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_a_failed_upload_moved_to_done_by_hand_stays_failed(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """The reviewer's case: FAILED, then the folder moved by hand, then upload again."""
    fake.behave(exit_code=1, stderr="connection refused\n")
    with pytest.raises(UploadFailedError):
        upload_roll(catalogue, settings, ROLL)
    (settings.outbox / ROLL).rename(settings.done / ROLL)

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert not isinstance(caught.value, UploadFailedError)
    assert FAILED_MARKER in caught.value.message
    assert (settings.done / ROLL / FAILED_MARKER).is_file()
    assert "connection refused" in (settings.done / ROLL / FAILED_MARKER).read_text()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert set(stages(catalogue, ready).values()) == {Stage.PROMOTED, Stage.REJECTED}
    assert "upload_succeeded" not in actions(catalogue, ready)


def test_no_message_tells_a_person_to_move_a_folder_to_done_by_hand(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    catalogue.set_roll_state(ready.roll.id, RollState.UPLOADED, actor="test")

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert "by hand" not in str(caught.value)
    assert str(settings.done) not in str(caught.value)


def test_a_marker_left_in_done_after_the_record_is_cleared_by_the_next_upload(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    left: list[Left],
) -> None:
    uploaded_and_not_archived(settings, catalogue, monkeypatch)
    (settings.done / ROLL / UPLOADED_MARKER).write_text("left by a run that died at the end\n")
    assert scan_outbox(settings).unrecorded == (ROLL,)

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert [upload.markers for upload in left] == [[]]  # cleared before the archive began
    assert scan_outbox(settings).unrecorded == ()
    assert len(fake.calls) == 1
    assert not (settings.done / ROLL).exists()
    assert tree(settings.library) == in_library(ready)


def test_a_dry_run_of_an_uploaded_roll_leaves_a_leftover_marker_alone(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uploaded_and_not_archived(settings, catalogue, monkeypatch)
    (settings.done / ROLL / UPLOADED_MARKER).write_text("left by a run that died at the end\n")

    result = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert markers(settings.done / ROLL) == [UPLOADED_MARKER]
    assert tree(settings.library) == {}


def test_a_proof_that_cannot_be_read_still_finishes_the_record_and_names_no_log(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """Only immich-go's clean run makes UPLOADED. What the file says is for a person."""
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).unlink()
    (folder / UPLOADED_MARKER).mkdir()  # reading it fails, whoever runs the tests

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert result.log_path is None
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert fake.calls == []
    succeeded = [event for event in catalogue.events() if event.action == "upload_succeeded"]
    assert succeeded[-1].detail["log"] is None


def test_a_busy_catalogue_after_the_move_leaves_the_proof_for_a_later_run(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def busy(self: Catalogue, shot_id: int, to: Stage, *, actor: str) -> None:
        raise busy_error(settings.catalogue_db)

    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "move_shot_files", busy)
        with pytest.raises(ImageRollError):
            upload_roll(catalogue, settings, ROLL)

    assert not (settings.outbox / ROLL).exists()
    assert markers(settings.done / ROLL) == [UPLOADED_MARKER]
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    scan = scan_outbox(settings)
    assert (scan.ready, scan.unrecorded) == ((), (ROLL,))


def test_a_dry_run_of_a_roll_already_moved_to_done_changes_nothing_and_says_what_to_run(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / UPLOADED_MARKER)
    folder.rename(settings.done / ROLL)
    events_before = len(catalogue.events())

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert str(settings.done / ROLL) in caught.value.message
    assert caught.value.hint is not None
    assert f"image-roll upload {ROLL}" in caught.value.hint
    assert markers(settings.done / ROLL) == [UPLOADED_MARKER]
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert len(catalogue.events()) == events_before
    assert fake.calls == []


def test_a_dry_run_of_a_roll_uploaded_and_not_yet_moved_changes_nothing(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).rename(folder / UPLOADED_MARKER)
    before = snapshot(folder)

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert UPLOADED_MARKER in caught.value.message
    assert snapshot(folder) == before
    assert not (settings.done / ROLL).exists()
    assert fake.calls == []


# --- READY beside another marker ------------------------------------------------------------


@pytest.mark.parametrize("stale", [FAILED_MARKER, UPLOADING_MARKER])
@pytest.mark.parametrize("exit_code", [0, 3])
def test_ready_beside_a_stale_marker_asks_for_an_upload_and_never_survives_it(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    stale: str,
    exit_code: int,
    left: list[Left],
) -> None:
    """A person adds READY to a failed roll to ask for another try. No --retry is needed."""
    folder = settings.outbox / ROLL
    (folder / stale).write_text("Reason: the server was down last week.\n")
    assert scan_outbox(settings).ready == (ROLL,)
    fake.behave(exit_code=exit_code, stderr="boom\n" if exit_code else "")

    if exit_code:
        with pytest.raises(UploadFailedError):
            upload_roll(catalogue, settings, ROLL)
        assert markers(folder) == [FAILED_MARKER]
        assert "boom" in (folder / FAILED_MARKER).read_text()
        assert "last week" not in (folder / FAILED_MARKER).read_text()
    else:
        assert upload_roll(catalogue, settings, ROLL).status is UploadStatus.UPLOADED
        assert not folder.exists()
        assert [upload.markers for upload in left] == [[]]
        assert not (settings.done / ROLL).exists()
    assert fake.calls[0]["markers"] == [UPLOADING_MARKER]  # one marker while immich-go runs
    assert scan_outbox(settings).ready == ()


def test_ready_beside_the_proof_of_a_clean_run_finishes_the_record_and_uploads_nothing(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    left: list[Left],
) -> None:
    folder = settings.outbox / ROLL
    (folder / UPLOADED_MARKER).write_text("Upload finished.\n")
    scan = scan_outbox(settings)
    assert (scan.ready, scan.unrecorded) == ((), (ROLL,))

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert fake.calls == []
    assert not folder.exists()
    assert [upload.markers for upload in left] == [[]]
    assert not (settings.done / ROLL).exists()


# --- dry run -------------------------------------------------------------------------------


def test_a_dry_run_passes_the_flag_and_changes_nothing(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    outbox_before = snapshot(settings.outbox / ROLL)
    stages_before = stages(catalogue, ready)
    events_before = len(catalogue.events())

    result = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert result.status is UploadStatus.DRY_RUN_PASSED
    assert "Nothing was changed" in result.message
    call = fake.calls[0]
    assert "--dry-run" in call["argv"]
    assert call["argv"][-1] == str(settings.outbox / ROLL)
    assert call["markers"] == [READY_MARKER]
    assert snapshot(settings.outbox / ROLL) == outbox_before
    assert stages(catalogue, ready) == stages_before
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert len(catalogue.events()) == events_before
    assert not (settings.done / ROLL).exists()
    (log,) = logs(settings)
    assert log.name.endswith("_dry-run.log")

    # The roll is still ready, and a real upload follows as if nothing had happened.
    assert upload_roll(catalogue, settings, ROLL).status is UploadStatus.UPLOADED


def test_a_failing_dry_run_reports_the_failure_and_still_changes_nothing(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=4, stderr="bad flag\n")
    outbox_before = snapshot(settings.outbox / ROLL)
    events_before = len(catalogue.events())

    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert "Dry run" in caught.value.message
    assert "bad flag" in caught.value.message
    assert caught.value.hint is not None
    assert "Nothing was changed" in caught.value.hint
    assert snapshot(settings.outbox / ROLL) == outbox_before
    assert markers(settings.outbox / ROLL) == [READY_MARKER]
    assert len(catalogue.events()) == events_before


def test_a_dry_run_without_settings_is_an_error_that_leaves_ready(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    with pytest.raises(UploadFailedError) as caught:
        upload_roll(catalogue, replace(settings, immich_api_key=None), ROLL, dry_run=True)

    assert caught.value.hint is not None
    assert ENV_IMMICH_API_KEY in caught.value.hint
    assert markers(settings.outbox / ROLL) == [READY_MARKER]
    assert fake.calls == []


def test_a_dry_run_of_a_failed_roll_needs_retry_and_keeps_the_marker(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(exit_code=1)
    with pytest.raises(UploadFailedError):
        upload_roll(catalogue, settings, ROLL)
    fake.behave()
    failed_before = (settings.outbox / ROLL / FAILED_MARKER).read_text()

    with pytest.raises(UploadSkippedError):
        upload_roll(catalogue, settings, ROLL, dry_run=True)
    result = upload_roll(catalogue, settings, ROLL, retry=True, dry_run=True)

    assert result.status is UploadStatus.DRY_RUN_PASSED
    assert (settings.outbox / ROLL / FAILED_MARKER).read_text() == failed_before


# --- scanning the outbox -------------------------------------------------------------------


def test_scan_outbox_lists_ready_rolls_in_name_order_and_says_why_others_are_skipped(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    for name in ("2026-12-03_c_01", "2026-12-01_a_01", "2026-12-02_b_01", "2026-12-04_d_01"):
        promoted_roll(settings, catalogue, name)
    failed = settings.outbox / "2026-12-02_b_01"
    (failed / READY_MARKER).unlink()
    (failed / FAILED_MARKER).write_text("Upload failed.\nReason: the server was down.\n")
    uploading = settings.outbox / "2026-12-04_d_01"
    (uploading / READY_MARKER).rename(uploading / UPLOADING_MARKER)
    (settings.outbox / ".hidden").mkdir()
    (settings.outbox / ".hidden" / READY_MARKER).write_text("")
    (settings.staging / "half-copied").mkdir()
    (settings.staging / "half-copied" / READY_MARKER).write_text("")
    (settings.outbox / "unmarked").mkdir()
    (settings.outbox / "a-file").write_text("not a roll")

    scan = scan_outbox(settings)

    assert scan.ready == ("2026-12-01_a_01", "2026-12-03_c_01")
    skipped = dict(scan.skipped)
    assert sorted(skipped) == ["2026-12-02_b_01", "2026-12-04_d_01", "unmarked"]
    assert FAILED_MARKER in skipped["2026-12-02_b_01"]
    assert "the server was down" in skipped["2026-12-02_b_01"]
    assert "--retry" in skipped["2026-12-02_b_01"]
    assert UPLOADING_MARKER in skipped["2026-12-04_d_01"]
    assert "--retry" in skipped["2026-12-04_d_01"]
    assert "image-roll promote unmarked" in skipped["unmarked"]
    assert scan.unrecorded == ()


def test_scan_outbox_lists_the_rolls_uploaded_cleanly_and_not_yet_recorded(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    for name in ("2026-12-01_a_01", "2026-12-02_b_01", "2026-12-03_c_01", "2026-12-04_d_01"):
        promoted_roll(settings, catalogue, name)
    in_outbox = settings.outbox / "2026-12-02_b_01"
    (in_outbox / READY_MARKER).rename(in_outbox / UPLOADED_MARKER)
    in_done = settings.outbox / "2026-12-01_a_01"
    (in_done / READY_MARKER).rename(in_done / UPLOADED_MARKER)
    in_done.rename(settings.done / in_done.name)
    by_hand = settings.outbox / "2026-12-04_d_01"
    (by_hand / READY_MARKER).rename(by_hand / FAILED_MARKER)
    by_hand.rename(settings.done / by_hand.name)
    (settings.done / ".hidden").mkdir()
    (settings.done / ".hidden" / UPLOADED_MARKER).write_text("")

    scan = scan_outbox(settings)

    assert scan.ready == ("2026-12-03_c_01",)
    assert scan.skipped == ()
    assert scan.unrecorded == ("2026-12-02_b_01", "2026-12-01_a_01")


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("Upload failed.\nReason: the server was down.\n", "the server was down"),
        ("somebody wrote this by hand\n", "somebody wrote this by hand"),
        ("", "no reason was recorded"),
        (None, "its reason can't be read"),
    ],
)
def test_a_failed_folder_is_skipped_with_whatever_reason_its_marker_holds(
    settings: Settings, content: str | None, reason: str
) -> None:
    folder = settings.outbox / "2026-12-02_b_01"
    folder.mkdir()
    if content is None:
        (folder / FAILED_MARKER).mkdir()  # not a file, so it cannot be read
    else:
        (folder / FAILED_MARKER).write_text(content)

    scan = scan_outbox(settings)

    assert scan.ready == ()
    ((name, why),) = scan.skipped
    assert name == "2026-12-02_b_01"
    assert f"({reason})" in why


def test_fail_ready_rolls_marks_only_folders_that_hold_ready_and_says_which(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    for name in ("2026-12-01_a_01", "2026-12-02_b_01", "2026-12-03_c_01"):
        promoted_roll(settings, catalogue, name)
    uploading = settings.outbox / "2026-12-02_b_01"
    (uploading / READY_MARKER).rename(uploading / UPLOADING_MARKER)
    outside = settings.photos_root / "elsewhere"
    outside.mkdir()
    (outside / READY_MARKER).write_text("not a roll of ours")
    error = UploadError("Couldn't open the catalogue.", hint="Free some disk space.")

    marked = fail_ready_rolls(
        settings,
        ["2026-12-01_a_01", "2026-12-02_b_01", "2026-12-03_c_01", "no-such-roll", "../elsewhere"],
        error,
    )

    assert marked == ("2026-12-01_a_01", "2026-12-03_c_01")
    for name in marked:
        assert markers(settings.outbox / name) == [FAILED_MARKER]
        failed = (settings.outbox / name / FAILED_MARKER).read_text()
        assert "Reason: Couldn't open the catalogue." in failed
        assert "Free some disk space." in failed
        assert f"image-roll upload {name} --retry" in failed
    assert markers(uploading) == [UPLOADING_MARKER]
    assert markers(outside) == [READY_MARKER]
    skipped = dict(scan_outbox(settings).skipped)
    assert "(Couldn't open the catalogue)" in skipped["2026-12-01_a_01"]


def test_fail_ready_rolls_leaves_out_a_roll_it_could_not_mark(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(folder: Path, text: str) -> None:
        raise PermissionError(13, "Permission denied", str(folder))

    monkeypatch.setattr(immich_go, "_mark_failed", refuse)

    assert fail_ready_rolls(settings, [ROLL], UploadError("It broke.")) == ()
    assert markers(settings.outbox / ROLL) == [READY_MARKER]


def test_scan_outbox_of_a_dataset_without_an_outbox_is_empty(tmp_path: Path) -> None:
    scan = scan_outbox(Settings(photos_root=tmp_path / "nothing-here"))

    assert scan.ready == ()
    assert scan.skipped == ()


# --- the log -------------------------------------------------------------------------------


def write_log(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "immich-go.log"
    path.write_text("".join(line + "\n" for line in lines))
    return path


def test_scan_log_counts_entries_warnings_and_errors(tmp_path: Path) -> None:
    path = write_log(
        tmp_path,
        '{"time":"2026-12-12T10:00:00.1+01:00","level":"INFO","msg":"immich-go version:0.32.0"}',
        "",
        '{"time":"2026-12-12T10:00:01.1+01:00","level":"WARN","msg":"unsupported","file":"a.bin"}',
        '{"time":"2026-12-12T10:00:02.1+01:00","level":"ERROR","msg":"Can\'t create stack",'
        '"error":"500"}',
        '{"time":"2026-12-12T10:00:03.1+01:00","level":"ERROR+4","msg":"worse"}',
        '{"time":"2026-12-12T10:00:04.1+01:00","level":"DEBUG","msg":"detail"}',
    )

    scan = scan_log(path)

    assert scan.problem is None
    assert (scan.entries, scan.warnings, scan.error_count) == (5, 1, 2)
    assert scan.errors == ("Can't create stack (error: 500)", "worse")
    assert (scan.not_accepted, scan.other_warnings) == (0, 1)


def test_scan_log_counts_the_files_immich_go_did_not_accept(tmp_path: Path) -> None:
    """One per file, by the event names of immich-go v0.32.0's ``fileevents.go``."""

    def event(level: str, msg: str, **fields: object) -> str:
        return json.dumps(
            {"time": "2026-12-12T10:00:00+01:00", "level": level, "msg": msg, **fields}
        )

    path = write_log(
        tmp_path,
        event("WARN", "discovered unsupported file", file="roll:DCIM/notes.bin", reason="x"),
        event("WARN", "discovered unknown file", file="DCIM/Thumbs.db"),
        event("WARN", "discovered banned file", file="DCIM/.DS_Store"),
        event("WARN", "discarded banned", file="DCIM/a.jpg"),
        event("WARN", "discarded unsupported", file="DCIM/b.jpg"),
        event("WARN", "discarded filtered", file="DCIM/c.jpg"),
        event("WARN", "discarded local duplicate", file="DCIM/d.jpg"),
        event("WARN", "discarded not selected", file="DCIM/e.jpg"),
        event("WARN", "not handled", file="DCIM/f.jpg"),
        event("WARN", "discarded filtered", file="DCIM/c.jpg"),  # the same file again
        # the roll folder's own marker, with and without the folder name in front
        event("WARN", "discovered unsupported file", file="roll:UPLOADING"),
        event("WARN", "discovered unsupported file", file="READY"),
        event("WARN", "discovered unsupported file", file="/data/20_outbox/roll/FAILED"),
        # not about a file immich-go refused
        event("INFO", "server has duplicate", file="DCIM/g.jpg"),
        event("INFO", "discarded server better", file="DCIM/h.jpg"),
        event("INFO", "discovered unsupported file", file="DCIM/i.jpg"),
        event("WARN", "missing metadata", file="DCIM/j.jpg"),
        event("WARN", "JSON file detected but not from immich-go", file="DCIM/k.json"),
        event("WARN", "discovered unsupported file"),  # names no file
        event("WARN", "discovered unsupported file", file=["not", "text"]),
    )

    scan = scan_log(path)

    assert scan.problem is None
    assert scan.not_accepted == 9
    assert scan.other_warnings == 4
    assert scan.warnings == 17
    assert scan.error_count == 0


def test_scan_log_keeps_only_the_first_few_errors_but_counts_them_all(tmp_path: Path) -> None:
    path = write_log(
        tmp_path,
        *(json.dumps({"level": "ERROR", "msg": f"failure {number}"}) for number in range(1, 41)),
    )

    scan = scan_log(path)

    assert scan.error_count == 40
    assert scan.errors == tuple(f"failure {number}" for number in range(1, 6))


@pytest.mark.parametrize(
    ("lines", "why"),
    [
        ((), "empty"),
        (("", "  "), "empty"),
        (("2026-12-12 10:00:00 INF immich-go version:0.32.0",), "line 1 of the log is not a JSON"),
        (('{"level":"INFO","msg":"ok"}', '{"level":"INF'), "line 2 of the log is not a JSON"),
        (('{"level":"INFO","msg":"ok"}', "[1, 2]"), "line 2 of the log is not a JSON"),
        (('{"msg":"no level"}',), "line 1 of the log has no level"),
        (('{"level":7,"msg":"numeric level"}',), "line 1 of the log has no level"),
    ],
)
def test_scan_log_reports_a_log_it_cannot_read(
    tmp_path: Path, lines: tuple[str, ...], why: str
) -> None:
    scan = scan_log(write_log(tmp_path, *lines))

    assert scan.problem is not None
    assert why in scan.problem


def test_scan_log_reports_a_missing_log(tmp_path: Path) -> None:
    scan = scan_log(tmp_path / "never-written.log")

    assert scan.problem is not None
    assert "no log" in scan.problem
    assert str(tmp_path / "never-written.log") in scan.problem


def test_scan_log_reports_a_log_it_cannot_open(tmp_path: Path) -> None:
    folder = tmp_path / "a-folder.log"
    folder.mkdir()

    scan = scan_log(folder)

    assert scan.problem is not None
    assert "can't be read" in scan.problem
    assert str(folder) in scan.problem


def test_scan_log_reports_a_log_that_is_not_text(tmp_path: Path) -> None:
    path = tmp_path / "immich-go.log"
    path.write_bytes(b'{"level":"INFO","msg":"ok"}\n\xff\xfe\x00binary\n')

    scan = scan_log(path)

    assert scan.problem is not None
    assert "line 2 of the log is not a JSON" in scan.problem


# --- promote and upload agree --------------------------------------------------------------


def test_promote_and_upload_agree_on_the_marker_names() -> None:
    """The two packages do not import each other, so each names the markers itself."""
    assert immich_go.READY_MARKER == promote_module.READY_MARKER == "READY"
    assert immich_go.UPLOADING_MARKER == promote_module.UPLOADING_MARKER == "UPLOADING"
    assert immich_go.FAILED_MARKER == promote_module.FAILED_MARKER == "FAILED"
    assert immich_go.UPLOADED_MARKER == promote_module.UPLOADED_MARKER == "UPLOADED"
    assert set(immich_go.MARKERS) == set(promote_module.MARKERS)


# --- the archive after an upload -----------------------------------------------------------
#
# Once the catalogue records the upload, the kept files move on from 30_done to
# library/YYYY/MM/DD (docs/promote-upload.md §13). The built roll's files carry no capture
# time, so they all go by the roll's date.

DAY = "2026/12/01"


def in_library(built: BuiltRoll) -> dict[str, bytes]:
    """Where the archive puts the kept files of a ``ready`` roll, with their bytes."""
    kept = set(built.contents) - built.paths_of(VIDEO)
    return {f"{DAY}/{Path(path).name}": built.contents[path] for path in kept}


def test_a_clean_upload_archives_every_kept_file_and_says_how_many_and_where(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    before_close: list[Snapshot],
) -> None:
    inbox_before = snapshot(settings.inbox)

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert tree(settings.library) == in_library(ready)
    assert not (settings.done / ROLL).exists()
    assert settings.done.is_dir()
    assert result.files_archived == 8
    assert result.library_folders == (DAY,)
    assert "8 files recorded as uploaded" in result.message
    assert f"Archived 8 files of roll '{ROLL}' into {settings.library}, in {DAY}." in result.message
    for record in catalogue.list_files(roll_id=ready.roll.id):
        if str(record.rel_path) in ready.paths_of(VIDEO):
            assert (record.stage, record.library_path) == (Stage.SET_ASIDE, None)
        else:
            assert record.stage is Stage.ARCHIVED
            assert str(record.library_path) == f"{DAY}/{record.rel_path.name}"
    # The archive copied nothing out of the inbox and changed nothing in it: the close did.
    assert before_close == [inbox_before]
    assert_closed_on_disk(settings, ready)
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED


def test_the_archive_starts_only_after_the_upload_is_recorded_and_the_marker_is_gone(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}
    real = archive.archive_roll

    def spy(catalogue: Catalogue, settings: Settings, roll_name: str) -> archive.ArchiveResult:
        seen["state"] = catalogue.get_roll(roll_name).state
        seen["stages"] = set(stages(catalogue, ready).values())
        seen["done"] = tree(settings.done / roll_name)
        seen["succeeded"] = [e.action for e in catalogue.events()].count("upload_succeeded")
        return real(catalogue, settings, roll_name)

    monkeypatch.setattr(immich_go, "archive_roll", spy)

    upload_roll(catalogue, settings, ROLL)

    assert seen["state"] is RollState.UPLOADED
    assert seen["stages"] == {Stage.UPLOADED, Stage.REJECTED}
    assert seen["succeeded"] == 1
    # The folder immich-go read, whole and with no marker.
    assert seen["done"] == {
        p: c for p, c in ready.contents.items() if p not in ready.paths_of(VIDEO)
    }


def test_a_kill_between_the_record_and_the_archive_is_finished_by_the_next_upload(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def dying(catalogue: Catalogue, settings: Settings, roll_name: str) -> archive.ArchiveResult:
        raise Crash("before the archive")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "archive_roll", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert tree(settings.library) == {}
    assert len(tree(settings.done / ROLL)) == 8

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert "already uploaded" in result.message
    assert "Archived 8 files" in result.message
    assert "Nothing was changed" not in result.message
    assert result.files_archived == 8
    assert len(fake.calls) == 1  # immich-go did not run again
    assert tree(settings.library) == in_library(ready)
    assert not (settings.done / ROLL).exists()
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}


def test_a_kill_inside_the_archive_is_finished_by_the_next_upload(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = archive._place
    calls = 0

    def dying(source: Path, target: Path, record: Any) -> None:
        nonlocal calls
        calls += 1
        real(source, target, record)
        if calls == 3:
            raise Crash("after the third file was put in place")

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_place", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert Stage.UPLOADED in stages(catalogue, ready).values()
    assert Stage.ARCHIVED in stages(catalogue, ready).values()

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert len(fake.calls) == 1
    assert tree(settings.library) == in_library(ready)
    assert not (settings.done / ROLL).exists()
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.SET_ASIDE}


def test_an_archive_that_stops_leaves_the_upload_recorded_and_says_so(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def full(source: Any, target: Any, **options: Any) -> None:
        raise OSError(28, "No space left on device", str(source), None, str(target))

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", full)
        with pytest.raises(archive.ArchiveError) as caught:
            upload_roll(catalogue, settings, ROLL)

    error = caught.value
    assert f"Roll '{ROLL}' is uploaded and the catalogue records it" in error.message
    assert "No space left on device" in error.message
    assert error.hint is not None
    assert "is still in place" in error.hint
    assert f"image-roll archive {ROLL}" in error.hint
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert "upload_failed" not in [e.action for e in catalogue.events()]
    assert markers(settings.done / ROLL) == []  # the upload did not fail: no FAILED
    assert len(tree(settings.done / ROLL)) == 8
    assert tree(settings.library) == {}

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert len(fake.calls) == 1
    assert tree(settings.library) == in_library(ready)


def test_a_dry_run_of_an_uploaded_roll_archives_nothing(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def dying(catalogue: Catalogue, settings: Settings, roll_name: str) -> archive.ArchiveResult:
        raise Crash("before the archive")

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "archive_roll", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    done_before = snapshot(settings.done)
    events_before = len(catalogue.events())

    result = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert "Nothing was changed" in result.message
    assert snapshot(settings.done) == done_before
    assert tree(settings.library) == {}
    assert len(catalogue.events()) == events_before


def test_uploading_an_archived_roll_again_changes_nothing_in_the_library(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    upload_roll(catalogue, settings, ROLL)
    library_before = snapshot(settings.library)
    events_before = len(catalogue.events())

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert "Nothing was changed" in result.message
    assert result.files_archived == 0
    assert snapshot(settings.library) == library_before
    assert len(catalogue.events()) == events_before


def test_scan_outbox_lists_the_other_roll_folders_in_done(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    for name in ("2026-12-01_a_01", "2026-12-02_b_01", "2026-12-03_c_01"):
        promoted_roll(settings, catalogue, name)
    unrecorded = settings.outbox / "2026-12-01_a_01"
    (unrecorded / READY_MARKER).rename(unrecorded / UPLOADED_MARKER)
    unrecorded.rename(settings.done / unrecorded.name)
    waiting = settings.outbox / "2026-12-03_c_01"
    (waiting / READY_MARKER).unlink()
    waiting.rename(settings.done / waiting.name)
    (settings.done / ".hidden").mkdir()
    (settings.done / "a-file").write_text("not a roll")

    both = settings.outbox / "2026-12-04_d_01"  # the proof in the outbox and in 30_done
    for parent in (settings.outbox, settings.done):
        (parent / both.name).mkdir()
        (parent / both.name / UPLOADED_MARKER).write_text("")

    scan = scan_outbox(settings)

    assert scan.unrecorded == ("2026-12-04_d_01", "2026-12-01_a_01")
    assert scan.in_done == ("2026-12-03_c_01",)
    assert scan.ready == ("2026-12-02_b_01",)


# --- the close -----------------------------------------------------------------------------


WHOLE_ROLL_EVENTS = ("upload_started", "upload_succeeded", archive.ROLL_ARCHIVED, close.ROLL_CLOSED)


def nothing_kept_roll(settings: Settings, catalogue: Catalogue, name: str = ROLL) -> BuiltRoll:
    """A roll with no shot marked keep, and that confirmed, as promote leaves it."""
    built = build_roll(settings, catalogue, name)
    promote_module.promote_roll(catalogue, settings, name, keep_nothing=True)
    assert catalogue.get_roll(name).state is RollState.NOTHING_KEPT
    return built


def test_a_clean_upload_closes_the_roll_and_says_what_was_set_aside(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.UPLOADED
    assert result.closed is True
    assert result.files_set_aside == len(ready.paths_of(VIDEO)) == 1
    assert result.close_warnings == ()
    assert f"Closed roll '{ROLL}'" in result.message
    assert str(settings.rejected / ROLL) in result.message
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert_closed_on_disk(settings, ready)
    assert tree(settings.library) == in_library(ready)
    # The order in the event log: uploaded, archived, closed.
    order = [e.action for e in catalogue.events() if e.action in WHOLE_ROLL_EVENTS]
    assert order == ["upload_started", "upload_succeeded", "roll_archived", "roll_closed"]


def test_a_close_that_stops_leaves_the_upload_recorded_and_the_inbox_whole(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A library copy goes bad between the archive and the close."""
    inbox_before = snapshot(settings.inbox)
    victim = settings.library / DAY / "IMG_0001.JPG"
    real = close.close_roll

    def after_damage(catalogue: Catalogue, settings: Settings, roll_name: str) -> close.CloseResult:
        victim.write_bytes(b"not the picture")
        return real(catalogue, settings, roll_name)

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "close_roll", after_damage)
        with pytest.raises(close.CloseError) as caught:
            upload_roll(catalogue, settings, ROLL)

    assert not isinstance(caught.value, UploadError)  # the upload did not fail
    message, hint = caught.value.message, caught.value.hint or ""
    assert "is uploaded and its kept files are in the library" in message
    assert "not closed yet" in message
    assert "DCIM/100TEST/IMG_0001.JPG" in message
    assert str(victim) in message
    assert f"image-roll close {ROLL}" in hint
    assert "immich-go does not run again" in hint
    assert snapshot(settings.inbox) == inbox_before
    assert not os.path.lexists(settings.rejected / ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert set(stages(catalogue, ready).values()) == {Stage.ARCHIVED, Stage.REJECTED}
    assert not (settings.outbox / ROLL).exists()  # and no FAILED marker asks for a new upload

    victim.write_bytes(ready.contents["DCIM/100TEST/IMG_0001.JPG"])
    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert result.closed is True
    assert result.files_set_aside == 1
    assert "Nothing was changed" not in result.message
    assert f"Closed roll '{ROLL}'" in result.message
    assert len(fake.calls) == 1  # immich-go did not run again
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert_closed_on_disk(settings, ready)


def test_a_kill_between_the_archive_and_the_close_is_finished_by_the_next_upload(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def dying(catalogue: Catalogue, settings: Settings, roll_name: str) -> close.CloseResult:
        raise Crash("before the close")

    inbox_before = snapshot(settings.inbox)
    with monkeypatch.context() as patch:
        patch.setattr(immich_go, "close_roll", dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert snapshot(settings.inbox) == inbox_before

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert result.files_archived == 0
    assert result.closed is True
    assert len(fake.calls) == 1
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert_closed_on_disk(settings, ready)


def left_out_and_not_found(fake: FakeImmichGo) -> None:
    """An upload that leaves ``MISC/notes.bin`` out, and whose check misses two photos."""
    fake.behave(file_events=[SKIPPED], not_uploaded=[DNG], trashed=[HEIC])


#: What a run that only reads the record says: true also once a person has uploaded them.
WERE_NOT_SAID = (
    f"3 files were not in Immich when the upload was recorded: {DNG} ({immich_check.NOT_FOUND}), "
    f"{HEIC} ({immich_check.TRASHED}), MISC/notes.bin ({SKIP_REASON}). They are in the library "
    "with the roll's other kept files. If one is still not in Immich and belongs there, upload "
    "it from there by hand."
)


@pytest.mark.parametrize("step", ["archive_roll", "close_roll"])
def test_a_run_after_a_stopped_archive_or_close_names_the_files_not_in_immich(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    """The run that recorded them stopped before its message, so the next one says it (#36)."""
    left_out_and_not_found(fake)

    def dying(*args: Any, **kwargs: Any) -> Any:
        raise Crash(step)

    with monkeypatch.context() as patch:
        patch.setattr(immich_go, step, dying)
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert WERE_NOT_SAID in result.message
    assert " not in Immich:" not in result.message  # what the run that recorded them says
    assert sorted(result.not_in_immich) == sorted([DNG, HEIC, "MISC/notes.bin"])
    assert len(fake.calls) == 1


def test_uploading_a_closed_roll_again_names_the_files_not_in_immich(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    """The timer's run may have closed it, and its output goes to the journal."""
    left_out_and_not_found(fake)
    first = upload_roll(catalogue, settings, ROLL)

    result = upload_roll(catalogue, settings, ROLL)

    assert "already uploaded and closed. Nothing was changed." in result.message
    assert WERE_NOT_SAID in result.message
    assert " not in Immich:" in first.message
    assert " not in Immich:" not in result.message
    assert result.not_in_immich == first.not_in_immich


def test_one_file_that_was_not_in_immich_is_said_in_the_singular(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    fake.behave(not_uploaded=[DNG])
    upload_roll(catalogue, settings, ROLL)

    result = upload_roll(catalogue, settings, ROLL)

    assert result.message.endswith(
        f"1 file was not in Immich when the upload was recorded: {DNG} "
        f"({immich_check.NOT_FOUND}). It is in the library with the roll's other kept files. If "
        "it is still not in Immich and belongs there, upload it from there by hand."
    )


def assert_names_where_each_is(
    error: ImageRollError, places: dict[str, tuple[str, Path]], ready: BuiltRoll
) -> None:
    """The error ends with the files that were not in Immich, each at a path that holds it."""
    reasons = {
        DNG: immich_check.NOT_FOUND,
        HEIC: immich_check.TRASHED,
        "MISC/notes.bin": SKIP_REASON,
    }
    named = ", ".join(
        f"{path} ({reason}; {places[path][0]} {places[path][1]})"
        for path, reason in reasons.items()
    )
    assert error.hint is not None
    assert error.hint.endswith(
        "immich-go does not run again for this roll. 3 files were not in Immich when the upload "
        f"was recorded: {named}. If one is still not in Immich and belongs there, upload it from "
        "there by hand."
    )
    for path, (_, place) in places.items():
        assert place.read_bytes() == ready.contents[path]


def test_an_archive_that_keeps_failing_names_the_files_not_in_immich_and_where_each_is(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In the run that records the upload and in the next (#36). Part of the roll is archived."""
    left_out_and_not_found(fake)
    real = archive._place

    def full(source: Path, target: Path, record: Any) -> None:
        if str(record.rel_path) == HEIC:
            raise OSError(28, "No space left on device")
        real(source, target, record)

    monkeypatch.setattr(archive, "_place", full)

    for _ in range(2):
        with pytest.raises(archive.ArchiveError) as caught:
            upload_roll(catalogue, settings, ROLL)

        assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
        now = stages(catalogue, ready)
        assert (now[DNG], now[HEIC]) == (Stage.ARCHIVED, Stage.UPLOADED)
        assert caught.value.message.startswith(f"Roll '{ROLL}' is uploaded and the catalogue")
        assert "No space left on device" in caught.value.message
        places = {
            path: ("in the inbox at", settings.inbox / ROLL / path)
            if now[path] is Stage.UPLOADED
            else ("recorded in the library as", settings.library / DAY / Path(path).name)
            for path in (DNG, HEIC, "MISC/notes.bin")
        }
        assert_names_where_each_is(caught.value, places, ready)
    assert len(fake.calls) == 1


def test_a_close_that_keeps_failing_names_the_files_not_in_immich_and_where_each_is(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    left_out_and_not_found(fake)
    (settings.rejected / ROLL).mkdir(parents=True)  # a folder the close did not make

    for _ in range(2):
        with pytest.raises(close.CloseError) as caught:
            upload_roll(catalogue, settings, ROLL)

        assert "the roll is not closed yet" in caught.value.message
        assert "already exists" in caught.value.message
        places = {
            path: ("recorded in the library as", settings.library / DAY / Path(path).name)
            for path in (DNG, HEIC, "MISC/notes.bin")
        }
        assert_names_where_each_is(caught.value, places, ready)
    assert len(fake.calls) == 1


def test_a_catalogue_that_cannot_be_read_then_does_not_hide_why_the_archive_stopped(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing(catalogue: Catalogue, settings: Settings, roll_name: str) -> archive.ArchiveResult:
        def busy(*args: Any, **kwargs: Any) -> Any:
            raise busy_error(settings.catalogue_db)

        monkeypatch.setattr(catalogue, "list_files", busy)
        raise archive.ArchiveError("The archive stopped.", hint="Put it right.")

    monkeypatch.setattr(immich_go, "archive_roll", failing)

    with pytest.raises(archive.ArchiveError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert caught.value.hint == "Put it right. immich-go does not run again for this roll."


def test_a_dry_run_of_a_roll_that_is_not_closed_yet_says_nothing_of_the_library(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its files may not be in the library yet. The run that finishes the roll names them."""
    left_out_and_not_found(fake)
    uploaded_and_not_archived(settings, catalogue, monkeypatch)

    result = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert result.message == f"Roll '{ROLL}' is already uploaded. Nothing was changed."


def test_uploading_a_closed_roll_changes_nothing(
    settings: Settings, catalogue: Catalogue, ready: BuiltRoll, fake: FakeImmichGo
) -> None:
    upload_roll(catalogue, settings, ROLL)
    events = len(catalogue.events())
    disk = snapshot(settings.library), snapshot(settings.rejected), snapshot(settings.inbox)

    for dry_run in (False, True):
        result = upload_roll(catalogue, settings, ROLL, dry_run=dry_run)

        assert result.status is UploadStatus.ALREADY_UPLOADED
        assert "already uploaded and closed" in result.message
        assert "Nothing was changed" in result.message
        assert result.closed is True
        assert result.files_set_aside == 0
    assert len(fake.calls) == 1
    assert len(catalogue.events()) == events
    assert (
        snapshot(settings.library),
        snapshot(settings.rejected),
        snapshot(settings.inbox),
    ) == disk


def test_a_dry_run_of_an_uploaded_roll_that_is_not_closed_closes_nothing(
    settings: Settings,
    catalogue: Catalogue,
    ready: BuiltRoll,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uploaded_and_not_archived(settings, catalogue, monkeypatch)
    archive.archive_roll(catalogue, settings, ROLL)
    inbox_before = snapshot(settings.inbox)

    result = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert result.status is UploadStatus.ALREADY_UPLOADED
    assert result.closed is False
    assert snapshot(settings.inbox) == inbox_before
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED


def test_a_roll_with_nothing_kept_is_closed_without_immich_go(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    built = nothing_kept_roll(settings, catalogue)
    inbox_before = snapshot(settings.inbox)

    dry = upload_roll(catalogue, settings, ROLL, dry_run=True)

    assert dry.status is UploadStatus.NOTHING_TO_UPLOAD
    assert "nothing to upload" in dry.message
    assert "Nothing was changed" in dry.message
    assert dry.closed is False
    assert snapshot(settings.inbox) == inbox_before
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT

    result = upload_roll(catalogue, settings, ROLL)

    assert result.status is UploadStatus.NOTHING_TO_UPLOAD
    assert "nothing to upload" in result.message
    assert f"Closed roll '{ROLL}'" in result.message
    assert result.closed is True
    assert result.files_set_aside == len(built.contents)
    assert result.files_archived == 0
    assert fake.calls == []
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert not os.path.lexists(settings.inbox / ROLL)
    assert tree(settings.rejected / ROLL) == built.contents
    assert tree(settings.library) == {}
    assert "upload_started" not in [event.action for event in catalogue.events()]


@pytest.mark.parametrize("state", [RollState.NOTHING_KEPT, RollState.CLOSED])
def test_a_folder_left_in_the_outbox_for_a_finished_roll_is_refused(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo, state: RollState
) -> None:
    built = nothing_kept_roll(settings, catalogue)
    if state is RollState.CLOSED:
        close.close_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    folder.mkdir()
    (folder / READY_MARKER).write_text("put here by hand\n")
    (folder / "photo.jpg").write_bytes(b"a leftover")

    with pytest.raises(UploadError) as caught:
        upload_roll(catalogue, settings, ROLL)

    assert "is still in the outbox" in caught.value.message
    assert "Nothing was sent to Immich" in caught.value.message
    assert "approved" not in caught.value.message  # the roll is not waiting for an upload
    assert str(folder) in (caught.value.hint or "")
    assert fake.calls == []
    assert catalogue.get_roll(ROLL).state is state
    assert markers(folder) == [FAILED_MARKER]  # so the path unit does not start again
    assert (folder / "photo.jpg").read_bytes() == b"a leftover"
    assert built.contents
