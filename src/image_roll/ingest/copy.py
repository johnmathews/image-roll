"""Hash a file, and copy one file with verification.

``copy_verified`` is how every original enters the dataset. It reads the source
for reading only, never replaces an existing file, flushes the copy to disk and
then reads the copy back. The copy counts only when its SHA-256 equals the one
the caller computed from the source beforehand. ``docs/ingest.md`` §5 says why
each file is read three times.
"""

from __future__ import annotations

import hashlib
import os
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from image_roll.ingest.errors import DestinationError, SourceReadError, VerificationError

#: Bytes read at a time.
CHUNK = 1024 * 1024

# Read-only, never through a symbolic link, and never waiting on a pipe that was
# swapped in for a file. Platforms without a flag get 0.
_READ_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def hash_file(path: Path) -> tuple[str, int]:
    """The SHA-256 of a file's bytes and how many bytes there are, read in pieces.

    Raises ``OSError`` when the file cannot be read or is a symbolic link.
    """
    digest = hashlib.sha256()
    size = 0
    with _open_source(path) as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def copy_verified(source: Path, destination: Path, *, sha256: str) -> int:
    """Copy ``source`` to ``destination`` and prove the copy has the checksum ``sha256``.

    ``sha256`` is what an earlier read of ``source`` gave. The copy keeps the
    source's modification time. Returns the number of bytes copied.

    ``destination`` must not exist: an existing file is never replaced. When
    anything fails, the unfinished or unverified copy is removed and the source
    is left exactly as it was.

    Raises :class:`SourceReadError` when the source cannot be read,
    :class:`DestinationError` when the copy cannot be written or read back, and
    :class:`VerificationError` when the bytes read now, or the bytes on disk, do
    not have the checksum ``sha256``.
    """
    _reserve(destination)
    try:
        read_digest, size = _write_copy(source, destination)
        if read_digest != sha256:
            raise VerificationError(
                f"Couldn't verify the copy of {source}: the file read differently the second "
                f"time (sha256 {sha256[:12]}… at first, {read_digest[:12]}… while copying). "
                "The copy was removed.",
                hint="The card or the card reader returned different data on two reads. Run "
                "the ingest again. If it happens again, try another reader and check the card.",
            )
        try:
            copy_digest, _ = hash_file(destination)
        except OSError as error:
            raise DestinationError(
                f"Couldn't read back the copy at {destination} to verify it: {_reason(error)}. "
                "The copy was removed.",
                hint="Check the disk that holds the dataset, then run the ingest again.",
            ) from error
        if copy_digest != sha256:
            raise VerificationError(
                f"Couldn't verify the copy of {source}: the copy at {destination} does not "
                f"match the source (sha256 {sha256[:12]}… on the source, {copy_digest[:12]}… "
                "in the copy). The copy was removed.",
                hint="The data changed on its way to the dataset's disk. Run the ingest again. "
                "If it happens again, check the dataset's disk and the card reader.",
            )
    except BaseException:
        # Our own unfinished file under .incoming. The source is never touched.
        with suppress(OSError):
            destination.unlink()
        raise
    return size


def source_read_error(path: Path, error: OSError) -> SourceReadError:
    """The error for a file or folder on the source that could not be read."""
    return SourceReadError(
        f"Couldn't read {path}: {_reason(error)}.",
        hint="Check that the card or folder is still connected and that this user may read "
        "it, then run the ingest again. If the same file fails again, the card or the "
        "reader may be faulty.",
    )


def _open_source(path: Path) -> BinaryIO:
    """Open a file for reading only. A symbolic link is refused."""
    return os.fdopen(os.open(path, _READ_FLAGS), "rb")


def _reserve(destination: Path) -> None:
    """Create ``destination`` as a new, empty file. Fails when anything is already there."""
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise _write_error(destination, error) from error
    try:
        os.close(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644))
    except FileExistsError as error:
        raise DestinationError(
            f"Couldn't write {destination}: a file already exists there, and ingest never "
            "replaces a file.",
            hint="Either another program wrote into the ingest's work folder, or the source "
            "holds two names that differ only in letter case and the dataset's filesystem "
            "cannot tell them apart. Check which, then run the ingest again.",
        ) from error
    except OSError as error:
        raise _write_error(destination, error) from error


def _write_copy(source: Path, destination: Path) -> tuple[str, int]:
    """Stream ``source`` into the file ``_reserve`` made and flush it to disk.

    Returns the SHA-256 and the count of the bytes read from ``source``.
    """
    digest = hashlib.sha256()
    size = 0
    try:
        times = source.stat(follow_symlinks=False)
        reader = _open_source(source)
    except OSError as error:
        raise source_read_error(source, error) from error
    with reader:
        try:
            # "wb" truncates only the empty file this copy reserved a moment ago.
            with destination.open("wb") as writer:
                while True:
                    try:
                        chunk = reader.read(CHUNK)
                    except OSError as error:
                        raise source_read_error(source, error) from error
                    if not chunk:
                        break
                    digest.update(chunk)
                    size += len(chunk)
                    writer.write(chunk)
                writer.flush()
                os.fsync(writer.fileno())
            os.utime(destination, ns=(times.st_atime_ns, times.st_mtime_ns))
        except OSError as error:
            raise _write_error(destination, error) from error
    return digest.hexdigest(), size


def _write_error(destination: Path, error: OSError) -> DestinationError:
    return DestinationError(
        f"Couldn't write {destination}: {_reason(error)}.",
        hint="Check the free space and the permissions of the dataset's 00_inbox/.incoming "
        "folder, then run the ingest again.",
    )


def _reason(error: OSError) -> str:
    return error.strerror or str(error)
