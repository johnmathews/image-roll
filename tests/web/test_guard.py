"""Who may call the app: the host allow-list, writes from another site, and JSON-only writes.

These checks come before the login. They are what keeps a web page on another site,
open in a browser that is logged in, from reading the roll or approving it.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from image_roll.catalogue.models import RollState
from image_roll.config import ENV_ALLOWED_HOSTS, Settings
from image_roll.web.app import create_app
from image_roll.web.guard import host_name, same_origin
from tests.web.support import BASE_URL, decisions, error_of, logged_in, roll_of, stills

EVIL = {"Origin": "https://evil.example", "Referer": "https://evil.example/page"}


def unchanged(settings: Settings) -> bool:
    """The roll is still in review, nothing reached the outbox and no decision was made."""
    roll = roll_of(settings)
    return (
        roll.state is RollState.ANALYSED
        and not (settings.outbox / roll.name).exists()
        and {decision.value for decision in decisions(settings).values()} == {"undecided"}
    )


@pytest.fixture
def site(shared: Settings, tmp_path: Path) -> Iterator[TestClient]:
    """The app with a built front end, for the checks that cover pages too."""
    built = tmp_path / "dist"
    built.mkdir()
    (built / "index.html").write_text("<!doctype html><title>image-roll</title>")
    with logged_in(create_app(shared, static_dir=built)) as client:
        yield client


# --- the host allow-list ------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/api/rolls", "/api/health", "/api/shots/1/preview", "/", "/x"])
def test_a_request_for_a_host_the_server_does_not_serve_is_refused_everywhere(
    site: TestClient, path: str
) -> None:
    """DNS rebinding: a page points its own name at this server and reads the API through it."""
    response = site.get(path, headers={"Host": "attacker-rebind.example:8420"})

    error = error_of(response, 400, "host_not_allowed")
    assert "attacker-rebind.example:8420" in error["message"]
    assert ENV_ALLOWED_HOSTS in error["hint"]
    assert "localhost" in error["hint"]
    assert "127.0.0.1" in error["hint"]
    assert response.headers["content-type"] == "application/json"


def test_a_write_for_a_host_the_server_does_not_serve_changes_nothing(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)

    response = client.post(
        f"/api/rolls/{roll.name}/approve", json={}, headers={"Host": "evil.example"}
    )

    error_of(response, 400, "host_not_allowed")
    assert unchanged(dataset)


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1:8420",
        "127.0.0.1",
        "localhost:5173",
        "LOCALHOST:8420",
        "localhost.:8420",
        "[::1]:8420",
        "[::1]",
    ],
)
def test_this_machines_own_names_are_served_by_default_on_any_port(
    site: TestClient, host: str
) -> None:
    for path in ("/api/health", "/api/rolls", "/"):
        assert site.get(path, headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["", "127.0.0.1.evil.example", "evil.example:8420@127.0.0.1"])
def test_a_missing_or_lookalike_host_is_refused(site: TestClient, host: str) -> None:
    error = error_of(site.get("/api/health", headers={"Host": host}), 400, "host_not_allowed")

    assert ENV_ALLOWED_HOSTS in error["hint"]


def test_a_very_long_host_is_cut_short_in_the_message(site: TestClient) -> None:
    error = error_of(
        site.get("/api/health", headers={"Host": "a" * 5000 + ".example"}), 400, "host_not_allowed"
    )

    assert len(error["message"]) < 300


def test_the_setting_names_the_hosts_the_server_answers_to(shared: Settings) -> None:
    """Behind a proxy or Tailscale the app is opened under another name, which must be listed."""
    settings = replace(shared, allowed_hosts=("Photos.Example.com", "[fd7a::1]"))
    with TestClient(create_app(settings, static_dir=None), base_url=BASE_URL) as client:
        served = [
            client.get("/api/health", headers={"Host": host}).status_code
            for host in ("photos.example.com", "photos.example.com:443", "[fd7a::1]:8420")
        ]
        refused = client.get("/api/health")  # 127.0.0.1 is no longer in the list

    assert served == [200, 200, 200]
    error = error_of(refused, 400, "host_not_allowed")
    assert "photos.example.com" in error["hint"]


def test_a_star_turns_the_host_check_off(shared: Settings) -> None:
    settings = replace(shared, allowed_hosts=("*",))
    with TestClient(create_app(settings, static_dir=None), base_url=BASE_URL) as client:
        response = client.get("/api/health", headers={"Host": "anything.example"})

    assert response.status_code == 200


def test_host_name_reads_every_shape_a_host_header_takes() -> None:
    assert host_name("Example.COM:8420") == "example.com"
    assert host_name("example.com.") == "example.com"
    assert host_name("[::1]:8420") == "::1"
    assert host_name("::1") == "::1"
    assert host_name(" 10.0.0.5 ") == "10.0.0.5"
    assert host_name("") == ""


# --- writes from another site -------------------------------------------------------------


def test_a_form_on_another_site_cannot_approve_a_roll(
    client: TestClient, dataset: Settings
) -> None:
    """The reviewer's case: what ``<form method=post>`` on any web page sends."""
    roll = roll_of(dataset)

    response = client.post(
        f"/api/rolls/{roll.name}/approve",
        headers={**EVIL, "Content-Type": "application/x-www-form-urlencoded"},
        content=b"",
    )

    error = error_of(response, 403, "cross_site_request")
    assert "evil.example" in error["message"]
    assert "access-control-allow-origin" not in response.headers
    assert unchanged(dataset)


