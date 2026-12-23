from __future__ import annotations

import os
import shutil
import time
from datetime import datetime
from pathlib import Path, PurePosixPath

import pillow_heif
import pytest
from PIL import Image

from image_roll.catalogue.models import FileKind, FileMetadata, ShotShape
from tests.support.rolls import (
    BASE_TIME,
    LIVE_PHOTO_ID,
    FakeMetadataReader,
    make_card,
    tree_snapshot,
    write_jpeg,
)


def test_the_card_holds_every_shot_shape_and_every_file_kind(tmp_path: Path) -> None:
    card = make_card(tmp_path)

    assert {shot.shape for shot in card.expected_shots} == set(ShotShape)
    assert {file.kind for file in card.files} == set(FileKind)
    assert {file.format for file in card.files} >= {"jpeg", "heic", "raf", "mov", "mp4", "xmp"}


def test_every_card_file_is_on_disk_and_in_exactly_one_expected_shot(tmp_path: Path) -> None:
    card = make_card(tmp_path)

    on_disk = {PurePosixPath(path) for path in tree_snapshot(card.root)}
    in_shots = [rel_path for shot in card.expected_shots for rel_path in shot.rel_paths]

    assert on_disk == set(card.rel_paths)
    assert sorted(in_shots) == sorted(card.rel_paths)
    assert all(shot.primary in shot.rel_paths for shot in card.expected_shots)
    assert len({shot.key for shot in card.expected_shots}) == len(card.expected_shots)


def test_the_card_has_the_cases_later_units_rely_on(tmp_path: Path) -> None:
    card = make_card(tmp_path)

    names = {path.name for path in card.rel_paths}
    assert {"IMG_0005.xmp", "IMG_0008.RAF.xmp", "IMG_0010.AAE"} <= names
    assert len([path for path in card.rel_paths if path.name == "IMG_0001.JPG"]) == 2
    live = card.shots_of(ShotShape.LIVE_PHOTO)
    assert [shot.key for shot in live] == ["DCIM/100MEDIA/IMG_0011"]
    assert card.shot("DCIM/100MEDIA/IMG_0013").shape is ShotShape.RENDERED
    assert card.shot("DCIM/100MEDIA/IMG_0013~2").shape is ShotShape.VIDEO
    burst = [file.metadata.capture_time for file in card.files if file.format == "jpeg"][:4]
    assert burst == [BASE_TIME.replace(microsecond=us) for us in (0, 250_000, 500_000, 750_000)]


def test_the_card_is_the_same_for_the_same_seed_and_small(tmp_path: Path) -> None:
    # Most tests make a card, so it must stay cheap: about 0.03 s of work. The work is counted, not
    # the time on the clock, which a busy machine stretches, and the cheapest of three stands.
    work: list[float] = []
    for name in ("a", "b", "c"):
        started = time.process_time()
        make_card(tmp_path / name, seed=7)
        work.append(time.process_time() - started)

    first, second = tree_snapshot(tmp_path / "a"), tree_snapshot(tmp_path / "b")

    assert first == second
    assert sum(size for size, _, _ in first.values()) < 100_000
    assert min(work) < 1.0


def test_every_file_has_its_own_bytes_and_a_new_seed_changes_them_all(tmp_path: Path) -> None:
    zero = {digest for _, digest, _ in tree_snapshot(make_card(tmp_path / "0").root).values()}
    one = {
        digest for _, digest, _ in tree_snapshot(make_card(tmp_path / "1", seed=1).root).values()
    }

    assert len(zero) == len(make_card(tmp_path / "again").files)
    assert not zero & one


def test_rendered_files_are_real_images_that_differ(tmp_path: Path) -> None:
    card = make_card(tmp_path)
    pillow_heif.register_heif_opener()
    pictures: set[bytes] = set()

    for file in card.files:
        if file.kind is not FileKind.RENDERED:
            continue
        with Image.open(card.path(file.rel_path)) as image:
            image.load()
            assert image.size == (file.metadata.width, file.metadata.height)
            pictures.add(image.convert("RGB").tobytes())

    assert len(pictures) == 12


