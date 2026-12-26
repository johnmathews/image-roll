"""A LUT in memory, and the ``.cube`` file that holds one.

The format is Adobe's *Cube LUT Specification 1.0*: a few header lines, then one line of
three numbers per node, red moving fastest, then green, then blue.
"""

from __future__ import annotations

import io
from array import array
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import TextIO

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.errors import CubeError
from image_roll.lut.files import write_whole

#: The sizes the format allows for a 3D table.
MIN_SIZE = 2
MAX_SIZE = 256

#: Longer than any line of the format, so a file of another kind is not read whole.
_LONGEST_LINE = 4096

_EXPORT_AGAIN = "Export the LUT again as a 3D .cube file, from the program that made it."


@dataclass(frozen=True, slots=True, eq=False)
class Lut:
    """A colour table: sRGB-encoded values from 0 to 1 in, the same out.

    ``table[b, g, r]`` is the colour that the node at red ``r``, green ``g`` and blue ``b``
    becomes. That is the order of a ``.cube`` file and of a HALD chart, so neither is
    reordered. A result may lie outside 0 to 1. It is clamped when the LUT is applied.
    """

    table: NDArray[np.float32]
    title: str = ""

    def __post_init__(self) -> None:
        size = self.table.shape[0] if self.table.ndim == 4 else 0
        if self.table.shape != (size, size, size, 3) or not MIN_SIZE <= size <= MAX_SIZE:
            raise ValueError(f"a LUT table cannot have the shape {self.table.shape}")

    @property
    def size(self) -> int:
        """The number of nodes along each side."""
        return int(self.table.shape[0])

    @classmethod
    def identity(cls, size: int, *, title: str = "") -> Lut:
        """The LUT that changes nothing."""
        steps = np.linspace(0.0, 1.0, size, dtype=np.float32)
        blue, green, red = np.meshgrid(steps, steps, steps, indexing="ij")
        return cls(np.stack([red, green, blue], axis=-1), title)


def read_cube(path: Path) -> Lut:
    """Read a 3D ``.cube`` file. Anything malformed or unsupported raises :class:`CubeError`.

    The file is read a line at a time into the table's own 4-byte numbers, so the largest table
    the format allows takes about 200 MB, and a small file never takes more than its content.
    """
    try:
        with path.open(encoding="utf-8-sig") as file:
            return _parsed(path, file)
    except OSError as error:
        raise CubeError(
            f"{path} cannot be read: {error.strerror}.", hint="Check the path and try again."
        ) from error


def cube_in(content: bytes, path: Path) -> Lut:
    """:func:`read_cube` for a file whose bytes are read already. ``path`` is for the messages."""
    with io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig") as file:
        return _parsed(path, file)


def _parsed(path: Path, file: TextIO) -> Lut:
    try:
        return _read(path, file)
    except UnicodeDecodeError as error:
        raise CubeError(
            f"{path} is not a .cube file: it is not text.", hint=_EXPORT_AGAIN
        ) from error


def _read(path: Path, file: TextIO) -> Lut:
    title = ""
    size = 0
    values = array("f")
    for number, line in enumerate(iter(lambda: file.readline(_LONGEST_LINE), ""), start=1):
        if not line.endswith("\n"):
            if len(line) == _LONGEST_LINE:
                raise _malformed(path, f"line {number} is too long")
            # A number cut in two is still a number, so this is the only sign of it.
            raise _malformed(path, "it is cut short, for its last line has no line end")
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        keyword = words[0]
        if not keyword[0].isalpha() or keyword.lower() in ("nan", "inf"):
            if not size:
                raise _malformed(path, f"line {number} is a colour before its size is given")
            if len(values) == size**3 * 3:
                raise _malformed(path, f"it holds more than the {size**3} colours of its size")
            values.extend(_colour(path, number, words))
        elif keyword == "TITLE":
            title = line.strip()[len("TITLE") :].strip().strip('"')
        elif keyword == "LUT_3D_SIZE":
            if size:
                raise _malformed(path, "it gives its size twice")
            size = _size(path, " ".join(words[1:]))
        elif keyword == "LUT_1D_SIZE":
            raise CubeError(
                f"{path} holds a one-dimensional LUT, which changes each channel by itself.",
                hint=_EXPORT_AGAIN,
            )
        elif keyword in ("DOMAIN_MIN", "DOMAIN_MAX", "LUT_3D_INPUT_RANGE"):
            _check_range(path, keyword, words[1:])
        else:
            raise _malformed(path, f"line {number} starts with {keyword[:40]}, which is unknown")
    if not size:
        raise _malformed(path, "it names no size (LUT_3D_SIZE)")
    if len(values) != size**3 * 3:
        raise _malformed(
            path, f"it holds {len(values) // 3} colours, and a size of {size} needs {size**3}"
        )
    return Lut(np.frombuffer(values, dtype=np.float32).reshape(size, size, size, 3), title)


def write_cube(path: Path, lut: Lut, *, note: str = "") -> None:
    """Write a LUT as a ``.cube`` file in one step, replacing the file at ``path``.

    It is written beside its place and renamed, so no reader finds half a table. ``note`` is for
    whoever opens the file: a program passes over it.
    """
    write_whole(path, cube_text(lut, note=note), failure=CubeError)


def cube_text(lut: Lut, *, note: str = "") -> Iterable[str]:
    """What :func:`write_cube` writes, in pieces."""
    remark = f"# {' '.join(note.split())}\n" if note else ""
    title = " ".join(lut.title.replace('"', "'").split())
    rows = lut.table.reshape(-1, 3).tolist()
    head = f'TITLE "{title}"\nLUT_3D_SIZE {lut.size}\n'
    nodes = (f"{red:.8f} {green:.8f} {blue:.8f}\n" for red, green, blue in rows)
    return chain([remark, head], nodes)


def _malformed(path: Path, problem: str) -> CubeError:
    return CubeError(f"{path} is not a usable .cube file: {problem}.", hint=_EXPORT_AGAIN)


def _size(path: Path, text: str) -> int:
    if text.isascii() and text.isdigit() and len(text) < 6 and MIN_SIZE <= int(text) <= MAX_SIZE:
        return int(text)
    raise _malformed(
        path,
        f"its size is {text[:40]!r}, not a whole number from {MIN_SIZE} to {MAX_SIZE}",
    )


def _colour(path: Path, number: int, words: list[str]) -> tuple[float, float, float]:
    try:
        red, green, blue = (float(word) for word in words)
    except ValueError:
        pass
    else:
        if all(abs(value) < 1e30 for value in (red, green, blue)):  # false for NaN too
            return red, green, blue
    raise _malformed(path, f"line {number} is not three ordinary numbers")


def _check_range(path: Path, keyword: str, words: list[str]) -> None:
    wanted = {"DOMAIN_MIN": [0.0] * 3, "DOMAIN_MAX": [1.0] * 3, "LUT_3D_INPUT_RANGE": [0.0, 1.0]}
    try:
        given = [float(word) for word in words]
    except ValueError:
        given = []
    if given != wanted[keyword]:
        line = " ".join([keyword, *words])[:80]
        raise CubeError(
            f"{path} takes colours in a range other than 0 to 1 ({line}).",
            hint=_EXPORT_AGAIN + " Choose an input range of 0 to 1.",
        )
