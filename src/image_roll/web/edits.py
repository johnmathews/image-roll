"""The edit of a photo in the API: its document, the file it reads and the presets it can have
(``docs/api.md`` §4.20).

The catalogue keeps the edit and refuses what no edit can hold (ADR-0046). What it can't know is
which presets there are: that is in the LUTs the last preset check left on the disk, each with a
record of the camera and the recipe it holds for. They are only read here.
"""

from __future__ import annotations

import logging
from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from image_roll.analysis.preview import ProxySize, cache_path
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
from image_roll.edit.finish import turned_edit
from image_roll.finished.freeze import changes_the_photo
from image_roll.presets.errors import LutsNotReadError
from image_roll.presets.fitted import Luts, camera_named, look_up
from image_roll.render.camera import camera_picture
from image_roll.render.reduced import Measured, measured_with, reduced_file, size_of
from image_roll.web import review
from image_roll.web.picture import stamp_of

type Json = dict[str, Any]

#: Why a photo can have no preset.
NO_RAW = "no_raw"
NO_PRESET_FITS = "no_preset_fits"
DAMAGED = "damaged"
#: The EXIF orientations that swap the width and the height.
_QUARTER_TURNS = frozenset({5, 6, 7, 8})

_NO_LUTS = Luts({}, {})

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Reduced:
    """The reduced picture of a shot's RAW, and what was measured with it."""

    picture: Path
    #: What stands for its content.
    stamp: tuple[int, int]
    size: tuple[int, int]
    measured: Measured
    #: The preview of the JPG or HEIC beside the RAW. ``None`` for a RAW alone.
    camera: Path | None


def reduced_of(settings: Settings, roll: str, shot: Shot, found: Originals) -> Reduced | None:
    """The RAW when an edit can be made of it, as ``GET /api/shots/{id}/raw`` counts it ready.

    The shot has to have a RAW. One look at the disk, once it was read.
    """
    assert found.raw is not None
    path = reduced_file(settings, roll, found.raw.sha256)
    stamp = stamp_of(path)
    if stamp is None:
        return None
    beside = [each for each in (found.rendered, found.raw) if each is not None]
    camera = camera_picture(settings, roll, shot, beside)
    preview = None if camera is None else camera.preview
    read = _read_reduced(path, stamp, preview)
    if read is None or read[1].unplaced is not None:
        # A preview that comes later lets the place be measured after all, and the picture is
        # the same until then.
        size, measured = size_of(path), measured_with(path, preview)
        read = None if size is None or measured is None else (size, measured)
    return None if read is None else Reduced(path, stamp, *read, preview)


@lru_cache(maxsize=1024)
def _read_reduced(
    path: Path, _stamp: tuple[int, int], camera: Path | None
) -> tuple[tuple[int, int], Measured] | None:
    """The file with what was measured is written before each picture, so the picture's stamp
    stands for both."""
    size, measured = size_of(path), measured_with(path, camera)
    return None if size is None or measured is None else (size, measured)


def preview_of(
    settings: Settings, roll: str, found: Originals
) -> tuple[Path, tuple[int, int]] | None:
    """The cached preview that shows the shot, with what stands for its content: that of its JPG or
    HEIC, or else the RAW's own. ``None`` when neither is there."""
    for file in (found.rendered, found.raw):
        if file is not None:
            path = cache_path(settings, roll, file.sha256, ProxySize.PREVIEW)
            stamp = stamp_of(path)
            if stamp is not None:
                return path, stamp
    return None


def frame_of_shot(
    settings: Settings, roll: str, shot: Shot, found: Originals
) -> tuple[int, int] | None:
    """The size of the frame that the shape of an edit is measured in, for a shot with a RAW and
    a JPG or HEIC: that of the RAW's picture as it is seen (ADR-0045).

    Once the RAW's reduced picture is there, only its size counts. Until then it is what the
    catalogue has of the file. ``None`` for a shot with one file, and where nobody knows: the
    picture on show is the frame then.
    """
    if found.raw is None or found.rendered is None:
        return None
    reduced = reduced_of(settings, roll, shot, found)
    if reduced is not None:
        return reduced.size
    metadata = found.raw.metadata
    if not metadata.width or not metadata.height:
        return None
    if metadata.extra.get("Orientation") in _QUARTER_TURNS:
        return metadata.height, metadata.width
    return metadata.width, metadata.height