def test_scanned_files_carry_the_size_checksum_and_metadata(tmp_path: Path) -> None:
    card = make_card(tmp_path)
    snapshot = tree_snapshot(card.root)

    scanned = card.scanned_files()

    assert [file.rel_path for file in scanned] == list(card.rel_paths)
    for file, described in zip(scanned, card.files, strict=True):
        size, digest, _ = snapshot[file.rel_path.as_posix()]
        assert (file.size, file.sha256) == (size, digest)
        assert (file.kind, file.format, file.metadata) == (
            described.kind,
            described.format,
            described.metadata,
        )


def test_the_fake_reader_finds_card_files_wherever_they_were_copied(tmp_path: Path) -> None:
    card = make_card(tmp_path / "card")
    copy = tmp_path / "photos" / "00_inbox" / ".incoming" / "2026-12-11_ec-1_01"
    shutil.copytree(card.root, copy)
    first = copy / "DCIM/100MEDIA/IMG_0001.JPG"
    second = copy / "DCIM/101MEDIA/IMG_0001.JPG"
    live = copy / "DCIM/100MEDIA/IMG_0011.MOV"
    stranger = copy / "DCIM/100MEDIA/NEW_FILE.JPG"

    result = card.metadata_reader.read([first, second, live, stranger])

    assert list(result) == [first, second, live, stranger]
    assert result[first].capture_time == BASE_TIME
    assert result[second].capture_time == datetime(2026, 12, 11, 11, 0, 0)
    assert result[live].content_identifier == LIVE_PHOTO_ID
    assert result[live].duration_seconds == 2.5
    assert result[stranger] == FileMetadata()
    assert card.metadata_reader.calls == [(first, second, live, stranger)]


def test_the_fake_reader_matches_a_bare_file_name_when_it_is_unambiguous(tmp_path: Path) -> None:
    card = make_card(tmp_path / "card")

    flat = tmp_path / "flat" / "IMG_0012.MP4"

    assert card.metadata_reader.read([flat])[flat].codec == "avc1"


def test_the_fake_reader_refuses_to_guess_between_two_card_files(tmp_path: Path) -> None:
    card = make_card(tmp_path / "card")

    with pytest.raises(LookupError, match="more than one card file"):
        card.metadata_reader.read([tmp_path / "flat" / "IMG_0001.JPG"])


def test_the_fake_reader_learns_added_files() -> None:
    reader = FakeMetadataReader()
    added = FileMetadata(make="Added")

    reader.add("DCIM/100MEDIA/NEW_FILE.JPG", added)
    reader.add("DCIM/100MEDIA/NEW_FILE.JPG", FileMetadata(make="Replaced"))

    path = Path("/anywhere/DCIM/100MEDIA/NEW_FILE.JPG")
    assert reader.read([path])[path].make == "Replaced"


def test_a_snapshot_changes_when_a_file_is_edited_touched_added_or_removed(
    tmp_path: Path,
) -> None:
    card = make_card(tmp_path)
    before = tree_snapshot(card.root)
    target = card.path("DCIM/100MEDIA/IMG_0009.JPG")

    assert tree_snapshot(card.root) == before, "reading must not change the snapshot"

    stat = target.stat()
    os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1))
    assert tree_snapshot(card.root) != before
    os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert tree_snapshot(card.root) == before

    write_jpeg(card.path("DCIM/100MEDIA/IMG_0100.JPG"), seed="new")
    assert set(tree_snapshot(card.root)) - set(before) == {"DCIM/100MEDIA/IMG_0100.JPG"}

    target.unlink()
    assert "DCIM/100MEDIA/IMG_0009.JPG" not in tree_snapshot(card.root)


def test_card_files_carry_the_capture_time_as_their_modification_time(tmp_path: Path) -> None:
    card = make_card(tmp_path)

    # 10:00:00.25 local at UTC+1 is 09:00:00.25 UTC.
    mtime_ns = card.path("DCIM/100MEDIA/IMG_0002.JPG").stat().st_mtime_ns

    assert mtime_ns == 1_796_979_600_250_000_000
