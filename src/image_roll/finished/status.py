"""How the finished photos stand, for the command and the app, and another try.

``docs/promote-upload.md`` §17.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from image_roll.catalogue.finished import (
    NEEDS_NEW_RECIPE,
    WITHOUT_ITS_LUT,
    FinishedPhoto,
    PhotoState,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.finished.freeze import freeze_anew
from image_roll.finished.make import on
from image_roll.render.queue import Queue
from image_roll.render.recipe import RECIPE


@dataclass(frozen=True, slots=True)
class Standing:
    """The finished photos of a roll, each in one of the four."""

    in_immich: int = 0
    making: int = 0
    #: To be made, or made and to be sent.
    waiting: int = 0
    failed: list[FinishedPhoto] = field(default_factory=list)
    #: When the quiet hours end, while they keep a photo waiting, or a failed one from its next try.
    waits_until: datetime | None = None
    #: A photo is to be made, and the service that makes them has not come for a while.
    not_started: bool = False


def standing(settings: Settings, photos: Sequence[FinishedPhoto]) -> Standing:
    """How these photos stand now."""
    queue = Queue(settings)
    making = queue.working_on() if photos else None
    to_make = False
    counts = {"in_immich": 0, "making": 0, "waiting": 0}
    failed: list[FinishedPhoto] = []
    for photo in photos:
        if photo.state is PhotoState.IN_IMMICH:
            counts["in_immich"] += 1
        elif photo.sha1 is None and on(photo) == making:
            # Also one that failed before and is tried again now.
            counts["making"] += 1
        elif photo.state is PhotoState.FAILED:
            failed.append(photo)
        else:
            counts["waiting"] += 1
            to_make = to_make or photo.state is PhotoState.WAITING
    held = counts["waiting"] > 0 or any(photo.next_try_at is not None for photo in failed)
    waits_until = settings.quiet_hours.until() if held else None
    not_started = to_make and waits_until is None and queue.nobody_comes()
    return Standing(**counts, failed=failed, waits_until=waits_until, not_started=not_started)


#: What a person reads for ``not_started``, and what to do.
NOT_STARTED = "The server has not started on the finished photos."
NOT_STARTED_HINT = (
    "Check the service that makes them, image-roll-render-queue, as docs/runbook.md §7.10 says."
)


def can_be_retried(photo: FinishedPhoto) -> bool:
    """Whether :func:`retry` puts this failed photo back without another recipe."""
    return photo.helped_by_a_retry(RECIPE.identity)


def needs_this_recipe(photo: FinishedPhoto) -> bool:
    """Whether the photo could not come out as it was approved from a release that makes RAW files
    another way."""
    return (
        photo.state is not PhotoState.IN_IMMICH
        and photo.sha1 is None
        and photo.frozen.recipe == RECIPE.identity
        and photo.fault not in WITHOUT_ITS_LUT
    )


@dataclass(frozen=True, slots=True)
class Retried:
    """What another try did."""

    again: list[FinishedPhoto]
    #: Those that stay failed.
    left: list[FinishedPhoto]


def retry(
    settings: Settings,
    catalogue: Catalogue,
    roll: str,
    *,
    actor: str,
    with_new_recipe: bool = False,
) -> Retried:
    """Put the failed photos of a roll back to where they failed. A second time finds none.

    ``with_new_recipe`` is a person's choice to have those that failed for their recipe or their
    preset made with what the server has today, which can look different.
    """
    again = catalogue.retry_photos(roll, recipe=RECIPE.identity, actor=actor)
    if with_new_recipe:
        for photo in catalogue.finished_photos(roll, states={PhotoState.FAILED}):
            anew = freeze_anew(settings, photo) if photo.fault in NEEDS_NEW_RECIPE else None
            if anew is not None:
                again.append(catalogue.refreeze_photo(photo.id, *anew, actor=actor))
    return Retried(again, catalogue.finished_photos(roll, states={PhotoState.FAILED}))
