"""The body cap, the headers on every response and paths relative to the photos root."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from image_roll.config import Settings
from image_roll.web.app import create_app
from image_roll.web.limits import MAX_BODY_BYTES, BodyLimit
from image_roll.web.paths import RelativePaths
from tests.web.support import BASE_URL, decisions, error_of, logged_in, roll_of, stills

# --- the body cap ---------------------------------------------------------------------------


def padded(size: int) -> bytes:
    """A JSON object of exactly ``size`` bytes."""
    body = json.dumps({"decision": "keep", "pad": ""}).encode()
    return body.replace(b'""', b'"' + b"x" * (size - len(body)) + b'"')


def test_a_body_larger_than_the_cap_is_refused_and_changes_nothing(
    client: TestClient, dataset: Settings
) -> None:
    shot = stills(dataset, 1)[0]

    response = client.put(
        f"/api/shots/{shot}/decision",
        content=padded(MAX_BODY_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )

    error = error_of(response, 413, "body_too_large")
    assert "64 KiB" in error["message"]
    assert f"PUT /api/shots/{shot}/decision" in error["message"]
    assert decisions(dataset)[shot].value == "undecided"


def test_a_body_at_the_cap_reaches_the_endpoint(client: TestClient, dataset: Settings) -> None:
    shot = stills(dataset, 1)[0]

    response = client.put(
        f"/api/shots/{shot}/decision",
        content=padded(MAX_BODY_BYTES),
        headers={"Content-Type": "application/json"},
    )

    # The endpoint read it and refused the key it does not know.
    error = error_of(response, 422, "invalid_request")
    assert "pad" in error["message"]


def test_a_body_sent_in_pieces_with_no_length_is_cut_off_at_the_cap(
    client: TestClient, dataset: Settings
) -> None:
    shot = stills(dataset, 1)[0]
    sent: list[int] = []

    def pieces() -> Iterator[bytes]:
        yield b'{"decision": "keep", "pad": "'
        for _ in range(64):
            sent.append(8192)
            yield b"x" * 8192
        yield b'"}'

    response = client.put(
        f"/api/shots/{shot}/decision",
        content=pieces(),
        headers={"Content-Type": "application/json"},
    )

    assert "content-length" not in response.request.headers
    error_of(response, 413, "body_too_large")
    assert decisions(dataset)[shot].value == "undecided"


def test_the_login_route_reads_no_large_body_from_a_stranger(shared: Settings) -> None:
    """The one route that reads a body without a session."""
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as stranger:
        response = stranger.post(
            "/api/session",
            content=padded(16 * 1024 * 1024),
            headers={"Content-Type": "application/json"},
        )

    error_of(response, 413, "body_too_large")
    assert response.headers["x-content-type-options"] == "nosniff"


def run_capped(app: Any, chunks: list[bytes], limit: int = 10) -> list[Message]:
    """Send a body in pieces, with no length given, to ``app`` behind a cap of ``limit`` bytes."""
    sent: list[Message] = []
    waiting = [
        {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
        for index, chunk in enumerate(chunks)
    ]

    async def receive() -> Message:
        return waiting.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    scope = {"type": "http", "method": "PUT", "path": "/api/x", "headers": []}
    asyncio.run(BodyLimit(app, max_bytes=limit)(scope, receive, send))
    return sent


def test_past_the_cap_the_app_is_told_the_caller_has_gone_and_its_answer_is_dropped() -> None:
    seen: list[str] = []

    async def reads_it_all(scope: Scope, receive: Receive, send: Send) -> None:
        for _ in range(4):
            seen.append((await receive())["type"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"read it all"})
        raise RuntimeError("the caller went away")

    sent = run_capped(reads_it_all, [b"12345678", b"9012", b"never read"])

    # One piece under the cap, then the piece that passed it, then nothing more is read.
    assert seen == ["http.request", "http.disconnect", "http.disconnect", "http.disconnect"]
    assert [message["type"] for message in sent] == ["http.response.start", "http.response.body"]
    assert sent[0]["status"] == 413
    assert b"body_too_large" in sent[1]["body"]


def test_a_failure_of_the_app_under_the_cap_is_not_hidden() -> None:
    async def fails(scope: Scope, receive: Receive, send: Send) -> None:
        await receive()
        raise RuntimeError("the app's own failure")

    with pytest.raises(RuntimeError, match="own failure"):
        run_capped(fails, [b"small"])


def test_an_answer_already_started_is_not_followed_by_a_second_one() -> None:
    async def answers_first(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await receive()
        await send({"type": "http.response.body", "body": b"late"})

    sent = run_capped(answers_first, [b"far more than ten bytes"])

    assert [message.get("status") for message in sent] == [200]


def test_the_cap_leaves_what_is_no_http_request_alone() -> None:
    reached: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        reached.append(scope["type"])

    async def unused(*_: Any) -> Any: ...

    asyncio.run(BodyLimit(inner)({"type": "lifespan"}, unused, unused))

    assert reached == ["lifespan"]


# --- headers ----------------------------------------------------------------------------------


@pytest.fixture
def site(shared: Settings, tmp_path: Path) -> Iterator[TestClient]:
    built = tmp_path / "dist"
    built.mkdir()
    (built / "index.html").write_text("<!doctype html><title>image-roll</title>")
    (built / "app.js").write_text("console.log('image-roll')")
    with TestClient(create_app(shared, static_dir=built), base_url=BASE_URL) as client:
        yield client


@pytest.mark.parametrize(
    ("method", "path", "headers", "status"),
    [
        ("GET", "/", {}, 200),
        ("GET", "/app.js", {}, 200),
        ("GET", "/api/health", {}, 200),
        ("GET", "/api/rolls", {}, 401),
        ("GET", "/api/health", {"Host": "evil.example"}, 400),
        ("POST", "/api/session", {"Origin": "https://evil.example"}, 403),
        ("POST", "/api/session", {"Content-Length": "99999999"}, 413),
        ("GET", "/missing.png", {}, 404),
    ],
)
def test_every_response_carries_the_security_headers(
    site: TestClient, method: str, path: str, headers: dict[str, str], status: int
) -> None:
    response = site.request(method, path, headers=headers)

    assert response.status_code == status
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert response.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert response.headers["x-frame-options"] == "DENY"


# --- paths relative to the photos root --------------------------------------------------------


def test_no_response_of_a_review_names_the_servers_folders(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    shot = stills(dataset, 1)[0]
    video = next(
        s
        for s in client.get(f"/api/rolls/{roll.name}").json()["not_scored"]
        if s["thumb_url"] is None
    )
    assert client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"}).status_code == 200
    responses = [
        client.get("/api/rolls"),
        client.get(f"/api/rolls/{roll.name}"),
        client.get(f"/api/shots/{shot}"),
        client.get(f"/api/shots/{video['id']}/preview"),
        client.get("/api/rolls/no-such-roll"),
        client.get("/api/shots/99999"),
        client.get("/api/tuning"),
        client.post(f"/api/rolls/{roll.name}/approve", json={}),
        client.post(f"/api/rolls/{roll.name}/approve", json={}),
        client.get("/api/rolls"),
    ]

    assert [response.status_code for response in responses] == [
        200, 200, 200, 404, 404, 404, 200, 200, 409, 200,
    ]  # fmt: skip
    for response in responses:
        assert str(dataset.photos_root) not in response.text
        assert str(dataset.photos_root.resolve()) not in response.text
    assert responses[7].json()["outbox_path"] == f"20_outbox/{roll.name}"


def test_a_catalogue_kept_outside_the_root_is_named_by_its_file(
    dataset: Settings, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "local-disk" / "catalogue.db"
    settings = replace(dataset, catalogue_db_override=elsewhere)

    with logged_in(create_app(settings, static_dir=None)) as client:
        response = client.get("/api/rolls")

    error = error_of(response, 503, "dataset_not_ready")
    assert "catalogue.db" in error["message"]
    assert str(tmp_path) not in response.text


def test_relative_paths_cut_the_root_and_nothing_that_only_looks_like_it(tmp_path: Path) -> None:
    root = tmp_path / "photos"
    paths = RelativePaths(Settings(photos_root=root))

    assert paths.text(f"wrote {root}/20_outbox/a_roll.") == "wrote 20_outbox/a_roll."
    assert paths.text(f"in {root}/00_inbox/.incoming/x") == "in 00_inbox/.incoming/x"
    assert (
        paths.text(f"The dataset at {root} is empty") == "The dataset at the photos root is empty"
    )
    assert (
        paths.text(f"The dataset at {root}/ is empty") == "The dataset at the photos root is empty"
    )
    assert paths.text(f"({root})") == "(the photos root)"
    # Another folder whose name starts the same way is not the root.
    assert paths.text(f"{root}-old/x and {root}.bak") == f"{root}-old/x and {root}.bak"
    assert paths.text(f"x{root}/y") == f"x{root}/y"
    assert paths.text("nothing to change") == "nothing to change"


def test_relative_paths_reach_every_string_of_a_body(tmp_path: Path) -> None:
    root = tmp_path / "photos"
    paths = RelativePaths(Settings(photos_root=root))

    body = {
        "a": f"{root}/10_cull/catalogue.db",
        "b": [f"{root}/x", {"c": f"{root}/y", "d": 3, "e": None, "f": True}],
        f"{root}/key": 1.5,
    }

    assert paths.walk(body) == {
        "a": "10_cull/catalogue.db",
        "b": ["x", {"c": "y", "d": 3, "e": None, "f": True}],
        f"{root}/key": 1.5,
    }


def test_a_500_keeps_its_full_text_in_the_servers_log(
    dataset: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """The operator still needs the full path. It goes to the log, never to the caller."""
    dataset.weights_file.write_text("{not json")
    caplog.set_level("WARNING", logger="image_roll.web")

    with logged_in(create_app(dataset, static_dir=None)) as client:
        error_of(client.get("/api/tuning"), 500, "operation_failed")

    assert str(dataset.weights_file) in caplog.text
