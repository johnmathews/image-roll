"""Every error has one shape, and an unexpected one leaks nothing."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.web.app import create_app
from image_roll.web.errors import http_error
from tests.web.support import BASE_URL, TEST_PASSWORD, TEST_USER, error_of, logged_in, roll_of


def test_an_unknown_api_path_is_a_json_404(reader: TestClient) -> None:
    for path in ("/api/nothing-here", "/api", "/api/", "/api/rolls/a/b/c"):
        error = error_of(reader.get(path), 404, "not_found")
        assert path.rstrip("/") in error["message"]
        assert "docs/api.md" in error["hint"]


def test_a_method_a_path_does_not_take_is_a_json_405(reader: TestClient, shared: Settings) -> None:
    roll = roll_of(shared)

    for response in (
        reader.post("/api/rolls"),
        reader.delete(f"/api/rolls/{roll.name}"),
        reader.get(f"/api/rolls/{roll.name}/undo"),
        reader.get(f"/api/rolls/{roll.name}/approve"),
        reader.post("/api/shots/1/decision", json={"decision": "keep"}),
    ):
        error = error_of(response, 405, "method_not_allowed")
        assert response.request.method in error["message"]
    assert roll_of(shared).state.value == "analysed"


def test_an_unexpected_failure_is_a_500_with_a_reference_and_no_internals(
    dataset: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(self: Catalogue) -> list[object]:
        raise RuntimeError("secret-internal-detail at /srv/private/path line 42")

    monkeypatch.setattr(Catalogue, "list_rolls", explode)
    caplog.set_level(logging.ERROR, logger="image_roll.web")

    with logged_in(create_app(dataset), raise_server_exceptions=False) as client:
        response = client.get("/api/rolls")

    error = error_of(response, 500, "internal_error")
    assert "secret-internal-detail" not in response.text
    assert "/srv/private" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text
    assert "GET /api/rolls" in error["message"]
    found = re.search(r"reference ([0-9a-f]{8})", error["message"])
    assert found is not None
    reference = found.group(1)
    assert reference in error["hint"]
    # The server's own log has the detail under the same reference.
    logged = [record for record in caplog.records if reference in record.getMessage()]
    assert len(logged) == 1
    exc_info = logged[0].exc_info
    assert exc_info
    assert "secret-internal-detail" in str(exc_info[1])


def test_an_expected_failure_with_no_status_of_its_own_is_a_500_with_its_message_and_hint(
    dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Catalogue) -> list[object]:
        raise ImageRollError(
            "Couldn't read the roll list: the disk went away.", hint="Mount the disk again."
        )

    monkeypatch.setattr(Catalogue, "list_rolls", refuse)

    with logged_in(create_app(dataset)) as client:
        error = error_of(client.get("/api/rolls"), 500, "operation_failed")

    assert error == {
        "code": "operation_failed",
        "message": "Couldn't read the roll list: the disk went away.",
        "hint": "Mount the disk again.",
    }


def test_a_busy_catalogue_is_a_503_that_says_to_try_again(
    dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(self: Catalogue) -> list[object]:
        raise CatalogueBusyError(
            "Couldn't write to the catalogue: another process holds its lock.",
            hint="Wait for the other command to finish, then try again.",
        )

    monkeypatch.setattr(Catalogue, "list_rolls", busy)

    with logged_in(create_app(dataset)) as client:
        error = error_of(client.get("/api/rolls"), 503, "catalogue_busy")

    assert "try again" in error["hint"]


def test_a_catalogue_that_is_no_database_is_an_error_that_names_the_file(
    dataset: Settings,
) -> None:
    app = create_app(dataset)
    with logged_in(app) as client:
        dataset.catalogue_db.write_bytes(b"not a database at all" * 400)
        session = error_of(client.get("/api/rolls"), 500, "operation_failed")
        login = error_of(
            client.post("/api/session", json={"username": TEST_USER, "password": TEST_PASSWORD}),
            500,
            "operation_failed",
        )

    # The login reads its password from the catalogue (ADR-0016), so the session and the
    # login both meet the broken file first, and neither falls back to the settings file.
    # The file is named by its place in the dataset, never by the server's full path.
    for error in (session, login):
        assert "10_cull/catalogue.db" in error["message"]
        assert str(dataset.photos_root) not in json.dumps(error)


def test_a_validation_error_names_where_the_field_is(reader: TestClient) -> None:
    query = error_of(reader.get("/api/shots/1/preview?size=huge"), 422, "invalid_request")
    path = error_of(reader.get("/api/shots/one"), 422, "invalid_request")
    body = error_of(reader.put("/api/shots/1/decision", json={}), 422, "invalid_request")

    assert "query parameter 'size'" in query["message"]
    assert "'huge'" in query["message"]
    assert "path parameter 'shot_id'" in path["message"]
    assert "body field 'decision'" in body["message"]
    for error in (query, path, body):
        assert "send" in error["hint"]


def test_a_long_value_is_cut_short_in_the_message(reader: TestClient) -> None:
    error = error_of(
        reader.put("/api/shots/1/decision", json={"decision": "x" * 5000}), 422, "invalid_request"
    )

    assert len(error["message"]) < 600


def test_with_debug_on_the_api_documents_itself_under_api(shared: Settings) -> None:
    with logged_in(create_app(replace(shared, debug=True), static_dir=None)) as client:
        schema = client.get("/api/openapi.json")
        docs = client.get("/api/docs")

    assert schema.status_code == 200
    paths = set(schema.json()["paths"])
    assert {
        "/api/health",
        "/api/session",
        "/api/rolls",
        "/api/rolls/{name}",
        "/api/rolls/{name}/decisions",
        "/api/rolls/{name}/undo",
        "/api/rolls/{name}/viewed",
        "/api/rolls/{name}/redo",
        "/api/rolls/{name}/approve",
        "/api/shots/{shot_id}",
        "/api/shots/{shot_id}/preview",
        "/api/shots/{shot_id}/overlay",
        "/api/shots/{shot_id}/decision",
        "/api/shots/{shot_id}/edit",
        "/api/shots/{shot_id}/edit/turn",
        "/api/shots/{shot_id}/edit/auto-exposure",
        "/api/shots/{shot_id}/auto-exposure",
        "/api/rolls/{name}/edited-pictures",
        "/api/rolls/{name}/finished-photos/retry",
        "/api/rolls/{name}/ready-to-edit",
        "/api/shots/{shot_id}/raw",
        "/api/shots/{shot_id}/raw/picture",
        "/api/shots/{shot_id}/raw/luts/{key}",
        "/api/tuning",
        "/api/tuning/preview",
        "/api/progress",
        "/api/account",
        "/api/account/password",
        "/api/settings",
        "/api/preferences",
        "/api/presets",
        "/api/presets/pictures/{key}/{kind}",
        "/api/presets/{preset_id}/look",
        "/api/search/shots",
        "/api/search/docs",
        "/api/search/ask",
    } == paths
    assert docs.status_code == 200


def test_without_debug_the_api_serves_no_docs_page_and_no_schema(reader: TestClient) -> None:
    """The docs page loads a script from a CDN, which would run here with the session."""
    for path in ("/api/docs", "/api/openapi.json", "/api/redoc", "/api/docs/oauth2-redirect"):
        error_of(reader.get(path), 404, "not_found")


def test_a_server_with_no_login_serves_the_schema_and_still_no_docs_page(demo: Settings) -> None:
    """The front end's end-to-end tests read the schema from a server on this machine."""
    with TestClient(create_app(demo, static_dir=None), base_url=BASE_URL) as client:
        schema = client.get("/api/openapi.json")
        docs = client.get("/api/docs")

    assert schema.status_code == 200
    assert "/api/rolls" in schema.json()["paths"]
    error_of(docs, 404, "not_found")


def test_no_hint_sends_a_person_to_a_docs_page_that_is_off(reader: TestClient) -> None:
    unknown = error_of(reader.get("/api/nothing-here"), 404, "not_found")
    method = error_of(reader.post("/api/rolls"), 405, "method_not_allowed")

    assert "/api/docs" not in unknown["hint"]
    assert "/api/docs" not in method["hint"]


def test_no_cors_header_is_sent(reader: TestClient) -> None:
    response = reader.get("/api/health", headers={"Origin": "http://elsewhere.example"})
    preflight = reader.options(
        "/api/rolls",
        headers={"Origin": "http://elsewhere.example", "Access-Control-Request-Method": "GET"},
    )

    assert not [name for name in response.headers if name.lower().startswith("access-control")]
    assert not [name for name in preflight.headers if name.lower().startswith("access-control")]


def test_any_other_http_status_from_the_router_keeps_the_shape() -> None:
    response = http_error(400, "GET", "/api/rolls")

    assert response.status_code == 400
    assert json.loads(bytes(response.body)) == {
        "error": {
            "code": "http_400",
            "message": "The server answered GET /api/rolls with HTTP status 400 and gave no "
            "reason.",
            "hint": None,
        }
    }
