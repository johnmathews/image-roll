"""``GET /api/presets`` and its pictures, over a finished check."""

from __future__ import annotations

import io
import json
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from image_roll.config import Settings
from image_roll.lut.colour import is_srgb, srgb_profile
from image_roll.lut.words import NO_DIRECTION
from image_roll.presets.files import reduced_picture, results_folder
from image_roll.presets.record import (
    Alive,
    Check,
    PhotoCheck,
    PresetCheck,
    State,
    Step,
    read_check,
    write_check,
)
from image_roll.web.app import create_app
from tests.presets.support import Shoot, photo, tree
from tests.web.support import BASE_URL, Json, error_of, logged_in, with_login


@pytest.fixture(scope="module")
def reader(finished: Shoot) -> Iterator[TestClient]:
    with logged_in(create_app(with_login(finished.settings), static_dir=None)) as client:
        yield client


@pytest.fixture
def empty(settings: Settings) -> Iterator[TestClient]:
    with logged_in(create_app(with_login(settings), static_dir=None)) as client:
        yield client


def named(body: Json, name: str | None) -> Json:
    found: Json = next(each for each in body["presets"] if each["name"] == name)
    return found


def key_in(finished: Shoot, name: str | None = "Green", of: str = "P2") -> str:
    check = read_check(finished.settings)
    assert check is not None
    result = photo(check, name, of).result
    assert result is not None
    return result.key


def test_the_page_gets_every_verdict_with_its_figures(reader: TestClient) -> None:
    body = reader.get("/api/presets").json()

    assert set(body) == {"folder", "running", "finished_at", "stopped", "limits", "presets"}
    assert body["folder"] == "lightroom-exports"
    assert body["running"] is None
    assert body["stopped"] is None
    assert datetime.fromisoformat(body["finished_at"]).tzinfo is not None
    assert body["limits"] == {
        "typical": 3.0,
        "worst": 8.0,
        "badly": {"typical": 6.0, "worst": 16.0},
        "one_in": 5,
    }
    figures = ("name", "state", "verdict", "count", "not_passing", "may_fail", "unjudged")
    assert [tuple(each[key] for key in figures) for each in body["presets"]] == [
        (None, "passes", "passes", 6, 0, 1, 0),
        ("Green", "fails", "fails", 6, 1, 1, 0),
        ("Warm", "passes", "passes", 6, 0, 1, 0),
    ]
    green = named(body, "Green")
    assert set(green) == {*figures, "id", "remarks", "reason", "hint", "look", "photos"}
    assert green["remarks"] == []
    assert [(each["name"], each["state"]) for each in green["photos"] if each["badly"]] == [
        ("P2", "fails")
    ]
    bad = green["photos"][1]
    assert set(bad) == {"name", "state", "badly", "reason", "hint", "result"}
    result = bad["result"]
    assert result["typical"] == round(result["typical"], 1)
    assert set(result["spot"]) == {"across", "down", "side", "mean"}
    assert result["change"] == {"stops": 0.0, "contrast": 1.0}
    assert set(result["kinds"][0]) == {"name", "typical", "direction"}
    # A sentence about no direction reads as one in the page's own words, so it is null instead.
    ways = {
        kind["direction"]
        for preset in body["presets"]
        for photo in preset["photos"]
        for kind in photo["result"]["kinds"]
    }
    assert None in ways
    assert len(ways) > 1
    assert NO_DIRECTION not in ways
    assert "inputs" not in json.dumps(body)


def test_nothing_checked_yet_is_an_empty_answer(empty: TestClient) -> None:
    body = empty.get("/api/presets").json()
    assert body["presets"] == []
    assert body["finished_at"] is None
    assert body["stopped"] is None


def test_asking_changes_nothing_on_the_disk(shoot: Shoot) -> None:
    before = tree(shoot.settings.photos_root)
    app = create_app(with_login(shoot.settings), static_dir=None)
    with logged_in(app) as client:
        key = key_in(shoot)
        assert client.get("/api/presets").status_code == 200
        assert client.get(f"/api/presets/pictures/{key}/ours").status_code == 200
    assert tree(shoot.settings.photos_root) == before


