"""Archive: an uploaded roll's kept files move from ``30_done`` into ``library/YYYY/MM/DD``.

The rule every test here leans on: at every instant each kept file is whole in
``30_done/<roll>/`` or in ``library/``, and nothing in ``library/`` is ever
overwritten, changed or deleted. No test reads a real camera file.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.catalogue.models import (
    Decision,
    FileKind,
    FileMetadata,
    FileRecord,
    Roll,
    RollState,
    ScannedFile,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import STAGE_CHANGED, Catalogue, UnknownRollError
from image_roll.config import Settings
from image_roll.upload import archive, immich_go
from image_roll.upload.archive import (
    ACTOR,
    ROLL_ARCHIVED,
    ArchiveError,
    ArchiveStatus,
    archive_roll,
    capture_day,
    library_file,
    roll_day,
    sha256_of,
    verify_library_copy,
)
from tests.promote.rolls import MTIME, Crash, make_read_only, snapshot, tree

ROLL = "2026-12-01_test_01"

PAIR = "DCIM/100TEST/IMG_0001"
LIVE = "DCIM/100TEST/IMG_0002"
VIDEO = "DCIM/100TEST/MOV_0003"
UNDATED = "MISC/notes"
NOT_KEPT = "DCIM/100TEST/IMG_0005"


@dataclass(frozen=True, slots=True)
class Spec:
    """One shot of a test roll."""

    key: str
    shape: ShotShape
    #: The shot's files as (path, kind, format), the primary first.
    files: tuple[tuple[str, FileKind, str], ...]
    #: The camera's local wall-clock time, with no time zone, as the catalogue holds it.
    taken: datetime | None
    #: The shot is not marked keep, so promote left its files at the stage ``rejected``.
    not_kept: bool = False
    #: Capture times of single files where they differ from the shot's, by path.
    file_times: Mapping[str, datetime] = field(default_factory=dict)
    utc_offset_minutes: int | None = None
    #: The shot is undecided, and "keep everything" promoted it anyway.
    kept_undecided: bool = False


#: A RAW and JPG pair with a sidecar, a Live Photo taken at 23:59, a video taken at 00:01
#: the next day, a file with no capture time and a shot that was not kept.
SPECS: tuple[Spec, ...] = (
    Spec(
        PAIR,
        ShotShape.RAW_RENDERED,
        (
            ("DCIM/100TEST/IMG_0001.JPG", FileKind.RENDERED, "jpeg"),
            ("DCIM/100TEST/IMG_0001.RAF", FileKind.RAW, "raf"),
            ("DCIM/100TEST/IMG_0001.RAF.xmp", FileKind.SIDECAR, "xmp"),
        ),
        datetime(2026, 12, 1, 10, 0, 0),
    ),
    Spec(
        LIVE,
        ShotShape.LIVE_PHOTO,
        (
            ("DCIM/100TEST/IMG_0002.HEIC", FileKind.RENDERED, "heic"),
            ("DCIM/100TEST/IMG_0002.MOV", FileKind.VIDEO, "mov"),
        ),
        datetime(2026, 12, 1, 23, 59, 30),
    ),
    Spec(
        VIDEO,
        ShotShape.VIDEO,
        (("DCIM/100TEST/MOV_0003.MP4", FileKind.VIDEO, "mp4"),),
        datetime(2026, 12, 2, 0, 1, 0),
    ),
    Spec(UNDATED, ShotShape.OTHER, (("MISC/notes.bin", FileKind.OTHER, "bin"),), None),
    Spec(
        NOT_KEPT,
        ShotShape.RENDERED,
        (("DCIM/100TEST/IMG_0005.JPG", FileKind.RENDERED, "jpeg"),),
        datetime(2026, 12, 1, 12, 0, 0),
        not_kept=True,
    ),
)

#: Where each kept file of ``SPECS`` belongs under the library.
EXPECTED: dict[str, str] = {
    "DCIM/100TEST/IMG_0001.JPG": "2026/12/01/IMG_0001.JPG",
    "DCIM/100TEST/IMG_0001.RAF": "2026/12/01/IMG_0001.RAF",
    "DCIM/100TEST/IMG_0001.RAF.xmp": "2026/12/01/IMG_0001.RAF.xmp",
    "DCIM/100TEST/IMG_0002.HEIC": "2026/12/01/IMG_0002.HEIC",
    "DCIM/100TEST/IMG_0002.MOV": "2026/12/01/IMG_0002.MOV",
    "DCIM/100TEST/MOV_0003.MP4": "2026/12/02/MOV_0003.MP4",
    "MISC/notes.bin": "2026/12/01/notes.bin",
}


@dataclass(frozen=True, slots=True)
class Uploaded:
    """An uploaded roll: catalogued, its originals in the inbox, its kept files in ``30_done``."""

    roll: Roll
    shots: dict[str, Shot]
    #: Every file's bytes by its path in the roll.
    contents: dict[str, bytes]
    #: The paths of the kept files.
    kept: frozenset[str]

    @property
    def name(self) -> str:
        return self.roll.name


def content_of(roll: str, path: str) -> bytes:
    return f"{roll}:{path}:".encode() + bytes(range(256))


def uploaded_roll(
    settings: Settings,
    catalogue: Catalogue,
    name: str = ROLL,
    specs: Sequence[Spec] = SPECS,
) -> Uploaded:
    """Build a roll the way ingest, promote and a clean upload leave it, without running them."""
    inbox = settings.inbox / name
    done = settings.done / name
    contents: dict[str, bytes] = {}
    kept: set[str] = set()
    drafts: list[ShotDraft] = []
    for spec in specs:
        scanned: list[ScannedFile] = []
        for path, kind, file_format in spec.files:
            content = contents[path] = content_of(name, path)
            folders = [inbox] if spec.not_kept else [inbox, done]
            for folder in folders:
                target = folder.joinpath(*PurePosixPath(path).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                os.utime(target, (MTIME, MTIME))
            if not spec.not_kept:
                kept.add(path)
            scanned.append(
                ScannedFile(
                    rel_path=PurePosixPath(path),
                    size=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    kind=kind,
                    format=file_format,
                    metadata=FileMetadata(
                        capture_time=spec.file_times.get(path, spec.taken),
                        utc_offset_minutes=spec.utc_offset_minutes,
                    ),
                )
            )
        drafts.append(
            ShotDraft(key=spec.key, shape=spec.shape, files=tuple(scanned), capture_time=spec.taken)
        )
    inbox.mkdir(parents=True, exist_ok=True)
    make_read_only(inbox)
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    shots = {shot.key: shot for shot in catalogue.list_shots(roll.id)}
    for spec in specs:
        if not spec.not_kept and not spec.kept_undecided:
            catalogue.set_decision(shots[spec.key].id, Decision.KEEP, actor="test")
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
    for spec in specs:
        shot = shots[spec.key]
        if spec.not_kept:
            catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="test")
        else:
            catalogue.move_shot_files(shot.id, Stage.PROMOTED, actor="test")
            catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="test")
    roll = catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="test")
    return Uploaded(roll=roll, shots=shots, contents=contents, kept=frozenset(kept))


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


@pytest.fixture
def uploaded(settings: Settings, catalogue: Catalogue) -> Uploaded:
    return uploaded_roll(settings, catalogue)


def records(catalogue: Catalogue, built: Uploaded) -> dict[str, FileRecord]:
    return {str(r.rel_path): r for r in catalogue.list_files(roll_id=built.roll.id)}


def final_files(settings: Settings) -> dict[str, bytes]:
    """Every file under the library that carries a final name, with its bytes."""
    return {
        path: content
        for path, content in tree(settings.library).items()
        if not path.endswith(".part")
    }


def work_files(settings: Settings) -> list[str]:
    return [path for path in tree(settings.library) if path.endswith(".part")]


def expected_library(built: Uploaded, places: Mapping[str, str] = EXPECTED) -> dict[str, bytes]:
    return {places[path]: built.contents[path] for path in built.kept}


def assert_archived(
    settings: Settings,
    catalogue: Catalogue,
    built: Uploaded,
    places: Mapping[str, str] = EXPECTED,
) -> None:
    """Every kept file is in its place, recorded there, and reads back with its checksum."""
    for path, record in records(catalogue, built).items():
        if path not in built.kept:
            assert record.stage is Stage.REJECTED
            assert record.library_path is None
            continue
        assert record.stage is Stage.ARCHIVED, path
        assert str(record.library_path) == places[path]
        assert sha256_of(settings.library / places[path]) == record.sha256
        assert verify_library_copy(settings, record) == settings.library / places[path]
    assert not (settings.done / built.name).exists()
    assert work_files(settings) == []


# --- a whole roll --------------------------------------------------------------------------


def test_every_kept_file_lands_in_its_day_folder_and_reads_back_with_its_checksum(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    inbox_before = snapshot(settings.inbox)

    result = archive_roll(catalogue, settings, ROLL)

    assert final_files(settings) == expected_library(uploaded)
    assert_archived(settings, catalogue, uploaded)
    assert snapshot(settings.inbox) == inbox_before
    assert result.status is ArchiveStatus.ARCHIVED
    assert result.files_archived == result.files_in_library == 7
    assert result.folders == ("2026/12/01", "2026/12/02")
    assert result.done_removed is True
    assert result.left_in_done == ()
    assert result.library == settings.library
    assert "7 files" in result.message
    assert str(settings.library) in result.message
    assert "2026/12/01, 2026/12/02" in result.message


def test_a_raw_and_jpg_pair_and_its_sidecar_share_one_folder_whatever_each_file_says(
    settings: Settings, catalogue: Catalogue
) -> None:
    # The JPG was written a second after midnight. The shot's time is the primary's.
    pair = Spec(
        PAIR,
        ShotShape.RAW_RENDERED,
        (
            ("DCIM/100TEST/IMG_0001.RAF", FileKind.RAW, "raf"),
            ("DCIM/100TEST/IMG_0001.JPG", FileKind.RENDERED, "jpeg"),
            ("DCIM/100TEST/IMG_0001.RAF.xmp", FileKind.SIDECAR, "xmp"),
        ),
        datetime(2026, 12, 1, 23, 59, 59),
        file_times={"DCIM/100TEST/IMG_0001.JPG": datetime(2026, 12, 2, 0, 0, 1)},
    )
    uploaded_roll(settings, catalogue, specs=[pair])

    archive_roll(catalogue, settings, ROLL)

    assert sorted(final_files(settings)) == [
        "2026/12/01/IMG_0001.JPG",
        "2026/12/01/IMG_0001.RAF",
        "2026/12/01/IMG_0001.RAF.xmp",
    ]


def test_a_live_photo_pair_stays_together_and_a_video_goes_by_its_own_day(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    archive_roll(catalogue, settings, ROLL)

    now = records(catalogue, uploaded)
    assert str(now["DCIM/100TEST/IMG_0002.HEIC"].library_path) == "2026/12/01/IMG_0002.HEIC"
    assert str(now["DCIM/100TEST/IMG_0002.MOV"].library_path) == "2026/12/01/IMG_0002.MOV"
    assert str(now["DCIM/100TEST/MOV_0003.MP4"].library_path) == "2026/12/02/MOV_0003.MP4"


def test_a_file_that_was_not_kept_is_not_read_and_does_not_reach_the_library(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    archive_roll(catalogue, settings, ROLL)

    assert not any("IMG_0005" in path for path in tree(settings.library))
    assert records(catalogue, uploaded)["DCIM/100TEST/IMG_0005.JPG"].stage is Stage.REJECTED
    assert (settings.inbox / ROLL / "DCIM/100TEST/IMG_0005.JPG").is_file()


def test_an_undecided_shot_that_keep_everything_promoted_is_archived_by_its_stage(
    settings: Settings, catalogue: Catalogue
) -> None:
    # "Keep everything" promotes a shot that is not marked keep (ADR-0010 item 6).
    built = uploaded_roll(settings, catalogue, specs=[replace(SPECS[0], kept_undecided=True)])
    assert catalogue.get_shot(built.shots[PAIR].id).decision is Decision.UNDECIDED

    archive_roll(catalogue, settings, ROLL)

    assert len(final_files(settings)) == 3
    assert_archived(settings, catalogue, built)


def test_the_moved_file_keeps_its_modification_time(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    archive_roll(catalogue, settings, ROLL)

    for place in EXPECTED.values():
        assert int((settings.library / place).stat().st_mtime) == MTIME


def test_every_archived_file_has_its_own_event_and_the_roll_has_one(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    before = len(catalogue.events(roll_id=uploaded.roll.id))

    archive_roll(catalogue, settings, ROLL)

    events = catalogue.events(roll_id=uploaded.roll.id)[before:]
    moves = [event for event in events if event.action == STAGE_CHANGED]
    assert len(moves) == 7
    assert {(event.old, event.new, event.actor) for event in moves} == {
        ("uploaded", "archived", ACTOR)
    }
    assert sorted(event.detail["library_path"] for event in moves) == sorted(EXPECTED.values())
    (summary,) = [event for event in events if event.action == ROLL_ARCHIVED]
    assert summary.actor == ACTOR
    assert dict(summary.detail) == {
        "files": 7,
        "folders": ["2026/12/01", "2026/12/02"],
        "library": str(settings.library),
        "done_removed": True,
        "sidecars_removed": 0,
    }
    assert events[-1] is summary


# --- the day -------------------------------------------------------------------------------


def test_a_roll_across_midnight_is_split_by_the_cameras_clock(
    settings: Settings, catalogue: Catalogue
) -> None:
    specs = [
        Spec(
            "DCIM/100TEST/A",
            ShotShape.RENDERED,
            (("DCIM/100TEST/A.JPG", FileKind.RENDERED, "jpeg"),),
            datetime(2026, 12, 31, 23, 59, 0),
        ),
        Spec(
            "DCIM/100TEST/B",
            ShotShape.RENDERED,
            (("DCIM/100TEST/B.JPG", FileKind.RENDERED, "jpeg"),),
            datetime(2027, 1, 1, 0, 1, 0),
        ),
    ]
    uploaded_roll(settings, catalogue, "2026-12-31_test_01", specs)

    result = archive_roll(catalogue, settings, "2026-12-31_test_01")

    assert sorted(final_files(settings)) == ["2026/12/31/A.JPG", "2027/01/01/B.JPG"]
    assert result.folders == ("2026/12/31", "2027/01/01")


@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Pacific/Pago_Pago", "UTC"])
@pytest.mark.parametrize("offset", [None, -660, 840])
def test_the_day_does_not_move_with_the_servers_zone_or_the_files_utc_offset(
    settings: Settings,
    catalogue: Catalogue,
    monkeypatch: pytest.MonkeyPatch,
    zone: str,
    offset: int | None,
) -> None:
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        specs = [
            Spec(
                "DCIM/100TEST/A",
                ShotShape.RENDERED,
                (("DCIM/100TEST/A.JPG", FileKind.RENDERED, "jpeg"),),
                datetime(2026, 12, 1, 23, 59, 0),
                utc_offset_minutes=offset,
            ),
            Spec(
                "DCIM/100TEST/B",
                ShotShape.RENDERED,
                (("DCIM/100TEST/B.JPG", FileKind.RENDERED, "jpeg"),),
                datetime(2026, 12, 2, 0, 1, 0),
                utc_offset_minutes=offset,
            ),
        ]
        uploaded_roll(settings, catalogue, specs=specs)

        archive_roll(catalogue, settings, ROLL)

        assert sorted(final_files(settings)) == ["2026/12/01/A.JPG", "2026/12/02/B.JPG"]
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_shot_with_no_capture_time_goes_by_the_date_in_its_rolls_name(
    settings: Settings, catalogue: Catalogue
) -> None:
    undated = Spec(UNDATED, ShotShape.OTHER, (("MISC/notes.bin", FileKind.OTHER, "bin"),), None)
    uploaded_roll(settings, catalogue, "2025-02-28_scans_03", [undated])

    archive_roll(catalogue, settings, "2025-02-28_scans_03")

    assert sorted(final_files(settings)) == ["2025/02/28/notes.bin"]


@pytest.mark.parametrize("name", ["holiday", "2026-13-45_bad_01", "20261201_x_01", "2026-W01-1"])
def test_a_roll_named_without_a_date_uses_the_utc_date_it_was_created(
    settings: Settings, catalogue: Catalogue, name: str
) -> None:
    undated = Spec(UNDATED, ShotShape.OTHER, (("MISC/notes.bin", FileKind.OTHER, "bin"),), None)
    built = uploaded_roll(settings, catalogue, name, [undated])
    created = built.roll.created_at.astimezone(UTC).date()

    archive_roll(catalogue, settings, name)

    assert roll_day(built.roll) == created
    assert sorted(final_files(settings)) == [f"{created:%Y/%m/%d}/notes.bin"]


def test_capture_day_reads_the_wall_clock_date_and_falls_back_to_the_roll(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    assert capture_day(uploaded.roll, uploaded.shots[LIVE]).isoformat() == "2026-12-01"
    assert capture_day(uploaded.roll, uploaded.shots[VIDEO]).isoformat() == "2026-12-02"
    assert capture_day(uploaded.roll, uploaded.shots[UNDATED]).isoformat() == "2026-12-01"


# --- names ---------------------------------------------------------------------------------


def tag_of(built: Uploaded, first_path: str) -> str:
    return hashlib.sha256(built.contents[first_path]).hexdigest()[:8]


def test_a_name_taken_by_different_content_keeps_both_files_and_suffixes_the_whole_shot(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    other = settings.library / "2026/12/01/IMG_0001.RAF"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"another camera's IMG_0001")
    before = snapshot(settings.library / "2026/12/01/IMG_0001.RAF")
    tag = tag_of(uploaded, "DCIM/100TEST/IMG_0001.JPG")
    places = dict(EXPECTED) | {
        "DCIM/100TEST/IMG_0001.JPG": f"2026/12/01/IMG_0001-{tag}.JPG",
        "DCIM/100TEST/IMG_0001.RAF": f"2026/12/01/IMG_0001-{tag}.RAF",
        "DCIM/100TEST/IMG_0001.RAF.xmp": f"2026/12/01/IMG_0001-{tag}.RAF.xmp",
    }

    archive_roll(catalogue, settings, ROLL)

    assert snapshot(other) == before
    assert final_files(settings) == expected_library(uploaded, places) | {
        "2026/12/01/IMG_0001.RAF": b"another camera's IMG_0001"
    }
    assert_archived(settings, catalogue, uploaded, places)


def test_two_rolls_with_the_same_file_names_on_one_day_both_keep_every_file(
    settings: Settings, catalogue: Catalogue
) -> None:
    first = uploaded_roll(settings, catalogue, "2026-12-01_a_01", SPECS[:1])
    second = uploaded_roll(settings, catalogue, "2026-12-01_b_01", SPECS[:1])

    archive_roll(catalogue, settings, first.name)
    library_after_first = snapshot(settings.library / "2026/12/01")
    archive_roll(catalogue, settings, second.name)

    tag = tag_of(second, "DCIM/100TEST/IMG_0001.JPG")
    now = final_files(settings)
    assert len(now) == 6
    assert now[f"2026/12/01/IMG_0001-{tag}.RAF"] == second.contents["DCIM/100TEST/IMG_0001.RAF"]
    assert now["2026/12/01/IMG_0001.RAF"] == first.contents["DCIM/100TEST/IMG_0001.RAF"]
    after = snapshot(settings.library / "2026/12/01")
    for path, state in library_after_first.items():
        if path != ".":  # the folder itself gained entries
            assert after[path] == state


def test_a_rerun_after_a_collision_picks_the_same_names(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploaded_roll(settings, catalogue, "2026-12-01_a_01", SPECS[:1])
    second = uploaded_roll(settings, catalogue, "2026-12-01_b_01", SPECS[:1])
    archive_roll(catalogue, settings, "2026-12-01_a_01")
    with monkeypatch.context() as patch:
        crash_on(patch, "mark_archived", "before", nth=2)
        with pytest.raises(Crash):
            archive_roll(catalogue, settings, second.name)
    names_after_crash = set(final_files(settings))

    archive_roll(catalogue, settings, second.name)

    tag = tag_of(second, "DCIM/100TEST/IMG_0001.JPG")
    assert names_after_crash <= set(final_files(settings))
    assert sorted(str(r.library_path) for r in records(catalogue, second).values()) == [
        f"2026/12/01/IMG_0001-{tag}.JPG",
        f"2026/12/01/IMG_0001-{tag}.RAF",
        f"2026/12/01/IMG_0001-{tag}.RAF.xmp",
    ]
    assert len(final_files(settings)) == 6


def test_the_same_content_already_in_the_library_is_the_copy_and_is_left_alone(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    already = settings.library / "2026/12/01/IMG_0001.RAF"
    already.parent.mkdir(parents=True)
    already.write_bytes(uploaded.contents["DCIM/100TEST/IMG_0001.RAF"])
    os.utime(already, (MTIME + 500, MTIME + 500))
    before = snapshot(already)
    inode = already.stat().st_ino

    archive_roll(catalogue, settings, ROLL)

    assert snapshot(already) == before
    assert already.stat().st_ino == inode
    assert final_files(settings) == expected_library(uploaded)  # one copy, no suffix
    assert_archived(settings, catalogue, uploaded)


def test_a_file_of_the_same_size_and_other_content_is_not_taken_for_the_copy(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    content = uploaded.contents["DCIM/100TEST/MOV_0003.MP4"]
    lookalike = settings.library / "2026/12/02/MOV_0003.MP4"
    lookalike.parent.mkdir(parents=True)
    lookalike.write_bytes(bytes(reversed(content)))
    tag = tag_of(uploaded, "DCIM/100TEST/MOV_0003.MP4")

    archive_roll(catalogue, settings, ROLL)

    assert lookalike.read_bytes() == bytes(reversed(content))
    assert (settings.library / f"2026/12/02/MOV_0003-{tag}.MP4").read_bytes() == content


def test_a_suffixed_name_that_is_taken_too_gets_the_files_own_checksum(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    content = uploaded.contents["DCIM/100TEST/MOV_0003.MP4"]
    tag = tag_of(uploaded, "DCIM/100TEST/MOV_0003.MP4")
    folder = settings.library / "2026/12/02"
    folder.mkdir(parents=True)
    (folder / "MOV_0003.MP4").write_bytes(b"one")
    (folder / f"MOV_0003-{tag}.MP4").mkdir()  # a folder holds the name: other content

    archive_roll(catalogue, settings, ROLL)

    assert (folder / f"MOV_0003-{tag}-{tag}.MP4").read_bytes() == content
    assert (folder / "MOV_0003.MP4").read_bytes() == b"one"
    assert (folder / f"MOV_0003-{tag}.MP4").is_dir()


def test_a_file_with_every_name_taken_stops_the_archive_and_stays_in_done(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    content = uploaded.contents["DCIM/100TEST/MOV_0003.MP4"]
    full = hashlib.sha256(content).hexdigest()
    folder = settings.library / "2026/12/02"
    folder.mkdir(parents=True)
    for name in ("MOV_0003", f"MOV_0003-{full[:8]}", f"MOV_0003-{full[:8]}-{full[:8]}"):
        (folder / f"{name}.MP4").write_bytes(b"taken")
    (folder / f"MOV_0003-{full[:8]}-{full}.MP4").write_bytes(b"taken")

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert "MOV_0003.MP4" in caught.value.message
    assert "taken by other content" in caught.value.message
    assert caught.value.hint is not None
    assert "30_done is still in place" in caught.value.hint
    assert (settings.done / ROLL / "DCIM/100TEST/MOV_0003.MP4").read_bytes() == content
    assert records(catalogue, uploaded)["DCIM/100TEST/MOV_0003.MP4"].stage is Stage.UPLOADED


def test_two_files_of_one_roll_with_one_name_on_one_day_are_both_kept(
    settings: Settings, catalogue: Catalogue
) -> None:
    # A camera's counter wraps: two folders on the card hold a DSCF0001.JPG from one day.
    specs = [
        Spec(
            f"DCIM/{folder}/DSCF0001",
            ShotShape.RENDERED,
            ((f"DCIM/{folder}/DSCF0001.JPG", FileKind.RENDERED, "jpeg"),),
            taken,
        )
        for folder, taken in (
            ("100TEST", datetime(2026, 12, 1, 9, 0, 0)),
            ("101TEST", datetime(2026, 12, 1, 18, 0, 0)),
        )
    ]
    built = uploaded_roll(settings, catalogue, specs=specs)

    archive_roll(catalogue, settings, ROLL)

    tag = tag_of(built, "DCIM/101TEST/DSCF0001.JPG")
    assert final_files(settings) == {
        "2026/12/01/DSCF0001.JPG": built.contents["DCIM/100TEST/DSCF0001.JPG"],
        f"2026/12/01/DSCF0001-{tag}.JPG": built.contents["DCIM/101TEST/DSCF0001.JPG"],
    }


def test_a_name_that_starts_with_a_dot_gets_its_suffix_at_the_end(
    settings: Settings, catalogue: Catalogue
) -> None:
    spec = Spec("MISC/.hidden", ShotShape.OTHER, (("MISC/.hidden", FileKind.OTHER, "bin"),), None)
    built = uploaded_roll(settings, catalogue, specs=[spec])
    (settings.library / "2026/12/01").mkdir(parents=True)
    (settings.library / "2026/12/01/.hidden").write_bytes(b"taken")

    archive_roll(catalogue, settings, ROLL)

    tag = tag_of(built, "MISC/.hidden")
    assert (settings.library / f"2026/12/01/.hidden-{tag}").read_bytes() == (
        built.contents["MISC/.hidden"]
    )


@pytest.mark.parametrize("mode", ["link", "copy", "rename"])
def test_a_name_that_appears_while_the_file_is_put_there_is_never_replaced(
    settings: Settings,
    catalogue: Catalogue,
    uploaded: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    MODES[mode](monkeypatch)
    real = archive._place
    intruder = settings.library / "2026/12/01/IMG_0001.JPG"

    def place(source: Path, target: Path, record: FileRecord) -> None:
        if target == intruder and not intruder.exists():
            intruder.write_bytes(b"written by something else")
        real(source, target, record)

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_place", place)
        with pytest.raises(ArchiveError) as caught:
            archive_roll(catalogue, settings, ROLL)

    assert intruder.read_bytes() == b"written by something else"
    assert "Nothing was replaced" in caught.value.message
    assert caught.value.hint is not None
    assert str(settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG") in caught.value.hint
    assert f"image-roll archive {ROLL}" in caught.value.hint
    assert (settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG").is_file()
    assert work_files(settings) == []  # the copy made for the lost name is not left behind

    archive_roll(catalogue, settings, ROLL)  # the rerun picks a name again

    tag = tag_of(uploaded, "DCIM/100TEST/IMG_0001.JPG")
    assert intruder.read_bytes() == b"written by something else"
    assert (settings.library / f"2026/12/01/IMG_0001-{tag}.JPG").read_bytes() == (
        uploaded.contents["DCIM/100TEST/IMG_0001.JPG"]
    )
    assert work_files(settings) == []


def test_two_files_of_one_shot_with_one_name_are_both_kept(
    settings: Settings, catalogue: Catalogue
) -> None:
    spec = Spec(
        "MISC/X",
        ShotShape.OTHER,
        (("MISC/a/X.BIN", FileKind.OTHER, "bin"), ("MISC/b/X.BIN", FileKind.OTHER, "bin")),
        None,
    )
    built = uploaded_roll(settings, catalogue, specs=[spec])

    archive_roll(catalogue, settings, ROLL)
    again = archive_roll(catalogue, settings, ROLL)

    tag = tag_of(built, "MISC/a/X.BIN")
    own = tag_of(built, "MISC/b/X.BIN")
    assert final_files(settings) == {
        f"2026/12/01/X-{tag}.BIN": built.contents["MISC/a/X.BIN"],
        f"2026/12/01/X-{tag}-{own}.BIN": built.contents["MISC/b/X.BIN"],
    }
    assert again.status is ArchiveStatus.ALREADY_ARCHIVED


# --- how a file is put in place ------------------------------------------------------------


def across_file_systems(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every hard link between two folders fail the way two file systems do."""
    real = os.link

    def link(source: Any, target: Any, **options: Any) -> None:
        if Path(source).parent != Path(target).parent:
            raise OSError(errno.EXDEV, os.strerror(errno.EXDEV), str(source), None, str(target))
        real(source, target, **options)

    monkeypatch.setattr(os, "link", link)


