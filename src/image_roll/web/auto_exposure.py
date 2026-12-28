"""The exposure that the server works out for a photo that a person asks it for (ADR-0054,
``docs/api.md`` §4.24).

It goes by the plain photo, as its cached preview shows it, and never opens an original. The rule
is in :mod:`image_roll.edit.exposure`.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import replace
from typing import Any

from image_roll.catalogue.edit import NO_EDIT, version_of
from image_roll.catalogue.models import Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.edit.exposure import LONG_SIDE, Figure, exposure_for
from image_roll.web import edits
from image_roll.web.errors import ApiError
from image_roll.web.picture import DamagedError, small_preview
from image_roll.web.previews import NO_PREVIEW

type Json = dict[str, Any]


def auto_exposure(settings: Settings, catalogue: Catalogue, shot: Shot) -> Figure:
    """The exposure for the shot, in tenths of a stop. 0 for a photo that is fine.

    It is refused as a save of an edit is, and for a photo without a preview.
    """
    found = catalogue.editable(shot.id)
    roll = catalogue.get_roll_by_id(shot.roll_id)
    name = shot.key.rsplit("/", 1)[-1]

    def refused(why: str) -> ApiError:
        return ApiError(
            404,
            NO_PREVIEW,
            f"Couldn't work out the exposure of {name}: {why}. Nothing was changed.",
            hint="The original is safe in the inbox. Analyse the roll to make its preview again: "
            f"sudo image-roll-analyse {roll.name}",
        )

    preview = edits.preview_of(settings, roll.name, found)
    if preview is None:
        raise refused("there is no preview of it")
    try:
        return exposure_for(small_preview(settings, preview[0], LONG_SIDE))
    except DamagedError as error:
        raise refused("its preview can't be read") from error
    except OSError as error:
        raise ApiError(
            503,
            "dataset_not_ready",
            f"Couldn't work out the exposure of {name}: the server's disk did not give its preview "
            f"{preview[0]} ({error.strerror or error}). Nothing was changed.",
            hint="Check that the photos dataset is mounted and that its disk works, then try "
            "again.",
        ) from error


def set_auto_exposure(
    settings: Settings, catalogue: Catalogue, shot: Shot, writing: AbstractContextManager[object]
) -> Json:
    """Give the shot's edit that exposure, and leave the rest of the edit as it is.

    ``writing`` is the app's review lock. The photo is looked at before it is taken.
    """
    figure = auto_exposure(settings, catalogue, shot)
    with writing:
        before = catalogue.edit_of(shot.id)
        wanted = replace(before or NO_EDIT, exposure=figure.exposure)
        answer = edits.save(settings, catalogue, shot, wanted, version_of(before))
    return {**answer, **figure._asdict(), "changed": answer["action"] is not None}
