"""How many kept photos of a roll are ready to edit (``docs/api.md`` §4.23).

The render queue's command prepares them ahead of time, and :class:`image_roll.render.ahead.Ahead`
knows how they stand. Nothing here starts it or changes what it noted.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.render.ahead import Ahead
from image_roll.render.queue import Queue
from image_roll.web.errors import ApiError

type Json = dict[str, Any]

READY_PATH = "/api/rolls/{name}/ready-to-edit"


def install_ready(
    app: FastAPI, settings: Settings, *, open_catalogue: Callable[[], Catalogue]
) -> None:
    """Add the route of the count. ``open_catalogue`` is the app's own."""

    @app.get(READY_PATH)
    def get_ready_to_edit(name: str) -> Json | None:
        with open_catalogue() as catalogue:
            roll = catalogue.get_roll(name)
            try:
                count = Ahead(settings, Queue(settings)).count(catalogue, roll.name)
            except OSError as error:
                raise ApiError(
                    503,
                    "dataset_not_ready",
                    f"Couldn't see which photos of roll {name!r} are ready to edit: the server's "
                    f"disk did not give {error.filename or settings.previews} "
                    f"({error.strerror or error}).",
                    hint="Check that the photos dataset is mounted, that its disk works and that "
                    "image-roll's user can read it.",
                ) from error
        if count is None:
            return None
        until, held_up_by = count.waits_until, count.held_up_by
        return {
            "ready": count.ready,
            "of": count.of,
            "given_up": count.given_up,
            "waits_until": None if until is None else until.isoformat(),
            "held_up_by": None if held_up_by is None else held_up_by.value,
        }