def without_hard_links(monkeypatch: pytest.MonkeyPatch, code: int = errno.EPERM) -> None:
    """Make every hard link fail the way a file system without them does."""

    def link(source: Any, target: Any, **options: Any) -> None:
        raise OSError(code, os.strerror(code), str(source), None, str(target))

    monkeypatch.setattr(os, "link", link)


MODES: dict[str, Callable[[pytest.MonkeyPatch], None]] = {
    "link": lambda monkeypatch: None,
    "copy": across_file_systems,
    "rename": without_hard_links,
}


@pytest.mark.parametrize("mode", sorted(MODES))
def test_every_way_of_putting_a_file_in_place_archives_the_same_roll(
    settings: Settings,
    catalogue: Catalogue,
    uploaded: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    MODES[mode](monkeypatch)
    inbox_before = snapshot(settings.inbox)

    archive_roll(catalogue, settings, ROLL)

    assert final_files(settings) == expected_library(uploaded)
    assert_archived(settings, catalogue, uploaded)
    assert snapshot(settings.inbox) == inbox_before
    for place in EXPECTED.values():
        assert int((settings.library / place).stat().st_mtime) == MTIME


def test_a_move_across_file_systems_is_found_by_the_error_and_copies_under_a_work_name(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    across_file_systems(monkeypatch)
    named: list[tuple[str, bytes, bool]] = []
    real = archive._name_part

    def name_part(part: Path, target: Path) -> None:
        # The copy is whole and flushed under its work name before the final name exists.
        named.append((part.name, part.read_bytes(), target.exists()))
        real(part, target)

    monkeypatch.setattr(archive, "_name_part", name_part)

    archive_roll(catalogue, settings, ROLL)

    assert len(named) == 7
    for part_name, content, target_existed in named:
        assert part_name.startswith(".") and part_name.endswith(".part")
        assert content in uploaded.contents.values()
        assert target_existed is False
    assert_archived(settings, catalogue, uploaded)


def test_a_rename_that_crosses_file_systems_falls_back_to_the_copy(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    without_hard_links(monkeypatch, errno.EOPNOTSUPP)
    real = Path.rename

    def rename(self: Path, target: Path) -> Path:
        if self.parent != Path(target).parent:
            raise OSError(errno.EXDEV, os.strerror(errno.EXDEV), str(self), None, str(target))
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)

    archive_roll(catalogue, settings, ROLL)

    assert final_files(settings) == expected_library(uploaded)
    assert_archived(settings, catalogue, uploaded)


def test_a_copy_that_does_not_read_back_never_gets_a_final_name(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    across_file_systems(monkeypatch)
    real = archive._copy_to_part

    def damaged(source: Path, part: Path) -> None:
        real(source, part)
        part.write_bytes(part.read_bytes()[:-1] + b"!")

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_copy_to_part", damaged)
        with pytest.raises(ArchiveError) as caught:
            archive_roll(catalogue, settings, ROLL)

    source = settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG"
    assert "did not read back" in caught.value.message
    assert caught.value.hint is not None
    assert f"The copy at {source} is intact" in caught.value.hint
    assert tree(settings.library) == {}  # no final name, and the damaged copy is gone
    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}
    assert {r.stage for r in records(catalogue, uploaded).values()} == {
        Stage.UPLOADED,
        Stage.REJECTED,
    }

    archive_roll(catalogue, settings, ROLL)

    assert_archived(settings, catalogue, uploaded)


def test_a_work_name_left_behind_is_never_written_through(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A crash can leave a work name that is a second name of a file already in the library.
    # Writing to it would change that file.
    across_file_systems(monkeypatch)
    content = uploaded.contents["DCIM/100TEST/MOV_0003.MP4"]
    digest = hashlib.sha256(content).hexdigest()
    folder = settings.library / "2026/12/02"
    folder.mkdir(parents=True)
    precious = folder / "precious.bin"
    precious.write_bytes(b"something already in the library")
    os.link(precious, folder / f".MOV_0003.MP4.{digest[:16]}.part")

    archive_roll(catalogue, settings, ROLL)

    assert precious.read_bytes() == b"something already in the library"
    assert (folder / "MOV_0003.MP4").read_bytes() == content
    assert work_files(settings) == []


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EACCES, errno.EIO])
def test_a_failed_file_operation_stops_the_archive_and_says_which_copy_is_intact(
    settings: Settings,
    catalogue: Catalogue,
    uploaded: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
    code: int,
) -> None:
    def link(source: Any, target: Any, **options: Any) -> None:
        raise OSError(code, os.strerror(code), str(source), None, str(target))

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", link)
        with pytest.raises(ArchiveError) as caught:
            archive_roll(catalogue, settings, ROLL)

    source = settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG"
    assert "DCIM/100TEST/IMG_0001.JPG" in caught.value.message
    assert os.strerror(code) in caught.value.message
    assert caught.value.hint is not None
    assert f"The copy at {source} is still in place" in caught.value.hint
    assert f"image-roll archive {ROLL}" in caught.value.hint
    assert tree(settings.library) == {}
    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}

    archive_roll(catalogue, settings, ROLL)

    assert_archived(settings, catalogue, uploaded)