@pytest.mark.parametrize(
    "headers",
    [
        EVIL,
        {"Origin": "null"},
        {"Origin": "http://127.0.0.1:9999"},  # this machine, another port: another origin
        {"Origin": "http://127.0.0.1.evil.example:8420"},
        {"Origin": "not a url"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Sec-Fetch-Site": "cross-site", "Origin": "http://127.0.0.1:8420"},
    ],
    ids=lambda headers: " ".join(headers.values()),
)
def test_no_write_from_another_site_changes_anything(
    client: TestClient, dataset: Settings, headers: dict[str, str]
) -> None:
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    writes = [
        client.post(f"/api/rolls/{roll.name}/approve", json={"keep_all": True}, headers=headers),
        client.post(f"/api/rolls/{roll.name}/undo", json={}, headers=headers),
        client.post(f"/api/rolls/{roll.name}/redo", json={}, headers=headers),
        client.post(
            f"/api/rolls/{roll.name}/viewed",
            json={"shot_ids": [shot], "viewed": True},
            headers=headers,
        ),
        client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"}, headers=headers),
        client.put(
            f"/api/rolls/{roll.name}/decisions",
            json={"decision": "keep", "shot_ids": [shot]},
            headers=headers,
        ),
        client.put("/api/tuning", json={"tuning": {"blur_floor": 0.9}}, headers=headers),
        client.post("/api/tuning/preview", json={"tuning": {}, "roll": roll.name}, headers=headers),
        client.post("/api/no-such-endpoint", json={}, headers=headers),
        client.delete(f"/api/rolls/{roll.name}", headers=headers),
    ]

    for response in writes:
        error_of(response, 403, "cross_site_request")
    assert unchanged(dataset)
    assert client.get("/api/tuning").json()["tuning"]["blur_floor"] != 0.9


@pytest.mark.parametrize(
    ("host", "headers"),
    [
        # The built app served by image-roll itself, as the end-to-end tests open it. The dev
        # proxy in frontend/vite.config.ts sends the same: it sets both headers to the API's own.
        ("127.0.0.1:8420", {"Origin": "http://127.0.0.1:8420", "Sec-Fetch-Site": "same-origin"}),
        ("127.0.0.1:53127", {"Origin": "http://127.0.0.1:53127", "Sec-Fetch-Site": "same-origin"}),
        # Through a dev proxy that passes the browser's Host and Origin on unchanged.
        ("localhost:5173", {"Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-origin"}),
        # A browser too old to send Sec-Fetch-Site, and one that leaves Origin out.
        ("localhost:8420", {"Origin": "http://LOCALHOST:8420"}),
        ("127.0.0.1:8420", {"Sec-Fetch-Site": "same-origin"}),
        ("[::1]:8420", {"Origin": "http://[::1]:8420"}),
        # curl and scripts send neither header.
        ("127.0.0.1:8420", {}),
        # A person typing an address: not a write in practice, and not another site.
        ("127.0.0.1:8420", {"Sec-Fetch-Site": "none"}),
    ],
    ids=lambda value: value if isinstance(value, str) else " ".join(value.values()) or "none",
)
def test_the_apps_own_pages_and_plain_clients_can_write(
    client: TestClient, dataset: Settings, host: str, headers: dict[str, str]
) -> None:
    (shot,) = stills(dataset, 1)

    response = client.put(
        f"/api/shots/{shot}/decision",
        json={"decision": "keep"},
        headers={"Host": host, **headers},
    )

    assert response.status_code == 200, response.text
    assert decisions(dataset)[shot].value == "keep"


def test_behind_a_proxy_that_ends_tls_the_apps_own_origin_still_matches(shared: Settings) -> None:
    """The browser says https and no port. The app sees http and the name the proxy passed on."""
    settings = replace(shared, allowed_hosts=("photos.example.com",))
    roll = roll_of(shared)
    # The session cookie of such a server is marked Secure, so the client speaks https.
    with logged_in(
        create_app(settings, static_dir=None), base_url="https://photos.example.com"
    ) as client:
        own = client.post(
            "/api/tuning/preview",
            json={"tuning": {}, "roll": roll.name},
            headers={"Host": "photos.example.com", "Origin": "https://photos.example.com"},
        )
        other = client.post(
            "/api/tuning/preview",
            json={"tuning": {}, "roll": roll.name},
            headers={"Host": "photos.example.com", "Origin": "https://photos.example.com:8443"},
        )

    assert own.status_code == 200
    error_of(other, 403, "cross_site_request")


def test_another_site_may_cause_a_read_and_gets_no_cors_header_to_see_it(
    reader: TestClient,
) -> None:
    """A read changes nothing, and without a CORS header the other site's script cannot see it."""
    response = reader.get("/api/rolls", headers={**EVIL, "Sec-Fetch-Site": "cross-site"})

    assert response.status_code == 200
    assert not [name for name in response.headers if name.lower().startswith("access-control-")]


def test_same_origin_compares_host_and_port_and_not_the_scheme() -> None:
    assert same_origin("http://localhost:8420", "localhost:8420")
    assert same_origin("https://photos.example.com", "photos.example.com")
    assert same_origin("https://photos.example.com", "photos.example.com:443")
    assert same_origin("http://photos.example.com:80", "photos.example.com")
    assert not same_origin("https://photos.example.com", "photos.example.com:80")
    assert not same_origin("http://localhost:8420", "localhost:8421")
    assert not same_origin("http://localhost:8420", "127.0.0.1:8420")
    assert not same_origin("http://localhost:port", "localhost")
    assert not same_origin("null", "localhost")
    assert not same_origin("file://", "localhost")
    assert not same_origin("http://localhost", "")


# --- JSON-only writes ---------------------------------------------------------------------


def write_routes(client: TestClient) -> list[tuple[str, str]]:
    """Every method and path of the API that is not a read, from the app's own route table."""
    found: list[tuple[str, str]] = []
    for route in client.app.routes:  # type: ignore[attr-defined]
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            path = route.path.replace("{name}", "anything").replace("{shot_id}", "1")
            path = path.replace("{preset_id}", "0123456789abcdef")
            found += [
                (method, path) for method in sorted(set(route.methods or ()) - {"GET", "HEAD"})
            ]
    return found


def test_the_api_has_the_writes_this_file_expects(reader: TestClient) -> None:
    """The nine writes of the review, logging in and out, changing the password, setting a
    preference, saving a preset's look, asking for a RAW file, having the server set a photo's
    exposure, another try for the finished photos, and a question to the docs.

    The question changes nothing here, and costs the documentation server tokens, so it
    is a POST that only JSON reaches, like a write.
    """
    assert sorted(write_routes(reader)) == [
        ("DELETE", "/api/session"),
        ("POST", "/api/account/password"),
        ("POST", "/api/rolls/anything/approve"),
        ("POST", "/api/rolls/anything/finished-photos/retry"),
        ("POST", "/api/rolls/anything/redo"),
        ("POST", "/api/rolls/anything/undo"),
        ("POST", "/api/rolls/anything/viewed"),
        ("POST", "/api/search/ask"),
        ("POST", "/api/session"),
        ("POST", "/api/shots/1/edit/auto-exposure"),
        ("POST", "/api/shots/1/edit/turn"),
        ("POST", "/api/shots/1/raw"),
        ("POST", "/api/tuning/preview"),
        ("PUT", "/api/preferences"),
        ("PUT", "/api/presets/0123456789abcdef/look"),
        ("PUT", "/api/rolls/anything/decisions"),
        ("PUT", "/api/shots/1/decision"),
        ("PUT", "/api/shots/1/edit"),
        ("PUT", "/api/tuning"),
    ]


@pytest.mark.parametrize(
    "content_type",
    ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None],
)
def test_every_write_takes_json_only(reader: TestClient, content_type: str | None) -> None:
    """A page on another site can send these three types without the browser asking first."""
    headers = {} if content_type is None else {"Content-Type": content_type}

    # A DELETE takes no body, and no page on another site can send one without a preflight.
    writes = [(method, path) for method, path in write_routes(reader) if method != "DELETE"]
    assert len(writes) == 18
    for method, path in writes:
        response = reader.request(method, path, headers=headers, content=b'{"keep_all": true}')

        error = error_of(response, 415, "unsupported_media_type")
        assert f"{method} {path}" in error["message"]
        assert (content_type or "missing") in error["message"]
        assert "application/json" in error["hint"]


