"""``ingest/copy.py``: hash a file, and copy one with verification."""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
from pathlib import Path

import pytest

from image_roll.ingest import copy as copy_module
from image_roll.ingest.copy import (
    UNFINISHED_SUFFIX,
    OnChunk,
    copy_verified,
    finish_copy,
    hash_file,
    start_copy,
)
from image_roll.ingest.errors import DestinationError, SourceReadError, VerificationError
from tests.ingest.support import Crash, FailingReader, entries

DATA = bytes(range(256)) * 40  # 10 240 bytes
DIGEST = hashlib.sha256(DATA).hexdigest()
MTIME_NS = 1_765_447_200_250_000_000


@pytest.fixture
def original(tmp_path: Path) -> Path:
    """A source file with a known modification time, read-only like a file on a card."""
    path = tmp_path / "card" / "DCIM" / "IMG_0001.RAF"
    path.parent.mkdir(parents=True)
    path.write_bytes(DATA)
    os.utime(path, ns=(MTIME_NS, MTIME_NS))
    path.chmod(0o444)
    path.parent.chmod(0o555)
    return path


@pytest.fixture
def small_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read in 1 kB pieces so that a small file takes several reads."""
    monkeypatch.setattr(copy_module, "CHUNK", 1024)


def corrupting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Flip one byte of every copy after it is written and before it is verified."""
    real = copy_module._write_copy

    def write_then_corrupt(
        source: Path, destination: Path, on_chunk: OnChunk | None = None
    ) -> tuple[str, int]:
        result = real(source, destination, on_chunk)
        data = bytearray(destination.read_bytes())
        data[100] ^= 0xFF
        destination.write_bytes(data)
        return result

    monkeypatch.setattr(copy_module, "_write_copy", write_then_corrupt)


def test_hash_file_gives_the_sha256_and_the_size(original: Path, small_chunks: None) -> None:
    assert hash_file(original) == (DIGEST, len(DATA))


def test_hash_file_tells_progress_each_piece_it_reads(original: Path, small_chunks: None) -> None:
    sizes: list[int] = []

    hash_file(original, on_chunk=sizes.append)

    assert sizes == [1024] * 10


def test_a_copy_tells_progress_each_chunk_written_and_each_chunk_read_back_as_zero(
    tmp_path: Path, original: Path, small_chunks: None
) -> None:
    sizes: list[int] = []

    copy_verified(original, tmp_path / "work" / "IMG_0001.RAF", on_chunk=sizes.append)

    # Ten chunks counted as they are written, then ten reads of the copy that only show the
    # run is alive: the bytes are counted once.
    assert sizes == [1024] * 10 + [0] * 10


