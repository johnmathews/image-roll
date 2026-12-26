"""What an approval freezes for each edited photo, and that nothing later changes it."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any

import pytest
from PIL import Image

from image_roll.catalogue.edit import NO_EDIT, Crop, Edit, originals
from image_roll.catalogue.finished import NOT_COMPARED, Fault, FinishedPhoto, PhotoState
from image_roll.catalogue.look import Look
from image_roll.catalogue.models import Decision, Roll, RollState, Stage
from image_roll.catalogue.store import FINISHED_PHOTO_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.edit.shape import Rect
from image_roll.errors import ImageRollError
from image_roll.finished import freeze as freeze_module
from image_roll.finished.freeze import Unfinishable, approve, freeze_anew, unfinishable
from image_roll.finished.status import retry
from image_roll.lut.cube import Lut
from image_roll.lut.matching import record_path
from image_roll.lut.own_change import Part, Rule, Tones
from image_roll.presets.files import luts_folder
from image_roll.presets.fitted import Fitted, camera_named, look_up
from image_roll.promote import promote as promote_module
from image_roll.promote.promote import promote_roll
from image_roll.render.camera import camera_picture
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import Measured, Unplaced, reduced_file
from image_roll.web.edits import frame_of_shot
from tests.finished.killed import kill_at
from tests.finished.rolls import (
    BRIGHTER,
    CROPPED,
    JPG_ONLY,
    NAMESAKE,
    PAIR,
    RAW_ONLY,
    ROLL,
    TAKEN,
    VIDEO,
    EditedRoll,
    build,
    closed,
    edit,
    keep,
    leave_reduced,
    shot_of,
)
from tests.presets.luts import leave_lut, sha256_of

WARM = Edit(preset="Warm", exposure=3)
LOOK = Look(shadows=20, darkest=10)


@pytest.fixture
def built(settings: Settings, catalogue: Catalogue) -> EditedRoll:
    return build(settings, catalogue)


def photos_of(catalogue: Catalogue) -> dict[str, FinishedPhoto]:
    return {photo.shot: photo for photo in catalogue.finished_photos()}


def test_each_kept_photo_with_an_edit_is_frozen_with_the_approval(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    edit(catalogue, built.roll, {PAIR: BRIGHTER, NAMESAKE: CROPPED, JPG_ONLY: CROPPED})
    keep(catalogue, built.roll, PAIR, NAMESAKE, RAW_ONLY, VIDEO)
    rated = shot_of(catalogue, built.roll, PAIR).id
    catalogue.set_decisions(
        built.roll.id, [(rated, Decision.KEEP)], ratings={rated: 4}, actor="test", action="rated"
    )

    promote_roll(catalogue, settings, ROLL)

    photos = photos_of(catalogue)
    # The one of JPG_ONLY is not kept, and RAW_ONLY has no edit.
    assert set(photos) == {PAIR, NAMESAKE}
    pair, namesake = photos[PAIR], photos[NAMESAKE]
    assert (pair.state, pair.name, pair.roll) == (PhotoState.WAITING, "edited-DSCF0074.jpg", ROLL)
    assert pair.frozen.edit == BRIGHTER
    assert pair.frozen.reads == built.sha256(PAIR + ".RAF")
    assert pair.frozen.recipe == RECIPE.identity
    assert [each.name for each in pair.frozen.originals] == ["DSCF0074.JPG", "DSCF0074.RAF"]
    assert (pair.frozen.utc_offset, pair.frozen.make) == (60, "Demo")
    assert (pair.frozen.rating, pair.frozen.capture_time) == (4, TAKEN)
    # A crop alone reads the JPG, so no recipe has a part in it.
    assert namesake.frozen.reads == built.sha256(NAMESAKE + ".JPG")
    assert namesake.frozen.recipe is None
    assert namesake.frozen.lies.raw_size == (1500, 1000)
    # Two shots of one name are two photos, told apart by their ids.
    assert (namesake.name, namesake.id != pair.id) == (pair.name, True)


def test_the_look_and_the_lut_are_those_of_the_approval(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    rule = Rule(Part(0.1, 0.2, 0.3, 0.1), Part(0.4, 0.5, 0.6, 0.1))
    cube = leave_lut(settings, "Warm", Lut.identity(5), rule)
    content, sha256 = cube.read_bytes(), sha256_of(cube)
    catalogue.set_preset_look("Warm", LOOK, actor="test")
    edit(catalogue, built.roll, {PAIR: WARM, RAW_ONLY: WARM})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)

    # A minute later the preset looks another way, and its LUT is another one.
    shutil.rmtree(luts_folder(settings))
    catalogue.set_preset_look("Warm", Look(), actor="test")

    for photo in photos_of(catalogue).values():
        assert photo.frozen.look == LOOK
        assert photo.frozen.rule == rule.to_json()
        assert photo.lut_sha256 == sha256
        assert catalogue.finished_lut(sha256).content() == content


@pytest.mark.parametrize(
    ("made", "key", "photo"),
    [
        (NO_EDIT, PAIR, False),
        (Edit(ratio="free"), JPG_ONLY, False),
        (Edit(crop=Crop(0, 0, 1, 1), ratio="free"), JPG_ONLY, False),
        (Edit(crop=Crop(0, 0, 1, 1), ratio="free"), PAIR, True),
        (Edit(ratio="1:1"), JPG_ONLY, True),
        (Edit(ratio_turned=True), JPG_ONLY, True),
        (Edit(straighten=1), JPG_ONLY, True),
        # It takes the photo from the JPG to the RAW.
        (Edit(black_point=0), PAIR, True),
    ],
)
def test_an_edit_that_changes_nothing_gives_no_photo(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    made: Edit,
    key: str,
    photo: bool,
) -> None:
    edit(catalogue, built.roll, {key: made})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)
    assert set(photos_of(catalogue)) == ({key} if photo else set())


def test_a_preset_that_is_gone_fails_at_once_and_holds_up_nothing(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    edit(catalogue, built.roll, {PAIR: WARM, RAW_ONLY: BRIGHTER})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)

    assert (settings.outbox / ROLL / "READY").exists()
    photos = photos_of(catalogue)
    assert photos[RAW_ONLY].state is PhotoState.WAITING
    failed = photos[PAIR]
    assert (failed.state, failed.fault, failed.next_try_at) == (
        PhotoState.FAILED,
        Fault.PRESET_GONE,
        None,
    )
    assert failed.why is not None and "'Warm'" in failed.why and "presets check" in failed.why
    assert failed.why.endswith(f"image-roll finish {ROLL} --retry --with-new-recipe")


def unfinishable_now(settings: Settings, catalogue: Catalogue, roll: Roll) -> list[Unfinishable]:
    shots = catalogue.list_shots(roll.id)
    files = {shot.id: catalogue.list_files(shot_id=shot.id) for shot in shots}
    return unfinishable(settings, roll, shots, files, catalogue.edits_of_roll(roll.id))


def test_what_cannot_be_finished_is_known_before_the_approval(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    edit(catalogue, built.roll, {PAIR: WARM, NAMESAKE: WARM, RAW_ONLY: BRIGHTER, JPG_ONLY: CROPPED})
    keep(catalogue, built.roll, PAIR, RAW_ONLY, JPG_ONLY)

    def listed() -> list[tuple[int, str, Fault]]:
        found = unfinishable_now(settings, catalogue, built.roll)
        return [(each.shot_id, each.name, each.fault) for each in found]

    pair = shot_of(catalogue, built.roll, PAIR)
    # NAMESAKE is not kept.
    assert listed() == [(pair.id, "DSCF0074", Fault.PRESET_GONE)]
    leave_lut(settings, "Warm", Lut.identity(3))
    assert listed() == []


def test_an_older_look_is_not_taken_while_a_newer_lut_has_lost_its_record(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    edit(catalogue, built.roll, {PAIR: WARM})
    keep(catalogue, built.roll, PAIR)
    leave_lut(settings, "Warm", Lut.identity(3))
    record_path(leave_lut(settings, "Warm", Lut.identity(5))).unlink()

    [found] = unfinishable_now(settings, catalogue, built.roll)
    assert (found.name, found.fault) == ("DSCF0074", Fault.PRESET_DAMAGED)
    assert "a newer LUT" in found.why and "presets check" in found.why
    promote_roll(catalogue, settings, ROLL)
    [photo] = catalogue.finished_photos()
    assert (photo.state, photo.fault) == (PhotoState.FAILED, Fault.PRESET_DAMAGED)


@pytest.mark.parametrize("what", ["the folder", "the record", "the LUT"])
@pytest.mark.parametrize("preset", [None, "Warm"])
def test_a_disk_that_fails_stops_the_approval_and_changes_nothing(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
    preset: str | None,
) -> None:
    """Else the photo would be made without its LUT, or count as one that can't be made."""
    cube = leave_lut(settings, preset, Lut.identity(3))
    edit(catalogue, built.roll, {PAIR: Edit(exposure=5, preset=preset)})
    keep(catalogue, built.roll)
    broken = {"the folder": luts_folder(settings), "the record": record_path(cube)}.get(what, cube)
    mode, events = broken.stat().st_mode, len(catalogue.events())
    broken.chmod(0)
    try:
        with monkeypatch.context() as patch, pytest.raises(ImageRollError) as caught:
            patch.setattr(promote_module, "_stage", None)  # no roll is copied for nothing
            promote_roll(catalogue, settings, ROLL)
        [listed] = unfinishable_now(settings, catalogue, built.roll)
    finally:
        broken.chmod(mode)
    assert "Permission denied" in caught.value.message and str(broken) in caught.value.message
    assert "Nothing was approved" in caught.value.message
    assert caught.value.hint is not None and "approve the roll again" in caught.value.hint
    assert (listed.name, listed.fault) == ("DSCF0074", Fault.DISK)
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert (catalogue.finished_photos(), len(catalogue.events())) == ([], events)
    assert not (settings.staging / ROLL).exists()

    promote_roll(catalogue, settings, ROLL)
    [photo] = catalogue.finished_photos()
    assert (photo.state, photo.lut_sha256) == (PhotoState.WAITING, sha256_of(cube))


