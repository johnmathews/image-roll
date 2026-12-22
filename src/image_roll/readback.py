"""Read a stored file back from its disk or its file server, not from this machine's memory.

A check that a copy arrived whole proves nothing when the kernel answers it from the page
cache, which still holds the bytes the copy just wrote. On the homelab's NFS mount a plain
read right after a write fetched nothing from the NAS, and the same read after
:func:`drop_cache` fetched every byte (#73). So every check that decides whether a file can
be trusted, or an original removed, drops the file's cached pages first.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
from contextlib import suppress
from pathlib import Path

_CHUNK = 1024 * 1024


def drop_cache(descriptor: int) -> None:
    """Ask the kernel to read a file from its disk or its server, not from the page cache.

    Linux: ``posix_fadvise(POSIX_FADV_DONTNEED)`` drops the file's clean cached
    pages, which every page is after an ``fsync``; the NFS client then
    reads the file from the server. macOS has no ``posix_fadvise``:
    ``F_NOCACHE`` turns caching off for this descriptor, which may still serve
    pages that are already cached. A system with neither, or a refusal, leaves
    the read to the cache: it still proves the bytes were written whole.
    """
    advise = getattr(os, "posix_fadvise", None)
    dont_need = getattr(os, "POSIX_FADV_DONTNEED", None)
    if advise is not None and dont_need is not None:
        with suppress(OSError):
            advise(descriptor, 0, 0, dont_need)
        return
    no_cache = getattr(fcntl, "F_NOCACHE", None)
    if no_cache is not None:
        with suppress(OSError):
            fcntl.fcntl(descriptor, no_cache, 1)


def sha256_from_storage(path: Path) -> str:
    """The SHA-256 of a file's bytes as its disk or file server holds them. Raises ``OSError``."""
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        drop_cache(reader.fileno())
        while chunk := reader.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
