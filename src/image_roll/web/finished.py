"""The finished photos of a roll's edits in the API (``docs/api.md`` §4.22).

The app makes and sends none. It shows how they stand, and puts the failed ones back for the
services that do.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from fastapi import Depends, FastAPI
from pydantic import BaseModel, ConfigDict

from image_roll.catalogue.edit import Edit
from image_roll.catalogue.finished import FinishedPhoto
from image_roll.catalogue.models import FileRecord, Roll, Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished.freeze import unfinishable
from image_roll.finished.make import wake_if_due
from image_roll.finished.status import (
    NOT_STARTED,
    NOT_STARTED_HINT,
    can_be_retried,
    retry,
    standing,
)
from image_roll.web.guard import require_json
from image_roll.web.review import ACTOR

type Json = dict[str, Any]

RETRY_PATH = "/api/rolls/{name}/finished-photos/retry"

_logger = logging.getLogger("image_roll.web")


class _Nothing(BaseModel):
    """The body of the request for another try: ``{}``."""

    model_config = ConfigDict(extra="forbid")


def install_finished(
    app: FastAPI, settings: Settings, *, open_catalogue: Callable[[], Catalogue]
) -> None:
    """Add the route for another try. ``open_catalogue`` is the app's own."""

    @app.post(RETRY_PATH, dependencies=[Depends(require_json)])
    def try_finished_photos_again(name: str, body: _Nothing) -> Json:
        with open_catalogue() as catalogue:
            if not catalogue.finished_photos(name):
                catalogue.get_roll(name)  # A retired roll has its photos still.
            retried = retry(settings, catalogue, name, actor=ACTOR)
            try:
                wake_if_due(settings)
            except ImageRollError as error:
                # They are put back. The upload's timer wakes the queue's service too.
                _logger.warning("%s", error)
            return {
                "roll": name,
                "retried": len(retried.again),
                "finished_photos": finished_photos(settings, catalogue, name),
            }


def finished_photos(settings: Settings, catalogue: Catalogue, roll: str) -> Json | None:
    """How a roll's finished photos stand. ``None`` for a roll that has none."""
    photos = catalogue.finished_photos(roll)
    if not photos:
        return None
    found = standing(settings, photos)
    return {
        "in_immich": found.in_immich,
        "making": found.making,
        "waiting": found.waiting,
        "failed": len(found.failed),
        "waits_until": None if found.waits_until is None else found.waits_until.isoformat(),
        "not_started": {"message": NOT_STARTED, "hint": NOT_STARTED_HINT}
        if found.not_started
        else None,
        "failures": [_failure(photo) for photo in found.failed],
    }


def _failure(photo: FinishedPhoto) -> Json:
    again = photo.next_try_at
    return {
        "id": photo.id,
        "shot_key": photo.shot,
        "name": photo.shot.rsplit("/", 1)[-1],
        "kind": photo.fault,
        "reason": photo.why,
        "next_try_at": None if again is None else again.isoformat(),
        "can_retry": can_be_retried(photo),
    }


def cannot_be_finished(
    settings: Settings,
    roll: Roll,
    shots: Sequence[Shot],
    files: Mapping[int, Sequence[FileRecord]],
    edits: Mapping[str, Edit | None],
) -> list[Json]:
    """The keepers whose finished photo would fail, were the roll approved now."""
    return [
        {"shot_id": each.shot_id, "name": each.name, "kind": each.fault, "reason": each.why}
        for each in unfinishable(settings, roll, shots, files, edits)
    ]
