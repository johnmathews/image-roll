"""Hash a file, and copy one file with verification.

``copy_verified`` is how every original enters the dataset. It reads the source
for reading only, never replaces an existing file, flushes the copy to disk and
then reads the copy back. The copy counts only when its SHA-256 equals the one
the caller computed from the source beforehand. ``docs/ingest.md`` §5 says why
each file is read three times.

Until that check passes the copy is named ``<name>.image-roll-part``. A file
that carries its real name is therefore always a whole, verified copy, even
after a run that was killed in the middle of a file.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from image_roll.ingest.errors import DestinationError, SourceReadError, VerificationError

#: Bytes read at a time.
CHUNK = 1024 * 1024
#: What a copy's name ends in until it is verified. The suffix is image-roll's own, and
#: ingest never copies a source file that carries it.
UNFINISHED_SUFFIX = ".image-roll-part"
#: The longest file name, in bytes, on ext4, ZFS and APFS.
_NAME_LIMIT = 255

#: Told the size of each chunk as it is read or written, for progress (``docs/ingest.md`` §9).
type OnChunk = Callable[[int], None]

# Read-only, never through a symbolic link, and never waiting on a pipe that was
# swapped in for a file. Platforms without a flag get 0.
_READ_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def hash_file(path: Path, *, on_chunk: OnChunk | None = None) -> tuple[str, int]:
    """The SHA-256 of a file's bytes and how many bytes there are, read in pieces.

    ``on_chunk`` is told the size of each piece once it is read. Raises
    ``OSError`` when the file cannot be read or is a symbolic link.
    """
    digest = hashlib.sha256()
    size = 0
    with _open_source(path) as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
            if on_chunk is not None:
                on_chunk(len(chunk))
    return digest.hexdigest(), size


def is_unfinished(name: str) -> bool:
    """Whether a file name marks a copy that was never verified."""
    return name.casefold().endswith(UNFINISHED_SUFFIX)


def unfinished_name(name: str) -> str:
    """The name a copy of ``name`` carries until it is verified.

    The real name with the suffix added, so a leftover says which photo it was.
    A name too long to take the suffix gets a short one made from its hash, so a
    file the card could hold is never refused for the length of a temporary name.
    """
    longer = name + UNFINISHED_SUFFIX
    if len(os.fsencode(longer)) <= _NAME_LIMIT:
        return longer
    return hashlib.sha256(os.fsencode(name)).hexdigest()[:32] + UNFINISHED_SUFFIX


def copy_verified(
    source: Path, destination: Path, *, sha256: str, on_chunk: OnChunk | None = None
) -> int:
    """Copy ``source`` to ``destination`` and prove the copy has the checksum ``sha256``.

    ``sha256`` is what an earlier read of ``source`` gave. The copy keeps the
    source's modification time. Returns the number of bytes copied.

    ``on_chunk`` is told the size of each chunk as it is written, and ``0`` for
    each chunk read back, so that a long read-back still shows the run is alive.

    The bytes are written and read back under an unfinished name
    (:func:`unfinished_name`), and the file gets its real name only once it is
    verified. ``destination`` must not exist: an existing file is never replaced.
    When anything fails, the unfinished or unverified copy is removed and the
    source is left exactly as it was. A process that is killed leaves the file
    under its unfinished name.

    Raises :class:`SourceReadError` when the source cannot be read,
    :class:`DestinationError` when the copy cannot be written or read back, and
    :class:`VerificationError` when the bytes read now, or the bytes on disk, do
    not have the checksum ``sha256``.
    """
    unfinished = destination.with_name(unfinished_name(destination.name))
    _reserve(destination, unfinished)
    try:
        read_digest, size = _write_copy(source, unfinished, on_chunk)
        if read_digest != sha256:
            raise VerificationError(
                f"Couldn't verify the copy of {source}: the file read differently the second "
                f"time (sha256 {sha256[:12]}… at first, {read_digest[:12]}… while copying). "
                "The copy was removed.",
                hint="The card or the card reader returned different data on two reads. Run "
                "the ingest again. If it happens again, try another reader and check the card.",
            )
        try:
            copy_digest, _ = hash_file(unfinished, on_chunk=_alive(on_chunk))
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
        _give_real_name(unfinished, destination)
    except BaseException:
        # Our own unfinished file under .incoming. The source is never touched.
        with suppress(OSError):
            unfinished.unlink()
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


def _reserve(destination: Path, unfinished: Path) -> None:
    """Create ``unfinished`` as a new, empty file. Fails when either name is already taken."""
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise _write_error(destination, error) from error
    if os.path.lexists(destination):
        raise _in_the_way(destination)
    try:
        os.close(os.open(unfinished, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644))
    except FileExistsError as error:
        raise _in_the_way(unfinished) from error
    except OSError as error:
        raise _write_error(destination, error) from error


def _give_real_name(unfinished: Path, destination: Path) -> None:
    """Rename a verified copy to its real name. Fails when that name was taken meanwhile."""
    if os.path.lexists(destination):
        raise _in_the_way(destination)
    try:
        unfinished.rename(destination)
    except OSError as error:
        raise _write_error(destination, error) from error


def _in_the_way(path: Path) -> DestinationError:
    return DestinationError(
        f"Couldn't write {path}: a file already exists there, and ingest never replaces a file.",
        hint="Either another program wrote into the ingest's work folder, or the source "
        "holds two names that differ only in letter case and the dataset's filesystem "
        "cannot tell them apart. Check which, then run the ingest again.",
    )


def _alive(on_chunk: OnChunk | None) -> OnChunk | None:
    """A callback that passes on each chunk as ``0``: the run is alive, and no work is counted."""
    if on_chunk is None:
        return None
    report = on_chunk
    return lambda size: report(0)


def _write_copy(
    source: Path, destination: Path, on_chunk: OnChunk | None = None
) -> tuple[str, int]:
    """Stream ``source`` into ``destination``, the file ``_reserve`` made, and flush it to disk.

    Returns the SHA-256 and the count of the bytes read from ``source``.
    ``on_chunk`` is told the size of each chunk once it is written.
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
                    if on_chunk is not None:
                        on_chunk(len(chunk))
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
