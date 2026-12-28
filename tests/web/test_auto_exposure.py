"""The exposure that the server works out for a photo (``docs/api.md`` §4.24, ADR-0054)."""

from __future__ import annotations

import io
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.models import FileKind, ShotShape
from image_roll.catalogue.store import EDIT_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import promote_roll
from image_roll.quiet_hours import QuietHours
from image_roll.render.queue import WAKE_AHEAD, Queue
from image_roll.web import review
from image_roll.web.app import create_app
from image_roll.web.auto_exposure import set_auto_exposure
from tests.lut.icc import WIDE_GAMUTS
from tests.web.support import Json, error_of, events, keep_shots, logged_in, roll_of
from tests.web.test_edits import (
    CROP,
    NOTHING,
    SHAPE,
    TONES,
    edit_in,
    marked,
    saved,
    shot_json,
    shot_with,
    turn,
    undo,
)


@pytest.fixture
def both(dataset: Settings) -> int:
    return shot_with(dataset, ShotShape.RAW_RENDERED, "jpeg", "dng")


@pytest.fixture
def awake(dataset: Settings) -> Iterator[TestClient]:
    """A client on an app without quiet hours, whatever time it is."""
    settings = replace(dataset, quiet_hours=QuietHours.read("none"))
    with logged_in(create_app(settings, static_dir=None)) as client:
        yield client


def preview_of(settings: Settings, shot_id: int, kind: FileKind = FileKind.RENDERED) -> Path:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        files = catalogue.list_files(shot_id=shot_id)
    (sha256,) = [each.sha256 for each in files if each.kind is kind]
    return cache_path(settings, roll_of(settings).name, sha256, ProxySize.PREVIEW)


def looks(settings: Settings, shot_id: int, tone: int) -> None:
    """The photo is this grey all over."""
    Image.new("RGB", (900, 600), (tone, tone, tone)).save(preview_of(settings, shot_id), "JPEG")


def press(client: TestClient, shot_id: int) -> Json:
    answer = client.post(f"/api/shots/{shot_id}/edit/auto-exposure", json={})
    assert answer.status_code == 200, answer.text
    body: Json = answer.json()
    return body


def told(client: TestClient, shot_id: int) -> int:
    answer = client.get(f"/api/shots/{shot_id}/auto-exposure")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert set(body) == {"exposure", "held_back"}
    return int(body["exposure"])


def test_a_dark_photo_gets_its_exposure_in_one_press(
    client: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 40)
    body = press(client, both)

    assert (body["exposure"], body["changed"]) == (22, True)
    assert body["edit"] == edit_in(client, both)
    assert body["edit"]["document"] == {**NOTHING, "exposure": 22}
    assert body["edited_pictures"] == shot_json(client, both)["edited_pictures"]
    assert body["edited_pictures"]["quick"] is True
    # But for the three, it is the answer to a save.
    answer = saved(client, both, {**NOTHING, "exposure": 5})
    assert set(body) == {*answer, "exposure", "held_back", "changed"}
    assert answer["undoable"] == body["undoable"] + 1
    (first, _) = events(dataset, review.EDIT_ACTION)
    assert first.detail["id"] == body["action"]
    assert events(dataset, EDIT_CHANGED)[0].actor == "web"


def test_the_crop_and_the_other_tones_stay_and_an_undo_gives_back_what_was_there(
    client: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 235)
    saved(client, both, TONES)
    before = edit_in(client, both)
    assert TONES["crop"] == CROP and TONES["exposure"] == 3

    assert press(client, both)["edit"]["document"] == {**TONES, "exposure": -17}

    assert undo(client, dataset).status_code == 200
    assert edit_in(client, both) == before


def test_a_photo_that_is_fine_is_left_alone(
    client: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 118)
    saved(client, both, SHAPE)
    before = edit_in(client, both)
    body = press(client, both)
    assert (body["exposure"], body["changed"], body["action"]) == (0, False, None)
    assert body["edit"] == before == edit_in(client, both)
    assert body["undoable"] == 1


def test_a_dark_photo_that_would_turn_white_is_left_alone_and_the_answer_says_so(
    client: TestClient, dataset: Settings, both: int
) -> None:
    dark = Image.new("RGB", (900, 600), (20, 20, 20))
    dark.paste((255, 255, 255), (0, 0, 90, 600))
    dark.save(preview_of(dataset, both), "JPEG")
    body = press(client, both)
    assert (body["exposure"], body["held_back"], body["changed"]) == (0, True, False)
    answer = client.get(f"/api/shots/{both}/auto-exposure").json()
    assert answer == {"exposure": 0, "held_back": True}
    looks(dataset, both, 118)
    assert press(client, both)["held_back"] is False


