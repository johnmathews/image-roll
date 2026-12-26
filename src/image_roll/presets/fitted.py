"""Which LUTs a photo can have, from what the last preset check left on the disk.

The one place that chooses them: the presets that an edit can have, what the browser draws with
and the finished picture all ask here, so they can never differ (``docs/api.md`` §4.20 item 5).
The files are only read.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from image_roll.config import Settings
from image_roll.lut.cube import Lut, cube_in
from image_roll.lut.errors import CubeError, MatchError
from image_roll.lut.matching import _FORMAT, Camera, record_path
from image_roll.lut.own_change import NO_CHANGE, Change, Rule, Tones
from image_roll.presets.files import lut_path, luts_folder
from image_roll.presets.record import shown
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


def fitted_to(settings: Settings, camera: Camera) -> dict[str | None, Fitted]:
    """The LUTs fitted to this camera by the present recipe, by preset. ``None`` is the one of
    no preset. A LUT without a whole record is left out. While a check runs, a preset can have
    its old LUT and the new one. The new one counts."""
    folder = luts_folder(settings)
    try:
        inside, keys = folder.resolve(), [path.name for path in folder.iterdir()]
    except OSError:
        # No check was run yet, or its folder can't be reached: no preset can be used either.
        return {}
    found: list[tuple[int, str, Fitted]] = []
    for key in keys:
        cube = lut_path(settings, key)
        try:
            if not cube.resolve().is_relative_to(inside):
                continue  # a link that leads out of the folder. The check makes none
            record_written = record_path(cube).stat().st_mtime_ns
            fitted = _read(cube, (cube.stat().st_mtime_ns, record_written))
        except (AttributeError, OSError, ValueError, KeyError, TypeError):
            continue  # a LUT that is being written, or a damaged one, which is no use
        if (fitted.camera, fitted.recipe) == (camera, RECIPE.identity):
            found.append((record_written, key, fitted))
    return {fitted.preset: fitted for _, _, fitted in sorted(found, key=lambda each: each[:2])}


@lru_cache(maxsize=512)
def _read(cube: Path, _written: tuple[int, int]) -> Fitted:
    """A LUT by the record beside it.

    It refuses what ``read_fitted`` refuses, but for a table that was damaged before its record
    was written. That one also reads the table, which takes 0.03 s for the 33 nodes a fitted LUT
    has, on a Mac. Kept in memory until a file is written again, because every photo opened asks
    for all.
    """
    data: Any = json.loads(record_path(cube).read_text(encoding="utf-8"))
    if data["format"] != _FORMAT:
        raise ValueError("a record of another version of image-roll")
    with cube.open("rb") as file:
        sha256 = hashlib.file_digest(file, "sha256").hexdigest()
    if data["cube_sha256"] != sha256:
        raise ValueError("a record of another LUT")
    preset, camera, rule = data["preset"], data["camera"], data["own_change"]
    return Fitted(
        None if preset is None else shown(preset),
        camera_named(camera["make"], camera["model"]),
        data["recipe"],
        None if rule is None else Rule.from_json(rule),
        cube,
        sha256,
    )
