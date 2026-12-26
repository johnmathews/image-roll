"""What each finished photo of a roll is made from, written down when the roll is approved.

The approval is one transaction, and everybody else waits while it runs. So :class:`Gathered` reads
the disk before it, and inside it only the catalogue is read again. When an edit was changed in
between, the approval starts over.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

from PIL import Image

from image_roll.catalogue.edit import NO_EDIT, Crop, Edit, Originals, originals
from image_roll.catalogue.finished import (
    NEEDS_NEW_RECIPE,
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
from image_roll.lut.matching import Camera
from image_roll.presets.errors import LutsNotReadError
from image_roll.presets.fitted import Fitted, Luts, camera_named, look_up, problem_in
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
    """An edit or a decision is not the one that was gathered for, or a LUT not the one that was
    looked up."""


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
    settings: Settings,
    catalogue: Catalogue,
    roll: Roll,
    kept: Kept,
    *,
    actor: str,
    event: tuple[str, Mapping[str, Any]] | None = None,
) -> Roll:
    """Approve the roll, and freeze a finished photo for each kept shot whose edit changes it.

    ``kept`` gives the ids of the shots that the approval keeps. A photo that can't be made is
    frozen as one that failed. Two things keep a roll from being approved: an edit that is changed
    again and again meanwhile, and a disk that does not give the LUTs of the kept photos
    (``LutsNotReadError``). Which photo looks how is not known then. ``event`` is written down with
    the approval, and not without it.
    """
    for _ in range(_AT_MOST):
        try:
            gathered = _gather(settings, catalogue, roll, kept)

            def photos(
                approved: Roll, gathered: Mapping[str, _OnDisk] = gathered
            ) -> list[PhotoDraft]:
                return _drafts(catalogue, approved, gathered, kept)

            return catalogue.approve_roll(roll.id, photos, actor=actor, event=event)
        except _ChangedMeanwhileError:
            continue
        except LutsNotReadError as error:
            raise _not_approved(roll, error) from error
    raise ImageRollError(
        f"Couldn't approve roll {roll.name!r}: its edits were changed while they were read, "
        f"or its decisions, or the LUTs of their presets, {_AT_MOST} times in a row. Nothing was "
        "approved.",
        hint="Finish editing its photos, in every tab and on every device, then approve it again.",
    )


def check_luts(settings: Settings, catalogue: Catalogue, roll: Roll, kept: Kept) -> None:
    """Raise what :func:`approve` would raise now for a disk that does not give the LUTs, before
    the caller copies a whole roll for nothing."""
    edits = catalogue.edits_of_roll(roll.id)
    if not edits:
        return
    files, cameras = _by_shot(catalogue.list_files(roll_id=roll.id)), _Cameras(settings)
    try:
        for shot, found, edit in _to_finish(catalogue.list_shots(roll.id), files, edits, kept):
            cameras.luts_for(shot, found, edit)
    except LutsNotReadError as error:
        raise _not_approved(roll, error) from error


def _not_approved(roll: Roll, error: LutsNotReadError) -> LutsNotReadError:
    return LutsNotReadError(
        error.error,
        error.path,
        said=f"Couldn't approve roll {roll.name!r}: {error.reason}, which has the colours of its "
        "edited photos. Nothing was approved.",
        hint="Check that the photos dataset is mounted, that its disk works and that image-roll's "
        "user can read it. Then approve the roll again.",
    )


def unfinishable(
    settings: Settings,
    roll: Roll,
    shots: Sequence[Shot],
    files: Mapping[int, Sequence[FileRecord]],
    edits: Mapping[str, Edit | None],
) -> list[Unfinishable]:
    """The shots marked keep whose finished photo would fail if the roll were approved now, and
    those that keep it from being approved, with ``Fault.DISK``.

    ``files`` are the roll's by shot, and ``edits`` as the store has them for the roll.
    """
    cameras = _Cameras(settings)
    listed: list[Unfinishable] = []
    for shot, found, edit in _to_finish(shots, files, edits, _marked_keep):
        try:
            _, fault = _choice(shot, edit, cameras.luts_for(shot, found, edit))
        except LutsNotReadError as error:
            fault = (
                Fault.DISK,
                f"The roll can't be approved now with the edit of {name_of(shot)}: the "
                f"server's disk did not give the LUTs of the presets ({error.why}). Check "
                "that the photos dataset is mounted and that its disk works.",
            )
        if fault is not None:
            listed.append(Unfinishable(shot.id, name_of(shot), *fault))
    return listed


def _marked_keep(shots: Sequence[Shot]) -> set[int]:
    return {shot.id for shot in shots if shot.decision is Decision.KEEP}


def _to_finish(
    shots: Sequence[Shot],
    files: Mapping[int, Sequence[FileRecord]],
    edits: Mapping[str, Edit | None],
    kept: Kept,
) -> Iterator[tuple[Shot, Originals, Edit | None]]:
    """The kept shots whose edit gives a finished photo. ``None`` for an edit that can't be read:
    its photo is one that fails. Nothing is asked of the disk for any other shot."""
    if not edits:
        return
    keeps = kept(shots)
    for shot in shots:
        found = originals(shot.shape, files.get(shot.id, ()))
        if shot.id not in keeps or found is None or found.owner.sha256 not in edits:
            continue
        edit = edits[found.owner.sha256]
        if edit is None or changes_the_photo(edit, found):
            yield shot, found, edit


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
    the preset has none that is whole. The edit and the look stay those of the approval."""
    edit = photo.frozen.edit
    if edit is None:
        return None
    camera = camera_named(photo.frozen.make or "", photo.frozen.model or "")
    try:
        luts = look_up(settings, camera)
        fitted = luts.fitted.get(edit.preset)
        lut = None if fitted is None or problem_in(fitted) else _packed(fitted)
    except LutsNotReadError as error:
        raise ImageRollError(
            f"Couldn't have {photo.name} made anew: {error.reason}. It stays as it was.",
            hint="Check that the disk works, then run the same command again.",
        ) from error
    # Without a preset, and without a LUT for that, the photo starts from the plain render.
    plain = fitted is None and edit.preset is None and luts.problem(None) is None
    if lut is None and not plain:
        return None
    rule = None if fitted is None or fitted.rule is None else fitted.rule.to_json()
    return replace(photo.frozen, recipe=RECIPE.identity, rule=rule), lut


