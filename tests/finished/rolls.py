"""A roll of edited photos for the tests of the finished ones, from its card to its close."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

import numpy as np
from PIL import Image

from image_roll.catalogue.edit import Crop, Edit, version_of
from image_roll.catalogue.finished import FinishedPhoto
from image_roll.catalogue.models import (
    Decision,
    FileKind,
    FileMetadata,
    Roll,
    RollState,
    ScannedFile,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import promote_roll
from image_roll.render.reduced import MAGIC, Measured, measured_file
from image_roll.upload.archive import archive_roll
from image_roll.upload.close import close_roll
from tests.promote.rolls import make_read_only

ROLL = "2026-12-01_test_01"
#: A RAW with its JPG, and another pair of the same name in another folder of the card.
PAIR = "DCIM/100TEST/DSCF0074"
NAMESAKE = "DCIM/101TEST/DSCF0074"
RAW_ONLY = "DCIM/100TEST/DSCF0075"
JPG_ONLY = "DCIM/100TEST/DSCF0076"
VIDEO = "DCIM/100TEST/MOV_0077"
SHOTS: Mapping[str, tuple[ShotShape, tuple[str, ...]]] = {
    PAIR: (ShotShape.RAW_RENDERED, (".JPG", ".RAF", ".RAF.xmp")),
    NAMESAKE: (ShotShape.RAW_RENDERED, (".JPG", ".RAF")),
    RAW_ONLY: (ShotShape.RAW, (".RAF",)),
    JPG_ONLY: (ShotShape.RENDERED, (".JPG",)),
    VIDEO: (ShotShape.VIDEO, (".MP4",)),
}
KINDS = {
    ".JPG": (FileKind.RENDERED, "jpeg"),
    ".RAF": (FileKind.RAW, "raf"),
    ".xmp": (FileKind.SIDECAR, "xmp"),
    ".MP4": (FileKind.VIDEO, "mp4"),
}
TAKEN = datetime(2026, 12, 1, 23, 30, 15, 250000)
#: The size of each JPG. The stand-in for darktable makes RAW files of 1500 by 1000.
JPG_SIZE = (900, 600)

BRIGHTER = Edit(exposure=5)
CROPPED = Edit(crop=Crop(0.1, 0.1, 0.5, 0.5), ratio="free")


def jpg(seed: str, size: tuple[int, int] = JPG_SIZE) -> bytes:
    """A small smooth photo, another one for each seed."""
    rng = np.random.default_rng(int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16))
    small = Image.fromarray(rng.integers(0, 255, (6, 9, 3), dtype=np.uint8))
    content = io.BytesIO()
    small.resize(size, Image.Resampling.BICUBIC).save(content, "JPEG", quality=95)
    return content.getvalue()


@dataclass(frozen=True, slots=True)
class EditedRoll:
    roll: Roll
    contents: dict[str, bytes]

    def sha256(self, path: str) -> str:
        return hashlib.sha256(self.contents[path]).hexdigest()

    def sha1(self, path: str) -> str:
        return hashlib.sha1(self.contents[path], usedforsecurity=False).hexdigest()


def build(
    settings: Settings,
    catalogue: Catalogue,
    name: str = ROLL,
    *,
    shots: Collection[str] = tuple(SHOTS),
    contents: Mapping[str, bytes] | None = None,
    offset: int | None = 60,
) -> EditedRoll:
    """A roll on the disk and in the catalogue, under review, with no decision and no edit."""
    folder = settings.inbox / name
    written: dict[str, bytes] = {}
    drafts: list[ShotDraft] = []
    for key in shots:
        shape, endings = SHOTS[key]
        files: list[ScannedFile] = []
        for ending in endings:
            path, seed = key + ending, f"{name}:{key}{ending}"
            kind, file_format = KINDS[PurePosixPath(path).suffix]
            content = jpg(seed) if kind is FileKind.RENDERED else seed.encode() * 50
            content = (contents or {}).get(path, content)
            written[path] = content
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            size = (1500, 1000) if kind is FileKind.RAW else JPG_SIZE
            files.append(
                ScannedFile(
                    PurePosixPath(path),
                    len(content),
                    hashlib.sha256(content).hexdigest(),
                    kind,
                    file_format,
                    FileMetadata(TAKEN, offset, "Demo", "Demo Camera", *size)
                    if kind is not FileKind.SIDECAR
                    else FileMetadata(),
                )
            )
        drafts.append(ShotDraft(key, shape, tuple(files), TAKEN, "Demo", "Demo Camera"))
    make_read_only(folder)
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    return EditedRoll(roll, written)


def shot_of(catalogue: Catalogue, roll: Roll, key: str) -> Shot:
    return next(shot for shot in catalogue.list_shots(roll.id) if shot.key == key)


def edit(catalogue: Catalogue, roll: Roll, edits: Mapping[str, Edit]) -> None:
    """Give shots an edit, in place of the one they may have."""
    for key, wanted in edits.items():
        shot = shot_of(catalogue, roll, key)
        before = version_of(catalogue.edit_of(shot.id))
        catalogue.set_edit(shot.id, wanted, made_on=before, actor="test", action="edited")


def keep(catalogue: Catalogue, roll: Roll, *keys: str) -> None:
    for shot in catalogue.list_shots(roll.id):
        if not keys or shot.key in keys:
            catalogue.set_decision(shot.id, Decision.KEEP, actor="test")


def leave_reduced(picture: Path, size: tuple[int, int], measured: Measured) -> None:
    """A grey reduced picture with what was measured, as the render queue leaves the two."""
    width, height = size
    picture.parent.mkdir(parents=True, exist_ok=True)
    grey = np.full((height, width, 3), 30_000, dtype="<u2").tobytes()
    sizes = b"".join(number.to_bytes(4, "little") for number in size)
    picture.write_bytes(MAGIC + sizes + grey)
    measured_file(picture).write_text(json.dumps({"format": 1, **asdict(measured)}))


def upload_and_close(settings: Settings, catalogue: Catalogue, roll: Roll) -> None:
    """What the upload does with a promoted roll, but for Immich: archive it and close it."""
    folder = settings.outbox / roll.name
    (folder / "READY").unlink()
    folder.rename(settings.done / roll.name)
    kept = {
        file.shot_id
        for file in catalogue.list_files(roll_id=roll.id)
        if file.stage is Stage.PROMOTED
    }
    for shot_id in kept:
        catalogue.move_shot_files(shot_id, Stage.UPLOADED, actor="test")
    catalogue.record_upload(roll.id, {}, actor="test", action="uploaded")
    archive_roll(catalogue, settings, roll.name)
    close_roll(catalogue, settings, roll.name)
    assert catalogue.get_roll(roll.name).state is RollState.CLOSED


def closed(
    settings: Settings,
    catalogue: Catalogue,
    edits: Mapping[str, Edit],
    name: str = ROLL,
    *,
    contents: Mapping[str, bytes] | None = None,
    offset: int | None = 60,
) -> tuple[EditedRoll, dict[str, FinishedPhoto]]:
    """A closed roll whose edited photos are due, by the key of their shot. All of it is kept."""
    built = build(settings, catalogue, name, contents=contents, offset=offset)
    edit(catalogue, built.roll, edits)
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, name)
    upload_and_close(settings, catalogue, built.roll)
    return built, {photo.shot: photo for photo in catalogue.finished_photos(name)}