def edit_json(
    settings: Settings, roll: str, shot: Shot, files: Sequence[FileRecord], edit: Edit | None
) -> Json | None:
    """The edit of a shot, or what a new one starts from. ``None`` for a shot that has no photo
    to edit, such as a video.

    A disk that does not give the LUTs keeps nobody from the rest: no preset is listed then, and
    none is told as missing or as one that doesn't fit.
    """
    found = originals(shot.shape, files)
    if found is None:
        return None
    document = edit or NO_EDIT
    luts, known = _NO_LUTS, True
    try:
        if found.raw is not None:
            luts = fits(settings, shot, found.raw)
    except LutsNotReadError as error:
        logger.warning("the presets of shot %d are not known: %s", shot.id, error)
        known = False
    presets = names_of(luts.fitted)
    off = None
    if known and not presets:
        off = NO_RAW if found.raw is None else _why_none(luts)
    frame = frame_of_shot(settings, roll, shot, found)
    return {
        "version": version_of(edit),
        "document": as_json(document),
        "reads": found.read_by(document).id,
        "frame": None if frame is None else {"width": frame[0], "height": frame[1]},
        "presets": presets,
        "presets_off": off,
        "preset_missing": known and document.preset is not None and document.preset not in presets,
    }


def _why_none(luts: Luts) -> str:
    """Why the photo of a RAW has no preset. A LUT that nobody can name can be any preset's."""
    return DAMAGED if names_of(luts.damaged) or luts.unnamed is not None else NO_PRESET_FITS


def is_edited(found: Originals | None, edits: Mapping[str, Edit | None]) -> bool:
    """Whether a shot counts as edited, by the approval's own rule (``changes_the_photo``): an edit
    that is stored and changes nothing is none.

    ``edits`` are the roll's, as the store has them. One that can't be read counts.
    """
    if found is None or found.owner.sha256 not in edits:
        return False
    edit = edits[found.owner.sha256]
    return edit is None or changes_the_photo(edit, found)


def save(
    settings: Settings, catalogue: Catalogue, shot: Shot, edit: Edit | None, made_on: str | None
) -> Json:
    """Save the shot's edit, or remove it. The caller holds the review lock."""
    files = catalogue.list_files(shot_id=shot.id)
    found = originals(shot.shape, files)
    presets: Container[str] | None = None
    try:
        presets = None if found is None else _presets_for(settings, shot, found)
    except LutsNotReadError as error:
        presets = _NotKnown(error)
    action = review.set_edit(catalogue, shot, edit, made_on=made_on, presets=presets)
    roll = catalogue.get_roll_by_id(shot.roll_id)
    return {
        "roll": roll.name,
        "shot_id": shot.id,
        "action": action,
        "edit": edit_json(settings, roll.name, shot, files, catalogue.edit_of(shot.id)),
        "undoable": review.undoable(catalogue, roll),
    }


def turn(settings: Settings, catalogue: Catalogue, shot: Shot) -> Json:
    """Turn the shot's photo a quarter clockwise, on top of the edit as it is stored now, and
    answer as :func:`save` does. The caller holds the review lock, so none of two is lost."""
    before = catalogue.edit_of(shot.id)
    edit = turned_edit(before or NO_EDIT)
    found = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
    # Turned all the way round, with nothing else, is no edit.
    is_none = found is not None and not changes_the_photo(edit, found)
    return save(settings, catalogue, shot, None if is_none else edit, version_of(before))


class _NotKnown(Container[str]):
    """The presets, when the disk does not give them. Only an edit that needs one is refused."""

    def __init__(self, error: LutsNotReadError) -> None:
        self._error = error

    def __contains__(self, preset: object) -> bool:
        raise LutsNotReadError(
            self._error.error,
            self._error.path,
            said=f"Couldn't save the edit: {self._error.reason}, so nobody knows whether the photo "
            f"can have the preset {preset!r}. Nothing was changed.",
        )


def fits(settings: Settings, shot: Shot, raw: FileRecord) -> Luts:
    """The LUTs fitted to the camera of the shot's RAW, by preset, and by ``None`` for no preset.
    Raises ``LutsNotReadError`` when the disk does not say which there are."""
    make, model = raw.metadata.make or shot.make, raw.metadata.model or shot.model
    return look_up(settings, camera_named(make or "", model or ""))


def names_of(luts: Iterable[str | None]) -> list[str]:
    """The presets among them, in the order the app has them everywhere."""
    return sorted(name for name in luts if name is not None)


def _presets_for(settings: Settings, shot: Shot, found: Originals) -> list[str]:
    return [] if found.raw is None else names_of(fits(settings, shot, found.raw).fitted)