def test_hash_file_of_an_empty_file(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.touch()

    assert hash_file(empty) == (hashlib.sha256(b"").hexdigest(), 0)


def test_hash_file_does_not_follow_a_symlink(tmp_path: Path, original: Path) -> None:
    link = tmp_path / "link.raf"
    link.symlink_to(original)

    with pytest.raises(OSError):
        hash_file(link)


def test_copy_verified_copies_the_bytes_and_keeps_the_modification_time(
    tmp_path: Path, original: Path, small_chunks: None
) -> None:
    destination = tmp_path / "work" / "DCIM" / "IMG_0001.RAF"

    copied = copy_verified(original, destination)

    assert (copied.sha256, copied.size) == (DIGEST, len(DATA))
    assert destination.read_bytes() == DATA
    assert destination.stat().st_mtime_ns == MTIME_NS


def test_a_copy_reads_the_source_once(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checksum comes from the bytes as they are written: no read of the card before."""
    real = copy_module._open_source
    opened: list[Path] = []

    def counting(path: Path) -> object:
        opened.append(path)
        return real(path)

    monkeypatch.setattr(copy_module, "_open_source", counting)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    copied = copy_verified(original, destination)

    assert opened.count(original) == 1
    assert copied.sha256 == DIGEST


def test_copy_verified_leaves_the_source_as_it_was(tmp_path: Path, original: Path) -> None:
    before = (original.read_bytes(), original.stat().st_mtime_ns, original.stat().st_mode)

    copy_verified(original, tmp_path / "work" / "IMG_0001.RAF")

    assert (original.read_bytes(), original.stat().st_mtime_ns, original.stat().st_mode) == before
    assert [path.name for path in original.parent.iterdir()] == ["IMG_0001.RAF"]


def test_copy_verified_never_replaces_an_existing_file(tmp_path: Path, original: Path) -> None:
    destination = tmp_path / "work" / "IMG_0001.RAF"
    destination.parent.mkdir()
    destination.write_bytes(b"already here")

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert destination.read_bytes() == b"already here"
    assert str(destination) in caught.value.message
    assert "already exists" in caught.value.message
    assert caught.value.hint


def test_a_copy_carries_a_name_that_marks_it_unfinished_until_it_is_verified(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "work" / "IMG_0001.RAF"
    seen: list[list[str]] = []
    real_fsync, real_read_back = os.fsync, copy_module._read_back

    def flushing(descriptor: int) -> None:
        seen.append(entries(destination.parent))
        real_fsync(descriptor)

    def reading_back(path: Path, on_chunk: OnChunk | None = None) -> str:
        seen.append(entries(destination.parent))
        return real_read_back(path, on_chunk)

    monkeypatch.setattr(os, "fsync", flushing)
    monkeypatch.setattr(copy_module, "_read_back", reading_back)

    copy_verified(original, destination)

    # While it is written and while it is read back, the bytes sit under the unfinished name.
    assert seen == [[f"IMG_0001.RAF{UNFINISHED_SUFFIX}"]] * 2
    assert entries(destination.parent) == ["IMG_0001.RAF"]
    assert destination.read_bytes() == DATA
    assert destination.stat().st_mtime_ns == MTIME_NS


def test_a_copy_killed_midway_leaves_only_a_file_marked_unfinished(
    tmp_path: Path, original: Path, small_chunks: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def killed(descriptor: int) -> None:
        raise Crash

    def no_cleanup(self: Path, missing_ok: bool = False) -> None:
        raise OSError(errno.EIO, "a killed process cleans nothing up")

    monkeypatch.setattr(os, "fsync", killed)
    monkeypatch.setattr(Path, "unlink", no_cleanup)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    with pytest.raises(Crash):
        copy_verified(original, destination, sha256=DIGEST)

    assert entries(destination.parent) == [f"IMG_0001.RAF{UNFINISHED_SUFFIX}"]


def test_an_unfinished_copy_already_in_the_way_is_never_replaced(
    tmp_path: Path, original: Path
) -> None:
    destination = tmp_path / "work" / "IMG_0001.RAF"
    stray = destination.with_name(destination.name + UNFINISHED_SUFFIX)
    stray.parent.mkdir()
    stray.write_bytes(b"left by something else")

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(stray) in caught.value.message
    assert "already exists" in caught.value.message
    assert stray.read_bytes() == b"left by something else"
    assert not destination.exists()


def test_a_file_that_takes_the_name_during_the_copy_is_never_replaced(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = copy_module._read_back
    destination = tmp_path / "work" / "IMG_0001.RAF"

    def someone_writes_meanwhile(path: Path, on_chunk: OnChunk | None = None) -> str:
        destination.write_bytes(b"put here by another program")
        return real(path, on_chunk)

    monkeypatch.setattr(copy_module, "_read_back", someone_writes_meanwhile)

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(destination) in caught.value.message
    assert "already exists" in caught.value.message
    assert entries(destination.parent) == ["IMG_0001.RAF"]
    assert destination.read_bytes() == b"put here by another program"


def test_a_verified_copy_that_cannot_get_its_name_is_a_destination_error_and_is_removed(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(self: Path, target: Path) -> Path:
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(Path, "rename", refused)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(destination) in caught.value.message
    assert "Permission denied" in caught.value.message
    assert entries(destination.parent) == []  # no copy, finished or not


def test_a_copy_corrupted_before_verification_is_refused_and_removed(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    corrupting(monkeypatch)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    with pytest.raises(VerificationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(original) in caught.value.message
    assert f"the copy at {destination} does not match the source" in caught.value.message
    assert DIGEST[:12] in caught.value.message
    assert caught.value.hint
    assert entries(destination.parent) == []  # no copy, finished or not
    assert original.read_bytes() == DATA


def test_a_source_that_no_longer_matches_its_checksum_is_refused(
    tmp_path: Path, original: Path
) -> None:
    """A file read before the copy, by the check of a card inserted again, gave other bytes
    then than it gives now."""
    earlier = hashlib.sha256(b"what the first read saw").hexdigest()
    destination = tmp_path / "work" / "IMG_0001.RAF"

    with pytest.raises(VerificationError) as caught:
        copy_verified(original, destination, sha256=earlier)

    assert str(original) in caught.value.message
    assert "read differently the second time" in caught.value.message
    assert earlier[:12] in caught.value.message
    assert DIGEST[:12] in caught.value.message
    assert caught.value.hint is not None
    assert "card reader" in caught.value.hint
    assert entries(destination.parent) == []  # no copy, finished or not


def test_a_read_failure_partway_names_the_file_and_removes_the_partial_copy(
    tmp_path: Path, original: Path, small_chunks: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = copy_module._open_source
    monkeypatch.setattr(copy_module, "_open_source", lambda path: FailingReader(real(path)))
    destination = tmp_path / "work" / "IMG_0001.RAF"

    with pytest.raises(SourceReadError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(original) in caught.value.message
    assert "Input/output error" in caught.value.message
    assert caught.value.hint
    assert entries(destination.parent) == []  # no copy, finished or not


def test_a_missing_source_file_is_a_read_error(tmp_path: Path) -> None:
    destination = tmp_path / "work" / "gone.jpg"

    with pytest.raises(SourceReadError) as caught:
        copy_verified(tmp_path / "card" / "gone.jpg", destination, sha256=DIGEST)

    assert "gone.jpg" in caught.value.message
    assert entries(destination.parent) == []  # no copy, finished or not


def test_a_write_failure_names_the_destination_and_removes_the_partial_copy(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(descriptor: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(destination) in caught.value.message
    assert "No space left on device" in caught.value.message
    assert caught.value.hint
    assert entries(destination.parent) == []  # no copy, finished or not


def test_a_destination_folder_that_cannot_be_created_is_a_destination_error(
    tmp_path: Path, original: Path
) -> None:
    blocker = tmp_path / "work"
    blocker.write_text("a file where the folder belongs")

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, blocker / "DCIM" / "IMG_0001.RAF", sha256=DIGEST)

    assert str(blocker / "DCIM" / "IMG_0001.RAF") in caught.value.message
    assert blocker.read_text() == "a file where the folder belongs"


def test_a_copy_that_cannot_be_read_back_is_a_destination_error(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "work" / "IMG_0001.RAF"

    def unreadable(path: Path, on_chunk: OnChunk | None = None) -> str:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(copy_module, "_read_back", unreadable)

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, destination, sha256=DIGEST)

    assert str(destination) in caught.value.message
    assert entries(destination.parent) == []  # no copy, finished or not


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file modes")
def test_a_destination_folder_that_refuses_writes_is_a_destination_error(
    tmp_path: Path, original: Path
) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    folder.chmod(0o555)

    with pytest.raises(DestinationError) as caught:
        copy_verified(original, folder / "IMG_0001.RAF", sha256=DIGEST)

    assert str(folder / "IMG_0001.RAF") in caught.value.message
    assert "Permission denied" in caught.value.message
    assert list(folder.iterdir()) == []


def test_a_name_at_the_file_systems_limit_is_still_copied(original: Path, tmp_path: Path) -> None:
    """The unfinished name must not be longer than the limit the real name already meets."""
    name = "L" * 251 + ".JPG"  # 255 bytes, the limit of ext4, ZFS and APFS
    destination = tmp_path / "roll" / name

    copied = copy_verified(original, destination)

    assert copied.size == original.stat().st_size
    assert entries(tmp_path / "roll") == [name]
    assert destination.read_bytes() == original.read_bytes()


def test_a_long_names_unfinished_copy_is_still_marked_unfinished(
    original: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "L" * 251 + ".JPG"
    monkeypatch.setattr(copy_module, "_give_real_name", lambda unfinished, destination: None)

    copy_verified(original, tmp_path / "roll" / name)

    [left] = entries(tmp_path / "roll")
    assert copy_module.is_unfinished(left)
    assert len(os.fsencode(left)) <= 255


# --- the read-back reads the disk or the NAS, not the page cache (ADR-0015) ----------------


def copy_inode(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The inode of each copy, seen when it is flushed after it is written."""
    seen: list[int] = []
    real_fsync = os.fsync

    def flushing(descriptor: int) -> None:
        seen.append(os.fstat(descriptor).st_ino)
        real_fsync(descriptor)

    monkeypatch.setattr(os, "fsync", flushing)
    return seen


def test_the_read_back_asks_the_kernel_to_drop_the_cached_copy_before_it_reads(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Linux: ``posix_fadvise(fd, 0, 0, POSIX_FADV_DONTNEED)`` on the copy, at offset 0."""
    calls: list[tuple[int, int, int, int, int]] = []

    def fadvise(descriptor: int, offset: int, length: int, advice: int) -> None:
        position = os.lseek(descriptor, 0, os.SEEK_CUR)
        calls.append((os.fstat(descriptor).st_ino, position, offset, length, advice))

    monkeypatch.setattr(os, "posix_fadvise", fadvise, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)
    written = copy_inode(monkeypatch)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    copied = copy_verified(original, destination)

    # Once, on the copy just written, for the whole file, before a byte of it is read back.
    [inode] = written
    assert calls == [(inode, 0, 0, 0, 4)]
    assert destination.stat().st_ino == inode
    assert copied.sha256 == DIGEST


def test_without_fadvise_the_read_back_turns_the_cache_off_with_fcntl(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS: ``fcntl(fd, F_NOCACHE, 1)`` on the copy before it is read back."""
    nocache = 48
    calls: list[tuple[int, int, int]] = []
    real_fcntl = fcntl.fcntl

    def recording(descriptor: int, command: int, argument: int = 0) -> int:
        if command != nocache:
            return real_fcntl(descriptor, command, argument)
        position = os.lseek(descriptor, 0, os.SEEK_CUR)
        calls.append((os.fstat(descriptor).st_ino, position, argument))
        return 0

    monkeypatch.delattr(os, "posix_fadvise", raising=False)
    monkeypatch.setattr(fcntl, "F_NOCACHE", nocache, raising=False)
    monkeypatch.setattr(fcntl, "fcntl", recording)
    written = copy_inode(monkeypatch)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    copy_verified(original, destination)

    [inode] = written
    assert calls == [(inode, 0, 1)]


def test_a_system_with_neither_call_still_reads_the_copy_back(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(os, "posix_fadvise", raising=False)
    monkeypatch.delattr(fcntl, "F_NOCACHE", raising=False)
    corrupting(monkeypatch)

    with pytest.raises(VerificationError):
        copy_verified(original, tmp_path / "work" / "IMG_0001.RAF")


def test_a_cache_drop_the_kernel_refuses_does_not_stop_the_copy(
    tmp_path: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(descriptor: int, offset: int, length: int, advice: int) -> None:
        raise OSError(errno.EINVAL, "Invalid argument")

    monkeypatch.setattr(os, "posix_fadvise", refused, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)
    destination = tmp_path / "work" / "IMG_0001.RAF"

    copied = copy_verified(original, destination)

    assert copied.sha256 == DIGEST
    assert destination.read_bytes() == DATA


# --- a copy in two halves, for a read-back that runs beside the next copy ------------------


def test_a_started_copy_waits_under_its_unfinished_name_until_it_is_finished(
    tmp_path: Path, original: Path
) -> None:
    destination = tmp_path / "work" / "IMG_0001.RAF"

    started = start_copy(original, destination)

    assert (started.sha256, started.size) == (DIGEST, len(DATA))
    assert entries(destination.parent) == [f"IMG_0001.RAF{UNFINISHED_SUFFIX}"]

    copied = finish_copy(started)

    assert (copied.sha256, copied.size) == (DIGEST, len(DATA))
    assert entries(destination.parent) == ["IMG_0001.RAF"]
    assert destination.read_bytes() == DATA


def test_a_started_copy_that_is_discarded_leaves_nothing(tmp_path: Path, original: Path) -> None:
    destination = tmp_path / "work" / "IMG_0001.RAF"
    started = start_copy(original, destination)

    started.discard()
    started.discard()  # a second time finds nothing to remove, and is no error

    assert entries(destination.parent) == []
