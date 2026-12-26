"""What each finished photo of a roll is made from, written down when the roll is approved.

The approval is one transaction, and everybody else waits while it runs. So :class:`Gathered` reads
the disk before it, and inside it only the catalogue is read again. When an edit was changed in
between, the approval starts over.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from PIL import Image

from image_roll.catalogue.edit import NO_EDIT, Crop, Edit, Originals, originals
from image_roll.catalogue.finished import (
    NOT_COMPARED,
    Fault,
    FinishedPhoto,
    Frozen,
    FrozenOriginal,
    Lies,
    PackedLut,
    PhotoDraft,
)
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.catalogue.models import Decision, FileKind, FileRecord, Roll, Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.presets.fitted import Fitted, camera_named, fitted_to
from image_roll.render.camera import camera_picture
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import measured_with, reduced_file, size_of

#: What stands before the original's name. Immich's uploader pairs files by how their names start,
#: and so does our ingest, so the name must not start as the original's does.
PREFIX = "edited-"
#: How often an approval starts over because an edit changed while the disk was read.
_AT_MOST = 5
#: The EXIF orientations that swap the width and the height.
_QUARTER_TURNS = frozenset({5, 6, 7, 8})
_WHOLE_FRAME = Crop(0.0, 0.0, 1.0, 1.0)

type Kept = Callable[[Sequence[Shot]], Collection[int]]


class _ChangedMeanwhileError(Exception):
    """An edit is not the one that was gathered."""


@dataclass(frozen=True, slots=True)
class Unfinishable:
    """A photo with an edit whose finished photo can't be made as things are now."""

    shot_id: int
    name: str
    fault: Fault
    why: str


@dataclass(frozen=True, slots=True)
class _OnDisk:
    """What the disk has for one edit."""

    edit: Edit | None
    fitted: Fitted | None = None
    lut: PackedLut | None = None
    lies: Lies = NOT_COMPARED
    fault: Fault | None = None
    why: str | None = None


def approve(
    settings: Settings, catalogue: Catalogue, roll: Roll, kept: Kept, *, actor: str
) -> Roll:
    """Approve the roll, and freeze a finished photo for each kept shot whose edit changes it.

    ``kept`` gives the ids of the shots that the approval keeps. A photo that can't be made is
    frozen as one that failed: nothing here keeps a roll from being approved but an edit that is
    changed again and again meanwhile.
    """
    for _ in range(_AT_MOST):
        gathered = _gather(settings, catalogue, roll)

        def photos(approved: Roll, gathered: Mapping[str, _OnDisk] = gathered) -> list[PhotoDraft]:
            return _drafts(catalogue, approved, gathered, kept)

        try:
            return catalogue.approve_roll(roll.id, photos, actor=actor)
        except _ChangedMeanwhileError:
            continue
    raise ImageRollError(
        f"Couldn't approve roll {roll.name!r}: its edits were changed while they were read, "
        f"{_AT_MOST} times in a row. Nothing was approved.",
        hint="Finish editing its photos, in every tab and on every device, then approve it again.",
    )


def unfinishable(
    settings: Settings,
    roll: Roll,
    shots: Sequence[Shot],
    files: Mapping[int, Sequence[FileRecord]],
    edits: Mapping[str, Edit | None],
) -> list[Unfinishable]:
    """The shots marked keep whose finished photo would fail if the roll were approved now.

    ``files`` are the roll's by shot, and ``edits`` as the store has them for the roll.
    """
    cameras: _Cameras = {}
    listed: list[Unfinishable] = []
    for shot in shots if edits else ():
        found = originals(shot.shape, files.get(shot.id, ()))
        if shot.decision is Decision.KEEP and found is not None and found.owner.sha256 in edits:
            edit = edits[found.owner.sha256]
            if edit is None or changes_the_photo(edit, found):
                fault = _fault_of(shot, edit, _fitted(settings, cameras, shot, found, edit))
                if fault is not None:
                    listed.append(Unfinishable(shot.id, name_of(shot), *fault))
    return listed


def changes_the_photo(edit: Edit, found: Originals) -> bool:
    """Whether the picture with this edit is another one than without."""
    if edit.needs_raw:
        return True
    if edit.ratio == "free" and not edit.ratio_turned:
        edit = replace(edit, ratio=NO_EDIT.ratio)
    # Of a shot with two files the frame can be larger than the camera's picture.
    if edit.crop == _WHOLE_FRAME and (found.raw is None or found.rendered is None):
        edit = replace(edit, crop=None, beyond_camera=False)
    return edit != NO_EDIT