def test_a_save_that_comes_just_before_it_is_kept(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """The edit is read once nobody else can write, and not while the photo was looked at."""
    looks(dataset, both, 40)

    @contextmanager
    def after_another_save() -> Iterator[None]:
        saved(client, both, SHAPE)
        yield

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        shot = catalogue.get_shot(both)
        set_auto_exposure(dataset, catalogue, shot, after_another_save())
    assert edit_in(client, both)["document"] == {**SHAPE, "exposure": 22}


def test_a_second_press_changes_nothing(client: TestClient, dataset: Settings, both: int) -> None:
    """The figure is of the plain photo, so the edit that the first press made does not count."""
    looks(dataset, both, 40)
    first, second = press(client, both), press(client, both)
    assert (second["exposure"], second["changed"], second["action"]) == (22, False, None)
    assert second["undoable"] == first["undoable"]


def test_the_figure_takes_the_place_of_a_persons_own(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """Of a photo that is fine too, which then has no edit any more."""
    looks(dataset, both, 118)
    saved(client, both, {**NOTHING, "exposure": 30})
    body = press(client, both)
    assert (body["exposure"], body["changed"]) == (0, True)
    assert (body["edit"]["version"], body["edited_pictures"]) == (None, None)
    assert marked(client, dataset) == set()


def test_the_edit_view_gets_the_figure_and_nothing_is_saved(
    client: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 40)
    before = events(dataset)
    assert told(client, both) == 22
    assert events(dataset) == before and edit_in(client, both)["version"] is None


def test_a_photo_in_a_wide_colour_space_is_judged_in_srgb(
    client: TestClient, dataset: Settings, both: int
) -> None:
    """The same numbers are other light in another colour space."""
    looks(dataset, both, 40)
    plain, path = told(client, both), preview_of(dataset, both)
    found = {}
    for name, profile in WIDE_GAMUTS.items():
        Image.new("RGB", (900, 600), (40, 40, 40)).save(path, "JPEG", icc_profile=profile)
        found[name] = told(client, both)
    # 40 of 255 is a light of 0.021 in sRGB, of 0.017 with a gamma of 2.2, and of 0.157 as it is.
    assert found["Adobe RGB (1998)"] == 24 > plain
    assert found["Linear sRGB"] == 0
    Image.new("RGB", (900, 600), (40, 40, 40)).save(path, "JPEG", icc_profile=b"no profile")
    assert told(client, both) == plain


def test_a_raw_alone_is_judged_by_its_own_preview(
    client: TestClient, dataset: Settings, both: int
) -> None:
    alone = shot_with(dataset, ShotShape.RAW, "dng")
    error = error_of(client.get(f"/api/shots/{alone}/auto-exposure"), 404, "no_preview")
    assert "there is no preview of it" in error["message"]
    looks(dataset, both, 40)
    preview_of(dataset, alone, FileKind.RAW).write_bytes(preview_of(dataset, both).read_bytes())
    assert told(client, alone) == press(client, alone)["exposure"] == 22


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_it_is_refused_as_a_save_is(
    client: TestClient, dataset: Settings, both: int, method: str
) -> None:
    def refused(shot_id: int, status: int, code: str) -> Json:
        if method == "GET":
            return error_of(client.get(f"/api/shots/{shot_id}/auto-exposure"), status, code)
        path = f"/api/shots/{shot_id}/edit/auto-exposure"
        return error_of(client.post(path, json={}), status, code)

    refused(999999, 404, "unknown_shot")
    refused(shot_with(dataset, ShotShape.VIDEO), 422, "no_edit_possible")

    preview = preview_of(dataset, both)
    preview.write_bytes(b"no picture")
    damaged = refused(both, 404, "no_preview")
    assert "can't be read" in damaged["message"] and "--rebuild" not in str(damaged)
    preview.unlink()
    preview.symlink_to(dataset.inbox)
    refused(both, 404, "no_preview")
    preview.unlink()
    preview.mkdir()
    refused(both, 503, "dataset_not_ready")

    keep_shots(client, dataset, [both])
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        promote_roll(catalogue, dataset, roll_of(dataset).name)
    refused(both, 409, "roll_not_reviewable")
    assert events(dataset, EDIT_CHANGED) == []


def test_the_save_has_the_raw_prepared(awake: TestClient, dataset: Settings, both: int) -> None:
    queue = Queue(dataset)
    looks(dataset, both, 118)
    press(awake, both)
    saved(awake, both, SHAPE)
    assert not queue.is_woken(WAKE_AHEAD)  # Fine, and then cropped: neither reads the RAW.

    looks(dataset, both, 40)
    press(awake, both)
    assert queue.is_woken(WAKE_AHEAD)

    queue.rest(WAKE_AHEAD)
    undo(awake, dataset)
    assert not queue.is_woken(WAKE_AHEAD)
    saved(awake, both, TONES)
    assert queue.is_woken(WAKE_AHEAD)
    queue.rest(WAKE_AHEAD)
    saved(awake, both, None)
    assert not queue.is_woken(WAKE_AHEAD)
    undo(awake, dataset)  # The tones are back.
    assert queue.is_woken(WAKE_AHEAD)


def test_a_turn_has_the_raw_prepared_when_the_edit_reads_it(
    awake: TestClient, dataset: Settings, both: int
) -> None:
    queue = Queue(dataset)
    turn(awake, both)
    assert not queue.is_woken(WAKE_AHEAD)  # The JPG shows it.

    saved(awake, both, TONES)
    queue.rest(WAKE_AHEAD)
    turn(awake, both)
    assert queue.is_woken(WAKE_AHEAD)


def test_the_exposure_of_a_turned_photo_leaves_its_turn(
    client: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 40)
    turn(client, both)
    assert press(client, both)["edit"]["document"] == {**NOTHING, "turn": 1, "exposure": 22}
    assert turn(client, both).json()["edit"]["document"] == {**NOTHING, "turn": 2, "exposure": 22}

    looks(dataset, both, 118)  # Fine: the exposure goes, and the turn stays.
    assert press(client, both)["edit"]["document"] == {**NOTHING, "turn": 2}


def test_a_press_is_saved_when_the_queue_cannot_be_written(
    awake: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 40)
    Queue(dataset).folder.write_bytes(b"a file in its place")
    assert press(awake, both)["changed"] is True


def test_the_quick_picture_is_as_light_as_the_figure_says(
    client: TestClient, dataset: Settings, both: int
) -> None:
    looks(dataset, both, 40)
    url = press(client, both)["edited_pictures"]["preview_url"]
    with Image.open(io.BytesIO(client.get(url).content)) as image:
        tone = float(np.asarray(image).mean())
    # 2.2 stops are 4.6 times the light: 0.0212 becomes 0.0975, which is the tone 88.
    assert tone == pytest.approx(88, abs=1)
