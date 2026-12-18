"""``GET`` and ``PUT /api/preferences``: the reviewer's preferences (ADR-0030, docs/api.md §4.18).

A preference belongs to the reviewer's account, so it is stored in the catalogue and every
browser reads the same value. The routes sit behind the login, take JSON only from the app's
own pages, and never create a catalogue.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.store import PREFERENCE_CHANGED, Catalogue, Event
from image_roll.config import Settings
from image_roll.web.app import create_app
from tests.web.support import BASE_URL, error_of, logged_in, with_login

PATH = "/api/preferences"


def put(client: TestClient, body: Any, **headers: str) -> Any:
    return client.put(PATH, json=body, headers=headers)


def changes(settings: Settings) -> list[Event]:
    """Every ``preference_changed`` event, oldest first."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return [event for event in catalogue.events() if event.action == PREFERENCE_CHANGED]


def stored(settings: Settings) -> dict[str, str]:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.preferences()


def test_a_new_catalogue_answers_every_preference_with_its_default(reader: TestClient) -> None:
    answer = reader.get(PATH)

    assert answer.status_code == 200
    assert answer.json() == {"depth_colours": "hues"}


def test_a_change_is_stored_answered_in_full_and_logged_as_web(
    client: TestClient, dataset: Settings
) -> None:
    changed = put(client, {"depth_colours": "ramp"})

    assert changed.status_code == 200
    assert changed.json() == {"depth_colours": "ramp"}
    assert client.get(PATH).json() == {"depth_colours": "ramp"}
    assert stored(dataset) == {"depth_colours": "ramp"}
    (event,) = changes(dataset)
    assert (event.actor, event.old, event.new) == ("web", "hues", "ramp")


def test_the_choice_follows_the_reviewer_to_another_browser(dataset: Settings) -> None:
    app = create_app(dataset, static_dir=None)
    with logged_in(app) as laptop:
        put(laptop, {"depth_colours": "ramp"})
    with logged_in(app) as phone:
        assert phone.get(PATH).json() == {"depth_colours": "ramp"}


def test_the_same_value_again_answers_200_and_logs_nothing(
    client: TestClient, dataset: Settings
) -> None:
    assert put(client, {"depth_colours": "hues"}).json() == {"depth_colours": "hues"}
    assert changes(dataset) == []


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({}, "none was given"),
        ({"depth_colour": "ramp"}, "'depth_colour' is not a preference"),
        ({"depth_colours": "rainbow"}, "depth_colours takes 'hues' or 'ramp'"),
        ({"depth_colours": None}, "was given None"),
        ({"depth_colours": ["ramp"]}, "was given ['ramp']"),
        ({"depth_colours": "ramp", "grid": "thirds"}, "'grid' is not a preference"),
    ],
)
def test_a_change_not_taken_is_a_422_that_names_the_preference_and_its_values(
    client: TestClient, dataset: Settings, body: Any, words: str
) -> None:
    refused = put(client, body)

    error = error_of(refused, 422, "preference_invalid")
    assert words in error["message"]
    assert "depth_colours ('hues' or 'ramp')" in error["message"] or "takes" in error["message"]
    assert "Nothing was changed" in error["message"]
    assert '{"depth_colours": "ramp"}' in error["hint"]
    assert stored(dataset) == {"depth_colours": "hues"}
    assert changes(dataset) == []


@pytest.mark.parametrize("body", [b'["depth_colours"]', b'"ramp"', b"3", b"null", b"{"])
def test_a_body_that_is_not_a_json_object_is_an_invalid_request(
    client: TestClient, dataset: Settings, body: bytes
) -> None:
    sent = client.put(PATH, content=body, headers={"Content-Type": "application/json"})

    error_of(sent, 422, "invalid_request")
    assert stored(dataset) == {"depth_colours": "hues"}


def test_both_routes_need_a_session(shared: Settings) -> None:
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as stranger:
        error_of(stranger.get(PATH), 401, "login_required")
        error_of(put(stranger, {"depth_colours": "ramp"}), 401, "login_required")
    assert stored(shared) == {"depth_colours": "hues"}


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"}],
)
def test_another_site_cannot_change_a_preference(
    client: TestClient, dataset: Settings, headers: dict[str, str]
) -> None:
    error_of(put(client, {"depth_colours": "ramp"}, **headers), 403, "cross_site_request")
    assert stored(dataset) == {"depth_colours": "hues"}


def test_a_form_cannot_change_a_preference(client: TestClient, dataset: Settings) -> None:
    refused = client.put(PATH, data={"depth_colours": "ramp"})

    error_of(refused, 415, "unsupported_media_type")
    assert stored(dataset) == {"depth_colours": "hues"}


def test_a_body_over_the_cap_is_refused_unread(client: TestClient, dataset: Settings) -> None:
    refused = client.put(
        PATH,
        content=b'{"depth_colours": "' + b"r" * (70 * 1024) + b'"}',
        headers={"Content-Type": "application/json"},
    )

    error_of(refused, 413, "body_too_large")
    assert stored(dataset) == {"depth_colours": "hues"}


def test_with_no_catalogue_both_answer_503_and_create_none(tmp_path: Path) -> None:
    settings = with_login(Settings(photos_root=tmp_path / "photos"))
    with logged_in(create_app(settings, static_dir=None)) as client:
        read = client.get(PATH)
        written = put(client, {"depth_colours": "ramp"})
        # A change the catalogue would not take is refused first: it needs no dataset.
        invalid = put(client, {"depth_colours": "rainbow"})

    error_of(read, 503, "dataset_not_ready")
    error_of(written, 503, "dataset_not_ready")
    error_of(invalid, 422, "preference_invalid")
    assert not settings.catalogue_db.exists()


def test_a_busy_catalogue_is_a_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def busy(self: Catalogue, *args: Any, **kwargs: Any) -> None:
        raise CatalogueBusyError(
            "Couldn't use the catalogue: another process kept it locked.",
            hint="Wait for the other command to finish, then try again.",
        )

    monkeypatch.setattr(Catalogue, "preferences", busy)
    monkeypatch.setattr(Catalogue, "set_preferences", busy)

    error_of(client.get(PATH), 503, "catalogue_busy")
    error_of(put(client, {"depth_colours": "ramp"}), 503, "catalogue_busy")


def test_both_routes_are_in_the_openapi_document(demo: Settings) -> None:
    with TestClient(create_app(demo, static_dir=None), base_url=BASE_URL) as client:
        document = client.get("/api/openapi.json").json()

    assert {"get", "put"} <= set(document["paths"][PATH])
