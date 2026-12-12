"""Every error has one shape, and an unexpected one leaks nothing."""

from __future__ import annotations

import json
import logging
import re

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.web.app import create_app
from image_roll.web.errors import http_error
from tests.web.support import BASE_URL, error_of, roll_of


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

    with TestClient(
        create_app(dataset), raise_server_exceptions=False, base_url=BASE_URL
    ) as client:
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
    assert logged[0].exc_info is not None
    assert "secret-internal-detail" in str(logged[0].exc_info[1])


def test_an_expected_failure_with_no_status_of_its_own_is_a_500_with_its_message_and_hint(
    dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Catalogue) -> list[object]:
        raise ImageRollError(
            "Couldn't read the roll list: the disk went away.", hint="Mount the disk again."
        )

    monkeypatch.setattr(Catalogue, "list_rolls", refuse)

    with TestClient(create_app(dataset), base_url=BASE_URL) as client:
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

    with TestClient(create_app(dataset), base_url=BASE_URL) as client:
        error = error_of(client.get("/api/rolls"), 503, "catalogue_busy")

    assert "try again" in error["hint"]


def test_a_catalogue_that_is_no_database_is_an_error_that_names_the_file(
    dataset: Settings,
) -> None:
    dataset.catalogue_db.write_bytes(b"not a database at all" * 400)

    with TestClient(create_app(dataset), base_url=BASE_URL) as client:
        error = error_of(client.get("/api/rolls"), 500, "operation_failed")

    assert str(dataset.catalogue_db) in error["message"]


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


def test_the_api_documents_itself_under_api(reader: TestClient) -> None:
    schema = reader.get("/api/openapi.json")

    assert schema.status_code == 200
    paths = set(schema.json()["paths"])
    assert {
        "/api/health",
        "/api/rolls",
        "/api/rolls/{name}",
        "/api/rolls/{name}/decisions",
        "/api/rolls/{name}/undo",
        "/api/rolls/{name}/approve",
        "/api/shots/{shot_id}",
        "/api/shots/{shot_id}/preview",
        "/api/shots/{shot_id}/decision",
        "/api/tuning",
        "/api/tuning/preview",
    } == paths
    assert reader.get("/api/docs").status_code == 200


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