def test_a_text_plain_approve_with_a_json_body_changes_nothing(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)

    response = client.post(
        f"/api/rolls/{roll.name}/approve",
        headers={"Content-Type": "text/plain"},
        content=b'{"keep_all": true}',
    )

    error_of(response, 415, "unsupported_media_type")
    assert unchanged(dataset)


def test_json_with_a_charset_is_json(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)

    response = client.put(
        f"/api/shots/{shot}/decision",
        headers={"Content-Type": "Application/JSON; charset=utf-8"},
        content=b'{"decision": "keep"}',
    )

    assert response.status_code == 200


@pytest.mark.parametrize("action", ["approve", "undo"])
def test_approve_and_undo_take_an_empty_object_and_refuse_no_body(
    client: TestClient, dataset: Settings, action: str
) -> None:
    roll = roll_of(dataset)
    path = f"/api/rolls/{roll.name}/{action}"

    missing = client.post(path, headers={"Content-Type": "application/json"})
    not_an_object = client.post(path, json=[])

    for response in (missing, not_an_object):
        error = error_of(response, 422, "invalid_request")
        assert "body" in error["message"]
    assert unchanged(dataset)
    # An empty object is a body the server reads: approve keeps the one shot marked keep,
    # and undo then finds the roll past review.
    (shot,) = stills(dataset, 1)
    assert client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"}).status_code == 200
    if action == "undo":
        assert client.post(path, json={}).status_code == 200
        assert client.post(path, json={}).status_code == 409
    else:
        assert client.post(path, json={}).status_code == 200