def freeze_anew(settings: Settings, photo: FinishedPhoto) -> tuple[Frozen, PackedLut | None] | None:
    """The photo with the recipe of this release and the LUT that its preset has now. ``None`` when
    the preset has none. The edit and the look stay those of the approval."""
    edit = photo.frozen.edit
    if edit is None:
        return None
    camera = camera_named(photo.frozen.make or "", photo.frozen.model or "")
    fitted = fitted_to(settings, camera).get(edit.preset)
    try:
        lut = None if fitted is None else _packed(fitted)
    except OSError as error:
        raise ImageRollError(
            f"Couldn't have {photo.name} made anew: the server's disk did not give its LUT "
            f"({error.strerror or error}). It stays as it was.",
            hint="Check that the disk works, then run the same command again.",
        ) from error
    if lut is None and (fitted is not None or edit.preset is not None):
        return None
    rule = None if fitted is None or fitted.rule is None else fitted.rule.to_json()
    return replace(photo.frozen, recipe=RECIPE.identity, rule=rule), lut


# --- before the transaction ------------------------------------------------------------------

type _Cameras = dict[tuple[str, str], dict[str | None, Fitted]]


def _gather(settings: Settings, catalogue: Catalogue, roll: Roll) -> dict[str, _OnDisk]:
    """What the disk has for each edit of the roll, by the checksum of the edit's original. A roll
    without edits costs one question to the catalogue."""
    edits = catalogue.edits_of_roll(roll.id)
    if not edits:
        return {}
    files = _by_shot(catalogue.list_files(roll_id=roll.id))
    cameras: _Cameras = {}
    luts: dict[str, PackedLut | str] = {}
    gathered: dict[str, _OnDisk] = {}
    for shot in catalogue.list_shots(roll.id):
        found = originals(shot.shape, files.get(shot.id, ()))
        if found is None or found.owner.sha256 not in edits:
            continue
        edit = edits[found.owner.sha256]
        fitted = _fitted(settings, cameras, shot, found, edit)
        fault = _fault_of(shot, edit, fitted)
        lut = None
        if fitted is not None:
            if fitted.sha256 not in luts:
                luts[fitted.sha256] = _packed_or_why(fitted)
            packed = luts[fitted.sha256]
            if isinstance(packed, str):
                fault = _preset_gone(shot, fitted.preset, packed)
            else:
                lut = packed
        lies = NOT_COMPARED
        if edit is not None:
            lies = _lies(settings, roll.name, shot, files[shot.id], found, edit)
        gathered[found.owner.sha256] = _OnDisk(edit, fitted, lut, lies, *(fault or (None, None)))
    return gathered


def _fitted(
    settings: Settings, cameras: _Cameras, shot: Shot, found: Originals, edit: Edit | None
) -> Fitted | None:
    """The LUT that the Edit view draws this edit with. ``None`` for a JPG or HEIC."""
    if edit is None or found.raw is None or found.read_by(edit) != found.raw:
        return None
    camera = _camera_of(shot, found.raw)
    if camera not in cameras:
        cameras[camera] = fitted_to(settings, camera_named(*camera))
    return cameras[camera].get(edit.preset)


def _camera_of(shot: Shot, raw: FileRecord) -> tuple[str, str]:
    return raw.metadata.make or shot.make or "", raw.metadata.model or shot.model or ""


def _fault_of(shot: Shot, edit: Edit | None, fitted: Fitted | None) -> tuple[Fault, str] | None:
    if edit is None:
        return Fault.NO_PICTURE, (
            f"The edit of {name_of(shot)} is none that this version of image-roll can read. "
            "Restore the catalogue from its backup, or edit the photo again while its roll is "
            "under review."
        )
    if edit.preset is not None and fitted is None:
        return _preset_gone(shot, edit.preset, "there is no LUT of it for this camera")
    return None


def _preset_gone(shot: Shot, preset: str | None, what: str) -> tuple[Fault, str]:
    said = "The colours without a preset" if preset is None else f"The preset {preset!r}"
    return Fault.PRESET_GONE, (
        f"{said} can't be used for {name_of(shot)}: {what}. Run the preset check on the server: "
        "image-roll presets check."
    )


def _packed(fitted: Fitted) -> PackedLut | None:
    """The LUT, or ``None`` when it is gone or another one. ``OSError`` when the disk fails."""
    try:
        lut = PackedLut.of(fitted.cube.read_bytes())
    except FileNotFoundError:
        return None
    return lut if lut.sha256 == fitted.sha256 else None


def _packed_or_why(fitted: Fitted) -> PackedLut | str:
    """The LUT, or what a person reads when there is none to freeze."""
    try:
        return _packed(fitted) or "its LUT on the server is gone or damaged"
    except OSError as error:
        return f"the server's disk did not give its LUT ({error.strerror or error})"


