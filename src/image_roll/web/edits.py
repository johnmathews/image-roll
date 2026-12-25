"""The edit of a photo in the API: its document, the file it reads and the presets it can have
(``docs/api.md`` §4.20).

The catalogue keeps the edit and refuses what no edit can hold (ADR-0046). What it can't know is
which presets there are: that is in the LUTs the last preset check left on the disk, each with a
record of the camera and the recipe it holds for. They are only read here.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from image_roll.catalogue.edit import (
    NO_EDIT,
    Edit,
    InvalidEditError,
    Originals,
    as_json,
    originals,
    version_of,
)
from image_roll.catalogue.look import quoted
from image_roll.catalogue.models import FileRecord, Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.lut.matching import Camera, record_path
from image_roll.presets.files import lut_path, luts_folder
from image_roll.presets.record import shown
from image_roll.render.recipe import RECIPE
from image_roll.web import review

type Json = dict[str, Any]

#: Why a photo can have no preset.
NO_RAW = "no_raw"
NO_PRESET_FITS = "no_preset_fits"


def edit_json(
    settings: Settings, shot: Shot, files: Sequence[FileRecord], edit: Edit | None
) -> Json | None:
    """The edit of a shot, or what a new one starts from. ``None`` for a shot that has no photo
    to edit, such as a video."""
    found = originals(shot.shape, files)
    if found is None:
        return None
    document = edit or NO_EDIT
    presets = _presets_for(settings, shot, found)
    off = None
    if not presets:
        off = NO_RAW if found.raw is None else NO_PRESET_FITS
    return {
        "version": version_of(edit),
        "document": as_json(document),
        "reads": found.read_by(document).id,
        "presets": presets,
        "presets_off": off,
        "preset_missing": document.preset is not None and document.preset not in presets,
    }


def save(
    settings: Settings, catalogue: Catalogue, shot: Shot, edit: Edit | None, made_on: str | None
) -> Json:
    """Save the shot's edit, or remove it. The caller holds the review lock."""
    files = catalogue.list_files(shot_id=shot.id)
    found = originals(shot.shape, files)
    # Without a RAW the catalogue refuses any preset, and says why.
    if edit is not None and edit.preset is not None and found is not None and found.raw is not None:
        before = catalogue.edit_of(shot.id)
        # A preset that is gone since stays with the edit that has it (ADR-0046).
        kept = before is not None and before.preset == edit.preset
        if not kept and edit.preset not in _presets_for(settings, shot, found):
            raise InvalidEditError(
                f"Couldn't save the edit of shot {shot.id} ({shot.key}): there is no preset "
                f"{quoted(edit.preset)} for the camera of this photo. Nothing was changed.",
                hint="Load the photo again to see which presets it can have. A preset that was "
                "added, renamed or fitted anew is there once the preset check has run.",
            )
    action = review.set_edit(catalogue, shot, edit, made_on=made_on)
    roll = catalogue.get_roll_by_id(shot.roll_id)
    return {
        "roll": roll.name,
        "shot_id": shot.id,
        "action": action,
        "edit": edit_json(settings, shot, files, catalogue.edit_of(shot.id)),
        "undoable": review.undoable(catalogue, roll),
    }


def _presets_for(settings: Settings, shot: Shot, found: Originals) -> list[str]:
    """The names of the presets fitted to the camera of the shot's RAW, by the present recipe."""
    if found.raw is None:
        return []
    metadata = found.raw.metadata
    camera = Camera(metadata.make or shot.make or "", metadata.model or shot.model or "")
    try:
        keys = [path.name for path in luts_folder(settings).iterdir()]
    except OSError:
        # No check was run yet, or its folder can't be reached: no preset can be used either.
        return []
    names = set()
    for key in keys:
        try:
            preset, fitted_to, recipe = _fitted(record_path(lut_path(settings, key)))
        except (OSError, ValueError, KeyError, TypeError):
            continue  # a LUT that is being written, or a damaged one, which is no use
        if preset is not None and (fitted_to, recipe) == (camera, RECIPE.identity):
            names.add(preset)
    return sorted(names)


@lru_cache(maxsize=512)
def _fitted(record: Path) -> tuple[str | None, Camera, str]:
    """The preset, the camera and the recipe of a LUT, from the record beside it.

    Kept in memory, because every photo opened asks for all of them. The folder's name stands for
    the files the LUT was fitted to, so these three never change in it. The LUT itself is not
    read: a table of 64 steps takes too long for a request.
    """
    data: Any = json.loads(record.read_text(encoding="utf-8"))
    if "own_change" not in data:
        raise ValueError("a record from before each photo had its own change")
    preset, camera = data["preset"], data["camera"]
    # The name as the check and the catalogue's preset tables have it.
    name = None if preset is None else shown(preset)
    return name, Camera(camera["make"], camera["model"]), data["recipe"]
