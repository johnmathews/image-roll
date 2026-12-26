"""Write a file in one step, so that no reader finds half of it."""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from image_roll.errors import ImageRollError
from image_roll.lut.errors import LutError


def write_whole(
    path: Path, lines: Iterable[str], *, failure: type[ImageRollError] = LutError
) -> None:
    """Write text beside its place, flush it to the disk and rename it to ``path``.

    A file already there is replaced. When that fails it is left as it was, and ``failure``
    says why.
    """
    with written_beside(path, lines, failure=failure) as temporary:
        temporary.replace(path)


@contextmanager
def written_beside(
    path: Path, lines: Iterable[str], *, failure: type[ImageRollError] = LutError
) -> Iterator[Path]:
    """The text in a file beside ``path`` that is on the disk, for the caller to rename. When
    writing or renaming fails, ``failure`` says why. It is gone afterwards."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        # A folder's name need not be text. What UTF-8 cannot hold is written as JSON writes it.
        with temporary.open("w", encoding="utf-8", errors="backslashreplace") as file:
            file.writelines(lines)
            file.flush()
            os.fsync(file.fileno())
        yield temporary
    except OSError as error:
        raise failure(
            f"{path} cannot be written: {error.strerror}.",
            hint="Check that the folder exists, has space and can be written to.",
        ) from error
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
