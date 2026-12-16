"""Take the demo roll past review, with files that are not in Immich.

``image-roll demo-upload`` marks keep the best shot of each burst and every
single, approves the roll, then runs the real upload, archive and close
(``image_roll.upload.immich_go``). The stand-ins are immich-go and Immich
(:mod:`image_roll.demo.stand_in`). The stand-in immich-go contacts no server and
logs the files named here as left out of the upload, so the catalogue records
them as not in Immich (ADR-0014) and the app's note can show them (docs/api.md
§2.2). The stand-in Immich answers the check by checksum after the upload
(ADR-0019) on a port of ``127.0.0.1``, and holds every file it is asked about.
"""

from __future__ import annotations

import json
import tempfile
import uuid
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Decision, FileRecord
from image_roll.catalogue.store import Catalogue
from image_roll.config import ENV_PHOTOS_ROOT, Settings
from image_roll.demo import stand_in
from image_roll.demo.build import DEMO_SHOTS, DEMO_SOURCE, DemoError
from image_roll.promote.promote import promote_roll
from image_roll.upload.immich_go import UploadResult, upload_roll

#: How many files the stand-in leaves out: none, the one file of an unknown type, or every
#: kept file that is not a JPEG or a HEIC (14 on the demo roll).
LEFT_OUT: tuple[str, ...] = ("none", "one", "many")

#: Who the event log names for the decisions this module makes.
ACTOR = "demo"
#: The decision action's name, as the review API logs one (docs/api.md §5).
DECISION_ACTION = "decision_action"
#: The key the stand-ins are given. The stand-in Immich's address is a port of 127.0.0.1.
STAND_IN_KEY = "demo-stand-in-key-not-a-secret"

_UNKNOWN = ("discovered unknown file", "useless file")
_UNSUPPORTED = ("discovered unsupported file", "unsupported file type")
#: The kept files a real immich-go takes in the demo's story: everything else is left out.
_TAKEN = frozenset({".jpg", ".heic"})
#: The files a real immich-go does not know at all. Any other type is unsupported.
_UNKNOWN_TYPES = frozenset({".bin", ".xmp"})


class DemoUploadError(DemoError):
    """The demo roll was not taken past review."""


def kept_stems() -> frozenset[str]:
    """The shots the demo keeps, by file name without its extension: each burst's best and
    every single."""
    return frozenset(shot.stem for shot in DEMO_SHOTS if shot.burst is None or shot.best)


def upload_demo_roll(settings: Settings, left_out: str) -> UploadResult:
    """Keep, approve, upload, archive and close the dataset's demo roll, leaving out files.

    ``left_out`` is one of :data:`LEFT_OUT`. Only the demo roll is touched, and only
    while it is under review: a dataset with no demo roll, or a demo roll already
    approved, raises :class:`DemoUploadError` and nothing changes. The Immich settings
    of ``settings`` are never used: the stand-ins get their own.
    """
    if left_out not in LEFT_OUT:
        raise ValueError(f"left_out must be one of {LEFT_OUT}, not {left_out!r}")
    fresh = (
        f"Delete the folder {ENV_PHOTOS_ROOT} names, then run: image-roll demo-roll, "
        f"and then: image-roll demo-upload {left_out}"
    )
    if not settings.catalogue_db.exists():
        raise _no_demo_roll(settings)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = next((each for each in catalogue.list_rolls() if each.source == DEMO_SOURCE), None)
        if roll is None:
            raise _no_demo_roll(settings)
        if roll.state not in REVIEWABLE_ROLL_STATES:
            raise DemoUploadError(
                f"Couldn't upload the demo roll {roll.name}: it is already {roll.state}, and only "
                "a roll under review can be approved and uploaded. Nothing was changed.",
                hint=fresh,
            )
        stems = kept_stems()
        records = catalogue.list_files(roll_id=roll.id)
        keep = sorted({record.shot_id for record in records if record.rel_path.stem in stems})
        catalogue.set_decisions(
            roll.id,
            [(shot_id, Decision.KEEP) for shot_id in keep],
            actor=ACTOR,
            action=DECISION_ACTION,
            detail={"id": uuid.uuid4().hex[:12], "decision": Decision.KEEP.value},
        )
        promote_roll(catalogue, settings, roll.name)
        kept = [record for record in records if record.shot_id in keep]
        with (
            tempfile.TemporaryDirectory(prefix="image-roll-demo-immich-go-") as temporary,
            stand_in.immich(STAND_IN_KEY) as server,
        ):
            folder = Path(temporary)
            program = folder / "immich-go"
            program.write_text(stand_in.script(folder))
            program.chmod(0o755)
            (folder / stand_in.LEFT_OUT_FILE).write_text(json.dumps(_left_out(left_out, kept)))
            stand = replace(
                settings,
                immich_go=str(program),
                immich_server=server,
                immich_api_key=STAND_IN_KEY,
            )
            return upload_roll(catalogue, stand, roll.name)


def _left_out(choice: str, kept: Sequence[FileRecord]) -> list[list[str]]:
    """The kept files the stand-in leaves out, in the order catalogued, each with what its
    log says: ``[path in the roll, event, reason]``."""
    chosen: list[FileRecord]
    if choice == "one":
        chosen = [record for record in kept if record.rel_path.suffix.lower() == ".bin"]
    elif choice == "many":
        chosen = [record for record in kept if record.rel_path.suffix.lower() not in _TAKEN]
    else:
        chosen = []
    listed: list[list[str]] = []
    for record in sorted(chosen, key=lambda each: each.id):
        event, reason = (
            _UNKNOWN if record.rel_path.suffix.lower() in _UNKNOWN_TYPES else _UNSUPPORTED
        )
        listed.append([str(record.rel_path), event, reason])
    return listed


def _no_demo_roll(settings: Settings) -> DemoUploadError:
    return DemoUploadError(
        f"Couldn't upload the demo roll: the dataset at {settings.photos_root} holds no demo "
        "roll. Nothing was changed.",
        hint="Build it first: image-roll demo-roll",
    )