def test_a_folder_that_cannot_be_flushed_stops_the_archive_before_the_source_goes(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fsync(descriptor: int) -> None:
        raise OSError(errno.EIO, os.strerror(errno.EIO))

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fsync)
        with pytest.raises(ArchiveError):
            archive_roll(catalogue, settings, ROLL)

    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}
    assert {r.stage for r in records(catalogue, uploaded).values()} == {
        Stage.UPLOADED,
        Stage.REJECTED,
    }


def test_a_file_system_that_cannot_flush_folders_at_all_is_tolerated(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fsync(descriptor: int) -> None:
        raise OSError(errno.EINVAL, os.strerror(errno.EINVAL))

    monkeypatch.setattr(os, "fsync", fsync)

    archive_roll(catalogue, settings, ROLL)

    assert_archived(settings, catalogue, uploaded)


def test_the_copy_is_flushed_before_it_is_named_and_the_folder_before_the_catalogue_is_told(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = uploaded_roll(settings, catalogue, specs=SPECS[2:3])  # one file: the video
    across_file_systems(monkeypatch)
    order: list[str] = []
    target = settings.library / "2026/12/02/MOV_0003.MP4"
    real_fsync, real_name = os.fsync, archive._name_part
    real_mark, real_remove = Catalogue.mark_archived, archive._remove_source

    def fsync(descriptor: int) -> None:
        status = os.fstat(descriptor)
        if target.parent.is_dir() and status.st_ino == target.parent.stat().st_ino:
            order.append("flush the day folder")
        elif status.st_size == len(built.contents["DCIM/100TEST/MOV_0003.MP4"]):
            order.append("flush the copy")
        real_fsync(descriptor)

    def name_part(part: Path, final: Path) -> None:
        order.append("name the copy")
        real_name(part, final)

    def mark(self: Catalogue, file_id: int, path: PurePosixPath, *, actor: str) -> FileRecord:
        order.append("tell the catalogue")
        return real_mark(self, file_id, path, actor=actor)

    def remove(source: Path) -> None:
        assert sha256_of(target) == hashlib.sha256(source.read_bytes()).hexdigest()
        order.append("remove the source")
        real_remove(source)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(archive, "_name_part", name_part)
    monkeypatch.setattr(Catalogue, "mark_archived", mark)
    monkeypatch.setattr(archive, "_remove_source", remove)

    archive_roll(catalogue, settings, ROLL)

    assert order.index("flush the copy") < order.index("name the copy")
    named = order.index("name the copy")
    told = order.index("tell the catalogue")
    assert "flush the day folder" in order[named:told]
    assert order[-2:] == ["tell the catalogue", "remove the source"]


def test_a_rename_that_fails_for_another_reason_stops_the_archive_with_the_source_in_place(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    without_hard_links(monkeypatch)

    def rename(self: Path, target: Path) -> Path:
        raise OSError(errno.EACCES, os.strerror(errno.EACCES), str(self), None, str(target))

    monkeypatch.setattr(Path, "rename", rename)

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert os.strerror(errno.EACCES) in caught.value.message
    assert tree(settings.library) == {}
    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}


def test_a_copy_that_cannot_get_its_final_name_stops_the_archive_and_the_rerun_copies_again(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.link

    def link(source: Any, target: Any, **options: Any) -> None:
        code = errno.EXDEV if Path(source).parent != Path(target).parent else errno.EIO
        raise OSError(code, os.strerror(code), str(source), None, str(target))

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", link)
        with pytest.raises(ArchiveError) as caught:
            archive_roll(catalogue, settings, ROLL)

    assert os.strerror(errno.EIO) in caught.value.message
    assert final_files(settings) == {}
    assert len(work_files(settings)) == 1  # a whole copy under its work name, and no final name
    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}
    assert real is os.link

    archive_roll(catalogue, settings, ROLL)

    assert final_files(settings) == expected_library(uploaded)
    assert_archived(settings, catalogue, uploaded)


def test_an_error_after_a_rename_says_the_file_is_in_the_library(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without hard links the file is renamed, so its 30_done name is gone at once.
    without_hard_links(monkeypatch)
    real = archive._sync_folder
    target = settings.library / "2026/12/01/IMG_0001.JPG"

    def failing(folder: Path) -> None:
        if target.exists():
            raise OSError(errno.EIO, os.strerror(errno.EIO), str(folder))
        real(folder)

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_sync_folder", failing)
        with pytest.raises(ArchiveError) as caught:
            archive_roll(catalogue, settings, ROLL)

    assert caught.value.hint is not None
    assert f"The file is at {target}, and its copy in 30_done is gone" in caught.value.hint
    assert target.read_bytes() == uploaded.contents["DCIM/100TEST/IMG_0001.JPG"]
    assert_every_kept_file_is_whole_somewhere(settings, uploaded)

    archive_roll(catalogue, settings, ROLL)

    assert_archived(settings, catalogue, uploaded)


def test_a_library_folder_that_does_not_exist_yet_is_made(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    settings.library.rmdir()

    archive_roll(catalogue, settings, ROLL)

    assert_archived(settings, catalogue, uploaded)


def test_a_file_where_a_day_folder_belongs_stops_the_archive_and_is_left_alone(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    (settings.library / "2026").write_bytes(b"not a folder")

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert (settings.library / "2026").read_bytes() == b"not a folder"
    assert caught.value.hint is not None
    assert "Every kept file is whole" in caught.value.hint
    assert "nothing in the library was replaced" in caught.value.hint
    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}


def test_a_done_folder_that_cannot_be_removed_is_an_error_after_every_file_is_archived(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    def rmdir(self: Path) -> None:
        raise OSError(errno.EACCES, os.strerror(errno.EACCES), str(self))

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rmdir", rmdir)
        with pytest.raises(ArchiveError) as caught:
            archive_roll(catalogue, settings, ROLL)

    assert f"Couldn't finish archiving roll '{ROLL}'" in caught.value.message
    assert caught.value.hint is not None
    assert "Every kept file is whole" in caught.value.hint
    assert final_files(settings) == expected_library(uploaded)

    result = archive_roll(catalogue, settings, ROLL)

    assert result.status is ArchiveStatus.ARCHIVED  # it cleared what was left
    assert_archived(settings, catalogue, uploaded)
    assert len([e for e in catalogue.events() if e.action == ROLL_ARCHIVED]) == 1


# --- a crash at each step ------------------------------------------------------------------


def crash_on(monkeypatch: pytest.MonkeyPatch, step: str, when: str, *, nth: int = 2) -> None:
    """Make the ``nth`` call of one step of the archive die before or after its work."""
    owner: Any = Catalogue if step == "mark_archived" else archive
    real = getattr(owner, step)
    calls = 0

    def dying(*args: Any, **options: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == nth and when == "before":
            raise Crash(f"before {step}")
        result = real(*args, **options)
        if calls == nth and when == "after":
            raise Crash(f"after {step}")
        return result

    monkeypatch.setattr(owner, step, dying)


def crash_while_copying(monkeypatch: pytest.MonkeyPatch, *, nth: int = 2) -> None:
    """Make the ``nth`` copy die with half of the file under its work name."""
    calls = 0
    real = archive._copy_to_part

    def dying(source: Path, part: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == nth:
            content = source.read_bytes()
            part.write_bytes(content[: len(content) // 2])
            raise Crash("while copying")
        real(source, part)

    monkeypatch.setattr(archive, "_copy_to_part", dying)


def crash_after_the_work_copy_is_named(monkeypatch: pytest.MonkeyPatch, *, nth: int = 2) -> None:
    """Die right after a work copy got its final name, before the work name is removed."""
    calls = 0
    real = os.link

    def dying(source: Any, target: Any, **options: Any) -> None:
        nonlocal calls
        real(source, target, **options)
        if str(source).endswith(".part"):
            calls += 1
            if calls == nth:
                raise Crash("after the work copy was named")

    monkeypatch.setattr(os, "link", dying)


#: Every step of the archive of one file, and of the roll, that a kill can follow or precede.
STEPS: dict[str, Callable[[pytest.MonkeyPatch], None]] = {
    "after the day folder is made": lambda m: crash_on(m, "_make_folder", "after"),
    "after the source is checked": lambda m: crash_on(m, "_check_source", "after"),
    "after the file is put in place": lambda m: crash_on(m, "_place", "after"),
    "after the folder is flushed": lambda m: crash_on(m, "mark_archived", "before"),
    "after the catalogue is told": lambda m: crash_on(m, "mark_archived", "after"),
    "after the source is removed": lambda m: crash_on(m, "_remove_source", "after"),
    "before the done folder is tidied": lambda m: crash_on(m, "_tidy_done", "before", nth=1),
    "after the done folder is tidied": lambda m: crash_on(m, "_tidy_done", "after", nth=1),
}
#: The steps only a copy across file systems has.
COPY_STEPS: dict[str, Callable[[pytest.MonkeyPatch], None]] = {
    "while the copy is written": crash_while_copying,
    "after the copy is written": lambda m: crash_on(m, "_copy_to_part", "after"),
    "after the copy got its final name": crash_after_the_work_copy_is_named,
    "after the work name is removed": lambda m: crash_on(m, "_name_part", "after"),
}
CRASHES: list[tuple[str, str]] = [
    *((mode, step) for mode in sorted(MODES) for step in STEPS),
    *(("copy", step) for step in COPY_STEPS),
]


def assert_every_kept_file_is_whole_somewhere(settings: Settings, built: Uploaded) -> None:
    """The safety rule: each kept file is whole in ``30_done`` or under a final library name."""
    in_done = tree(settings.done / built.name)
    in_library = set(final_files(settings).values())
    for path in built.kept:
        content = built.contents[path]
        assert in_done.get(path) == content or content in in_library, path
    # No final name ever holds part of a file.
    assert in_library <= set(built.contents.values())


@pytest.mark.parametrize(("mode", "step"), CRASHES, ids=[f"{m}: {s}" for m, s in CRASHES])
def test_a_kill_at_each_step_loses_nothing_and_a_rerun_finishes(
    settings: Settings,
    catalogue: Catalogue,
    uploaded: Uploaded,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    step: str,
) -> None:
    MODES[mode](monkeypatch)
    inbox_before = snapshot(settings.inbox)
    with monkeypatch.context() as patch:
        {**STEPS, **COPY_STEPS}[step](patch)
        with pytest.raises(Crash):
            archive_roll(catalogue, settings, ROLL)

    assert_every_kept_file_is_whole_somewhere(settings, uploaded)
    library_after_crash = final_files(settings)

    result = archive_roll(catalogue, settings, ROLL)

    assert final_files(settings) == expected_library(uploaded)  # every file's bytes
    assert library_after_crash.items() <= final_files(settings).items()
    assert_archived(settings, catalogue, uploaded)
    assert snapshot(settings.inbox) == inbox_before
    assert result.files_in_library == 7
    assert result.done_removed is True


def test_a_kill_after_the_catalogue_is_told_leaves_both_copies_and_the_rerun_checks_first(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        crash_on(patch, "mark_archived", "after", nth=1)
        with pytest.raises(Crash):
            archive_roll(catalogue, settings, ROLL)
    record = records(catalogue, uploaded)["DCIM/100TEST/IMG_0001.JPG"]
    source = settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG"
    target = settings.library / "2026/12/01/IMG_0001.JPG"
    assert record.stage is Stage.ARCHIVED
    assert source.read_bytes() == target.read_bytes()
    target.unlink()
    target.write_bytes(b"rotted")  # the library copy went bad before the rerun

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert source.read_bytes() == uploaded.contents["DCIM/100TEST/IMG_0001.JPG"]
    assert target.read_bytes() == b"rotted"  # not replaced, not removed
    assert str(target) in caught.value.message
    assert f"The copy at {source} was left in place" in caught.value.message
    assert caught.value.hint is not None
    assert record.sha256 in caught.value.hint


def test_a_second_run_changes_nothing_in_the_library(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    archive_roll(catalogue, settings, ROLL)
    library_before = snapshot(settings.library)
    events = len(catalogue.events())
    inbox_before = snapshot(settings.inbox)

    result = archive_roll(catalogue, settings, ROLL)

    assert snapshot(settings.library) == library_before  # names, bytes, modes and times
    assert snapshot(settings.inbox) == inbox_before
    assert len(catalogue.events()) == events
    assert result.status is ArchiveStatus.ALREADY_ARCHIVED
    assert result.files_archived == 0
    assert result.files_in_library == 7
    assert "Nothing was changed" in result.message


def test_a_rerun_after_a_crash_changes_no_file_an_earlier_run_put_in_the_library(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        crash_on(patch, "_place", "before", nth=4)
        with pytest.raises(Crash):
            archive_roll(catalogue, settings, ROLL)
    files_before = {
        path: state
        for path, state in snapshot(settings.library).items()
        if state[2] is not None  # files only: a folder's time moves when it gains a name
    }
    assert len(files_before) == 3

    archive_roll(catalogue, settings, ROLL)

    after = snapshot(settings.library)
    assert {path: after[path] for path in files_before} == files_before


# --- a source that cannot be trusted -------------------------------------------------------


def test_a_damaged_copy_in_done_is_never_put_in_the_library(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    source = settings.done / ROLL / "DCIM/100TEST/IMG_0002.MOV"
    source.write_bytes(uploaded.contents["DCIM/100TEST/IMG_0002.MOV"][:-1] + b"!")
    original = settings.inbox / ROLL / "DCIM/100TEST/IMG_0002.MOV"

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert "DCIM/100TEST/IMG_0002.MOV" in caught.value.message
    assert "does not match its checksum" in caught.value.message
    assert "Nothing was put in the library for it" in caught.value.message
    assert caught.value.hint is not None
    assert f"The original at {original} is not touched by the archive" in caught.value.hint
    assert f"cp {original} {source}" in caught.value.hint
    assert f"image-roll archive {ROLL}" in caught.value.hint
    assert "IMG_0002.MOV" not in "".join(tree(settings.library))
    now = records(catalogue, uploaded)
    assert now["DCIM/100TEST/IMG_0002.MOV"].stage is Stage.UPLOADED
    # The files before it are archived and stay so. The next run carries on from there.
    assert now["DCIM/100TEST/IMG_0001.RAF"].stage is Stage.ARCHIVED

    source.write_bytes(uploaded.contents["DCIM/100TEST/IMG_0002.MOV"])
    archive_roll(catalogue, settings, ROLL)

    assert_archived(settings, catalogue, uploaded)


def test_a_file_missing_from_done_and_from_the_library_stops_the_archive(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    source = settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG"
    source.unlink()

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert f"{source} is missing" in caught.value.message
    assert caught.value.hint is not None
    assert str(settings.inbox / ROLL / "DCIM/100TEST/IMG_0001.JPG") in caught.value.hint
    assert tree(settings.library) == {}


def test_a_link_in_done_is_not_taken_for_the_copy(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    source = settings.done / ROLL / "DCIM/100TEST/IMG_0001.JPG"
    source.unlink()
    source.symlink_to(settings.inbox / ROLL / "DCIM/100TEST/IMG_0001.JPG")

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert "is not a regular file" in caught.value.message
    assert tree(settings.library) == {}


# --- what is left in 30_done ---------------------------------------------------------------


def test_the_markers_and_the_empty_folders_go_and_nothing_else(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    done = settings.done / ROLL
    for name in immich_go.MARKERS:
        (done / name).write_text("left by an upload\n")

    result = archive_roll(catalogue, settings, ROLL)

    assert not done.exists()
    assert settings.done.is_dir()
    assert result.done_removed is True


def test_a_file_the_catalogue_does_not_list_is_left_with_its_folder_and_named(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    done = settings.done / ROLL
    (done / "DCIM/100TEST/notes-by-hand.txt").write_text("the only record of something\n")

    result = archive_roll(catalogue, settings, ROLL)

    assert tree(done) == {"DCIM/100TEST/notes-by-hand.txt": b"the only record of something\n"}
    assert not (done / "MISC").exists()  # an empty folder still goes
    assert result.status is ArchiveStatus.ARCHIVED
    assert result.done_removed is False
    assert result.left_in_done == ("DCIM/100TEST/notes-by-hand.txt",)
    assert str(done) in result.message
    assert "notes-by-hand.txt" in result.message
    assert final_files(settings) == expected_library(uploaded)
    (summary,) = [e for e in catalogue.events() if e.action == ROLL_ARCHIVED]
    assert summary.detail["done_removed"] is False

    again = archive_roll(catalogue, settings, ROLL)

    assert again.status is ArchiveStatus.ALREADY_ARCHIVED
    assert again.left_in_done == ("DCIM/100TEST/notes-by-hand.txt",)
    assert "notes-by-hand.txt" in again.message
    assert len([e for e in catalogue.events() if e.action == ROLL_ARCHIVED]) == 1


def test_a_rejected_files_copy_found_in_done_is_left_alone(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    stray = settings.done / ROLL / "DCIM/100TEST/IMG_0005.JPG"
    stray.write_bytes(uploaded.contents["DCIM/100TEST/IMG_0005.JPG"])

    result = archive_roll(catalogue, settings, ROLL)

    assert stray.is_file()
    assert result.left_in_done == ("DCIM/100TEST/IMG_0005.JPG",)


def test_the_archive_and_upload_agree_on_the_marker_names() -> None:
    assert set(archive.MARKERS) == set(immich_go.MARKERS)


# --- which rolls ---------------------------------------------------------------------------


@pytest.mark.parametrize("state", [RollState.INGESTED, RollState.ANALYSED, RollState.APPROVED])
def test_a_roll_whose_upload_is_not_recorded_is_refused_and_nothing_moves(
    settings: Settings, catalogue: Catalogue, state: RollState
) -> None:
    draft = ShotDraft(
        key="A",
        shape=ShotShape.RENDERED,
        files=(
            ScannedFile(
                PurePosixPath("A.JPG"),
                1,
                hashlib.sha256(b"a").hexdigest(),
                FileKind.RENDERED,
                "jpeg",
            ),
        ),
    )
    roll = catalogue.create_roll(ROLL, "test", [draft], actor="test")
    if state is not RollState.INGESTED:
        catalogue.set_roll_state(roll.id, state, actor="test")
    (settings.done / ROLL).mkdir()
    (settings.done / ROLL / "A.JPG").write_bytes(b"a")

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert "its upload is not recorded" in caught.value.message
    assert f"'{state}'" in caught.value.message
    assert "Nothing was changed" in caught.value.message
    assert caught.value.hint is not None
    step = "image-roll upload" if state is RollState.APPROVED else "image-roll promote"
    assert f"{step} {ROLL}" in caught.value.hint
    assert tree(settings.library) == {}
    assert (settings.done / ROLL / "A.JPG").read_bytes() == b"a"


def test_a_roll_with_nothing_kept_has_nothing_to_archive(
    settings: Settings, catalogue: Catalogue
) -> None:
    not_kept = [spec for spec in SPECS if spec.not_kept]
    inbox = settings.inbox / ROLL
    inbox.mkdir()
    draft = ShotDraft(
        key=not_kept[0].key,
        shape=not_kept[0].shape,
        files=(
            ScannedFile(
                PurePosixPath("A.JPG"),
                1,
                hashlib.sha256(b"a").hexdigest(),
                FileKind.RENDERED,
                "jpeg",
            ),
        ),
    )
    roll = catalogue.create_roll(ROLL, "test", [draft], actor="test")
    catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
    (shot,) = catalogue.list_shots(roll.id)
    catalogue.move_shot_files(shot.id, Stage.REJECTED, actor="test")
    catalogue.set_roll_state(roll.id, RollState.NOTHING_KEPT, actor="test")

    result = archive_roll(catalogue, settings, ROLL)

    assert result.status is ArchiveStatus.NOTHING_TO_ARCHIVE
    assert "no kept file" in result.message
    assert tree(settings.library) == {}


def test_an_uploaded_roll_whose_every_file_is_rejected_has_nothing_to_archive(
    settings: Settings, catalogue: Catalogue
) -> None:
    # How promote records a confirmed roll with nothing kept until the close unit changes it.
    uploaded_roll(settings, catalogue, specs=[spec for spec in SPECS if spec.not_kept])
    events = len(catalogue.events())

    result = archive_roll(catalogue, settings, ROLL)

    assert result.status is ArchiveStatus.NOTHING_TO_ARCHIVE
    assert tree(settings.library) == {}
    assert len(catalogue.events()) == events


def test_a_closed_roll_is_already_archived_and_nothing_is_touched(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    archive_roll(catalogue, settings, ROLL)
    catalogue.close_roll(uploaded.roll.id, actor="test")
    library_before = snapshot(settings.library)

    result = archive_roll(catalogue, settings, ROLL)

    assert result.status is ArchiveStatus.ALREADY_ARCHIVED
    assert "closed" in result.message
    assert snapshot(settings.library) == library_before


def test_an_unknown_roll_is_the_catalogues_error(settings: Settings, catalogue: Catalogue) -> None:
    with pytest.raises(UnknownRollError):
        archive_roll(catalogue, settings, "2026-12-01_nobody_01")


# --- one archive at a time -----------------------------------------------------------------


def test_a_second_archive_waits_for_the_one_that_holds_the_lock(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    holder = os.open(settings.archive_lock, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(holder, fcntl.LOCK_EX)
    outcome: list[ArchiveStatus] = []

    def run() -> None:
        with Catalogue.open(settings.catalogue_db) as own:  # one thread per Catalogue
            outcome.append(archive_roll(own, settings, ROLL).status)

    thread = threading.Thread(target=run)
    try:
        thread.start()
        thread.join(0.3)
        assert thread.is_alive()
        assert tree(settings.library) == {}
    finally:
        os.close(holder)  # the lock ends with its holder
        thread.join(20)

    assert outcome == [ArchiveStatus.ARCHIVED]
    assert settings.archive_lock.is_file()


def test_a_lock_file_that_cannot_be_made_is_an_error_with_everything_in_place(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    settings.archive_lock.mkdir()

    with pytest.raises(ArchiveError) as caught:
        archive_roll(catalogue, settings, ROLL)

    assert "a file operation failed" in caught.value.message
    assert caught.value.hint is not None
    assert "nothing in the library was replaced" in caught.value.hint
    assert tree(settings.done / ROLL) == {p: uploaded.contents[p] for p in uploaded.kept}


# --- reading the library -------------------------------------------------------------------


def test_library_file_is_the_recorded_path_under_the_library(
    settings: Settings, catalogue: Catalogue, uploaded: Uploaded
) -> None:
    before = records(catalogue, uploaded)["DCIM/100TEST/IMG_0001.RAF"]
    with pytest.raises(ArchiveError) as caught:
        library_file(settings, before)
    assert "'uploaded'" in caught.value.message

    archive_roll(catalogue, settings, ROLL)

    record = records(catalogue, uploaded)["DCIM/100TEST/IMG_0001.RAF"]
    assert library_file(settings, record) == settings.library / "2026/12/01/IMG_0001.RAF"


@pytest.mark.parametrize(
    ("damage", "said"),
    [
        (lambda path: path.unlink(), "is missing"),
        (lambda path: path.write_bytes(path.read_bytes() + b"more"), "bytes where the catalogue"),
        (lambda path: path.write_bytes(bytes(reversed(path.read_bytes()))), "does not match"),
        (lambda path: (path.unlink(), path.mkdir()), "is not a regular file"),
    ],
)
def test_verify_library_copy_names_a_copy_that_cannot_be_trusted(
    settings: Settings,
    catalogue: Catalogue,
    uploaded: Uploaded,
    damage: Callable[[Path], object],
    said: str,
) -> None:
    archive_roll(catalogue, settings, ROLL)
    record = records(catalogue, uploaded)["DCIM/100TEST/IMG_0001.RAF"]
    target = settings.library / "2026/12/01/IMG_0001.RAF"
    assert verify_library_copy(settings, record) == target
    damage(target)

    with pytest.raises(ArchiveError) as caught:
        verify_library_copy(settings, record)

    assert str(target) in caught.value.message
    assert said in caught.value.message
    assert caught.value.hint is not None
    assert record.sha256 in caught.value.hint
