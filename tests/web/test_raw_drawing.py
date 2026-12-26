"""What a page gets to draw an edit by itself: ``drawing`` and the LUTs (``docs/api.md`` §4.21)."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray
from PIL import Image
from scripts.edit_drawing_cases import EVERYTHING, FULL_LOOK

from image_roll.catalogue.edit import Edit
from image_roll.catalogue.look import NO_LOOK, Look, as_json
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.edit.drawing import packed
from image_roll.edit.finish import contrast_factor, edited, finished, look_with
from image_roll.edit.shape import WHOLE, Rect
from image_roll.edit.tones import Ends
from image_roll.lut.cube import Lut
from image_roll.lut.matching import record_path
from image_roll.lut.own_change import Part, Rule, tones_of
from image_roll.presets.files import luts_folder
from image_roll.presets.fitted import Luts
from image_roll.promote.promote import promote_roll
from image_roll.render.camera import camera_picture
from image_roll.render.reasons import why_unplaced
from image_roll.render.reduced import Unplaced, measured_file, reduced_file, write_reduced
from image_roll.web import raws
from tests.edit.test_place import jpg_of, raw_of
from tests.lut.colours import lut_of
from tests.lut.scenes import develop, scene
from tests.presets.luts import leave_lut, sha256_of
from tests.render.stub import write_tiff
from tests.web.support import Json, error_of, keep_shots
from tests.web.test_raws import Raw, make_ready, raw, state_of

__all__ = ["raw"]  # the fixture

type Pixels = NDArray[np.uint16]
type Pixels8 = NDArray[np.uint8]

RULE = Rule(Part(-1.5, 0.5, 0.2, -0.05), Part(1.4, 0.4, 0.1, -0.1))
PLAIN: Json = {
    **{"preset": None, "lut": None, "stops": 0.0, "contrast": 1.0, "look": as_json(NO_LOOK)}
}


def drawing_of(client: TestClient, raw: Raw) -> Json:
    drawing: Json = state_of(client, raw)["drawing"]
    return drawing


def entry_of(client: TestClient, raw: Raw, preset: str | None) -> Json:
    (entry,) = [each for each in drawing_of(client, raw)["looks"] if each["preset"] == preset]
    assert isinstance(entry, dict)
    return entry


def unpacked(content: bytes) -> Lut:
    magic, size, zero = struct.unpack("<4sIQ", content[:16])
    assert (magic, zero) == (b"irl1", 0)
    table = np.frombuffer(content[16:], dtype="<f2").astype(np.float32)
    return Lut(table.reshape(size, size, size, 3))


def save_look(settings: Settings, preset: str, look: Look) -> None:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        catalogue.set_preset_look(preset, look, actor="test")


# --- what is in it --------------------------------------------------------------------------


def test_with_no_lut_there_is_the_plain_render(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    drawing = drawing_of(client, raw)
    assert drawing["looks"] == [PLAIN]
    assert set(drawing["tones"]) == {"light", "spread"}
    assert set(drawing) == {"tones", "looks", "place", "place_reason", "looks_problem"}


def test_its_presets_are_those_that_an_edit_can_have(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    for name in ("Warm", "Cafe\u0301", None):
        leave_lut(dataset, name, lut_of(3), RULE)
    leave_lut(dataset, "Other camera", lut_of(3), model="Demo Phone")
    leave_lut(dataset, "Old recipe", lut_of(3), recipe="darktable-5.6.0-0000000000000000")
    leave_lut(dataset, "Damaged", lut_of(3), cube_sha256="0" * 64)
    save_look(dataset, "Warm", FULL_LOOK)

    looks = drawing_of(client, raw)["looks"]

    offered = client.get(f"/api/shots/{raw.shot_id}").json()["shot"]["edit"]["presets"]
    assert offered == ["Caf\u00e9", "Warm"]
    assert [each["preset"] for each in looks] == [None, *offered]
    assert [each["look"] for each in looks] == [
        as_json(NO_LOOK),
        as_json(NO_LOOK),
        as_json(FULL_LOOK),
    ]
    assert len({each["lut"] for each in looks}) == 1  # the same table, so the same file


def test_the_two_lists_come_from_one_choice(
    client: TestClient,
    dataset: Settings,
    raw: Raw,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_ready(dataset, raw, tmp_path)
    leave_lut(dataset, "Warm", lut_of(3))
    monkeypatch.setattr("image_roll.web.edits.look_up", lambda settings, camera: Luts({}, {}))
    assert client.get(f"/api/shots/{raw.shot_id}").json()["shot"]["edit"]["presets"] == []
    assert drawing_of(client, raw)["looks"] == [PLAIN]


def test_until_the_raw_is_ready_nothing_of_it_is_looked_up(
    client: TestClient, raw: Raw, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page asks every second or two, and the LUTs are on the dataset's disks."""

    def looked_up(*_: object) -> None:
        raise AssertionError("the LUTs were listed for a poll")

    monkeypatch.setattr(raws, "fits", looked_up)
    assert state_of(client, raw)["drawing"] is None
    asked = client.post(raw.url, json={}).json()
    assert (asked["state"], asked["drawing"]) == ("waiting", None)
    assert state_of(client, raw)["drawing"] is None


