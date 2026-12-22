"""``image_roll.readback``: a check of a stored file reads the disk or the NAS, not memory (#73).

Whether a kernel honours the request cannot be tested here. On the homelab's NFS client it
does: the measurement is in ``journal/261222-the-read-back-reads-the-nas.md``.
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from image_roll.promote import promote as promote_module
from image_roll.readback import sha256_from_storage
from image_roll.upload.archive import sha256_of

DATA = bytes(range(256)) * 10_000  # 2.56 MB: more than one chunk
DIGEST = hashlib.sha256(DATA).hexdigest()

type Checksum = Callable[[Path], str]

#: Every function that decides whether a stored file can be trusted.
CHECKS = [
    pytest.param(sha256_from_storage, id="the shared read-back"),
    pytest.param(promote_module._sha256_of, id="promote"),
    pytest.param(sha256_of, id="archive and close"),
]


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    path = tmp_path / "IMG_0001.RAF"
    path.write_bytes(DATA)
    return path


@pytest.mark.parametrize("check", CHECKS)
def test_the_check_drops_the_cached_file_before_it_reads_a_byte(
    check: Checksum, stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[int, int, int, int, int]] = []

    def fadvise(descriptor: int, offset: int, length: int, advice: int) -> None:
        position = os.lseek(descriptor, 0, os.SEEK_CUR)
        calls.append((os.fstat(descriptor).st_ino, position, offset, length, advice))

    monkeypatch.setattr(os, "posix_fadvise", fadvise, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)

    assert check(stored) == DIGEST
    assert calls == [(stored.stat().st_ino, 0, 0, 0, 4)]


@pytest.mark.parametrize("check", CHECKS)
def test_a_refused_request_or_a_system_without_one_still_reads_the_file(
    check: Checksum, stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_: int) -> None:
        raise OSError(errno.EINVAL, "Invalid argument")

    monkeypatch.setattr(os, "posix_fadvise", refused, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_DONTNEED", 4, raising=False)
    assert check(stored) == DIGEST

    monkeypatch.delattr(os, "posix_fadvise")
    monkeypatch.delattr(fcntl, "F_NOCACHE", raising=False)
    assert check(stored) == DIGEST


@pytest.mark.parametrize("check", CHECKS)
def test_a_file_that_cannot_be_read_raises(check: Checksum, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        check(tmp_path / "gone.RAF")