def _lies(
    settings: Settings,
    roll: str,
    shot: Shot,
    files: Sequence[FileRecord],
    found: Originals,
    edit: Edit,
) -> Lies:
    """Where the file that the edit reads lies in the frame, as far as the Edit view knew it."""
    camera = camera_picture(settings, roll, shot, files)
    if found.raw is None or camera is None:
        return NOT_COMPARED
    picture = reduced_file(settings, roll, found.raw.sha256)
    size = size_of(picture)
    if found.read_by(edit) != found.raw:
        return Lies(raw_size=size or _size_in_catalogue(found.raw))
    measured = None if size is None else measured_with(picture, camera.preview)
    if measured is None:
        return NOT_COMPARED
    if measured.place is None:
        return Lies(measured=True)
    try:
        with Image.open(camera.preview) as image:
            camera_size = image.size
    except OSError:
        return NOT_COMPARED
    place = measured.place
    return Lies(
        measured=True,
        camera_size=camera_size,
        place=(place.left, place.top, place.width, place.height),
    )


def _size_in_catalogue(raw: FileRecord) -> tuple[int, int] | None:
    """The RAW's size as it is seen, while nobody has rendered it yet."""
    width, height = raw.metadata.width, raw.metadata.height
    if not width or not height:
        return None
    turned = raw.metadata.extra.get("Orientation") in _QUARTER_TURNS
    return (height, width) if turned else (width, height)


# --- inside it -------------------------------------------------------------------------------


def _drafts(
    catalogue: Catalogue, roll: Roll, gathered: Mapping[str, _OnDisk], kept: Kept
) -> list[PhotoDraft]:
    """The roll's finished photos as the catalogue is now, with what was gathered before."""
    edits = catalogue.edits_of_roll(roll.id)
    if not edits:
        return []
    shots = catalogue.list_shots(roll.id)
    looks, keeps = catalogue.preset_looks(), kept(shots)
    files = _by_shot(catalogue.list_files(roll_id=roll.id))
    drafts: list[PhotoDraft] = []
    for shot in shots:
        found = originals(shot.shape, files.get(shot.id, ()))
        if shot.id not in keeps or found is None or found.owner.sha256 not in edits:
            continue
        on_disk, edit = gathered.get(found.owner.sha256), edits[found.owner.sha256]
        if on_disk is None or on_disk.edit != edit:
            raise _ChangedMeanwhileError
        if edit is None or changes_the_photo(edit, found):
            drafts.append(_draft(roll, shot, files[shot.id], found, on_disk, looks))
    return drafts


def _draft(
    roll: Roll,
    shot: Shot,
    files: Sequence[FileRecord],
    found: Originals,
    on_disk: _OnDisk,
    looks: Mapping[str, Look],
) -> PhotoDraft:
    edit, fitted = on_disk.edit, on_disk.fitted
    read = found.owner if edit is None else found.read_by(edit)
    offsets = (each.metadata.utc_offset_minutes for each in (read, *files))
    make, model = _camera_of(shot, read)
    look = NO_LOOK
    if edit is not None and edit.preset is not None:
        look = looks.get(edit.preset, NO_LOOK)
    frozen = Frozen(
        edit=edit,
        reads=read.sha256,
        originals=tuple(
            FrozenOriginal(each.sha256, each.rel_path.name, each.kind)
            for each in files
            if each.kind in (FileKind.RAW, FileKind.RENDERED)
        ),
        look=look,
        rule=None if fitted is None or fitted.rule is None else fitted.rule.to_json(),
        recipe=RECIPE.identity if read.kind is FileKind.RAW else None,
        lies=on_disk.lies,
        rating=shot.rating,
        capture_time=read.metadata.capture_time or shot.capture_time,
        utc_offset=next((offset for offset in offsets if offset is not None), None),
        make=make or None,
        model=model or None,
    )
    name = f"{PREFIX}{PurePosixPath(read.rel_path.name).stem}.jpg"
    why = on_disk.why
    if on_disk.fault is Fault.PRESET_GONE:
        why = f"{why} Then: image-roll finish {roll.name} --retry --with-new-recipe"
    return PhotoDraft(shot.key, name, frozen, on_disk.lut, on_disk.fault, why)


def _by_shot(files: Sequence[FileRecord]) -> dict[int, list[FileRecord]]:
    by_shot: dict[int, list[FileRecord]] = {}
    for record in files:
        by_shot.setdefault(record.shot_id, []).append(record)
    return by_shot


def name_of(shot: Shot) -> str:
    return shot.key.rsplit("/", 1)[-1]
