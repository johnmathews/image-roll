"""Which LUTs a photo can have, from what the last preset check left on the disk.

The one place that chooses them: the presets that an edit can have, what the browser draws with
and the finished picture all ask here, so they can never differ (``docs/api.md`` §4.20 item 5).
The files are only read.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from image_roll.config import Settings
from image_roll.lut.cube import Lut, cube_in
from image_roll.lut.errors import CubeError, LutError, MatchError
from image_roll.lut.matching import _FORMAT, Camera, record_path
from image_roll.lut.own_change import NO_CHANGE, Change, Rule, Tones
from image_roll.presets.errors import LutsNotReadError, PresetCheckError
from image_roll.presets.files import lut_keys, lut_path, luts_folder
from image_roll.presets.record import read_check, shown
from image_roll.render.recipe import RECIPE


@dataclass(frozen=True, slots=True)
class Fitted:
    """A LUT of the last preset check, by the record beside it. Its table is not read yet."""

    #: The preset's name as the check and the catalogue's preset tables have it. ``None`` for the
    #: LUT of the photos exported with no preset.
    preset: str | None
    camera: Camera
    recipe: str
    #: ``None`` when each photo goes to the LUT as it is.
    rule: Rule | None
    cube: Path
    #: The checksum of the ``.cube`` file, which stands for this LUT and no other.
    sha256: str

    def change_for(self, tones: Tones) -> Change:
        """The photo's own change before this LUT, from the tones of its full render."""
        return NO_CHANGE if self.rule is None else self.rule.change_for(tones)

    def lut(self) -> Lut:
        """The LUT itself, read from its text. Raises
        :class:`~image_roll.lut.errors.LutError` when it is not this one any more or is damaged."""
        try:
            content = self.cube.read_bytes()
        except OSError as error:
            raise CubeError(
                f"{self.cube} cannot be read: {error.strerror}.", hint=_CHECK_AGAIN
            ) from error
        if hashlib.sha256(content).hexdigest() != self.sha256:
            raise MatchError(f"{self.cube} was replaced by another LUT.", hint=_CHECK_AGAIN)
        return cube_in(content, self.cube)


_CHECK_AGAIN = "Run the preset check again: image-roll presets check"


def camera_named(make: str, model: str) -> Camera:
    """A camera by its names as ``lut.tiff`` cleans those in a render. The catalogue has them
    from the original, where it only strips them."""
    return Camera(*(" ".join(name.replace("\0", " ").split()) for name in (make, model)))


@dataclass(frozen=True, slots=True)
class Luts:
    """The LUTs that the photos of one camera can have, and those that are damaged."""

    #: By preset. ``None`` is the one of no preset.
    fitted: Mapping[str | None, Fitted]
    #: What is wrong with a damaged one, by its preset.
    damaged: Mapping[str | None, str]
    #: The same of one whose record does not say what it is for. It can be any.
    unnamed: str | None = None

    def problem(self, preset: str | None) -> str | None:
        """What is wrong with the LUT of this preset, in a clause. ``None`` when it is whole, and
        when there is none and none that can be it."""
        if preset in self.fitted:
            return None
        return self.damaged.get(preset, self.unnamed)


@dataclass(frozen=True, slots=True)
class _Damaged:
    """A LUT that is there and is no good."""

    why: str
    #: What its record says, as far as that can be read.
    named: tuple[str | None, Camera, str] | None = None


_NO_RECORD = "there is no record beside its LUT, so nobody knows what the LUT is for"
_ODD_RECORD = "the record beside its LUT can't be read"
_NEWER = "a newer LUT has no record that can be read, so it may be the one for this look"
_NO_CUBE = "its LUT file is missing beside the record"
_OTHER_CUBE = "its LUT file is not the one that the preset check wrote"
_NO_RULE = "the record beside its LUT has a rule that is none"