@pytest.mark.parametrize("keepers", [(PAIR, JPG_ONLY), ()])
def test_a_look_that_no_kept_photo_needs_is_not_read(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, keepers: tuple[str, ...]
) -> None:
    """An edited RAW that is not kept, and a kept one whose edit changes nothing."""
    leave_lut(settings, None, Lut.identity(3))
    crop = Edit(crop=Crop(0, 0, 1, 1), ratio="free")
    edit(catalogue, built.roll, {PAIR: CROPPED, RAW_ONLY: BRIGHTER, NAMESAKE: WARM, JPG_ONLY: crop})
    if keepers:
        keep(catalogue, built.roll, *keepers)
    folder = luts_folder(settings)
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        assert unfinishable_now(settings, catalogue, built.roll) == []
        promote_roll(catalogue, settings, ROLL, keep_nothing=not keepers)
    finally:
        folder.chmod(mode)
    assert set(photos_of(catalogue)) == ({PAIR} if keepers else set())


def test_with_keep_all_the_looks_of_the_undecided_photos_are_read(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    cube = leave_lut(settings, "Warm", Lut.identity(3))
    edit(catalogue, built.roll, {PAIR: WARM})
    mode = cube.stat().st_mode
    cube.chmod(0)
    try:
        with pytest.raises(ImageRollError, match="Nothing was approved"):
            promote_roll(catalogue, settings, ROLL, keep_all=True)
    finally:
        cube.chmod(mode)
    assert not (settings.staging / ROLL).exists()
    promote_roll(catalogue, settings, ROLL, keep_all=True)
    assert photos_of(catalogue)[PAIR].lut_sha256 == sha256_of(cube)


def test_a_photo_that_is_kept_while_the_disk_is_read_gets_its_look(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    cube = leave_lut(settings, "Warm", Lut.identity(3))
    edit(catalogue, built.roll, {PAIR: WARM, JPG_ONLY: CROPPED})
    keep(catalogue, built.roll, JPG_ONLY)
    real: Callable[..., Any] = freeze_module._gather

    def gather(*args: Any) -> Any:
        found = real(*args)
        keep(catalogue, built.roll, PAIR)
        return found

    monkeypatch.setattr(freeze_module, "_gather", gather)
    promote_roll(catalogue, settings, ROLL)
    photos = photos_of(catalogue)
    assert set(photos) == {PAIR, JPG_ONLY}
    assert photos[PAIR].lut_sha256 == sha256_of(cube)


def test_a_disk_that_fails_after_the_copy_leaves_nothing_behind(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    cube = leave_lut(settings, "Warm", Lut.identity(3))
    edit(catalogue, built.roll, {PAIR: WARM})
    keep(catalogue, built.roll)
    mode, real = cube.stat().st_mode, promote_module._stage

    def stage(*args: Any) -> None:
        real(*args)
        cube.chmod(0)

    monkeypatch.setattr(promote_module, "_stage", stage)
    with pytest.raises(ImageRollError, match="Nothing was approved"):
        promote_roll(catalogue, settings, ROLL)
    cube.chmod(mode)
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert not (settings.staging / ROLL).exists()
    # Nobody approved it, so no rule of an approval is written down.
    assert promote_module.APPROVING not in {event.action for event in catalogue.events()}


def damage(cube: Path, how: str) -> None:
    record = record_path(cube)
    match how:
        case "the record is no record":
            record.write_text("{")
        case "the record is gone":
            record.unlink()
        case "the LUT is another":
            cube.write_bytes(b"another")
        case "the LUT is gone":
            cube.unlink()
        case "the table is torn":
            cube.write_bytes(cube.read_bytes()[:-20])
            said = json.loads(record.read_text())
            record.write_text(json.dumps({**said, "cube_sha256": sha256_of(cube)}))


@pytest.mark.parametrize(
    "how",
    [
        "the record is no record",
        "the record is gone",
        "the LUT is another",
        "the LUT is gone",
        "the table is torn",
    ],
)
@pytest.mark.parametrize("preset", [None, "Warm"])
def test_a_damaged_lut_is_a_fault_that_names_itself(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, how: str, preset: str | None
) -> None:
    cube = leave_lut(settings, preset, Lut.identity(3))
    whole, record = cube.read_bytes(), record_path(cube).read_bytes()
    damage(cube, how)
    edit(catalogue, built.roll, {PAIR: Edit(exposure=5, preset=preset), JPG_ONLY: CROPPED})
    keep(catalogue, built.roll)
    [listed] = unfinishable_now(settings, catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)

    photos = photos_of(catalogue)
    failed = photos[PAIR]
    assert (failed.fault, failed.lut_sha256) == (Fault.PRESET_DAMAGED, None)
    assert failed.why is not None and "damaged" in failed.why and "presets check" in failed.why
    assert (listed.name, listed.fault) == ("DSCF0074", Fault.PRESET_DAMAGED)
    assert failed.why.startswith(listed.why)
    assert photos[JPG_ONLY].state is PhotoState.WAITING

    # It is not made with less. Once the LUT is whole again a person has it frozen anew.
    assert retry(settings, catalogue, ROLL, actor="test").again == []
    assert retry(settings, catalogue, ROLL, actor="test", with_new_recipe=True).again == []
    cube.write_bytes(whole)
    record_path(cube).write_bytes(record)
    [again] = retry(settings, catalogue, ROLL, actor="test", with_new_recipe=True).again
    assert again.lut_sha256 == sha256_of(cube)


@pytest.mark.parametrize("preset", [None, "Warm"])
def test_the_older_lut_does_not_stand_in_for_a_damaged_one(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, preset: str | None
) -> None:
    """It has another look than the preset has now."""
    old = leave_lut(settings, preset, Lut.identity(3))
    os.utime(record_path(old), (1, 1))
    damage(leave_lut(settings, preset, Lut.identity(5)), "the LUT is another")
    edit(catalogue, built.roll, {PAIR: Edit(exposure=5, preset=preset)})
    keep(catalogue, built.roll)
    [listed] = unfinishable_now(settings, catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)
    [failed] = catalogue.finished_photos()
    assert (listed.fault, failed.fault) == (Fault.PRESET_DAMAGED,) * 2
    assert failed.lut_sha256 is None


def test_a_lut_of_another_version_is_none(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    """A new version checks the presets anew. A check makes the folder before the LUT."""
    leave_lut(settings, None, Lut.identity(3), format=2)
    (luts_folder(settings) / ("f" * 64)).mkdir()
    (luts_folder(settings) / "note.txt").write_text("not ours")
    edit(catalogue, built.roll, {PAIR: BRIGHTER})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)
    [photo] = catalogue.finished_photos()
    assert (photo.state, photo.lut_sha256) == (PhotoState.WAITING, None)


def test_a_lut_whose_bytes_changed_with_the_same_time_is_damaged(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cube = leave_lut(settings, None, Lut.identity(3))
    found = look_up(settings, camera_named("Demo", "Demo Camera"))
    monkeypatch.setattr(freeze_module, "look_up", lambda *_: found)
    cube.write_bytes(b"another")
    edit(catalogue, built.roll, {PAIR: BRIGHTER})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)
    failed = photos_of(catalogue)[PAIR]
    assert (failed.fault, failed.lut_sha256) == (Fault.PRESET_DAMAGED, None)


def test_a_lut_that_a_check_replaces_meanwhile_is_looked_up_again(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = leave_lut(settings, "Warm", Lut.identity(3))
    edit(catalogue, built.roll, {PAIR: WARM})
    keep(catalogue, built.roll)
    real, new = freeze_module._packed, list[Path]()

    def packed(fitted: Fitted) -> Any:
        if not new:
            new.append(leave_lut(settings, "Warm", Lut.identity(5)))
            shutil.rmtree(old.parent)
        return real(fitted)

    monkeypatch.setattr(freeze_module, "_packed", packed)
    promote_roll(catalogue, settings, ROLL)
    [photo] = catalogue.finished_photos()
    assert (photo.state, photo.lut_sha256) == (PhotoState.WAITING, sha256_of(new[0]))


def test_what_cannot_be_frozen_anew_stays_as_it_is(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    edit(catalogue, built.roll, {PAIR: WARM})
    keep(catalogue, built.roll)
    promote_roll(catalogue, settings, ROLL)
    [photo] = catalogue.finished_photos()
    assert freeze_anew(settings, replace(photo, frozen=replace(photo.frozen, edit=None))) is None
    assert freeze_anew(settings, photo) is None
    cube = leave_lut(settings, "Warm", Lut.identity(3))
    mode = cube.stat().st_mode
    cube.chmod(0)
    with pytest.raises(ImageRollError, match="Permission denied"):
        freeze_anew(settings, photo)
    cube.chmod(mode)
    assert freeze_anew(settings, photo) is not None


def test_an_edit_of_another_release_fails_alone(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    edit(catalogue, built.roll, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    keep(catalogue, built.roll)
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute(
            "UPDATE edits SET document = '{\"sparkle\": 1}' WHERE sha256 = ?",
            (built.sha256(PAIR + ".RAF"),),
        )
    promote_roll(catalogue, settings, ROLL)
    photos = photos_of(catalogue)
    assert (photos[PAIR].fault, photos[PAIR].frozen.edit) == (Fault.NO_PICTURE, None)
    assert photos[RAW_ONLY].state is PhotoState.WAITING


# --- where the files lie ---------------------------------------------------------------------


@pytest.mark.parametrize("place", [Rect(0.01, 0.02, 0.97, 0.95), None])
def test_what_the_edit_view_measured_is_frozen(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, place: Rect | None
) -> None:
    shot = shot_of(catalogue, built.roll, PAIR)
    files = catalogue.list_files(shot_id=shot.id)
    camera = camera_picture(settings, ROLL, shot, files)
    assert camera is not None
    camera.preview.parent.mkdir(parents=True)
    Image.new("RGB", (450, 300)).save(camera.preview)
    stat = camera.preview.stat()
    unplaced = None if place is not None else Unplaced.NO_MATCH
    measured = Measured(Tones(0.4, 0.2), place, unplaced, "", (stat.st_size, stat.st_mtime_ns))
    leave_reduced(reduced_file(settings, ROLL, built.sha256(PAIR + ".RAF")), (750, 500), measured)
    edit(catalogue, built.roll, {PAIR: BRIGHTER})
    keep(catalogue, built.roll)

    promote_roll(catalogue, settings, ROLL)

    lies = photos_of(catalogue)[PAIR].frozen.lies
    assert lies.measured
    if place is None:
        assert (lies.place, lies.camera_size) == (None, None)
    else:
        assert lies.place == (place.left, place.top, place.width, place.height)
        assert lies.camera_size == (450, 300)


@pytest.mark.parametrize("reduced", [None, (750, 501)])
def test_a_crop_of_the_jpg_is_frozen_in_the_frame_that_the_app_shows_it_in(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    reduced: tuple[int, int] | None,
) -> None:
    if reduced is not None:
        picture = reduced_file(settings, ROLL, built.sha256(PAIR + ".RAF"))
        measured = Measured(Tones(0.4, 0.2), None, Unplaced.NO_PREVIEW, "", None)
        leave_reduced(picture, reduced, measured)
    edit(catalogue, built.roll, {PAIR: CROPPED})
    keep(catalogue, built.roll)
    shot = shot_of(catalogue, built.roll, PAIR)
    found = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
    assert found is not None
    shown = frame_of_shot(settings, ROLL, shot, found)

    promote_roll(catalogue, settings, ROLL)

    assert photos_of(catalogue)[PAIR].frozen.lies.raw_size == shown == (reduced or (1500, 1000))


def test_a_preview_that_nobody_can_read_and_a_raw_of_no_known_size_are_left_open(
    settings: Settings, catalogue: Catalogue, built: EditedRoll
) -> None:
    shot = shot_of(catalogue, built.roll, PAIR)
    files = catalogue.list_files(shot_id=shot.id)
    camera = camera_picture(settings, ROLL, shot, files)
    assert camera is not None
    camera.preview.parent.mkdir(parents=True)
    camera.preview.write_bytes(b"no picture")
    stat = camera.preview.stat()
    place = Rect(0, 0, 1, 1)
    measured = Measured(Tones(0.4, 0.2), place, None, "", (stat.st_size, stat.st_mtime_ns))
    leave_reduced(reduced_file(settings, ROLL, built.sha256(PAIR + ".RAF")), (750, 500), measured)
    edit(catalogue, built.roll, {PAIR: BRIGHTER, NAMESAKE: CROPPED})
    keep(catalogue, built.roll)
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE files SET width = NULL WHERE kind = 'raw'")
    promote_roll(catalogue, settings, ROLL)
    photos = photos_of(catalogue)
    # The two are compared when the photo is made.
    assert photos[PAIR].frozen.lies == NOT_COMPARED
    assert photos[NAMESAKE].frozen.lies.raw_size is None


# --- the transaction ---------------------------------------------------------------------------


def test_an_edit_that_changes_while_the_disk_is_read_is_the_one_that_counts(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    edit(catalogue, built.roll, {PAIR: BRIGHTER})
    keep(catalogue, built.roll)
    darker = Edit(exposure=-7)
    changes = [{PAIR: darker}, {PAIR: darker, RAW_ONLY: darker}]
    real: Callable[..., Any] = freeze_module._gather

    def gather(*args: Any) -> Any:
        found = real(*args)
        if changes:
            edit(catalogue, built.roll, changes.pop(0))
        return found

    monkeypatch.setattr(freeze_module, "_gather", gather)
    promote_roll(catalogue, settings, ROLL)
    assert {key: photo.frozen.edit for key, photo in photos_of(catalogue).items()} == {
        PAIR: darker,
        RAW_ONLY: darker,
    }


def test_edits_that_never_stand_still_leave_the_roll_under_review(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keep(catalogue, built.roll)
    stops = iter(range(1, 50))
    real: Callable[..., Any] = freeze_module._gather

    def gather(*args: Any) -> Any:
        found = real(*args)
        edit(catalogue, built.roll, {PAIR: Edit(exposure=next(stops))})
        return found

    monkeypatch.setattr(freeze_module, "_gather", gather)
    with pytest.raises(ImageRollError, match="its edits were changed while they were read"):
        approve(settings, catalogue, built.roll, lambda shots: {s.id for s in shots}, actor="test")
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert catalogue.finished_photos() == []


def test_the_approval_and_its_photos_are_one_change(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    edit(catalogue, built.roll, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    keep(catalogue, built.roll)

    def killed(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Catalogue, "_set_roll_state", killed)
        with pytest.raises(KeyboardInterrupt):
            promote_roll(catalogue, settings, ROLL)
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert catalogue.finished_photos() == []

    promote_roll(catalogue, settings, ROLL)
    assert len(catalogue.finished_photos()) == 2
    promote_roll(catalogue, settings, ROLL)  # once more changes nothing
    assert len(catalogue.finished_photos()) == 2


@pytest.mark.parametrize("step", ["before _freeze", "after _freeze", "before _set_roll_state"])
def test_a_kill_in_the_approval_leaves_both_or_neither(
    settings: Settings, catalogue: Catalogue, built: EditedRoll, step: str
) -> None:
    """A roll that is approved without its photos would never get them."""
    edit(catalogue, built.roll, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    keep(catalogue, built.roll)
    when, name = step.split()
    kill_at(settings, "approve", f"{when} image_roll.catalogue.store:Catalogue.{name}")
    assert catalogue.get_roll(ROLL).state is RollState.INGESTED
    assert catalogue.finished_photos() == []
    promote_roll(catalogue, settings, ROLL)
    assert len(catalogue.finished_photos()) == 2


def test_a_photo_and_its_events_outlive_their_roll(
    settings: Settings, catalogue: Catalogue
) -> None:
    built, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    files = catalogue.list_files(roll_id=built.roll.id)
    assert all(file.stage is Stage.ARCHIVED for file in files)

    catalogue.retire_roll(built.roll.id, actor="test")

    assert catalogue.finished_photos(ROLL) == [photos[PAIR]]
    [event] = [e for e in catalogue.events() if e.action == FINISHED_PHOTO_CHANGED]
    assert (event.old, event.new, event.roll_id) == (None, "waiting", None)
    assert event.detail["roll"] == ROLL
    raw = built.sha256(PAIR + ".RAF")
    copies = catalogue.library_copies([raw, "0" * 64])
    assert set(copies) == {raw}
    assert (settings.library / copies[raw]).read_bytes() == built.contents[PAIR + ".RAF"]


# --- what it costs -----------------------------------------------------------------------------


def test_a_roll_without_edits_costs_one_look_at_the_edits(
    settings: Settings,
    catalogue: Catalogue,
    built: EditedRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing on the disk is looked at, and no shot or file is read a second time."""
    asked: list[str] = []

    def told(name: str) -> None:
        real = getattr(Catalogue, name)

        def tell(self: Catalogue, *args: Any, **kwargs: Any) -> Any:
            asked.append(name)
            return real(self, *args, **kwargs)

        monkeypatch.setattr(Catalogue, name, tell)

    for name in ("list_shots", "list_files", "preset_looks", "edits_of_roll"):
        told(name)
    monkeypatch.setattr(freeze_module, "look_up", None)
    approve(settings, catalogue, built.roll, lambda shots: {s.id for s in shots}, actor="test")
    # Before the transaction, and once more inside it.
    assert asked == ["edits_of_roll", "edits_of_roll"]
    assert catalogue.finished_photos() == []


def test_a_large_roll_with_many_edits_is_approved_in_a_moment(
    settings: Settings, catalogue: Catalogue
) -> None:
    from tests.finished.large import large_roll

    leave_lut(settings, "Warm", Lut.identity(33))
    roll = large_roll(catalogue, shots=900, edits=100, edit=replace(WARM, exposure=4))
    began = perf_counter()
    approve(settings, catalogue, roll, lambda shots: {s.id for s in shots}, actor="test")
    took = perf_counter() - began
    assert len(catalogue.finished_photos()) == 100
    # 0.3 s on a Mac. The bound only keeps out what a person would wait for.
    assert took < 5