@pytest.mark.parametrize("step", ["undo", "redo"])
def test_undo_and_redo_refuse_a_key_they_do_not_know(
    client: TestClient, dataset: Settings, step: str
) -> None:
    roll = roll_of(dataset)

    error = error_of(
        client.post(f"/api/rolls/{roll.name}/{step}", json={"all": True}), 422, "invalid_request"
    )

    assert "all" in error["message"]


def test_a_method_a_path_does_not_take_is_still_a_405_whatever_its_content_type(
    reader: TestClient,
) -> None:
    error_of(reader.post("/api/rolls", content=b"x=1"), 405, "method_not_allowed")
    error_of(
        reader.put("/api/health", headers={"Content-Type": "text/plain"}), 405, "method_not_allowed"
    )


# --- the container's health check ---------------------------------------------------------


def test_the_health_check_the_image_runs_is_served(reader: TestClient) -> None:
    """``Dockerfile``: ``urllib.request.urlopen('http://127.0.0.1:8420/api/health')``."""
    response = reader.get(
        "http://127.0.0.1:8420/api/health",
        headers={"Accept-Encoding": "identity", "User-Agent": "Python-urllib/3.13"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize(
    ("path", "headers", "status"),
    [
        ("/", {}, 200),
        ("/rolls/some-roll", {}, 200),
        ("/api/health", {}, 200),
        ("/api/rolls/no-such-roll", {}, 404),
        ("/api/health", {"Host": "evil.example"}, 400),
    ],
)
def test_no_response_may_be_shown_in_a_frame_on_another_site(
    site: TestClient, path: str, headers: dict[str, str], status: int
) -> None:
    """A page that frames the app could have its visitor click Approve without seeing it."""
    response = site.get(path, headers=headers)

    assert response.status_code == status
    assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert response.headers["x-frame-options"] == "DENY"