@pytest.mark.parametrize("kind", ["ours", "lightroom", "small", "seen", "over"])
def test_a_picture_is_served_as_it_was_written(
    reader: TestClient, finished: Shoot, kind: str
) -> None:
    key = key_in(finished)

    answer = reader.get(f"/api/presets/pictures/{key}/{kind}")

    assert answer.status_code == 200
    (path,) = results_folder(finished.settings).glob(f"{key}.{kind}.*")
    assert answer.content == path.read_bytes()
    is_photo = kind in ("ours", "lightroom", "small")
    assert answer.headers["content-type"] == ("image/jpeg" if is_photo else "image/png")
    assert answer.headers["cache-control"] == "private, no-cache"
    if is_photo:
        with Image.open(io.BytesIO(answer.content)) as picture:
            assert is_srgb(picture.info["icc_profile"])
    again = reader.get(
        f"/api/presets/pictures/{key}/{kind}", headers={"If-None-Match": answer.headers["etag"]}
    )
    assert again.status_code == 304


@pytest.mark.parametrize("kind", ["ours", "lightroom"])
def test_a_reduced_picture_is_the_same_one_smaller_and_leaves_no_file(
    shoot: Shoot, kind: str
) -> None:
    """The view of all photos shows 30 at once, and 30 whole ones are about 45 MB."""
    key, results = key_in(shoot), results_folder(shoot.settings)
    whole = results / f"{key}.{kind}.jpg"
    noisy = np.random.default_rng(1).integers(0, 256, (1300, 1900, 3), dtype=np.uint8)
    Image.fromarray(noisy).save(whole, "JPEG", quality=98, icc_profile=srgb_profile())
    before = tree(shoot.settings.photos_root)
    url = f"/api/presets/pictures/{key}/{kind}-reduced"
    with logged_in(create_app(with_login(shoot.settings), static_dir=None)) as client:
        answer = client.get(url)
        again = client.get(url, headers={"If-None-Match": answer.headers["etag"]})
        plain = client.get(f"/api/presets/pictures/{key}/{kind}")

    assert answer.status_code == 200
    assert answer.headers["content-type"] == "image/jpeg"
    assert answer.headers["cache-control"] == "private, no-cache"
    assert answer.headers["etag"] != plain.headers["etag"]
    with Image.open(io.BytesIO(answer.content)) as picture:
        assert picture.size == (960, 657)
        assert is_srgb(picture.info["icc_profile"])
    assert len(answer.content) < len(plain.content) / 2
    assert again.status_code == 304
    assert tree(shoot.settings.photos_root) == before


