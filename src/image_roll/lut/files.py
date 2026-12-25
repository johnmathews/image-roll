"""Write a file in one step, so that no reader finds half of it."""

from __future__ import annotations

import os
from collections.abc import Iterable
from contextlib import suppress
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
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        # A folder's name need not be text. What UTF-8 cannot hold is written as JSON writes it.
        with temporary.open("w", encoding="utf-8", errors="backslashreplace") as file:
            file.writelines(lines)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise failure(
            f"{path} cannot be written: {error.strerror}.",
            hint="Check that the folder exists, has space and can be written to.",
        ) from error
