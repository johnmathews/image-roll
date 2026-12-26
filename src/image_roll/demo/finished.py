"""``image-roll demo-finished``: the demo roll with edited photos, in each state of theirs.

The demo's RAW files are stand-ins that no decoder reads, and no Immich is at hand, so nothing here
makes a finished photo or sends one. It writes the states that the real services write, through the
catalogue and the render queue's own lock, so the app's lines about the finished photos can be seen
and tested (docs/frontend.md §12.1). The edits, the approval, the upload and the close are real.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from time import sleep

from image_roll.catalogue.edit import Edit, originals
from image_roll.catalogue.finished import Fault, FinishedPhoto, PhotoState
from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Decision, Roll, Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_PHOTOS_ROOT, Settings
from image_roll.demo.build import DEMO_SOURCE, DemoError
from image_roll.demo.upload import ACTOR, DECISION_ACTION, kept_stems, upload_demo_roll
from image_roll.finished.make import on
from image_roll.presets.files import luts_folder
from image_roll.render.queue import Queue

#: ``preset-gone`` and ``preset-damaged`` leave the roll under review. The others take it past.
HOW = ("preset-gone", "preset-damaged", "making", "failed", "stuck", "done")
_UNDER_REVIEW = frozenset({"preset-gone", "preset-damaged"})
#: The states whose last photo can't be made for its preset.
_WITHOUT_PRESET = frozenset({"preset-gone", "stuck"})

#: How many of the kept photos are edited. The last one has a preset.
EDITED = 4
#: A preset of the demo's own check, and one that no check has made.
PRESET, GONE = "Warm evening", "Golden hour"
NO_ROOM = "A disk of the server is too full. Free some room on it."
#: The edit action's name, as the review API logs one, so that Undo takes it back.
_EDIT_ACTION = "edit_action"
#: A hold without an end looks this often whether it was stopped.
_LOOK_SECONDS = 0.2


class DemoFinishedError(DemoError):
    """The demo roll was not brought to the state asked for."""


def show_demo_finished(
    settings: Settings,
    how: str,
    *,
    seconds: float | None = None,
    say: Callable[[str], None] = lambda line: None,
) -> None:
    """Bring the demo roll's finished photos to the state ``how``, one of :data:`HOW`.

    ``making`` holds the last photo for ``seconds``, or until Ctrl+C without them, and then it is in
    Immich as the others are.
    """
    if how not in HOW:
        raise ValueError(f"how must be one of {HOW}, not {how!r}")
    roll = _demo_roll(settings, how)
    if roll.state in REVIEWABLE_ROLL_STATES:
        _edit(settings, roll, GONE if how in _WITHOUT_PRESET else PRESET)
        if how == "preset-damaged":
            _damage(settings)
        if how not in _UNDER_REVIEW:
            upload_demo_roll(settings, "none")
    elif how in _UNDER_REVIEW:
        raise _started(roll, how, "is past review, and nobody can edit its photos any more")
    if how in _UNDER_REVIEW:
        say(f"{EDITED} kept photos of the demo roll {roll.name} are edited: {how}.")
        return
    with Catalogue.open(settings.catalogue_db) as catalogue:
        left = [
            photo
            for photo in catalogue.finished_photos(roll.name)
            if photo.state is not PhotoState.IN_IMMICH
        ]
        if not left:
            raise _started(roll, how, "has no finished photo that is still to come")
        *others, last = left
        for photo in others:
            _in_immich(catalogue, photo)
        if how == "failed":
            _fail(catalogue, last)
        elif how == "making":
            say(f"{last.name} of roll {roll.name} is being made.")
            _hold(settings, last, seconds)
        if how in {"making", "done"}:
            _in_immich(catalogue, last)
    say(f"The finished photos of the demo roll {roll.name}: {how}.")


def _demo_roll(settings: Settings, how: str) -> Roll:
    # What is written here is made up, so it must never reach a real roll.
    if settings.catalogue_db.is_file():
        with Catalogue.open(settings.catalogue_db) as catalogue:
            rolls = catalogue.list_rolls()
        if len(rolls) == 1 and rolls[0].source == DEMO_SOURCE:
            return rolls[0]
    raise DemoFinishedError(
        f"Couldn't show the demo's finished photos ({how}): the dataset at {settings.photos_root} "
        "does not hold the demo roll alone. Nothing was changed.",
        hint="Build the demo roll in a local folder first: image-roll demo-roll",
    )


def _started(roll: Roll, how: str, why: str) -> DemoFinishedError:
    return DemoFinishedError(
        f"Couldn't show the demo's finished photos ({how}): the roll {roll.name} {why}. Nothing "
        "was changed.",
        hint=f"Delete the folder {ENV_PHOTOS_ROOT} names, then run: image-roll demo-roll, and "
        f"then: image-roll demo-finished {how}",
    )


def _edit(settings: Settings, roll: Roll, preset: str) -> None:
    """Keep and edit the photos, unless some were edited before."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        if catalogue.edits_of_roll(roll.id):
            return
        chosen = _photos(catalogue, roll)
        catalogue.set_decisions(
            roll.id,
            [(shot.id, Decision.KEEP) for shot in chosen],
            actor=ACTOR,
            action=DECISION_ACTION,
            detail={"id": uuid.uuid4().hex[:12], "decision": Decision.KEEP.value},
        )
        *others, last = chosen
        for shot in others:
            _save(catalogue, shot, Edit(exposure=5))
        _save(catalogue, last, Edit(preset=preset))


def _photos(catalogue: Catalogue, roll: Roll) -> list[Shot]:
    """The first photos with a RAW and a JPG that the demo's upload keeps too."""
    stems = kept_stems()
    found = []
    for shot in catalogue.list_shots(roll.id):
        files = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
        if shot.key.rsplit("/", 1)[-1] not in stems or files is None:
            continue
        if files.raw is not None and files.rendered is not None:
            found.append(shot)
    return found[:EDITED]


def _save(catalogue: Catalogue, shot: Shot, edit: Edit) -> None:
    catalogue.set_edit(
        shot.id,
        edit,
        made_on=None,
        actor=ACTOR,
        action=_EDIT_ACTION,
        detail={"id": uuid.uuid4().hex[:12]},
    )


def _damage(settings: Settings) -> None:
    """Write other bytes over the LUT of the preset, as a failing disk would."""
    for record in luts_folder(settings).rglob("*.json"):
        if f'"{PRESET}"' in record.read_text():
            record.with_suffix("").write_bytes(b"damaged by the demo")


def _in_immich(catalogue: Catalogue, photo: FinishedPhoto) -> None:
    # A failed one stays as it is, unless it failed for a reason that passes.
    if photo.fault is not None and not photo.fault.passes:
        return
    if photo.sha1 is None:
        made_up = hashlib.sha1(photo.name.encode(), usedforsecurity=False).hexdigest()
        catalogue.photo_made(photo.id, made_up, actor=ACTOR)
    catalogue.photo_in_immich(photo.id, f"demo-{photo.id}", actor=ACTOR)


def _fail(catalogue: Catalogue, photo: FinishedPhoto) -> None:
    catalogue.photo_failed(photo.id, Fault.NO_ROOM, NO_ROOM, now=datetime.now(UTC), actor=ACTOR)


def _hold(settings: Settings, photo: FinishedPhoto, seconds: float | None) -> None:
    """Be on this photo, as the render queue's run is while it makes it."""
    queue = Queue(settings)
    with queue.at_work():
        queue.says_it_is_on(on(photo))
        if seconds is not None:
            sleep(seconds)
            return
        while True:
            sleep(_LOOK_SECONDS)