# --- before the transaction ------------------------------------------------------------------


class _Cameras:
    """The LUTs of each camera, looked up once."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._found: dict[Camera, Luts | LutsNotReadError] = {}

    def luts_for(self, shot: Shot, found: Originals, edit: Edit | None) -> Luts | None:
        """The LUTs that the Edit view draws this edit with. ``None`` for a JPG or HEIC."""
        if edit is None or found.raw is None or found.read_by(edit) != found.raw:
            return None
        camera = camera_named(*_camera_of(shot, found.raw))
        if camera not in self._found:
            try:
                self._found[camera] = look_up(self._settings, camera)
            except LutsNotReadError as error:
                self._found[camera] = error
        luts = self._found[camera]
        if isinstance(luts, LutsNotReadError):
            raise luts
        return luts


def _gather(settings: Settings, catalogue: Catalogue, roll: Roll, kept: Kept) -> dict[str, _OnDisk]:
    """What the disk has for each photo to finish, by the checksum of its edit's original. A roll
    without edits costs one question to the catalogue.

    Raises ``LutsNotReadError`` when the disk does not give the LUTs: without them nobody knows
    what these photos look like.
    """
    edits = catalogue.edits_of_roll(roll.id)
    if not edits:
        return {}
    files = _by_shot(catalogue.list_files(roll_id=roll.id))
    cameras = _Cameras(settings)
    packed: dict[str, PackedLut] = {}
    gathered: dict[str, _OnDisk] = {}
    for shot, found, edit in _to_finish(catalogue.list_shots(roll.id), files, edits, kept):
        fitted, fault = _choice(shot, edit, cameras.luts_for(shot, found, edit))
        lut = None
        if fitted is not None:
            lut = packed.get(fitted.sha256) or _packed(fitted)
            if lut is not None:
                packed[fitted.sha256] = lut
            elif look_up(settings, fitted.camera).fitted.get(fitted.preset) != fitted:
                raise _ChangedMeanwhileError  # A preset check replaced it since the look-up.
            else:
                fault = _preset_damaged(shot, fitted.preset, "its LUT file changed by itself")
        lies = NOT_COMPARED
        if edit is not None:
            lies = _lies(settings, roll.name, shot, files[shot.id], found, edit)
        gathered[found.owner.sha256] = _OnDisk(edit, fitted, lut, lies, *(fault or (None, None)))
    return gathered


def _camera_of(shot: Shot, raw: FileRecord) -> tuple[str, str]:
    return raw.metadata.make or shot.make or "", raw.metadata.model or shot.model or ""


def _choice(
    shot: Shot, edit: Edit | None, luts: Luts | None
) -> tuple[Fitted | None, tuple[Fault, str] | None]:
    """The LUT for this edit, or why the photo can't be made. Neither for one that has none."""
    if edit is None:
        return None, (
            Fault.NO_PICTURE,
            f"The edit of {name_of(shot)} is none that this version of image-roll can read. "
            "Restore the catalogue from its backup, or edit the photo again while its roll is "
            "under review.",
        )
    fitted = None if luts is None else luts.fitted.get(edit.preset)
    damaged = None if luts is None else luts.problem(edit.preset)
    if fitted is not None:
        damaged = problem_in(fitted)
    if damaged is not None:
        return None, _preset_damaged(shot, edit.preset, damaged)
    if edit.preset is not None and fitted is None:
        return None, _unusable(
            Fault.PRESET_GONE, shot, edit.preset, "there is no LUT of it for this camera"
        )
    return fitted, None


