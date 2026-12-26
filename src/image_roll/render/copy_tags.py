"""Set tags of the scratch copy to 0, so that darktable does not act on them.

darktable undoes the exposure compensation set on the camera, and Lightroom does not. The
recipe leaves the exposure step to darktable, because its settings depend on the file, so the
compensation is taken out of the copy darktable gets. The original is never named here.
``docs/render.md`` §3.1 and ADR-0036.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from image_roll.catalogue.metadata import ExiftoolReader
from image_roll.errors import ImageRollError
from image_roll.render.engine import dies_with_us, own_environment
from image_roll.render.errors import FileNotRenderedError, RenderError, Why

#: exiftool takes a second or so. One that takes this long hangs.
_TIME_LIMIT_SECONDS = 120.0
_WORDS_CHARACTERS = 300


def check_exiftool(exiftool: str) -> None:
    """Raise :class:`RenderError` unless exiftool runs and is recent enough."""
    try:
        ExiftoolReader(exiftool).version()
    except ImageRollError as error:
        raise RenderError(
            "Couldn't render: exiftool does not run, and a render needs it to take the camera's "
            f"exposure compensation out of its copy. Nothing was rendered. {error.message}",
            hint=error.hint,
            why=Why.PROGRAM,
        ) from error


def set_to_zero(
    exiftool: str, copy: Path, tags: Sequence[str], *, keep_open: Sequence[int] = ()
) -> None:
    """Set those of ``tags`` that ``copy`` has, and that are not 0, to 0.

    A tag is exiftool's name for it, with its group: ``ExifIFD:ISO``. A copy without any of
    them, or with each at 0, is not written. exiftool writes a second file beside the copy and
    puts it in the copy's place. Its home is the copy's folder, and it inherits the
    descriptors in ``keep_open``. Raises :class:`FileNotRenderedError` when a tag could not be
    read, or is not 0 afterwards.
    """
    if all(value == 0 for value in _read(exiftool, copy, tags, keep_open).values()):
        return
    said = _run(
        exiftool,
        # -wm w: change a tag that is there, and never add one.
        ["-overwrite_original", "-n", "-wm", "w", *(f"-{tag}=0" for tag in tags)],
        copy,
        keep_open,
    )
    if said.returncode != 0:
        raise _failed(_words(said))
    left = [value for value in _read(exiftool, copy, tags, keep_open).values() if value != 0]
    if left:
        raise _failed(f"after the write it still says {left[0]}")


def _read(
    exiftool: str, copy: Path, tags: Sequence[str], keep_open: Sequence[int]
) -> dict[str, Any]:
    """The value of each of ``tags`` that the copy has, by exiftool's key for it."""
    said = _run(
        exiftool,
        # -a and the family 4 group: a file can hold a tag twice, and each one counts.
        ["-json", "-n", "-a", "-G1:4", "-ExifTool:Error", *(f"-{tag}" for tag in tags)],
        copy,
        keep_open,
    )
    try:
        [found] = json.loads(said.stdout)
        del found["SourceFile"]
    except (ValueError, KeyError, TypeError) as error:
        raise _failed(_words(said)) from error
    for key, value in found.items():
        if key.endswith(":Error"):
            raise _failed(str(value))
    return dict(found)


def _run(
    exiftool: str, options: Sequence[str], copy: Path, keep_open: Sequence[int]
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            [*dies_with_us(), exiftool, *options, str(copy)],
            env=own_environment(copy.parent),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            pass_fds=tuple(keep_open),
            timeout=_TIME_LIMIT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise _failed(f"it gave no answer in {_TIME_LIMIT_SECONDS:g} seconds") from error


def _failed(why: str) -> FileNotRenderedError:
    return FileNotRenderedError(
        "exiftool could not take the camera's exposure compensation out of the copy that is "
        f"rendered, and darktable would undo it: {why}. Upgrade exiftool, then run it again for "
        "this file"
    )


def _words(said: subprocess.CompletedProcess[bytes]) -> str:
    text = " ".join(said.stderr.decode("utf-8", "replace").split())[:_WORDS_CHARACTERS]
    return (text or f"exit code {said.returncode}").rstrip(".")