# --- where the RAW lies ----------------------------------------------------------------------


def laid_beside(settings: Settings, raw: Raw, tmp_path: Path, preview: Pixels8 | None) -> Path:
    """The RAW made ready against this preview of its shot's JPG, or against none."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        files = catalogue.list_files(shot_id=raw.shot_id)
        beside = camera_picture(settings, raw.roll, catalogue.get_shot(raw.shot_id), files)
    assert beside is not None
    beside.preview.unlink(missing_ok=True)
    if preview is not None:
        Image.fromarray(preview).save(beside.preview)
    write_tiff(tmp_path / "render.tif", raw_of(scene(1)))
    write_reduced(
        tmp_path / "render.tif", reduced_file(settings, raw.roll, raw.sha256), beside.preview
    )
    return beside.preview


def test_the_place_of_the_raw_is_told_in_shares_of_the_frame(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    zoomed = jpg_of(scene(1), Rect(0.25, 0.25, 0.5, 0.5), (1200, 800))
    laid_beside(dataset, raw, tmp_path, zoomed)

    drawing = drawing_of(client, raw)

    assert drawing["place_reason"] is None
    place = drawing["place"]
    assert [round(place[side], 2) for side in ("left", "top", "width", "height")] == [
        *(-0.5, -0.5, 2, 2)
    ]


def test_when_the_two_cannot_be_lined_up_the_raw_is_ready_and_says_why(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    laid_beside(dataset, raw, tmp_path, jpg_of(scene(2), WHOLE, (1200, 800)))

    answer = state_of(client, raw)

    assert answer["state"] == "ready"
    assert answer["drawing"]["looks"] == [PLAIN]
    assert answer["drawing"]["place"] is None
    photo = raw.name.rpartition(".")[0]
    assert answer["drawing"]["place_reason"] == {
        "code": "no_match",
        "message": f"The JPG and the RAW file of {photo} couldn't be lined up.",
    }


def test_a_preview_that_comes_later_lets_the_page_ask_again(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    preview = laid_beside(dataset, raw, tmp_path, None)
    reason = drawing_of(client, raw)["place_reason"]
    assert reason["code"] == "no_preview"
    assert reason["message"].endswith("because the JPG has no preview.")

    Image.fromarray(jpg_of(scene(1), WHOLE, (1200, 800))).save(preview)

    assert state_of(client, raw)["state"] == "not_asked"
    assert client.post(raw.url, json={}).json()["state"] == "waiting"


def test_a_damaged_preview_that_is_made_again_lets_the_page_ask_again(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    preview = laid_beside(dataset, raw, tmp_path, jpg_of(scene(1), WHOLE, (1200, 800)))
    good = preview.read_bytes()
    preview.write_bytes(good[:5000])
    write_reduced(tmp_path / "render.tif", reduced_file(dataset, raw.roll, raw.sha256), preview)
    assert drawing_of(client, raw)["place_reason"]["code"] == "preview_damaged"

    preview.write_bytes(good)

    assert state_of(client, raw)["state"] == "not_asked"


@pytest.mark.parametrize("why", list(Unplaced))
def test_every_reason_is_one_sentence_without_a_path(why: Unplaced) -> None:
    said = why_unplaced(why, "DSCF4116", "HEIC")
    assert said.startswith("The HEIC and the RAW file of DSCF4116 couldn't be lined up")
    assert said.endswith(".") and said.count(".") == 1 and "{" not in said


# --- the picture that it leads to -------------------------------------------------------------


@pytest.mark.parametrize("preset", [None, "Warm evening"])
def test_it_leads_to_the_picture_that_the_server_makes(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path, preset: str | None
) -> None:
    render = np.tile(develop(scene(1), noise=0.03, seed=1), (12, 12, 1))
    write_tiff(tmp_path / "render.tif", render)
    write_reduced(tmp_path / "render.tif", reduced_file(dataset, raw.roll, raw.sha256), None)
    own = lut_of(33)
    leave_lut(dataset, None, own, RULE)
    leave_lut(dataset, "Warm evening", own, RULE)
    look = FULL_LOOK if preset else NO_LOOK
    save_look(dataset, "Warm evening", FULL_LOOK)
    answer = state_of(client, raw)
    small = np.frombuffer(client.get(answer["picture"]["url"]).content[16:], dtype="<u2")
    picture = small.reshape(answer["picture"]["height"], answer["picture"]["width"], 3)
    picture = picture.astype(np.uint16)
    assert picture.shape[0] < render.shape[0]
    assert tones_of(picture) != tones_of(render)

    given = entry_of(client, raw, preset)
    lut = unpacked(client.get(given["lut"]).content)
    edit: Edit = EVERYTHING
    said = {**given["look"], "points": tuple((x, y) for x, y in given["look"]["points"])}
    page = finished(
        picture,
        stops=given["stops"] + edit.exposure / 10,
        contrast=given["contrast"] * contrast_factor(edit.contrast),
        lut=lut,
        look=look_with(Look(**said), edit),
        curve=(edit.darkest, edit.lightest, edit.points),
    ).astype(np.int64)

    def server(lut: Lut) -> Pixels:
        return edited(picture, edit, look=look, rule=RULE, lut=lut, tones=tones_of(render))

    assert np.abs(page - server(lut)).max() <= 1
    # With the LUT's own numbers, which half floats round: within half a tone of 255.
    assert np.abs(page - server(own)).max() <= 128


def test_half_floats_stay_within_half_a_tone_also_with_strong_points() -> None:
    """The figures in docs/presets.md §7.6 item 10, on every value of a fog."""
    own, asked = lut_of(33), Edit(black_point=100, white_point=100)
    fog = np.random.default_rng(3).integers(0, 65536, (400, 500, 3), dtype=np.uint16)
    sent = unpacked(packed(own))

    def off(ends: Ends) -> int:
        page, server = (
            edited(fog, asked, lut=lut, ends=ends).astype(np.int64) for lut in (own, sent)
        )
        return int(np.abs(page - server).max())

    assert off(Ends(0, 255)) <= 17
    assert off(Ends(100, 180)) <= 128


# --- the route of a LUT -----------------------------------------------------------------------


def test_a_lut_comes_packed_and_may_be_kept_for_good(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    past = Lut(lut_of(9).table * 1.5 - 0.25)
    cube = leave_lut(dataset, "Warm", past)
    url = entry_of(client, raw, "Warm")["lut"]
    assert url == f"{raw.url}/luts/{sha256_of(cube)}"

    response = client.get(url)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert len(response.content) == 16 + 9**3 * 3 * 2
    table = unpacked(response.content).table
    assert table.min() < 0 and table.max() > 1
    assert np.abs(table - past.table).max() < 2**-10

    assert client.get(url).content == response.content


def test_a_lut_that_was_replaced_is_said_to_be_gone(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    cube = leave_lut(dataset, "Warm", lut_of(3))
    old = entry_of(client, raw, "Warm")["lut"]
    assert client.get(old).status_code == 200  # Now it is in memory too.
    record_path(cube).unlink()
    cube.unlink()
    leave_lut(dataset, "Warm", lut_of(5))

    error = error_of(client.get(old), 404, "no_lut")

    assert "newer preset check" in error["message"]
    new = entry_of(client, raw, "Warm")["lut"]
    assert new != old
    assert unpacked(client.get(new).content).size == 5


def test_a_preset_that_goes_takes_its_lut_along_and_no_other(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    warm = leave_lut(dataset, "Warm", lut_of(3))
    leave_lut(dataset, "Green", lut_of(5))
    gone = entry_of(client, raw, "Warm")["lut"]
    kept = entry_of(client, raw, "Green")["lut"]
    record_path(warm).unlink()

    error_of(client.get(gone), 404, "no_lut")
    assert [each["preset"] for each in drawing_of(client, raw)["looks"]] == [None, "Green"]
    assert unpacked(client.get(kept).content).size == 5


def test_a_lut_damaged_while_the_page_is_open_is_said_to_be_gone(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    cube = leave_lut(dataset, "Warm", lut_of(3))
    url = entry_of(client, raw, "Warm")["lut"]
    cube.write_bytes(cube.read_bytes()[:-20])

    error_of(client.get(url), 404, "no_lut")
    assert [each["preset"] for each in drawing_of(client, raw)["looks"]] == [None]


def test_a_table_damaged_before_its_record_was_written_is_said_to_be_damaged(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    """The one damage that the list can't see, for it doesn't read the tables."""
    make_ready(dataset, raw, tmp_path)
    cube = leave_lut(dataset, "Warm", lut_of(3))
    cube.write_bytes(cube.read_bytes()[:-20])
    record = record_path(cube)
    good = json.loads(record.read_text())
    record.write_text(json.dumps({**good, "cube_sha256": sha256_of(cube)}))

    error = error_of(client.get(entry_of(client, raw, "Warm")["lut"]), 404, "no_lut")
    assert "damaged" in error["message"]


@pytest.mark.parametrize("what", ["the folder", "the record", "the LUT"])
def test_a_disk_that_does_not_give_the_luts_is_never_the_plain_look(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path, what: str
) -> None:
    make_ready(dataset, raw, tmp_path)
    cube = leave_lut(dataset, None, lut_of(3))
    broken = {"the folder": luts_folder(dataset), "the record": record_path(cube)}.get(what, cube)
    mode = broken.stat().st_mode
    broken.chmod(0)
    try:
        error = error_of(client.get(raw.url), 503, "luts_not_read")
    finally:
        broken.chmod(mode)
    assert "Permission denied" in error["message"]
    url = entry_of(client, raw, None)["lut"]
    assert url is not None
    # The same of one whose record was read before.
    cube.chmod(0)
    try:
        error_of(client.get(url), 503, "luts_not_read")
    finally:
        cube.chmod(mode)
    assert client.get(url).status_code == 200


def test_a_damaged_lut_for_no_preset_is_said(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    assert drawing_of(client, raw)["looks_problem"] is None
    cube = leave_lut(dataset, None, lut_of(3))
    assert drawing_of(client, raw)["looks_problem"] is None
    cube.write_bytes(b"another")
    drawing = drawing_of(client, raw)
    assert entry_of(client, raw, None)["lut"] is None
    assert "damaged" in drawing["looks_problem"]


def test_a_lut_without_its_record_is_said(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    """It can be the one of any preset, also when the one for no preset is whole."""
    make_ready(dataset, raw, tmp_path)
    plain = leave_lut(dataset, None, lut_of(3))
    record_path(leave_lut(dataset, "Warm", lut_of(3))).unlink()
    said = drawing_of(client, raw)["looks_problem"]
    assert "drawn without" not in said and "no record" in said and "preset check" in said
    record_path(plain).unlink()
    said = drawing_of(client, raw)["looks_problem"]
    assert "drawn without the LUT for no preset" in said and said.count("no record") == 1


def test_only_a_lut_that_the_photo_can_have_is_served(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    phone = leave_lut(dataset, "Phone", lut_of(3), model="Demo Phone")
    leave_lut(dataset, "Warm", lut_of(5))
    for key in (sha256_of(phone), "0" * 64, phone.parent.name, raw.sha256):
        error_of(client.get(f"{raw.url}/luts/{key}"), 404, "no_lut")
    for key in ("warm", "..%2f..%2fcheck.json", "A" * 64, "0" * 63):
        assert client.get(f"{raw.url}/luts/{key}").status_code in (404, 422)


def test_a_lut_that_leads_out_of_its_folder_is_never_served(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    cube = leave_lut(dataset, "Warm", lut_of(3))
    url = entry_of(client, raw, "Warm")["lut"]
    cube.rename(tmp_path / "outside.cube")
    cube.symlink_to(tmp_path / "outside.cube")
    error_of(client.get(url), 404, "no_lut")
    assert drawing_of(client, raw)["looks"] == [PLAIN]


# --- while a page is open ----------------------------------------------------------------------


def test_a_roll_that_closes_ends_it(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    leave_lut(dataset, "Warm", lut_of(3))
    url = entry_of(client, raw, "Warm")["lut"]
    keep_shots(client, dataset, [raw.shot_id])
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        promote_roll(catalogue, dataset, raw.roll)

    for each in (raw.url, url):
        error = error_of(client.get(each), 409, "roll_not_reviewable")
        assert raw.roll in error["message"]


@pytest.mark.parametrize("damage", ["gone", "cut short", "a link out of the cache"])
def test_without_what_was_measured_the_raw_is_asked_for_again(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path, damage: str
) -> None:
    """So it is for a picture from before the tones were kept."""
    path = measured_file(make_ready(dataset, raw, tmp_path))
    if damage == "cut short":
        path.write_bytes(path.read_bytes()[:-3])
    else:
        path.rename(tmp_path / "outside.json")
        if damage != "gone":
            path.symlink_to(tmp_path / "outside.json")

    answer: dict[str, Any] = state_of(client, raw)

    assert (answer["state"], answer["picture"], answer["drawing"]) == ("not_asked", None, None)
    error_of(client.get(f"{raw.url}/picture"), 404, "raw_not_ready")
    assert client.post(raw.url, json={}).json()["state"] == "waiting"