def look_up(settings: Settings, camera: Camera) -> Luts:
    """The LUTs fitted to this camera by the present recipe, by preset. ``None`` is the one of
    no preset. While a check runs, a preset can have its old LUT and the new one. The new one
    counts, also when it is damaged: the old one has another look.

    A LUT whose record names no preset can be the one of any preset that has no whole one. It can
    also be the new one of a preset that has an older one, but not once a check has ended: that
    leaves one for each preset. Only what is really absent counts as absent: a folder that no
    check has made, or that has no LUT.
    Raises :class:`~image_roll.presets.errors.LutsNotReadError` when the disk does not say.
    """
    folder = luts_folder(settings)
    try:
        inside, keys = folder.resolve(), lut_keys(settings)
    except (FileNotFoundError, NotADirectoryError):
        return Luts({}, {})  # no check was run yet
    except OSError as error:
        raise LutsNotReadError(error, folder) from error
    found: list[tuple[int, str, str | None, Fitted | str]] = []
    unnamed: tuple[int, str] | None = None
    for key in keys:
        cube = lut_path(settings, key)
        if not cube.resolve().is_relative_to(inside):
            continue  # a link that leads out of the folder. The check makes none
        try:
            entry = _entry(cube)
        except OSError as error:
            raise LutsNotReadError(error, error.filename or cube) from error
        if entry is None:
            continue
        written, one = entry
        if isinstance(one, Fitted):
            if (one.camera, one.recipe) == (camera, RECIPE.identity):
                found.append((written, key, one.preset, one))
        elif one.named is None:
            unnamed = max(unnamed or (0, ""), (written, one.why))
        elif one.named[1:] == (camera, RECIPE.identity):
            found.append((written, key, one.named[0], one.why))
    since, why = unnamed or (0, None)
    if any(written < since for written, *_ in found) and _ended_after(settings, since):
        since = 0
    newest = {
        preset: _NEWER if isinstance(one, Fitted) and written < since else one
        for written, _, preset, one in sorted(found, key=lambda each: each[:2])
    }
    return Luts(
        {preset: one for preset, one in newest.items() if isinstance(one, Fitted)},
        {preset: one for preset, one in newest.items() if isinstance(one, str)},
        why,
    )


def _ended_after(settings: Settings, written: int) -> bool:
    """Whether the last check ended after this time, in nanoseconds. ``False`` when nobody knows."""
    try:
        check = read_check(settings)
    except PresetCheckError:
        return False
    if check is None or check.finished is None:
        return False
    return check.finished.timestamp() * 1e9 > written


def problem_in(fitted: Fitted) -> str | None:
    """What is wrong with the table of this LUT, in a clause. ``None`` when it is whole, and when
    it was replaced meanwhile. Raises ``LutsNotReadError`` when the disk does not give it."""
    try:
        stat = fitted.cube.stat()
        return _problem_in(fitted.cube, (stat.st_mtime_ns, stat.st_size))
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise LutsNotReadError(error, fitted.cube) from error


@lru_cache(maxsize=512)
def _problem_in(cube: Path, _written: tuple[int, int]) -> str | None:
    """Reading a table takes 0.03 s, so it is done once for each file."""
    try:
        cube_in(cube.read_bytes(), cube)
    except LutError:
        return "its LUT file has no whole table"
    return None


def _entry(cube: Path) -> tuple[int, Fitted | _Damaged] | None:
    """When the record of this LUT was written, and what it says. For a record that names no
    preset, when the LUT was. ``None`` without a LUT, and for one of another version. ``OSError``
    when the disk does not say."""
    while True:
        written = _written(cube)
        if written is None:
            return None
        try:
            one = _read(cube, written)
        except (FileNotFoundError, NotADirectoryError):
            continue  # The record went after the look: a check writes it anew or clears it away.
        if isinstance(one, _Damaged) and _written(cube) != written:
            continue  # The two were read while a check was between them.
        if one is None:
            return None
        nameless = isinstance(one, _Damaged) and one.named is None
        return ((written[0] or written[1]) if nameless else written[1]), one


def _written(cube: Path) -> tuple[int, int] | None:
    """When the LUT and its record were written, 0 for one that is not there. ``None`` without
    both."""
    record, lut = _time_of(record_path(cube)), _time_of(cube)
    return (lut, record) if lut or record else None


def _time_of(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except (FileNotFoundError, NotADirectoryError):
        return 0


@lru_cache(maxsize=512)
def _read(cube: Path, written: tuple[int, int]) -> Fitted | _Damaged | None:
    """A LUT by the record beside it. ``None`` for one of another version of image-roll.

    It finds the damage that ``read_fitted`` finds, but for a table that was damaged before its
    record was written, which is for :func:`problem_in`. Kept in memory until a file is written
    again, because every photo opened asks for all. An error of the disk is not kept.
    """
    if not written[1]:
        return _Damaged(_NO_RECORD)
    content = record_path(cube).read_bytes()
    try:
        data: Any = json.loads(content)
        if data["format"] != _FORMAT:
            return None
        preset, camera = data["preset"], data["camera"]
        named = (
            None if preset is None else shown(preset),
            camera_named(camera["make"], camera["model"]),
            data["recipe"],
        )
        says, own_change = data["cube_sha256"], data["own_change"]
    except (AttributeError, ValueError, KeyError, TypeError):
        return _Damaged(_ODD_RECORD)
    if not written[0]:
        return _Damaged(_NO_CUBE, named)
    with cube.open("rb") as file:
        sha256 = hashlib.file_digest(file, "sha256").hexdigest()
    if says != sha256:
        return _Damaged(_OTHER_CUBE, named)
    try:
        rule = None if own_change is None else Rule.from_json(own_change)
    except (AttributeError, ValueError, KeyError, TypeError):
        return _Damaged(_NO_RULE, named)
    return Fitted(*named, rule, cube, sha256)
