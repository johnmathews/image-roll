"""The photo with its saved edit through the API (``docs/api.md`` §4.5.1)."""

from __future__ import annotations

import io
import os
import shutil
import sqlite3
import sys
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.edit import checked
from image_roll.catalogue.look import Look
from image_roll.catalogue.models import FileKind, FileMetadata, FileRecord, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.edit.finish import edited as apply_edit
from image_roll.lut.matching import Camera, record_path
from image_roll.presets.fitted import Luts, look_up
from image_roll.preview_cache import EDITED, drop_files
from image_roll.promote.promote import promote_roll
from image_roll.quiet_hours import QuietHours
from image_roll.render import ahead as ahead_module
from image_roll.render.ahead import Ahead
from image_roll.render.errors import Why
from image_roll.render.queue import WAKE_AHEAD, Queue
from image_roll.render.reduced import measured_file, reduced_file, write_reduced
from image_roll.retention.remove import remove_roll
from image_roll.web import edited, edits
from image_roll.web import maker as making_all
from image_roll.web import picture as making
from image_roll.web.app import create_app
from image_roll.web.maker import Maker
from image_roll.web.picture import Wanted
from tests.ingest.support import finish_roll
from tests.lut.colours import lut_of
from tests.presets.luts import leave_lut
from tests.render.stub import picture, write_tiff
from tests.web.support import (
    Json,
    add_plain_roll,
    all_shots,
    error_of,
    keep_shots,
    logged_in,
    roll_of,
    shots_of,
)
from tests.web.test_edits import (
    CROP,
    NOTHING,
    SHAPE,
    fitted,
    saved,
    sheet,
    shot_json,
    shot_with,
    undo,
)

BRIGHT: Json = {**NOTHING, "exposure": 10}
WARM: Json = {**NOTHING, "preset": "Warm"}
HALF: Json = {**CROP, "left": 0, "top": 0, "width": 0.5, "height": 0.5}
SOON = 10


@pytest.fixture
def both(dataset: Settings) -> int:
    return shot_with(dataset, ShotShape.RAW_RENDERED, "jpeg", "dng")


@pytest.fixture
def jpg(dataset: Settings) -> int:
    return shot_with(dataset, ShotShape.RENDERED, "jpeg")


def files_of(settings: Settings, shot_id: int) -> dict[FileKind, FileRecord]:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return {each.kind: each for each in catalogue.list_files(shot_id=shot_id)}


def raw_ready(
    settings: Settings, shot_id: int, tmp_path: Path, size: tuple[int, int] = (60, 40)
) -> Path:
    raw = files_of(settings, shot_id)[FileKind.RAW]
    write_tiff(tmp_path / "render.tif", picture(size[1], size[0]))
    path = reduced_file(settings, roll_of(settings).name, raw.sha256)
    write_reduced(tmp_path / "render.tif", path, None)
    return path


def told(client: TestClient, shot_id: int) -> Json:
    """The shot's ``edited_pictures``, which is there."""
    pictures: Json = shot_json(client, shot_id)["edited_pictures"]
    assert set(pictures) == {"thumb_url", "preview_url", "problem", "quick"}
    assert not (pictures["quick"] and pictures["problem"])
    return pictures


def get(client: TestClient, url: str, **headers: str) -> httpx.Response:
    response: httpx.Response = client.get(url, headers=headers)
    return response


def seen(response: httpx.Response) -> NDArray[np.int64]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/jpeg"
    with Image.open(io.BytesIO(response.content)) as image:
        return np.asarray(image.convert("RGB")).astype(np.int64)


def pictures_in(settings: Settings) -> list[str]:
    return sorted(path.name for path in (settings.previews / EDITED).rglob("*") if path.is_file())


def until(what: str, true: Any) -> None:
    ends = monotonic() + SOON
    while not true():
        assert monotonic() < ends, f"waited too long for {what}"
        sleep(0.01)


def problem_of(client: TestClient, shot_id: int, code: str) -> Json:
    """The problem, after checking that both addresses give the plain picture and say so."""
    pictures = told(client, shot_id)
    problem: Json = pictures["problem"]
    assert set(problem) == {"code", "message", "hint"}
    assert problem["code"] == code
    for size in ("thumb", "preview"):
        answer = get(client, pictures[f"{size}_url"])
        assert answer.headers["x-edit-problem"] == code
        assert answer.content == get(client, f"/api/shots/{shot_id}/preview?size={size}").content
        again = get(client, pictures[f"{size}_url"], **{"If-None-Match": answer.headers["etag"]})
        assert (again.status_code, again.headers["x-edit-problem"]) == (304, code)
    return problem


@contextmanager
def held_up(
    monkeypatch: pytest.MonkeyPatch, made: list[Wanted] | None = None
) -> Iterator[threading.Event]:
    """Every picture waits until the block ends. The event is set once the first is begun, and
    ``made`` gets each as it is."""
    begun, go = threading.Event(), threading.Event()
    real = making.make

    def slow(settings: Settings, wanted: Wanted) -> None:
        if made is not None:
            made.append(wanted)
        begun.set()
        assert go.wait(SOON)
        real(settings, wanted)

    monkeypatch.setattr(edited, "make", slow)
    try:
        yield begun
    finally:
        go.set()


# --- where it is -----------------------------------------------------------------------------