@pytest.mark.parametrize(
    ("size", "decoded", "reduced"),
    [((2000, 1333), (1000, 667), (960, 640)), ((1333, 2000), (667, 1000), (640, 960))],
)
def test_a_picture_twice_as_large_is_never_decoded_whole(
    size: tuple[int, int],
    decoded: tuple[int, int],
    reduced: tuple[int, int],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whole it takes four times the memory, and the page asks for 30 of them."""
    path = tmp_path / "whole.jpg"
    sizes: list[tuple[int, int]] = []
    Image.new("RGB", size, (90, 120, 60)).save(path, "JPEG", quality=98, subsampling=0)
    smaller = Image.Image.thumbnail

    def seen(picture: Image.Image, *args: Any, **kwargs: Any) -> None:
        sizes.append(picture.size)
        smaller(picture, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "thumbnail", seen)
    content = reduced_picture(path)

    assert sizes == [decoded]
    with Image.open(io.BytesIO(content)) as picture:
        assert picture.size == reduced


def test_two_pictures_are_reduced_at_once_and_the_others_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "whole.jpg"
    Image.new("RGB", (400, 300)).save(path, "JPEG")
    smaller, lock = Image.Image.thumbnail, threading.Lock()
    now = most = 0

    def counted(picture: Image.Image, *args: Any, **kwargs: Any) -> None:
        nonlocal now, most
        with lock:
            now += 1
            most = max(most, now)
        time.sleep(0.05)
        smaller(picture, *args, **kwargs)
        with lock:
            now -= 1

    monkeypatch.setattr(Image.Image, "thumbnail", counted)
    # One that cannot be read gives its turn back.
    (tmp_path / "none.jpg").write_bytes(b"no picture")
    for _ in range(3):
        with pytest.raises(OSError, match="cannot identify"):
            reduced_picture(tmp_path / "none.jpg")
    with ThreadPoolExecutor(8) as threads:
        made = list(threads.map(reduced_picture, [path] * 8, timeout=20))

    assert len(made) == 8
    assert most == 2


def test_a_small_picture_is_not_made_larger(shoot: Shoot) -> None:
    key = key_in(shoot)
    Image.new("RGB", (400, 600)).save(results_folder(shoot.settings) / f"{key}.ours.jpg", "JPEG")
    with logged_in(create_app(with_login(shoot.settings), static_dir=None)) as client:
        answer = client.get(f"/api/presets/pictures/{key}/ours-reduced")
    with Image.open(io.BytesIO(answer.content)) as picture:
        assert picture.size == (400, 600)


def test_a_picture_that_cannot_be_read_cannot_be_reduced(shoot: Shoot) -> None:
    key = key_in(shoot)
    (results_folder(shoot.settings) / f"{key}.ours.jpg").write_bytes(b"no picture")
    with logged_in(create_app(with_login(shoot.settings), static_dir=None)) as client:
        answer = client.get(f"/api/presets/pictures/{key}/ours-reduced")
    error = error_of(answer, 404, "no_picture")
    assert "Run the preset check again" in error["hint"]


@pytest.mark.parametrize(
    "path",
    [
        "x/ours",
        f"{'a' * 64}/small-reduced",
        f"{'a' * 64}/seen-reduced",
        f"{'A' * 64}/ours-reduced",
        f"{'A' * 64}/ours",
        f"{'a' * 64}/json",
        f"{'a' * 64}/ours.jpg",
        f"{'A' * 64}/small",
        f"{'a' * 64}/small.jpg",
        f"{'a' * 64}/..%2f..%2fcheck",
        "..%2f..%2fcheck.json/ours",
        f"{'a' * 63}%0a/ours",
        "%2e%2e/check.json",
    ],
)
def test_no_other_file_can_be_asked_for(reader: TestClient, path: str) -> None:
    answer = reader.get(f"/api/presets/pictures/{path}")
    assert answer.status_code in (404, 422)
    assert set(answer.json()) == {"error"}


@pytest.mark.parametrize("kind", ["ours", "small", "ours-reduced"])
def test_a_picture_that_is_gone_is_said(reader: TestClient, kind: str) -> None:
    error_of(reader.get(f"/api/presets/pictures/{'a' * 64}/{kind}"), 404, "no_picture")


@pytest.mark.parametrize("what", ["the picture", "the folder"])
def test_a_link_out_of_the_results_is_not_followed(shoot: Shoot, what: str, tmp_path: Path) -> None:
    key, results = key_in(shoot), results_folder(shoot.settings)
    picture = results / f"{key}.ours.jpg"
    if what == "the picture":
        secret = tmp_path / "secret.jpg"
        picture.replace(secret)
        picture.symlink_to(secret)
    else:
        (results / f"{'b' * 64}.ours.jpg").symlink_to(results.parent / "check.json")
        key = "b" * 64
    with logged_in(create_app(with_login(shoot.settings), static_dir=None)) as client:
        for kind in ("ours", "ours-reduced"):
            error_of(client.get(f"/api/presets/pictures/{key}/{kind}"), 404, "no_picture")


def test_both_need_a_session_and_a_known_host(finished: Shoot) -> None:
    app = create_app(with_login(finished.settings), static_dir=None)
    pictures = f"/api/presets/pictures/{key_in(finished)}"
    paths = ("/api/presets", f"{pictures}/ours", f"{pictures}/small", f"{pictures}/ours-reduced")
    with TestClient(app, base_url=BASE_URL) as client:
        for path in paths:
            error_of(client.get(path), 401, "login_required")
            other = client.get(path, headers={"Host": "elsewhere.example"})
            error_of(other, 400, "host_not_allowed")


def test_a_running_check_says_what_it_does_and_a_killed_one_that_it_is_not_done(
    settings: Settings, empty: TestClient
) -> None:
    settings.preset_check.mkdir()
    waiting = PresetCheck("id", "Warm", (PhotoCheck("P1", State.WAITING),))
    write_check(settings, Check(datetime.now(UTC), presets=(waiting,)))
    alive = Alive(settings)
    with alive.running():
        alive.step(Step.FITTING)
        body = empty.get("/api/presets").json()
        assert body["running"] == "fitting"
        assert body["stopped"] is None

    body = empty.get("/api/presets").json()

    assert body["running"] is None
    assert "stopped before it was done" in body["stopped"]["message"]
    assert body["presets"][0]["state"] == "waiting"


def test_a_preset_without_photos_carries_its_reason(settings: Settings, empty: TestClient) -> None:
    settings.preset_check.mkdir()
    bare = PresetCheck("id", "Warm", (), ("A remark.",), reason="No photo.", hint="Export 2.")
    write_check(settings, Check(datetime.now(UTC), datetime.now(UTC), presets=(bare,)))

    assert empty.get("/api/presets").json()["presets"] == [
        {
            "id": "id",
            "name": "Warm",
            "state": "not_judged",
            "verdict": None,
            "count": 0,
            "not_passing": 0,
            "may_fail": 0,
            "unjudged": 0,
            "remarks": ["A remark."],
            "reason": "No photo.",
            "hint": "Export 2.",
            "look": {
                "shadows": 0,
                "midtone_contrast": 0,
                "highlights": 0,
                "darkest": None,
                "lightest": None,
                "points": [],
                "black_point": 0,
                "white_point": 0,
            },
            "photos": [],
        }
    ]


def test_a_photo_that_is_missing_or_waits_leaves_the_counts_true(
    settings: Settings, empty: TestClient
) -> None:
    """A page can say "3 of 6 do not pass" while the check still runs."""
    settings.preset_check.mkdir()
    states = [State.PHOTO_MISSING, State.NOT_JUDGED, State.CHART_MISSING, State.WAITING]
    photos = tuple(PhotoCheck(f"P{n}", state) for n, state in enumerate(states))
    write_check(settings, Check(datetime.now(UTC), presets=(PresetCheck("id", "Warm", photos),)))

    (found,) = empty.get("/api/presets").json()["presets"]

    assert (found["count"], found["not_passing"], found["may_fail"]) == (4, 3, 0)
    assert (found["verdict"], found["state"], found["unjudged"]) == (None, "waiting", 4)
    assert not any(photo["badly"] for photo in found["photos"])


def test_results_that_cannot_be_read_are_an_error_with_a_way_on(
    settings: Settings, empty: TestClient
) -> None:
    settings.preset_check.mkdir()
    (settings.preset_check / "check.json").write_text("{")
    error = error_of(empty.get("/api/presets"), 503, "preset_check_unreadable")
    assert str(settings.photos_root) not in error["message"]
    assert "Run the preset check again" in error["hint"]


def test_odd_names_are_data_and_reasons_have_no_server_paths(shoot: Shoot) -> None:
    """Folder names somebody typed, and a message that names a file on the disk."""
    exports = shoot.settings.preset_exports
    odd = [
        "<img src=x onerror=alert(1)>",
        "..",
        "%2e%2e",
        'a"b & c',
        "evil\u202egnp.exe",
        "\u00e9t\u00e9",
    ]
    for name in odd:
        if name != "..":
            (exports / name).mkdir()
    shoot.export("Warm", "P2-2", shoot.renders["P2"])

    shoot.check()

    with logged_in(create_app(with_login(shoot.settings), static_dir=None)) as client:
        answer = client.get("/api/presets")
    names = {each["name"] for each in answer.json()["presets"]}
    assert "<img src=x onerror=alert(1)>" in names
    assert "evil\ufffdgnp.exe" in names
    assert "%2e%2e" in names
    assert answer.headers["content-type"] == "application/json"
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert str(shoot.settings.photos_root) not in answer.text
    reason = named(answer.json(), "Warm")["photos"][0]["reason"]
    assert reason.startswith("presets/lightroom-exports/Warm/P2-2.tif is a second export")
