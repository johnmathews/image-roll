"""The edit of a photo in the API: its document, the file it reads and the presets it can have
(``docs/api.md`` §4.20).

The catalogue keeps the edit and refuses what no edit can hold (ADR-0046). What it can't know is
which presets there are: that is in the LUTs the last preset check left on the disk, each with a
record of the camera and the recipe it holds for. They are only read here.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from image_roll.catalogue.edit import (
    NO_EDIT,
    Edit,
    Originals,
    as_json,
    originals,
    version_of,
)
from image_roll.catalogue.models import FileRecord, Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.presets.fitted import Fitted, camera_named, fitted_to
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
    presets = None if found is None else _presets_for(settings, shot, found)
    action = review.set_edit(catalogue, shot, edit, made_on=made_on, presets=presets)
    roll = catalogue.get_roll_by_id(shot.roll_id)
    return {
        "roll": roll.name,
        "shot_id": shot.id,
        "action": action,
        "edit": edit_json(settings, shot, files, catalogue.edit_of(shot.id)),
        "undoable": review.undoable(catalogue, roll),
    }


def fits(settings: Settings, shot: Shot, raw: FileRecord) -> dict[str | None, Fitted]:
    """The LUTs fitted to the camera of the shot's RAW, by preset, and by ``None`` for no preset."""
    make, model = raw.metadata.make or shot.make, raw.metadata.model or shot.model
    return fitted_to(settings, camera_named(make or "", model or ""))


def names_of(luts: Iterable[str | None]) -> list[str]:
    """The presets among them, in the order the app has them everywhere."""
    return sorted(name for name in luts if name is not None)


def _presets_for(settings: Settings, shot: Shot, found: Originals) -> list[str]:
    return [] if found.raw is None else names_of(fits(settings, shot, found.raw))