def _preset_damaged(shot: Shot, preset: str | None, what: str) -> tuple[Fault, str]:
    said = f"its LUT on the server is damaged ({what})"
    return _unusable(Fault.PRESET_DAMAGED, shot, preset, said)


def _unusable(fault: Fault, shot: Shot, preset: str | None, what: str) -> tuple[Fault, str]:
    said = "The look without a preset" if preset is None else f"The preset {preset!r}"
    return fault, (
        f"{said} can't be used for {name_of(shot)}: {what}. Run the preset check on the server: "
        "image-roll presets check."
    )


def _packed(fitted: Fitted) -> PackedLut | None:
    """The LUT, or ``None`` when it is gone or another one."""
    try:
        lut = PackedLut.of(fitted.cube.read_bytes())
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise LutsNotReadError(error, fitted.cube) from error
    return lut if lut.sha256 == fitted.sha256 else None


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
    looks = catalogue.preset_looks()
    files = _by_shot(catalogue.list_files(roll_id=roll.id))
    drafts: list[PhotoDraft] = []
    for shot, found, edit in _to_finish(shots, files, edits, kept):
        on_disk = gathered.get(found.owner.sha256)
        if on_disk is None or on_disk.edit != edit:  # the edit or the decision is a new one
            raise _ChangedMeanwhileError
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
    if on_disk.fault in NEEDS_NEW_RECIPE:
        why = f"{why} Then: image-roll finish {roll.name} --retry --with-new-recipe"
    return PhotoDraft(shot.key, name, frozen, on_disk.lut, on_disk.fault, why)


def _by_shot(files: Sequence[FileRecord]) -> dict[int, list[FileRecord]]:
    by_shot: dict[int, list[FileRecord]] = {}
    for record in files:
        by_shot.setdefault(record.shot_id, []).append(record)
    return by_shot


def name_of(shot: Shot) -> str:
    return shot.key.rsplit("/", 1)[-1]
