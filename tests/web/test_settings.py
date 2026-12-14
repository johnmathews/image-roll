"""``GET /api/settings``: the server's settings, each with the setting that changes it.

Immich is a fake on this machine: a server that answers ``/api/server/ping`` the way
Immich does, or fails in one of the ways a real one can (docs/api.md §4.13).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll import __version__
from image_roll.config import Settings
from image_roll.web import account
from image_roll.web.app import create_app
from tests.ingest.support import closed_port_url
from tests.web.support import BASE_URL, TEST_USER, error_of, logged_in, with_login

API_KEY = "immich-api-key-of-the-settings-tests"


@dataclass
class FakeImmich:
    """What the fake answers, and every request it was sent."""

    url: str = ""
    mode: str = "pong"
    delay: float = 0.0
    requests: list[dict[str, str]] = field(default_factory=list)


@pytest.fixture
def immich() -> Iterator[FakeImmich]:
    state = FakeImmich()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            state.requests.append(
                {"path": self.path, **{name.lower(): value for name, value in self.headers.items()}}
            )
            if state.mode == "slow":
                time.sleep(state.delay)
            if state.mode == "redirect":
                self._answer(302, b"", {"Location": "/auth/login"})
            elif state.mode == "error":
                self._answer(500, b'{"message": "Internal server error"}')
            elif state.mode == "not-immich":
                self._answer(200, b"<!doctype html><title>Sign in</title>", {}, "text/html")
            elif self.path != "/api/server/ping":
                self._answer(404, b'{"message": "Not found"}')
            else:
                self._answer(200, json.dumps({"res": "pong"}).encode())

        def _answer(
            self,
            status: int,
            body: bytes,
            headers: dict[str, str] | None = None,
            kind: str = "application/json",
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    state.url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield state
    server.shutdown()
    server.server_close()


def facts(settings: Settings) -> dict[str, Any]:
    with logged_in(create_app(settings, static_dir=None)) as client:
        response = client.get("/api/settings")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_settings_list_each_fact_with_the_setting_that_changes_it(
    dataset: Settings, immich: FakeImmich
) -> None:
    settings = replace(dataset, immich_server=immich.url, immich_api_key=API_KEY)

    body = facts(settings)

    checked = body["immich_server"].pop("checked_at")
    assert body == {
        "version": __version__,
        "photos_root": {"value": str(settings.photos_root), "setting": "IMAGE_ROLL_PHOTOS_ROOT"},
        "immich_server": {
            "value": immich.url,
            "setting": "IMAGE_ROLL_IMMICH_SERVER",
            "answered": True,
        },
        "immich_api_key": {"set": True, "setting": "IMAGE_ROLL_IMMICH_API_KEY"},
        "login_user": {"value": TEST_USER, "setting": "IMAGE_ROLL_LOGIN_USER"},
        "session": {"idle_days": 7, "lifetime_days": 30, "setting": None},
        "retention": {"days": 14, "setting": None},
        "docs_server": {
            "set": False,
            "link_base": None,
            "settings": [
                "IMAGE_ROLL_DOCS_SERVER",
                "IMAGE_ROLL_DOCS_TOKEN",
                "IMAGE_ROLL_DOCS_LINK_BASE",
            ],
        },
    }
    assert isinstance(checked, str)


def test_immich_that_answers_pong_answered_when_it_was_asked(
    dataset: Settings, immich: FakeImmich
) -> None:
    from datetime import UTC, datetime

    before = datetime.now(UTC)
    fact = facts(replace(dataset, immich_server=immich.url))["immich_server"]
    after = datetime.now(UTC)

    assert fact["answered"] is True
    assert before <= datetime.fromisoformat(fact["checked_at"]) <= after
    assert [request["path"] for request in immich.requests] == ["/api/server/ping"]


def test_a_trailing_slash_on_the_server_is_one_address(
    dataset: Settings, immich: FakeImmich
) -> None:
    fact = facts(replace(dataset, immich_server=immich.url + "/"))["immich_server"]

    assert fact["answered"] is True
    assert [request["path"] for request in immich.requests] == ["/api/server/ping"]


@pytest.mark.parametrize("mode", ["redirect", "error", "not-immich"])
def test_an_answer_that_is_not_immichs_pong_did_not_answer(
    dataset: Settings, immich: FakeImmich, mode: str
) -> None:
    """A login page behind a proxy, an error, a redirect: none is Immich answering."""
    immich.mode = mode

    fact = facts(replace(dataset, immich_server=immich.url))["immich_server"]

    assert fact["answered"] is False
    assert fact["checked_at"] is not None
    # A redirect is not followed.
    assert len(immich.requests) == 1


def test_a_server_that_nothing_answers_did_not_answer(dataset: Settings) -> None:
    fact = facts(replace(dataset, immich_server="http://127.0.0.1:9"))["immich_server"]

    assert fact["answered"] is False


@pytest.mark.parametrize("server", ["photos.example.org", "ftp://photos.example.org", "http://"])
def test_an_address_that_is_not_http_did_not_answer(dataset: Settings, server: str) -> None:
    fact = facts(replace(dataset, immich_server=server))["immich_server"]

    assert fact == {
        "value": server,
        "setting": "IMAGE_ROLL_IMMICH_SERVER",
        "answered": False,
        "checked_at": fact["checked_at"],
    }


def test_a_slow_immich_does_not_hold_the_answer_long(
    dataset: Settings, immich: FakeImmich, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(account, "IMMICH_TIMEOUT", 0.3)
    immich.mode, immich.delay = "slow", 3.0

    started = time.monotonic()
    fact = facts(replace(dataset, immich_server=immich.url))["immich_server"]
    took = time.monotonic() - started

    assert fact["answered"] is False
    assert took < 2.0


def test_pin_the_wait_for_immich_is_two_seconds() -> None:
    """Pin: long enough for a server on the network, short enough for a page that waits."""
    assert account.IMMICH_TIMEOUT == 2.0


def test_the_check_sends_no_api_key(dataset: Settings, immich: FakeImmich) -> None:
    facts(replace(dataset, immich_server=immich.url, immich_api_key=API_KEY))

    (request,) = immich.requests
    assert API_KEY not in json.dumps(request)
    assert "x-api-key" not in request
    assert "authorization" not in request


def test_with_no_immich_server_set_nothing_is_asked(dataset: Settings) -> None:
    body = facts(dataset)

    assert body["immich_server"] == {
        "value": None,
        "setting": "IMAGE_ROLL_IMMICH_SERVER",
        "answered": None,
        "checked_at": None,
    }
    assert body["immich_api_key"] == {"set": False, "setting": "IMAGE_ROLL_IMMICH_API_KEY"}


def test_the_photos_folder_is_named_in_full(dataset: Settings) -> None:
    """The one path the API names in full: every other answer makes paths relative to it."""
    body = facts(dataset)

    assert body["photos_root"]["value"] == str(dataset.photos_root)
    assert body["photos_root"]["value"].startswith("/")


def test_a_server_with_no_login_lists_its_settings_and_no_user(demo: Settings) -> None:
    with TestClient(create_app(demo, static_dir=None), base_url=BASE_URL) as client:
        body = client.get("/api/settings").json()

    assert body["login_user"] == {"value": None, "setting": "IMAGE_ROLL_LOGIN_USER"}
    assert body["version"] == __version__


def test_the_settings_open_no_catalogue(tmp_path: Path) -> None:
    """They answer on a dataset that is not mounted, which is when they are most wanted."""
    settings = with_login(Settings(photos_root=tmp_path / "photos"))

    body = facts(settings)

    assert body["photos_root"]["value"] == str(tmp_path / "photos")
    assert not settings.catalogue_db.exists()
    assert not (tmp_path / "photos").exists()


def test_pin_the_settings_need_a_session(dataset: Settings) -> None:
    with TestClient(create_app(dataset, static_dir=None), base_url=BASE_URL) as stranger:
        error_of(stranger.get("/api/settings"), 401, "login_required")


def test_the_immich_address_is_shown_without_a_user_or_password_in_it(dataset: Settings) -> None:
    body = facts(replace(dataset, immich_server="https://someone:hunter2@photos.example.org:2283"))

    assert body["immich_server"]["value"] == "https://photos.example.org:2283"
    assert "hunter2" not in json.dumps(body)


def test_the_documentation_server_fact_names_the_link_and_never_the_address_or_token(
    dataset: Settings,
) -> None:
    token = "a-docs-token-that-must-not-show-0123456789"
    settings = replace(
        dataset,
        docs_server=closed_port_url(),
        docs_token=token,
        docs_link_base="https://docs.example.org/",
    )

    body = facts(settings)

    assert body["docs_server"]["set"] is True
    assert body["docs_server"]["link_base"] == "https://docs.example.org"
    text = json.dumps(body)
    assert token not in text
    assert settings.docs_server is not None
    assert settings.docs_server.split("//", 1)[1] not in text