def test_a_shot_has_its_addresses_wherever_it_is_told(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    before = shot_json(client, jpg)
    assert before["edited_pictures"] is None

    answer = saved(client, jpg, SHAPE)["edited_pictures"]

    assert answer["problem"] is None
    key = answer["thumb_url"].rpartition("=")[2]
    assert answer["thumb_url"] == f"/api/shots/{jpg}/preview?size=thumb&edit={key}"
    assert answer["preview_url"] == f"/api/shots/{jpg}/preview?size=preview&edit={key}"
    after = shot_json(client, jpg)
    assert after["edited_pictures"] == answer
    # The photo without its edit stays where it was.
    for name in ("thumb_url", "preview_url"):
        assert after[name] == before[name]
    on_the_sheet = {
        shot["id"]: shot["edited_pictures"] for shot in all_shots(sheet(client, dataset))
    }
    assert on_the_sheet.pop(jpg) == answer
    assert set(on_the_sheet.values()) == {None}

    saved(client, jpg, {**SHAPE, "straighten": 30})
    assert undo(client, dataset).json()["edit"]["edited_pictures"] == answer
    gone = undo(client, dataset).json()["edit"]
    assert (gone["edited"], gone["edited_pictures"]) == (False, None)


def test_a_shot_with_no_picture_at_all_has_no_address(
    client: TestClient, dataset: Settings
) -> None:
    raw_alone = shot_with(dataset, ShotShape.RAW, "dng")
    assert shot_json(client, raw_alone)["thumb_url"] is None
    assert saved(client, raw_alone, SHAPE)["edited_pictures"] is None
    assert shot_json(client, raw_alone)["edited_pictures"] is None
    on_the_sheet = {shot["id"]: shot for shot in all_shots(sheet(client, dataset))}[raw_alone]
    assert (on_the_sheet["edited"], on_the_sheet["edited_pictures"]) == (True, None)


def test_the_address_changes_with_the_edit_the_look_the_lut_and_the_raw(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    leave_lut(dataset, "Warm", lut_of(3))
    addresses = [saved(client, both, WARM)["edited_pictures"]["thumb_url"]]
    assert told(client, both)["problem"]["code"] == "raw_not_ready"

    def changed() -> None:
        now = told(client, both)
        assert now["problem"] is None
        on_the_sheet = {shot["id"]: shot for shot in all_shots(sheet(client, dataset))}[both]
        assert on_the_sheet["edited_pictures"] == now
        addresses.append(now["thumb_url"])

    raw_ready(dataset, both, tmp_path)
    changed()
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_preset_look("Warm", Look(shadows=40), actor="test")
    changed()
    leave_lut(dataset, "Warm", lut_of(5))
    changed()
    saved(client, both, {**WARM, "exposure": 1})
    changed()
    assert len(set(addresses)) == len(addresses)


def test_a_roll_reads_the_looks_and_the_luts_once(
    client: TestClient, dataset: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They are on the dataset's disks, and a roll can have a hundred photos with a preset."""
    leave_lut(dataset, "Warm", lut_of(3))
    shots = [
        shot["id"]
        for shot in all_shots(sheet(client, dataset))
        if shot["shape"] == "raw+rendered" and shot["thumb_url"] is not None
    ][:3]
    for shot in shots:
        raw_ready(dataset, shot, tmp_path)
        saved(client, shot, WARM)
    # A picture that is made looks too, once it is there.
    until("the pictures", lambda: len(pictures_in(dataset)) == 6)
    asked = list[str]()
    luts, looks = look_up, Catalogue.preset_looks

    def counted_luts(settings: Settings, camera: Camera) -> Luts:
        asked.append("luts")
        return luts(settings, camera)

    def counted_looks(self: Catalogue) -> dict[str, Look]:
        asked.append("looks")
        return looks(self)

    sleep(0.2)
    monkeypatch.setattr(edits, "look_up", counted_luts)
    monkeypatch.setattr(Catalogue, "preset_looks", counted_looks)
    told_of = [
        shot["edited_pictures"]["problem"]
        for shot in all_shots(sheet(client, dataset))
        if shot["id"] in shots
    ]
    assert told_of == [None] * 3
    assert sorted(asked) == ["looks", "luts"]


# --- the picture -----------------------------------------------------------------------------


def test_the_picture_is_the_photo_with_its_edit_at_the_plain_sizes(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    plain = seen(get(client, f"/api/shots/{jpg}/preview?size=preview"))
    pictures = saved(client, jpg, {**BRIGHT, "crop": HALF, "ratio": "free"})["edited_pictures"]

    large, small = (
        seen(get(client, pictures["preview_url"])),
        seen(get(client, pictures["thumb_url"])),
    )

    height, width = plain.shape[:2]
    assert large.shape == (height // 2, width // 2, 3)
    assert max(small.shape) == min(640, max(large.shape))
    assert large.mean() > plain[: height // 2, : width // 2].mean() + 15


def test_a_turned_photo_is_shown_turned(client: TestClient, jpg: int) -> None:
    plain = seen(get(client, f"/api/shots/{jpg}/preview?size=preview"))
    pictures = client.post(f"/api/shots/{jpg}/edit/turn", json={}).json()["edited_pictures"]

    large = seen(get(client, pictures["preview_url"]))

    assert large.shape == (plain.shape[1], plain.shape[0], 3)
    assert np.abs(large - np.rot90(plain, -1)).mean() < 3


def test_an_edit_with_a_tone_is_made_from_the_raw(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    raw_ready(dataset, both, tmp_path)
    pictures = saved(client, both, BRIGHT)["edited_pictures"]
    assert seen(get(client, pictures["preview_url"])).shape == (40, 60, 3)
    # And one of the shape alone from the JPG.
    pictures = saved(client, both, {**NOTHING, "ratio": "1:1"})["edited_pictures"]
    assert seen(get(client, pictures["preview_url"])).shape == (640, 640, 3)


def test_a_second_request_makes_nothing_and_costs_no_more_than_a_plain_one(
    client: TestClient, jpg: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
    first = get(client, url)
    monkeypatch.setattr(edited, "make", None)
    second = get(client, url)
    assert second.content == first.content
    assert second.headers["cache-control"] == "private, no-cache"
    assert "x-edit-problem" not in second.headers
    kept = get(client, url, **{"If-None-Match": second.headers["etag"]})
    assert (kept.status_code, kept.content) == (304, b"")


def test_a_save_has_the_picture_made_before_anyone_asks(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    saved(client, jpg, SHAPE)
    until("the picture", lambda: len(pictures_in(dataset)) == 2)


def test_an_old_address_gives_the_photo_as_it_is_now(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    old = saved(client, jpg, SHAPE)["edited_pictures"]["preview_url"]
    before = get(client, old)
    new = saved(client, jpg, {**SHAPE, "vertical": 40})["edited_pictures"]["preview_url"]
    now = get(client, new)
    assert now.content != before.content
    stale = get(client, old, **{"If-None-Match": before.headers["etag"]})
    assert (stale.status_code, stale.content) == (200, now.content)
    until("the old picture to go", lambda: len(pictures_in(dataset)) == 2)

    saved(client, jpg, None)
    plain = get(client, old)
    assert plain.content == get(client, f"/api/shots/{jpg}/preview?size=preview").content
    assert "x-edit-problem" not in plain.headers
    assert pictures_in(dataset) == []


@pytest.mark.parametrize("key", ["", "x", "../../etc/passwd", "ABCDEF0123456789", "0" * 17])
def test_an_address_nobody_gave_out_is_refused(client: TestClient, jpg: int, key: str) -> None:
    response = client.get(f"/api/shots/{jpg}/preview", params={"size": "thumb", "edit": key})
    error_of(response, 422, "invalid_request")


# --- when it can't be made -------------------------------------------------------------------


def test_a_raw_that_is_not_ready(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    """With a preset. Without one there is a quick version."""
    leave_lut(dataset, "Warm", lut_of(3))
    saved(client, both, WARM)
    problem = problem_of(client, both, "raw_not_ready")
    assert told(client, both)["quick"] is False
    assert ".DNG, which is not ready" in problem["message"]
    assert "Open Edit" in problem["hint"]

    path = raw_ready(dataset, both, tmp_path)
    assert told(client, both)["problem"] is None
    # The API says the same of the RAW itself.
    measured_file(path).unlink()
    path.touch()
    assert client.get(f"/api/shots/{both}/raw").json()["state"] == "not_asked"
    problem_of(client, both, "raw_not_ready")


def test_a_preset_that_is_gone(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    leave_lut(dataset, "Warm", lut_of(3))
    raw_ready(dataset, both, tmp_path)
    assert saved(client, both, WARM)["edited_pictures"]["problem"] is None
    shutil.rmtree(dataset.previews.parent / "preset-check" / "luts")
    problem = problem_of(client, both, "preset_missing")
    assert "'Warm' doesn't fit this photo any more" in problem["message"]


def test_a_disk_that_does_not_give_the_luts_is_asked_again(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    """Never the plain look without a word, and no page goes down."""
    raw_ready(dataset, both, tmp_path)
    leave_lut(dataset, None, lut_of(3))
    folder = dataset.previews.parent / "preset-check" / "luts"
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        pictures = saved(client, both, BRIGHT)["edited_pictures"]
        assert pictures["problem"]["code"] == "not_made"
        assert told(client, both) == pictures
        sheet(client, dataset)
        error_of(get(client, pictures["thumb_url"]), 503, "luts_not_read")
    finally:
        folder.chmod(mode)
    assert "x-edit-problem" not in get(client, pictures["thumb_url"]).headers
    assert told(client, both)["problem"] is None


@pytest.mark.parametrize("gone", [False, True])
@pytest.mark.parametrize("preset", [None, "Warm"])
def test_a_damaged_lut_is_told_and_not_left_out(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path, preset: str | None, gone: bool
) -> None:
    raw_ready(dataset, both, tmp_path)
    cube = leave_lut(dataset, preset, lut_of(3))
    saved(client, both, {**BRIGHT, "preset": preset})
    record_path(cube).unlink() if gone else cube.write_bytes(b"another")
    problem = problem_of(client, both, "damaged")
    assert "LUT" in problem["message"] and "preset check" in problem["hint"]


def test_a_damaged_file_is_found_while_the_picture_is_made(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    source = files_of(dataset, jpg)[FileKind.RENDERED].sha256
    preview = cache_path(dataset, roll_of(dataset).name, source, ProxySize.PREVIEW)
    whole = preview.read_bytes()
    preview.write_bytes(b"no picture")

    url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
    answer = get(client, url)

    assert answer.headers["x-edit-problem"] == "damaged"
    assert answer.content == get(client, f"/api/shots/{jpg}/preview?size=thumb").content
    assert "can't be read" in problem_of(client, jpg, "damaged")["message"]
    assert told(client, jpg)["thumb_url"] != url

    preview.unlink()
    assert "there is no preview of" in told(client, jpg)["problem"]["message"]
    preview.write_bytes(whole)
    pictures = told(client, jpg)
    assert pictures["problem"] is None
    assert "x-edit-problem" not in get(client, pictures["thumb_url"]).headers


def test_a_full_disk_is_told_and_tried_again_later(
    client: TestClient, jpg: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(settings: Settings, wanted: Wanted) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(edited, "make", full)
        url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
        assert get(client, url).headers["x-edit-problem"] == "not_made"
        assert "journalctl" in problem_of(client, jpg, "not_made")["hint"]
    problem_of(client, jpg, "not_made")
    now = monotonic()
    monkeypatch.setattr(edited, "monotonic", lambda: now + 61)
    assert told(client, jpg) == {**told(client, jpg), "thumb_url": url, "problem": None}
    assert "x-edit-problem" not in get(client, url).headers


def test_a_preview_beside_the_raw_that_is_repaired_is_noticed(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    raw_ready(dataset, both, tmp_path)
    source = files_of(dataset, both)[FileKind.RENDERED].sha256
    preview = cache_path(dataset, roll_of(dataset).name, source, ProxySize.PREVIEW)
    whole = preview.read_bytes()
    preview.write_bytes(b"torn")
    get(client, saved(client, both, BRIGHT)["edited_pictures"]["thumb_url"])
    assert told(client, both)["problem"]["code"] == "damaged"
    preview.unlink()
    assert "there is no preview of" in told(client, both)["problem"]["message"]
    preview.write_bytes(whole)
    pictures = told(client, both)
    assert pictures["problem"] is None
    assert "x-edit-problem" not in get(client, pictures["thumb_url"]).headers


def test_a_lut_that_is_repaired_is_noticed(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    """Its record says what it should hold, so its repair gives the same address."""
    leave_lut(dataset, "Warm", lut_of(3))
    raw_ready(dataset, both, tmp_path)
    url = saved(client, both, WARM)["edited_pictures"]["thumb_url"]
    get(client, url)
    (cube,) = (dataset.previews.parent / "preset-check" / "luts").rglob("*.cube")
    whole, written = cube.read_bytes(), cube.stat()
    making._lut.cache_clear()
    for path in (dataset.previews / EDITED).rglob("*.jpg"):
        path.unlink()
    # Another LUT of the same length and time, which only its content tells from the right one.
    cube.write_bytes(whole[:-2] + b"9\n")
    os.utime(cube, ns=(written.st_atime_ns, written.st_mtime_ns))
    assert get(client, url).headers["x-edit-problem"] == "damaged"
    assert told(client, both)["problem"]["code"] == "damaged"
    cube.write_bytes(whole)
    assert told(client, both) == {**told(client, both), "thumb_url": url, "problem": None}
    assert "x-edit-problem" not in get(client, url).headers


def test_an_error_of_the_disk_is_no_damage_and_passes(
    client: TestClient,
    dataset: Settings,
    both: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_ready(dataset, both, tmp_path)

    def fails(path: Path) -> None:
        raise OSError(5, "Input/output error", str(path))

    with monkeypatch.context() as patch:
        patch.setattr(making, "read_picture", fails)
        url = saved(client, both, BRIGHT)["edited_pictures"]["thumb_url"]
        assert get(client, url).headers["x-edit-problem"] == "not_made"
    assert told(client, both)["problem"]["code"] == "not_made"
    now = monotonic()
    monkeypatch.setattr(edited, "monotonic", lambda: now + 61)
    assert told(client, both)["problem"] is None
    assert "x-edit-problem" not in get(client, url).headers


def test_a_raw_whose_place_can_be_measured_after_all_is_not_ready(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    """Its JPG had no preview when it was prepared, and has one now. The RAW's file is the same."""
    source = files_of(dataset, both)[FileKind.RENDERED].sha256
    preview = cache_path(dataset, roll_of(dataset).name, source, ProxySize.PREVIEW)
    whole = preview.read_bytes()
    preview.unlink()
    write_reduced(tmp_path / "render.tif", raw_ready(dataset, both, tmp_path), preview)
    saved(client, both, BRIGHT)
    for _ in range(2):  # The second time from memory.
        assert told(client, both)["quick"] is False
    preview.write_bytes(whole)
    assert told(client, both)["quick"] is True


def test_an_edit_that_cannot_be_read_is_told_and_the_sheet_opens(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
    get(client, url)
    with closing(sqlite3.connect(dataset.catalogue_db)) as db, db:
        db.execute("UPDATE edits SET document = '{\"exposure\": 999}'")
    shot = {each["id"]: each for each in all_shots(sheet(client, dataset))}[jpg]
    assert shot["edited_pictures"]["problem"]["code"] == "damaged"
    assert get(client, url).headers["x-edit-problem"] == "damaged"


def test_a_link_out_of_the_cache_is_not_followed(
    client: TestClient, dataset: Settings, jpg: int, tmp_path: Path
) -> None:
    get(client, saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"])
    outside = tmp_path / "outside"
    (dataset.previews / EDITED).rename(outside)
    (dataset.previews / EDITED).symlink_to(outside)
    answer = get(client, told(client, jpg)["thumb_url"])
    assert answer.headers["x-edit-problem"] == "not_made"


def test_a_link_to_the_plain_previews_costs_none_of_them(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    plain = dataset.previews / "v1" / roll_of(dataset).name
    (dataset.previews / EDITED).mkdir()
    (dataset.previews / EDITED / roll_of(dataset).name).symlink_to(plain)
    before = {path: path.read_bytes() for path in plain.iterdir()}
    url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
    assert get(client, url).headers["x-edit-problem"] == "not_made"
    saved(client, jpg, None)
    assert {path: path.read_bytes() for path in plain.iterdir()} == before


def test_a_missing_plain_thumbnail_does_not_take_the_edited_one_with_it(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    source = files_of(dataset, jpg)[FileKind.RENDERED].sha256
    cache_path(dataset, roll_of(dataset).name, source, ProxySize.THUMBNAIL).unlink()
    pictures = saved(client, jpg, SHAPE)["edited_pictures"]
    assert get(client, pictures["thumb_url"]).status_code == 200


# --- the quick version -----------------------------------------------------------------------


def preview_of(settings: Settings, shot_id: int, kind: FileKind) -> Path:
    sha256 = files_of(settings, shot_id)[kind].sha256
    return cache_path(settings, roll_of(settings).name, sha256, ProxySize.PREVIEW)


def test_the_quick_version_is_the_edit_on_the_jpg(
    client: TestClient, dataset: Settings, both: int
) -> None:
    document = {**BRIGHT, "contrast": 20, "crop": HALF, "ratio": "free"}
    pictures = saved(client, both, document)["edited_pictures"]

    assert (pictures["quick"], pictures["problem"]) == (True, None)
    answer = get(client, pictures["preview_url"])
    assert "x-edit-problem" not in answer.headers
    with Image.open(preview_of(dataset, both, FileKind.RENDERED)) as image:
        photo = np.asarray(image.convert("RGB")).astype(np.uint16) * np.uint16(257)
    height, width = photo.shape[:2]
    expected = apply_edit(photo, checked(document))[: height // 2, : width // 2] / 257
    ours = seen(answer)
    assert ours.shape == expected.shape
    # A JPEG lies between the two.
    assert np.abs(ours - expected).mean() < 2
    assert np.abs(ours - photo[: height // 2, : width // 2] / 257).mean() > 15


def test_the_quick_version_of_a_turned_photo_is_that_picture_turned(
    client: TestClient, both: int
) -> None:
    document = {**BRIGHT, "crop": HALF, "ratio": "free"}
    before = seen(get(client, saved(client, both, document)["edited_pictures"]["preview_url"]))

    body = client.post(f"/api/shots/{both}/edit/turn", json={}).json()

    assert body["edited_pictures"]["quick"] is True
    after = seen(get(client, body["edited_pictures"]["preview_url"]))
    assert after.shape == (before.shape[1], before.shape[0], 3)
    # Two JPEGs of the same pixels.
    assert np.abs(after - np.rot90(before, -1)).mean() < 2


def test_the_exact_version_takes_its_place_once_the_raw_is_ready(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    quick = saved(client, both, BRIGHT)["edited_pictures"]
    first = get(client, quick["preview_url"])
    assert get(client, quick["thumb_url"]).status_code == 200

    raw_ready(dataset, both, tmp_path)

    exact = told(client, both)
    assert (exact["quick"], exact["problem"]) == (False, None)
    assert exact["preview_url"] != quick["preview_url"]
    # A page that still has the old address, and asks whether its picture is the newest.
    again = get(client, quick["preview_url"], **{"If-None-Match": first.headers["etag"]})
    assert again.status_code == 200
    assert seen(again).shape == (40, 60, 3)
    assert get(client, exact["preview_url"]).content == again.content
    until("the quick one to go", lambda: len(pictures_in(dataset)) == 2)


def test_a_raw_alone_has_a_quick_version_from_its_own_preview(
    client: TestClient, dataset: Settings, both: int
) -> None:
    alone = shot_with(dataset, ShotShape.RAW, "dng")
    preview = preview_of(dataset, alone, FileKind.RAW)
    shutil.copy(preview_of(dataset, both, FileKind.RENDERED), preview)
    shutil.copy(preview, preview.with_name(preview.name.replace("preview", "thumb")))
    with closing(sqlite3.connect(dataset.catalogue_db)) as db, db:
        db.execute(
            "UPDATE analysis_shots SET source_file_id = ? WHERE shot_id = ?",
            (files_of(dataset, alone)[FileKind.RAW].id, alone),
        )
    # Of the shape alone too: a RAW alone is what every edit reads.
    for document in (BRIGHT, {**NOTHING, "ratio": "1:1"}):
        pictures = saved(client, alone, document)["edited_pictures"]
        assert (pictures["quick"], pictures["problem"]) == (True, None)
        assert get(client, pictures["thumb_url"]).status_code == 200


def test_without_the_jpgs_preview_the_plain_photo_stays_and_says_why(
    client: TestClient, dataset: Settings, both: int
) -> None:
    preview_of(dataset, both, FileKind.RENDERED).unlink()
    pictures = saved(client, both, BRIGHT)["edited_pictures"]
    assert (pictures["quick"], pictures["problem"]["code"]) == (False, "raw_not_ready")


def test_a_photo_with_a_jpg_alone_has_no_quick_version(client: TestClient, jpg: int) -> None:
    assert saved(client, jpg, BRIGHT)["edited_pictures"]["quick"] is False


def test_a_quick_version_is_not_held_up_by_how_long_the_exact_ones_take(
    client: TestClient, both: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On the server an exact one that is turned takes 4 seconds, and a tile that would wait for
    longer than 2.5 is sent away at once."""
    monkeypatch.setattr(making_all, "_FIRST_GUESS", 10.0)
    pictures = saved(client, both, BRIGHT)["edited_pictures"]
    assert get(client, pictures["thumb_url"]).status_code == 200


# --- waiting for the exact ones --------------------------------------------------------------


@pytest.fixture
def awake(dataset: Settings) -> Iterator[TestClient]:
    """A client on an app without quiet hours, whatever time it is, on a disk with room."""
    with logged_in(create_app(at_any_hour(dataset), static_dir=None)) as opened:
        yield opened


@pytest.fixture(autouse=True)
def _any_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", 0)
    monkeypatch.setattr(ahead_module, "ROOM_BESIDE_THE_CATALOGUE", 0)


def at_any_hour(settings: Settings) -> Settings:
    return replace(settings, quiet_hours=QuietHours.read("none"))


def asked_for(client: TestClient, settings: Settings, *shots: int) -> Json:
    listed = ",".join(str(shot) for shot in shots)
    answer = client.get(f"/api/rolls/{roll_of(settings).name}/edited-pictures?shots={listed}")
    assert answer.status_code == 200, answer.text
    body: Json = answer.json()
    assert set(body) == {"edited_pictures", "ask_again_after"}
    return body


def test_a_page_asks_how_its_quick_versions_stand(
    awake: TestClient, dataset: Settings, both: int, jpg: int, tmp_path: Path
) -> None:
    plain, video = shot_with(dataset, ShotShape.LIVE_PHOTO), shot_with(dataset, ShotShape.VIDEO)
    for shot in (both, jpg):
        saved(awake, shot, BRIGHT)

    body = asked_for(awake, dataset, both, jpg, plain, video)

    assert body["edited_pictures"] == {
        str(shot): shot_json(awake, shot)["edited_pictures"] for shot in (both, jpg, plain, video)
    }
    assert [body["edited_pictures"][str(shot)] for shot in (plain, video)] == [None, None]
    assert body["edited_pictures"][str(both)]["quick"] is True
    assert 1 <= body["ask_again_after"] <= 60
    # Nothing in this question is quick.
    assert asked_for(awake, dataset, jpg, plain)["ask_again_after"] is None

    raw_ready(dataset, both, tmp_path)
    body = asked_for(awake, dataset, both, jpg)
    assert body["edited_pictures"][str(both)]["quick"] is False
    assert body["ask_again_after"] is None


def test_a_page_waits_for_the_raw_of_a_preset_too(
    awake: TestClient, dataset: Settings, both: int
) -> None:
    """There is no quick version of it, and its RAW file is prepared just the same."""
    fitted(dataset, "Warm")
    saved(awake, both, WARM)
    body = asked_for(awake, dataset, both)
    pictures = body["edited_pictures"][str(both)]
    assert (pictures["quick"], pictures["problem"]["code"]) == (False, "raw_not_ready")
    assert 1 <= body["ask_again_after"] <= 60


def test_a_page_asks_sooner_while_the_command_is_on_its_photo(
    awake: TestClient, dataset: Settings, both: int
) -> None:
    saved(awake, both, BRIGHT)
    queue = Queue(dataset)
    name = f"{files_of(dataset, both)[FileKind.RAW].sha256}.{roll_of(dataset).name}"
    woken = asked_for(awake, dataset, both)["ask_again_after"]
    with queue.at_work():
        assert asked_for(awake, dataset, both)["ask_again_after"] == woken
        queue.says_it_is_on(name)
        assert asked_for(awake, dataset, both)["ask_again_after"] < woken
    queue.rest(WAKE_AHEAD)  # The upload's timer finds it within 15 minutes.
    assert asked_for(awake, dataset, both)["ask_again_after"] > woken


@pytest.mark.parametrize("why", ["quiet hours", "switched off", "given up", "held up", "approved"])
def test_a_page_does_not_ask_again_when_nothing_will_change_soon(
    dataset: Settings, both: int, why: str
) -> None:
    settings, queue = at_any_hour(dataset), Queue(dataset)
    if why == "quiet hours":
        now = datetime.now(UTC)
        hours = f"{now - timedelta(hours=1):%H:%M}-{now + timedelta(hours=1):%H:%M}"
        settings = replace(settings, quiet_hours=QuietHours.read(hours, "UTC"))
    elif why == "switched off":
        settings = replace(settings, prepare_ahead=False)
    raw = files_of(dataset, both)[FileKind.RAW]
    with logged_in(create_app(settings, static_dir=None)) as client:
        saved(client, both, BRIGHT)
        if why == "given up":
            with Catalogue.open(dataset.catalogue_db) as catalogue:
                (mine,) = catalogue.edited_raws()
                at_work = Ahead(settings, queue)
                at_work.start(mine)
                at_work.failed(RuntimeError(), Why.NO_PICTURE)
        elif why == "held up":
            queue.pause(Why.PROGRAM)
        elif why == "approved":
            keep_shots(client, dataset, [both])
            with Catalogue.open(dataset.catalogue_db) as catalogue:
                promote_roll(catalogue, dataset, roll_of(dataset).name)
        body = asked_for(client, dataset, both)
        assert body["edited_pictures"][str(both)]["quick"] is True
        assert body["ask_again_after"] is None
        if why != "approved":
            # Somebody opened it in Edit, and that goes on at any hour.
            queue.ask(roll_of(dataset).name, raw.sha256)
            assert asked_for(client, dataset, both)["ask_again_after"] is not None


@pytest.mark.parametrize(
    ("shots", "status", "code"),
    [
        ("", 422, "invalid_request"),
        ("1,x", 422, "invalid_request"),
        ("0", 422, "invalid_request"),
        (",".join(["1"] * 501), 422, "invalid_request"),
        ("999999", 404, "unknown_shot"),
    ],
)
def test_a_question_that_makes_no_sense_is_refused(
    client: TestClient, dataset: Settings, shots: str, status: int, code: str
) -> None:
    name = roll_of(dataset).name
    answer = client.get(f"/api/rolls/{name}/edited-pictures", params={"shots": shots})
    error_of(answer, status, code)


def test_a_question_is_about_the_shots_of_one_roll(client: TestClient, dataset: Settings) -> None:
    other = add_plain_roll(dataset)
    shot = shots_of(dataset, other)[0].id
    path = f"/api/rolls/{roll_of(dataset).name}/edited-pictures"
    assert (
        other.name
        in error_of(get(client, f"{path}?shots={shot}"), 422, "invalid_request")["message"]
    )
    error_of(get(client, "/api/rolls/none/edited-pictures?shots=1"), 404, "unknown_roll")


def test_a_question_reads_nothing_on_the_disk_for_a_shot_without_an_edit(
    client: TestClient, dataset: Settings
) -> None:
    global _opened
    shots = [shot.id for shot in shots_of(dataset)]
    _opened = []
    try:
        asked_for(client, dataset, *shots)
        opened = _opened
    finally:
        _opened = None
    assert not [path for path in opened if path.startswith(str(dataset.previews))]


# --- waiting ---------------------------------------------------------------------------------


def test_a_picture_that_is_made_holds_up_nothing_else(
    client: TestClient, dataset: Settings, jpg: int, both: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More requests wait than the server has threads for its work: 40."""
    with ThreadPoolExecutor(60) as pool:
        with held_up(monkeypatch) as begun:
            url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
            assert begun.wait(SOON)
            waiting = [pool.submit(get, client, url) for _ in range(60)]
            assert client.get(f"/api/shots/{both}/preview").status_code == 200
            assert saved(client, both, SHAPE)["edited_pictures"]["problem"] is None
            assert not any(each.done() for each in waiting)
        answers = [each.result(SOON) for each in waiting]
    assert {each.status_code for each in answers} == {200}
    assert len({each.content for each in answers}) == 1


def test_whoever_waits_too_long_is_told_and_never_gets_the_plain_picture(
    client: TestClient,
    jpg: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Every request that waits has one of the browser's six connections.
    assert edited.LONGEST_WAIT <= 3
    monkeypatch.setattr(edited, "LONGEST_WAIT", 0.05)
    with held_up(monkeypatch):
        url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
        for seconds, told_to in ((0.2, "1"), (4.2, "5"), (600.0, "15")):
            with monkeypatch.context() as patch:
                patch.setattr(Maker, "seconds_until", lambda self, photo, s=seconds: s)
                response = get(client, url)
            error_of(response, 503, "edited_picture_waiting")
            assert response.headers["retry-after"] == told_to
        assert "edited_picture_waiting" not in caplog.text
    monkeypatch.setattr(edited, "LONGEST_WAIT", SOON)
    assert get(client, url).status_code == 200


def test_a_tile_that_will_not_be_there_in_time_is_told_at_once(
    client: TestClient, jpg: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would hold one of the browser's connections in vain. One opened photo may."""
    monkeypatch.setattr(edited, "LONGEST_WAIT", 1.0)
    monkeypatch.setattr(Maker, "seconds_until", lambda self, photo: 1.1)
    with held_up(monkeypatch):
        pictures = saved(client, jpg, SHAPE)["edited_pictures"]
        for url, more, shortest, longest in (
            ("thumb_url", "", 0, 0.8),
            ("thumb_url", "&behind=true", 0, 0.8),
            ("preview_url", "", 0.9, SOON),
        ):
            begun = monotonic()
            error_of(get(client, pictures[url] + more), 503, "edited_picture_waiting")
            assert shortest <= monotonic() - begun < longest


def test_the_rows_of_a_search_come_behind_the_tiles_of_the_sheet(
    client: TestClient, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each word that is typed finds other shots, and the sheet waits behind the panel."""
    made = list[Wanted]()
    held, tile, row, both = [
        shot["id"] for shot in all_shots(sheet(client, dataset)) if shot["thumb_url"] is not None
    ][:4]
    monkeypatch.setattr(edited, "LONGEST_WAIT", 0.05)
    with held_up(monkeypatch, made) as begun:
        saved(client, held, SHAPE)
        assert begun.wait(SOON)
        urls = {
            each: saved(client, each, SHAPE)["edited_pictures"]["thumb_url"]
            for each in (row, tile, both)
        }
        for shot, more in ((both, ""), (tile, ""), (both, "&behind=true"), (row, "&behind=true")):
            error_of(get(client, urls[shot] + more), 503, "edited_picture_waiting")
    until("the pictures", lambda: len(made) == 4)
    owners = {file.sha256: shot for shot in urls for file in files_of(dataset, shot).values()}
    # The one that a tile shows too stays a tile's, and the row alone is the last.
    assert [owners[each.owner] for each in made[1:]] == [both, tile, row]
    # Once it is there, the address gives the same with and without.
    monkeypatch.setattr(edited, "LONGEST_WAIT", SOON)
    plain, behind = (get(client, urls[row] + more) for more in ("", "&behind=true"))
    assert plain.status_code == 200
    assert (plain.content, plain.headers["etag"]) == (behind.content, behind.headers["etag"])


def test_the_large_view_comes_before_the_tiles(
    client: TestClient, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = list[Wanted]()
    held, opened, tile = [
        shot["id"] for shot in all_shots(sheet(client, dataset)) if shot["thumb_url"] is not None
    ][:3]
    with ThreadPoolExecutor(2) as pool:
        with held_up(monkeypatch, made) as begun:
            saved(client, held, SHAPE)
            assert begun.wait(SOON)
            urls = {each: saved(client, each, SHAPE)["edited_pictures"] for each in (opened, tile)}
            first = pool.submit(get, client, urls[opened]["preview_url"])
            sleep(0.2)
            get(client, urls[tile]["thumb_url"])  # asked for last
        assert first.result(SOON).status_code == 200
        until("the tile", lambda: len(made) == 3)
    raws = {each: files_of(dataset, each).values() for each in (opened, tile)}
    owners = {file.sha256: shot for shot, files in raws.items() for file in files}
    assert [owners[each.owner] for each in made[1:]] == [opened, tile]


def test_a_save_is_no_failure_when_no_thread_can_start(
    client: TestClient, jpg: int, both: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    start = threading.Thread.start

    def none(self: threading.Thread) -> None:
        if self.name == "edited pictures":
            raise RuntimeError("can't start new thread")
        start(self)

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", none)
        url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
    assert get(client, url).status_code == 200
    assert get(client, saved(client, both, SHAPE)["edited_pictures"]["thumb_url"]).is_success


def test_a_change_that_is_undone_while_the_picture_is_made_has_it_made_once(
    client: TestClient, dataset: Settings, jpg: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = list[Wanted]()
    with held_up(monkeypatch, made) as begun:
        url = saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"]
        assert begun.wait(SOON)
        saved(client, jpg, {**SHAPE, "vertical": 40})
        undo(client, dataset)
    assert get(client, url).status_code == 200
    sleep(0.1)
    assert [each.key in url for each in made] == [True]


def test_who_waits_for_an_edit_that_changes_gets_the_new_one(
    client: TestClient, both: int, jpg: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    with ThreadPoolExecutor(1) as pool:
        with held_up(monkeypatch) as begun:
            saved(client, both, SHAPE)  # holds the maker
            assert begun.wait(SOON)
            old = saved(client, jpg, SHAPE)["edited_pictures"]["preview_url"]
            waiting = pool.submit(get, client, old)
            sleep(0.1)
            new = saved(client, jpg, {**SHAPE, "vertical": 40})["edited_pictures"]["preview_url"]
        assert waiting.result(SOON).content == get(client, new).content


# --- what stays and what goes ----------------------------------------------------------------


@pytest.mark.parametrize("how", ["edit", "close", "remove"])
def test_one_that_comes_too_late_leaves_nothing_behind(
    client: TestClient,
    dataset: Settings,
    both: int,
    tmp_path: Path,
    how: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roll = roll_of(dataset)
    raw_ready(dataset, both, tmp_path)
    with held_up(monkeypatch) as begun:
        saved(client, both, BRIGHT)
        assert begun.wait(SOON)
        # The files it is made from were read before.
        real = making.drawn
        going = threading.Event()

        def drawn_then_cleaned(wanted: Wanted) -> Any:
            pixels = real(wanted)
            if how == "edit":
                saved(client, both, None)
            elif how == "close":
                drop_files(dataset, roll.name, [])
            else:
                with Catalogue.open(dataset.catalogue_db) as catalogue:
                    remove_roll(catalogue, dataset, roll.name)
            going.set()
            return pixels

        monkeypatch.setattr(making, "drawn", drawn_then_cleaned)
    assert going.wait(SOON)
    until("the picture to go", lambda: pictures_in(dataset) == [])
    sleep(0.1)
    assert pictures_in(dataset) == []


def test_the_pictures_go_when_their_roll_does(
    client: TestClient, dataset: Settings, jpg: int
) -> None:
    get(client, saved(client, jpg, SHAPE)["edited_pictures"]["thumb_url"])
    assert len(pictures_in(dataset)) == 2
    assert drop_files(dataset, roll_of(dataset).name, []).left == ()
    assert pictures_in(dataset) == []


def test_a_closed_roll_shows_what_can_still_be_made(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    """The reduced RAW went with the review. A shape alone is made from the preview, which stays."""
    preset, toned, shaped, left = [
        shot["id"]
        for shot in all_shots(sheet(client, dataset))
        if shot["shape"] == "raw+rendered" and shot["thumb_url"] is not None
    ][:4]
    leave_lut(dataset, "Warm", lut_of(3))
    for shot, document in ((preset, WARM), (toned, BRIGHT)):
        raw_ready(dataset, shot, tmp_path)
        assert saved(client, shot, document)["edited_pictures"]["quick"] is False
    saved(client, shaped, SHAPE)
    old = saved(client, left, SHAPE)["edited_pictures"]["thumb_url"]
    finish_roll(dataset, roll_of(dataset).name, not_kept=[shot_json(client, left)["key"]])

    assert problem_of(client, preset, "raw_not_ready")["hint"].endswith("under review.")
    assert told(client, toned)["quick"] is True
    assert "x-edit-problem" not in get(client, told(client, toned)["thumb_url"]).headers
    assert "x-edit-problem" not in get(client, told(client, shaped)["thumb_url"]).headers
    assert shot_json(client, left)["edited_pictures"] is None
    error_of(get(client, old), 404, "no_preview")


def test_an_approved_roll_still_shows_its_edits(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    leave_lut(dataset, "Warm", lut_of(3))
    raw_ready(dataset, both, tmp_path)
    before = saved(client, both, WARM)["edited_pictures"]
    keep_shots(client, dataset, [both])
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        promote_roll(catalogue, dataset, roll_of(dataset).name)
    assert told(client, both) == before
    assert get(client, before["thumb_url"]).status_code == 200
    # Nobody can have its RAW prepared again.
    reduced_file(
        dataset, roll_of(dataset).name, files_of(dataset, both)[FileKind.RAW].sha256
    ).unlink()
    assert "only while its roll is under review" in told(client, both)["problem"]["hint"]


_opened: list[str] | None = None


def _listen(event: str, arguments: tuple[Any, ...]) -> None:
    if _opened is not None and event == "open":
        _opened.append(str(arguments[0]))


sys.addaudithook(_listen)


def test_no_original_is_opened(
    client: TestClient, dataset: Settings, both: int, jpg: int, tmp_path: Path
) -> None:
    global _opened
    raw_ready(dataset, both, tmp_path)
    _opened = []
    try:
        for shot, document in ((both, {**BRIGHT, "crop": HALF}), (jpg, SHAPE)):
            assert get(client, saved(client, shot, document)["edited_pictures"]["preview_url"])
        opened = _opened
    finally:
        _opened = None
    assert any(EDITED in path for path in opened)
    assert not [path for path in opened if path.startswith(str(dataset.inbox))]


# --- the frame -------------------------------------------------------------------------------


def test_the_frame_is_the_raws_picture_once_it_is_ready(
    client: TestClient, dataset: Settings, both: int, jpg: int, tmp_path: Path
) -> None:
    # The demo's RAW is a stand-in that tells no size.
    assert shot_json(client, both)["edit"]["frame"] is None
    raw_ready(dataset, both, tmp_path)
    assert shot_json(client, both)["edit"]["frame"] == {"width": 60, "height": 40}
    assert saved(client, both, SHAPE)["edit"]["frame"] == {"width": 60, "height": 40}
    assert shot_json(client, jpg)["edit"]["frame"] is None


@pytest.mark.parametrize(
    ("orientation", "size"), [(None, (7728, 5152)), (3, (7728, 5152)), (6, (5152, 7728))]
)
def test_until_then_it_is_the_size_in_the_catalogue_as_the_photo_is_seen(
    dataset: Settings,
    both: int,
    orientation: int | None,
    size: tuple[int, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metadata = FileMetadata(width=7728, height=5152, extra={"Orientation": orientation})
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        shot, files = catalogue.get_shot(both), catalogue.list_files(shot_id=both)
    files = [
        replace(each, metadata=metadata) if each.kind is FileKind.RAW else each for each in files
    ]
    body = edits.edit_json(dataset, roll_of(dataset).name, shot, files, None)
    assert body is not None
    assert body["frame"] == {"width": size[0], "height": size[1]}


def test_a_crop_of_the_jpg_lies_in_the_frame(
    client: TestClient, dataset: Settings, both: int, tmp_path: Path
) -> None:
    """The camera cut its JPG from a taller RAW, so half of the RAW is not half of the JPG."""
    raw_ready(dataset, both, tmp_path, (60, 60))
    document = {**NOTHING, "crop": {**HALF, "top": 0.25}, "ratio": "free"}
    url = saved(client, both, document)["edited_pictures"]["preview_url"]
    height, width = seen(get(client, f"/api/shots/{both}/preview?size=preview")).shape[:2]
    # The JPG has two thirds of the RAW's height: from a sixth to five sixths.
    assert seen(get(client, url)).shape == (height * 3 // 4, width // 2, 3)
