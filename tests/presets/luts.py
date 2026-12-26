"""A LUT with its record, as the preset check leaves the two, without a check."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from image_roll.config import Settings
from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.matching import record_path
from image_roll.lut.own_change import Rule
from image_roll.presets.files import lut_path, luts_folder
from image_roll.render.recipe import RECIPE


def leave_lut(
    settings: Settings,
    preset: str | None,
    lut: Lut,
    rule: Rule | None = None,
    *,
    model: str = "Demo Camera",
    make: str = "Demo",
    **changes: Any,
) -> Path:
    """Write them for this camera and the present recipe. The path of the ``.cube``."""
    cube = lut_path(settings, f"{len(list(luts_folder(settings).glob('*'))):064x}")
    cube.parent.mkdir(parents=True)
    write_cube(cube, lut)
    record = {
        "format": 3,
        "cube_sha256": sha256_of(cube),
        "preset": preset,
        "camera": {"make": make, "model": model},
        "recipe": RECIPE.identity,
        "own_change": None if rule is None else rule.to_json(),
        **changes,
    }
    record_path(cube).write_text(json.dumps(record), encoding="utf-8")
    return cube


def sha256_of(cube: Path) -> str:
    return hashlib.sha256(cube.read_bytes()).hexdigest()
