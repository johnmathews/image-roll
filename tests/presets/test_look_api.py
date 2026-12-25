"""How a preset looks, in the API: its sliders, its curve and its black and white points
(ADR-0039, ADR-0041, ADR-0042, ``docs/api.md`` §4.19).

They stand on top of the last check: its figures, its files and its verdicts never change.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.look import Look
from image_roll.catalogue.store import PRESET_LOOK_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.lut.exports import Exports
from image_roll.presets.record import Check, PresetCheck, shown, write_check
from image_roll.web.app import create_app
from tests.presets.support import Shoot, tree
from tests.web.support import BASE_URL, Json, error_of, logged_in, with_login

SLIDERS: Json = {"shadows": 20, "midtone_contrast": 35, "highlights": -25}
CURVE: Json = {"darkest": 10, "lightest": 240, "points": [[72, 74], [180, 190]]}
STRAIGHT: Json = {"darkest": None, "lightest": None, "points": []}
ENDS: Json = {"black_point": 40, "white_point": 5}
OFF: Json = {"black_point": 0, "white_point": 0}
LOOK: Json = {**SLIDERS, **CURVE, **ENDS}
ZERO: Json = {"shadows": 0, "midtone_contrast": 0, "highlights": 0, **STRAIGHT, **OFF}


@pytest.fixture
def checked(shoot: Shoot) -> Shoot:
    """The finished check on a dataset that has a catalogue."""
    Catalogue.open(shoot.settings.catalogue_db).close()
    return shoot


@pytest.fixture
def client(checked: Shoot) -> Iterator[TestClient]:
    with logged_in(create_app(with_login(checked.settings), static_dir=None)) as opened:
        yield opened


def presets(client: TestClient) -> dict[str | None, Json]:
    return {each["name"]: each for each in client.get("/api/presets").json()["presets"]}


def path_of(client: TestClient, name: str | None) -> str:
    return f"/api/presets/{presets(client)[name]['id']}/look"


def stored(settings: Settings) -> dict[str, Look]:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.preset_looks()


def test_every_preset_starts_with_nothing_changed_and_no_preset_has_none(
    client: TestClient,
) -> None:
    found = presets(client)
    assert {name: each["look"] for name, each in found.items()} == {
        None: None,
        "Green": ZERO,
        "Warm": ZERO,
    }


def test_the_look_is_saved_for_one_preset_and_logged(client: TestClient, checked: Shoot) -> None:
    saved = client.put(path_of(client, "Warm"), json=LOOK)

    assert saved.status_code == 200
    assert saved.json() == LOOK
    found = presets(client)
    assert found["Warm"]["look"] == LOOK
    assert found["Green"]["look"] == ZERO
    assert stored(checked.settings) == {
        "Warm": Look(20, 35, -25, 10, 240, ((72, 74), (180, 190)), 40, 5)
    }
    with Catalogue.open(checked.settings.catalogue_db) as catalogue:
        (event,) = [each for each in catalogue.events() if each.action == PRESET_LOOK_CHANGED]
    assert (event.actor, event.detail) == ("web", {"preset": "Warm"})


def test_saving_leaves_the_check_as_it_is(client: TestClient, checked: Shoot) -> None:
    files = tree(checked.settings.preset_check)
    before = presets(client)

    client.put(path_of(client, "Warm"), json=LOOK)

    after = presets(client)
    assert after["Warm"].pop("look") != before["Warm"].pop("look")
    assert after == before
    assert tree(checked.settings.preset_check) == files


def test_they_outlive_a_new_check_and_one_without_the_preset(
    client: TestClient, checked: Shoot
) -> None:
    client.put(path_of(client, "Warm"), json=LOOK)
    folder = checked.settings.preset_exports / "Warm"
    away = folder.rename(checked.settings.photos_root / "Warm")

    checked.check()
    assert set(presets(client)) == {None, "Green"}

    away.rename(folder)
    checked.check()
    assert presets(client)["Warm"]["look"] == LOOK


def test_nothing_changed_takes_the_adjustment_away(client: TestClient, checked: Shoot) -> None:
    path = path_of(client, "Warm")
    client.put(path, json=LOOK)

    assert client.put(path, json=ZERO).json() == ZERO

    assert presets(client)["Warm"]["look"] == ZERO
    assert stored(checked.settings) == {}


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({}, "shadows is missing"),
        ({**LOOK, "shadows": 101}, "shadows was given 101"),
        ({**LOOK, "highlights": -101}, "highlights was given -101"),
        ({**LOOK, "shadows": 2.5}, "shadows was given 2.5"),
        ({**LOOK, "shadows": True}, "shadows was given True"),
        ({**LOOK, "blacks": 1}, "'blacks' is no part"),
        # What the app sent before there was a curve.
        (SLIDERS, "darkest is missing"),
        # And before there were two points.
        ({**SLIDERS, **CURVE}, "black_point is missing"),
        ({**LOOK, "black_point": 101}, "black_point was given 101"),
        ({**LOOK, "white_point": -1}, "white_point was given -1"),
        ({**LOOK, "darkest": 256}, "darkest was given 256"),
        ({**LOOK, "lightest": 189}, "lightest is 189, under the 190"),
        ({**LOOK, "points": [[180, 74], [72, 190]]}, "point 2 has 72 in"),
        ({**LOOK, "points": [[72, 90], [180, 74]]}, "point 2 has 74 out"),
        ({**LOOK, "points": [[20 * n, 100] for n in range(1, 7)]}, "there are 6 points"),
    ],
)
def test_other_values_are_refused_and_change_nothing(
    client: TestClient, checked: Shoot, body: Json, words: str
) -> None:
    error = error_of(client.put(path_of(client, "Warm"), json=body), 422, "preset_look_invalid")
    assert words in error["message"]
    assert "Nothing was changed" in error["message"]
    assert stored(checked.settings) == {}


@pytest.mark.parametrize("body", [b"[1, 2, 3]", b"20", b"null", b"{"])
def test_a_body_that_is_no_object_is_an_invalid_request(client: TestClient, body: bytes) -> None:
    sent = client.put(
        path_of(client, "Warm"), content=body, headers={"Content-Type": "application/json"}
    )
    error_of(sent, 422, "invalid_request")


@pytest.mark.parametrize("part", [{**ZERO, **SLIDERS}, {**ZERO, **CURVE}, {**ZERO, **ENDS}])
def test_one_part_alone_is_a_look(client: TestClient, part: Json) -> None:
    assert client.put(path_of(client, "Warm"), json=part).json() == part
    assert presets(client)["Warm"]["look"] == part


def test_no_preset_takes_no_look(client: TestClient, checked: Shoot) -> None:
    error = error_of(client.put(path_of(client, None), json=LOOK), 422, "preset_takes_no_look")
    assert "no preset" in error["message"].lower()
    assert stored(checked.settings) == {}


def test_a_preset_that_is_not_in_the_check_is_unknown(client: TestClient) -> None:
    error = error_of(client.put(f"/api/presets/{'0' * 16}/look", json=LOOK), 404, "unknown_preset")
    assert "GET /api/presets" not in error["message"]
    assert error["hint"]


@pytest.mark.parametrize("odd", ["Warm", "A" * 16, "0" * 15, "0" * 17, "..%2f..%2fcheck", "%0a"])
def test_an_id_of_another_shape_reaches_nothing(client: TestClient, odd: str) -> None:
    answer = client.put(f"/api/presets/{odd}/look", json=LOOK)
    assert answer.status_code in (404, 405, 422)
    assert set(answer.json()) == {"error"}


def test_before_the_first_check_every_preset_is_unknown(settings: Settings) -> None:
    Catalogue.open(settings.catalogue_db).close()
    with logged_in(create_app(with_login(settings), static_dir=None)) as client:
        sent = client.put(f"/api/presets/{'0' * 16}/look", json=LOOK)
    error_of(sent, 404, "unknown_preset")


def test_a_damaged_record_is_said_and_saves_nothing(client: TestClient, checked: Shoot) -> None:
    path = path_of(client, "Warm")
    (checked.settings.preset_check / "check.json").write_text("{")
    error_of(client.put(path, json=LOOK), 503, "preset_check_unreadable")
    assert stored(checked.settings) == {}


def test_saving_needs_a_session(checked: Shoot, client: TestClient) -> None:
    path = path_of(client, "Warm")
    app = create_app(with_login(checked.settings), static_dir=None)
    with TestClient(app, base_url=BASE_URL) as stranger:
        error_of(stranger.put(path, json=LOOK), 401, "login_required")
    assert stored(checked.settings) == {}


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"}],
)
def test_another_site_cannot_save(
    client: TestClient, checked: Shoot, headers: dict[str, str]
) -> None:
    sent = client.put(path_of(client, "Warm"), json=LOOK, headers=headers)
    error_of(sent, 403, "cross_site_request")
    assert stored(checked.settings) == {}


def test_a_form_cannot_save(client: TestClient, checked: Shoot) -> None:
    sent = client.put(path_of(client, "Warm"), data={"shadows": "20"})
    error_of(sent, 415, "unsupported_media_type")
    assert stored(checked.settings) == {}


def test_without_a_catalogue_reading_works_saving_does_not_and_none_is_made(shoot: Shoot) -> None:
    with logged_in(create_app(with_login(shoot.settings), static_dir=None)) as client:
        assert presets(client)["Warm"]["look"] == ZERO
        error_of(client.put(path_of(client, "Warm"), json=LOOK), 503, "dataset_not_ready")
        # What no preset takes is refused first: that needs no dataset.
        bad = client.put(path_of(client, "Warm"), json={})
        error_of(bad, 422, "preset_look_invalid")
    assert not shoot.settings.catalogue_db.exists()


def test_a_busy_catalogue_is_a_503_and_no_answer_of_0(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = path_of(client, "Warm")

    def busy(self: Catalogue, *args: Any, **kwargs: Any) -> None:
        raise CatalogueBusyError(
            "Couldn't use the catalogue: it is locked.", hint="Wait, then try again."
        )

    monkeypatch.setattr(Catalogue, "preset_looks", busy)
    monkeypatch.setattr(Catalogue, "set_preset_look", busy)
    error_of(client.get("/api/presets"), 503, "catalogue_busy")
    error_of(client.put(path, json=LOOK), 503, "catalogue_busy")


def test_a_name_of_composed_characters_keeps_its_look(settings: Settings, tmp_path: Path) -> None:
    """A Mac writes é as two characters and another system as one. It is one name."""
    Catalogue.open(settings.catalogue_db).close()
    settings.preset_check.mkdir()
    with logged_in(create_app(with_login(settings), static_dir=None)) as client:
        for number, name in enumerate(["e\u0301te\u0301", "\u00e9t\u00e9"]):
            folder = Exports(tmp_path / name, name)
            bare = PresetCheck(folder.id, shown(name), (), reason="No photo.", hint="Export 2.")
            write_check(settings, Check(datetime.now(UTC), datetime.now(UTC), presets=(bare,)))
            if number == 0:
                saved = client.put(f"/api/presets/{folder.id}/look", json=LOOK)
                assert saved.status_code == 200
        assert presets(client)["\u00e9t\u00e9"]["look"] == LOOK


def test_it_is_in_the_openapi_document(settings: Settings) -> None:
    with TestClient(create_app(settings, static_dir=None), base_url=BASE_URL) as client:
        document = client.get("/api/openapi.json").json()
    assert set(document["paths"]["/api/presets/{preset_id}/look"]) == {"put"}
