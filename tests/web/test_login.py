"""The login: which requests need a session, how one is made, and how failures back off."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from base64 import b64decode
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import itsdangerous
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from starlette.routing import BaseRoute, Mount, Route
from starlette.types import Message, Scope

from image_roll.config import Settings
from image_roll.web import passwords
from image_roll.web.app import create_app
from image_roll.web.auth import (
    SESSION_COOKIE,
    SESSION_IDLE_SECONDS,
    SESSION_LIFETIME_SECONDS,
    LoginGate,
    LoginThrottle,
    login_from,
)
from image_roll.web.errors import ApiError
from tests.web.support import (
    BASE_URL,
    TEST_HASH,
    TEST_PASSWORD,
    TEST_SECRET,
    TEST_USER,
    decisions,
    error_of,
    log_in,
    logged_in,
    roll_of,
    stills,
    with_login,
)

#: The requests a server with a login answers without a session.
OPEN = {("GET", "/api/health"), ("POST", "/api/session")}


def routes_of(routes: Sequence[BaseRoute], prefix: str = "") -> Iterator[tuple[str, str]]:
    """Every method and path the app routes, sub-apps included, with a value for each parameter."""
    for route in routes:
        if isinstance(route, Mount):
            yield "GET", f"{prefix}{route.path}/anything"
            yield from routes_of(route.routes, prefix + route.path)
        elif isinstance(route, Route):
            path = re.sub(r"\{[^}]+\}", "1", prefix + route.path)
            for method in sorted(route.methods or ()):
                yield method, path
        elif hasattr(route, "original_router") and hasattr(route, "include_context"):
            # How FastAPI keeps a router that was added with include_router.
            inner = prefix + route.include_context.prefix
            yield from routes_of(route.original_router.routes, inner)
        else:
            raise AssertionError(
                f"{route!r} is a kind of route this walk does not know. Decide how the login "
                "covers it, then teach the walk."
            )


def full_app(settings: Settings | None = None) -> FastAPI:
    """The app with a login and with every optional route on."""
    base = settings or Settings(photos_root=Path("/nonexistent/image-roll-route-table"))
    return create_app(with_login(base, debug=True), static_dir=None)


#: The route table of the real app, read when the tests are collected. A route added to
#: ``create_app`` joins this list by itself.
ROUTE_TABLE = sorted(set(routes_of(full_app().routes)))


@pytest.fixture(scope="module")
def stranger() -> Iterator[TestClient]:
    """A client with no session, on the app the route table was read from."""
    with TestClient(full_app(), base_url=BASE_URL) as client:
        yield client


# --- criterion 1: every route needs a session -------------------------------------------------


def test_the_route_table_holds_the_api_and_nothing_outside_it() -> None:
    """A route outside /api would be served without a session, so none may exist."""
    paths = {path for _, path in ROUTE_TABLE}

    assert all(path.startswith("/api/") for path in paths), sorted(paths)
    assert {
        "/api/health",
        "/api/session",
        "/api/rolls",
        "/api/rolls/1",
        "/api/rolls/1/approve",
        "/api/rolls/1/decisions",
        "/api/rolls/1/undo",
        "/api/rolls/1/viewed",
        "/api/shots/1",
        "/api/shots/1/decision",
        "/api/shots/1/preview",
        "/api/tuning",
        "/api/tuning/preview",
        "/api/progress",
        "/api/account",
        "/api/account/password",
        "/api/settings",
        "/api/search/shots",
        "/api/search/docs",
        "/api/search/ask",
        "/api/docs",
        "/api/openapi.json",
    } <= paths
    assert set(ROUTE_TABLE) >= OPEN


@pytest.mark.parametrize(("method", "path"), ROUTE_TABLE)
def test_every_route_but_the_open_ones_answers_401_without_a_session(
    stranger: TestClient, method: str, path: str
) -> None:
    response = stranger.request(method, path, json=None if method in ("GET", "HEAD") else {})

    if (method, path) in OPEN:
        assert response.status_code != 401 or response.json()["error"]["code"] == "login_failed"
        assert "login_required" not in response.text
        return
    assert response.status_code == 401
    assert "set-cookie" not in response.headers
    if method != "HEAD":
        error = error_of(response, 401, "login_required")
        assert f"{method} {path}" in error["message"]
        assert "Log in" in error["hint"]


def test_the_walk_reaches_a_sub_app_and_a_router_added_later(shared: Settings) -> None:
    """What a new route looks like to the walk, so that the table above cannot miss one."""
    app = full_app(shared)
    inner = FastAPI()

    @inner.get("/files/{name}")
    def a_file(name: str) -> dict[str, str]:
        return {"name": name}

    router = APIRouter()

    @router.get("/api/later")
    def later() -> dict[str, str]:
        return {"added": "later"}

    app.mount("/api/originals", inner)
    app.include_router(router)
    table = set(routes_of(app.routes))

    assert {("GET", "/api/originals/files/1"), ("GET", "/api/later")} <= table
    with TestClient(app, base_url=BASE_URL) as client:
        added = sorted(table - set(ROUTE_TABLE))
        assert len(added) >= 3
        for method, path in added:
            response = client.request(method, path)
            assert response.status_code == 401, (method, path)
            if method != "HEAD":
                error_of(response, 401, "login_required")
        log_in(client)
        assert client.get("/api/originals/files/a.raf").json() == {"name": "a.raf"}
        assert client.get("/api/later").json() == {"added": "later"}


def test_the_walk_refuses_a_kind_of_route_it_does_not_know() -> None:
    app = FastAPI()

    @app.websocket("/api/live")
    async def live(socket: Any) -> None: ...

    with pytest.raises(AssertionError, match="does not know"):
        list(routes_of(app.routes))


@pytest.mark.parametrize(
    "path",
    [
        "/api",
        "/api/",
        "/api/nothing-here",
        "/api/health/",
        "/api/health/x",
        "/api/session/x",
        "/api/rolls/",
        "/api//rolls",
        "/api/health/../rolls",
        "/api/health%2F..%2Frolls",
        "/api/rolls?x=/api/health",
    ],
)
def test_a_path_near_an_open_one_is_not_open(stranger: TestClient, path: str) -> None:
    error_of(stranger.get(path), 401, "login_required")


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "GET"])
def test_only_post_is_open_on_the_session_path(stranger: TestClient, method: str) -> None:
    error_of(stranger.request(method, "/api/session"), 401, "login_required")


def test_the_pages_load_without_a_session_and_the_api_does_not(
    shared: Settings, tmp_path: Path
) -> None:
    """The login screen is a page of the front end, so it has to load logged out."""
    built = tmp_path / "dist"
    (built / "assets").mkdir(parents=True)
    (built / "index.html").write_text("<!doctype html><title>image-roll</title>")
    (built / "assets" / "app.js").write_text("console.log('image-roll')")
    roll = roll_of(shared)
    shot = stills(shared, 1)[0]

    with TestClient(create_app(shared, static_dir=built), base_url=BASE_URL) as client:
        pages = [client.get(path) for path in ("/", "/login", f"/rolls/{roll.name}")]
        script = client.get("/assets/app.js")
        health = client.get("/api/health")
        preview = client.get(f"/api/shots/{shot}/preview")
        detail = client.get(f"/api/rolls/{roll.name}")

    assert [page.status_code for page in pages] == [200, 200, 200]
    assert all("image-roll" in page.text for page in pages)
    assert script.status_code == 200
    assert health.status_code == 200
    error_of(preview, 401, "login_required")
    error_of(detail, 401, "login_required")


def test_a_write_without_a_session_changes_nothing_and_its_body_is_not_read(
    dataset: Settings,
) -> None:
    roll = roll_of(dataset)
    shot = stills(dataset, 1)[0]

    with TestClient(create_app(dataset, static_dir=None), base_url=BASE_URL) as client:
        refused = [
            client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"}),
            client.post(f"/api/rolls/{roll.name}/approve", json={}),
            # Not JSON at all: a 401 and no 415 or 422 shows that nothing looked at it.
            client.post(f"/api/rolls/{roll.name}/approve", content=b"\xff not json"),
        ]

    for response in refused:
        error_of(response, 401, "login_required")
    assert decisions(dataset)[shot].value == "undecided"
    assert roll_of(dataset).state.value == "analysed"
    assert not (dataset.outbox / roll.name).exists()


def test_the_host_check_still_comes_before_the_login(stranger: TestClient) -> None:
    response = stranger.get("/api/rolls", headers={"Host": "attacker-rebind.example"})

    error_of(response, 400, "host_not_allowed")


def test_a_websocket_under_the_api_is_closed_without_a_session() -> None:
    """No route is a websocket today. Were one added, the gate would still stand in front."""
    sent: list[Message] = []
    reached: list[Scope] = []

    async def inner(scope: Scope, receive: Any, send: Any) -> None:
        reached.append(scope)

    async def send(message: Message) -> None:
        sent.append(message)

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    login = login_from(with_login(Settings(photos_root=Path("/nonexistent"))))
    assert login is not None
    gate = LoginGate(inner, login=login)
    asyncio.run(gate({"type": "websocket", "path": "/api/live", "session": {}}, receive, send))
    asyncio.run(gate({"type": "lifespan"}, receive, send))

    assert sent == [{"type": "websocket.close", "code": 1008}]
    assert [scope["type"] for scope in reached] == ["lifespan"]


# --- logging in and out -----------------------------------------------------------------------


def test_logging_in_opens_the_api_and_logging_out_closes_it(shared: Settings) -> None:
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        before = client.get("/api/session")
        response = log_in(client)
        who = client.get("/api/session")
        rolls = client.get("/api/rolls")
        out = client.delete("/api/session")
        after = client.get("/api/rolls")
        again = client.delete("/api/session")

    error_of(before, 401, "login_required")
    assert response.json() == {"username": TEST_USER, "login_required": True}
    assert who.json() == {"username": TEST_USER, "login_required": True}
    assert rolls.status_code == 200
    assert out.status_code == 200
    assert out.json() == {"username": None, "login_required": True}
    # The browser is told to drop the cookie.
    cleared = out.headers["set-cookie"].lower()
    assert cleared.startswith(f"{SESSION_COOKIE}=null;")
    assert "expires=thu, 01 jan 1970" in cleared
    error_of(after, 401, "login_required")
    error_of(again, 401, "login_required")


def cookie_of(response: Any) -> dict[str, str]:
    """The attributes of the session cookie a response set, names in lower case."""
    (header,) = response.headers.get_list("set-cookie")
    value, *attributes = [part.strip() for part in header.split(";")]
    found = {"value": value.partition("=")[2], "name": value.partition("=")[0]}
    for attribute in attributes:
        name, _, setting = attribute.partition("=")
        found[name.lower()] = setting.lower()
    return found


def test_the_cookie_is_httponly_and_samesite_lax_and_not_secure_on_this_machine(
    shared: Settings,
) -> None:
    """Acceptance criterion 3, on loopback."""
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        cookie = cookie_of(log_in(client))

    assert cookie["name"] == SESSION_COOKIE
    assert "httponly" in cookie
    assert cookie["samesite"] == "lax"
    # Sent with requests for the API only, never with a page or one of its files.
    assert cookie["path"] == "/api"
    assert cookie["max-age"] == str(SESSION_IDLE_SECONDS) == str(7 * 24 * 3600)
    assert "secure" not in cookie
    assert "domain" not in cookie


@pytest.mark.parametrize(
    "hosts",
    [
        ("photos.example.com",),
        ("localhost", "127.0.0.1", "photos.example.com"),
        ("localhost", "192.0.2.10"),
        ("localhost", "*"),
        ("localhost.example.com",),
        ("127.0.0.1.example.com",),
    ],
)
def test_the_cookie_is_secure_when_any_allowed_host_is_not_this_machine(
    shared: Settings, hosts: tuple[str, ...]
) -> None:
    """Acceptance criterion 3, behind a name another machine can use."""
    app = create_app(replace(shared, allowed_hosts=hosts), static_dir=None)
    with TestClient(app, base_url=f"https://{hosts[0]}") as client:
        cookie = cookie_of(log_in(client))

    assert "secure" in cookie
    assert "httponly" in cookie
    assert cookie["samesite"] == "lax"


@pytest.mark.parametrize(
    "hosts", [("localhost",), ("127.0.0.1", "[::1]"), ("LOCALHOST", "127.9.9.9")]
)
def test_this_machines_own_names_in_any_spelling_keep_the_cookie_usable_over_http(
    shared: Settings, hosts: tuple[str, ...]
) -> None:
    app = create_app(replace(shared, allowed_hosts=hosts), static_dir=None)
    host = hosts[0].lower()
    with TestClient(app, base_url=f"http://{host}:8420") as client:
        cookie = cookie_of(log_in(client))
        rolls = client.get("/api/rolls")

    assert "secure" not in cookie
    assert rolls.status_code == 200


def session_of(cookie_value: str) -> dict[str, Any]:
    """What a session cookie holds. It is signed, not encrypted, so anyone can read it."""
    data: dict[str, Any] = json.loads(b64decode(cookie_value.split(".")[0] + "=="))
    return data


def test_the_cookie_holds_no_password_no_hash_and_no_secret(shared: Settings) -> None:
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        value = cookie_of(log_in(client))["value"]

    session = session_of(value)
    assert sorted(session) == ["since", "stamp", "user"]
    assert session["user"] == TEST_USER
    readable = json.dumps(session)
    stored = passwords.PasswordHash.parse(TEST_HASH)
    for secret in (TEST_PASSWORD, TEST_HASH, TEST_SECRET, stored.key.hex(), stored.salt.hex()):
        assert secret not in readable
        assert secret not in value


def forged(session: dict[str, Any], secret: str) -> str:
    """A cookie value signed the way the session middleware signs one."""
    from base64 import b64encode

    signer = itsdangerous.TimestampSigner(secret)
    return signer.sign(b64encode(json.dumps(session).encode())).decode()


def test_a_cookie_signed_with_another_secret_or_changed_by_hand_is_no_session(
    shared: Settings,
) -> None:
    app = create_app(shared, static_dir=None)
    with TestClient(app, base_url=BASE_URL) as client:
        good = cookie_of(log_in(client))["value"]
    session = session_of(good)
    payload = good.partition(".")[0]
    tries = {
        "another secret": forged(session, "another-secret-0123456789abcdef-0123456789"),
        "no signature": payload,
        "changed payload": forged({**session, "user": "admin"}, TEST_SECRET),
        "no stamp": forged({"user": TEST_USER, "since": session["since"]}, TEST_SECRET),
        "wrong stamp": forged({**session, "stamp": "0" * 64}, TEST_SECRET),
        "odd types": forged({"user": 1, "stamp": None, "since": "now"}, TEST_SECRET),
        "empty": "",
    }

    for name, value in tries.items():
        with TestClient(app, base_url=BASE_URL, cookies={SESSION_COOKIE: value}) as client:
            error_of(client.get("/api/rolls"), 401, "login_required"), name
    with TestClient(app, base_url=BASE_URL, cookies={SESSION_COOKIE: good}) as client:
        assert client.get("/api/rolls").status_code == 200


def test_a_new_password_or_a_new_secret_ends_every_session(shared: Settings) -> None:
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        value = cookie_of(log_in(client))["value"]
    other_hash = passwords.hash_password("another password", n=16, r=1, p=1).encode()
    changed = {
        "password": replace(shared, login_password_hash=other_hash),
        "secret": replace(shared, session_secret="b" * 40),
        "user": replace(shared, login_user="someone-else"),
    }

    for name, settings in changed.items():
        app = create_app(settings, static_dir=None)
        with TestClient(app, base_url=BASE_URL, cookies={SESSION_COOKIE: value}) as client:
            error_of(client.get("/api/rolls"), 401, "login_required"), name


def test_a_session_ends_thirty_days_after_the_login_however_much_it_is_used(
    shared: Settings,
) -> None:
    login = login_from(shared)
    assert login is not None
    start = 1_800_000_000.0
    session = login.session(start)

    assert login.holds(session, start)
    assert login.holds(session, start + SESSION_LIFETIME_SECONDS)
    assert not login.holds(session, start + SESSION_LIFETIME_SECONDS + 1)
    assert SESSION_LIFETIME_SECONDS == 30 * 24 * 3600
    assert not login.holds({}, start)
    assert not login.holds({**session, "since": "yesterday"}, start)


def test_the_gate_reads_the_clock_it_is_given(shared: Settings) -> None:
    """The thirty days, through the real app: the clock is moved, the cookie is the same."""
    now = [1_800_000_000.0]
    app = create_app(shared, static_dir=None)
    for middleware in app.user_middleware:
        if middleware.cls is LoginGate:  # type: ignore[comparison-overlap]
            middleware.kwargs["clock"] = lambda: now[0]

    with TestClient(app, base_url=BASE_URL) as client:
        log_in(client)
        now[0] += SESSION_LIFETIME_SECONDS + 3600
        late = client.get("/api/rolls")

    error_of(late, 401, "login_required")


# --- criteria 2 and 4: a failed login ---------------------------------------------------------


class Clock:
    """The throttle's clock, moved by hand. No test of the hold waits for real time."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def pass_(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def door(shared: Settings) -> Iterator[tuple[TestClient, Clock]]:
    """A logged-out client, and the clock its server's login throttle reads."""
    app = create_app(shared, static_dir=None)
    clock = Clock()
    throttle: LoginThrottle = app.state.login_throttle
    throttle.clock = clock
    with TestClient(app, base_url=BASE_URL) as client:
        yield client, clock


def fail(client: TestClient, clock: Clock, times: int) -> Any:
    """Fail that many logins, each sent the moment the server takes one. The last answer."""
    answer = None
    for _ in range(times):
        answer = attempt(client, TEST_USER, "wrong")
        wait = error_of(answer, 401, "login_failed")["retry_after_seconds"]
        clock.pass_(wait)
    return answer


def attempt(client: TestClient, username: str, password: str) -> Any:
    return client.post("/api/session", json={"username": username, "password": password})


def test_a_wrong_password_and_an_unknown_user_get_the_same_answer(
    door: tuple[TestClient, Clock],
) -> None:
    """Acceptance criteria 2 and 4: one body, and it never says which of the two was wrong."""
    client, _ = door

    wrong_password = attempt(client, TEST_USER, "not the password")
    unknown_user = attempt(client, "nobody", TEST_PASSWORD)
    both_wrong = attempt(client, "nobody", "not the password")
    empty = attempt(client, "", "")

    error = error_of(wrong_password, 401, "login_failed")
    assert wrong_password.json() == unknown_user.json() == both_wrong.json() == empty.json()
    assert wrong_password.headers.keys() == unknown_user.headers.keys()
    # What failed, why, and what to do. Never which of the two.
    assert error["message"] == (
        "Couldn't log in: the user name or the password is not right. No session was started."
    )
    assert "Check both" in error["hint"]
    assert "try again" in error["hint"]
    for response in (wrong_password, unknown_user, both_wrong, empty):
        assert "set-cookie" not in response.headers
        for told in ("unknown user", "no such user", "wrong password", "nobody", TEST_USER):
            assert told not in response.text.lower()
    error_of(client.get("/api/rolls"), 401, "login_required")


def test_a_wrong_password_and_an_unknown_user_cost_the_same_scrypt_work(
    door: tuple[TestClient, Clock], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance criterion 2, the timing class: one scrypt run each, on the stored cost."""
    client, _ = door
    runs: list[tuple[Any, ...]] = []
    real = hashlib.scrypt

    def counted(password: bytes, **options: Any) -> bytes:
        runs.append((options["salt"], options["n"], options["r"], options["p"]))
        return real(password, **options)

    monkeypatch.setattr(hashlib, "scrypt", counted)
    stored = passwords.PasswordHash.parse(TEST_HASH)
    cost = (stored.salt, stored.n, stored.r, stored.p)

    attempt(client, TEST_USER, "not the password")
    assert runs == [cost]
    attempt(client, "nobody", TEST_PASSWORD)
    assert runs == [cost] * 2
    attempt(client, "", "")
    assert runs == [cost] * 3
    attempt(client, "n" * 5000, "p" * 5000)
    assert runs == [cost] * 4
    attempt(client, TEST_USER, TEST_PASSWORD)
    assert runs == [cost] * 5


def test_a_user_name_or_password_too_long_to_be_real_fails_like_any_other(
    door: tuple[TestClient, Clock],
) -> None:
    client, _ = door

    long_password = attempt(client, TEST_USER, "p" * 1025)
    long_user = attempt(client, "u" * 1025, TEST_PASSWORD)

    assert long_password.json() == long_user.json()
    error_of(long_password, 401, "login_failed")


def test_text_that_is_not_valid_unicode_fails_like_any_other(
    door: tuple[TestClient, Clock],
) -> None:
    """JSON can carry half of a surrogate pair. It is a wrong password, not a server error."""
    client, _ = door
    half = b'{"username": "\\ud800", "password": "\\udfff"}'

    response = client.post(
        "/api/session", content=half, headers={"Content-Type": "application/json"}
    )

    assert response.json() == attempt(client, "nobody", "wrong").json()
    error_of(response, 401, "login_failed")


def test_the_right_user_with_the_right_password_in_another_case_is_wrong(
    door: tuple[TestClient, Clock],
) -> None:
    client, _ = door

    error_of(attempt(client, TEST_USER.upper(), TEST_PASSWORD), 401, "login_failed")
    error_of(attempt(client, TEST_USER, TEST_PASSWORD.upper()), 401, "login_failed")
    error_of(attempt(client, TEST_USER + " ", TEST_PASSWORD), 401, "login_failed")
    assert attempt(client, TEST_USER, TEST_PASSWORD).status_code == 200


def test_a_failed_login_says_how_long_the_next_one_is_refused(
    door: tuple[TestClient, Clock],
) -> None:
    """W23: four failures earn no wait, then 1, 2, 4, 8, 16, 30, 30 seconds, as whole seconds."""
    client, clock = door
    told: list[int] = []

    for _ in range(11):
        answer = attempt(client, TEST_USER, "wrong")
        error = error_of(answer, 401, "login_failed")
        told.append(error["retry_after_seconds"])
        # The count the screen's words use is the server's own.
        assert error["failures_before_wait"] == LoginThrottle.FREE_FAILURES == 5
        # The header says the same as the body, and is absent when there is no wait.
        assert answer.headers.get("retry-after") == (str(told[-1]) if told[-1] else None)
        clock.pass_(told[-1])

    assert told == [0, 0, 0, 0, 1, 2, 4, 8, 16, 30, 30]
    assert all(type(seconds) is int for seconds in told)


def test_the_hint_of_a_failed_login_gives_the_wait_in_words(
    door: tuple[TestClient, Clock],
) -> None:
    client, clock = door

    free = error_of(attempt(client, TEST_USER, "wrong"), 401, "login_failed")
    assert "Check both and try again." in free["hint"]
    assert "5 failures in a row" in free["hint"]

    fail(client, clock, 5)
    held = error_of(attempt(client, TEST_USER, "wrong"), 401, "login_failed")
    assert held["retry_after_seconds"] == 4
    assert "wait 4 seconds" in held["hint"]


def test_an_attempt_sent_early_is_refused_unchecked_with_the_time_left(
    door: tuple[TestClient, Clock], monkeypatch: pytest.MonkeyPatch
) -> None:
    """W23 criterion 2: the hold is the server's. An early attempt is not checked at all."""
    client, clock = door
    for _ in range(7):
        clock.pass_(60)
        attempt(client, TEST_USER, "wrong")
    # The seventh failure: 4 seconds.
    runs: list[bytes] = []
    real = hashlib.scrypt

    def counted(password: bytes, **options: Any) -> bytes:
        runs.append(password)
        return real(password, **options)

    monkeypatch.setattr(hashlib, "scrypt", counted)

    early = attempt(client, TEST_USER, "wrong")

    error = error_of(early, 429, "login_held")
    assert error["retry_after_seconds"] == 4
    assert error["failures_before_wait"] == 5
    assert early.headers["retry-after"] == "4"
    assert "set-cookie" not in early.headers
    # What failed, why, and what to do.
    assert "was not checked" in error["message"]
    assert "4 seconds" in error["message"]
    assert "Wait 4 seconds, then try again." in error["hint"]
    assert runs == []

    # The time left is rounded up, so a caller who waits that long is never early.
    clock.pass_(2.5)
    assert (
        error_of(attempt(client, TEST_USER, "wrong"), 429, "login_held")["retry_after_seconds"] == 2
    )
    clock.pass_(1.4)
    assert (
        error_of(attempt(client, TEST_USER, "wrong"), 429, "login_held")["retry_after_seconds"] == 1
    )
    assert runs == []


def test_early_attempts_neither_lengthen_the_hold_nor_shorten_it_nor_count(
    door: tuple[TestClient, Clock],
) -> None:
    """W23 constraint 2: asking early is no way to reset the throttle, or to hold the door shut."""
    client, clock = door
    for _ in range(6):
        clock.pass_(60)
        attempt(client, TEST_USER, "wrong")
    throttle: LoginThrottle = client.app.state.login_throttle  # type: ignore[attr-defined]
    assert throttle.failures == 6

    for _ in range(50):
        error_of(attempt(client, "nobody", "x"), 429, "login_held")
    assert throttle.failures == 6
    assert throttle.wait() == 2

    # At the time the first answer gave, and not before, an attempt is checked again. The
    # next failure earns the next step: 4 seconds, not 1 and not 30.
    clock.pass_(1.9)
    error_of(attempt(client, TEST_USER, "wrong"), 429, "login_held")
    clock.pass_(0.2)
    after = error_of(attempt(client, TEST_USER, "wrong"), 401, "login_failed")
    assert after["retry_after_seconds"] == 4
    assert throttle.failures == 7


def test_the_right_password_during_the_hold_is_not_let_through_early(
    door: tuple[TestClient, Clock],
) -> None:
    """W23 criterion 2: the hold must not tell right from wrong, so it lets neither in."""
    client, clock = door
    fail(client, clock, 6)
    last = attempt(client, TEST_USER, "wrong")
    assert error_of(last, 401, "login_failed")["retry_after_seconds"] == 4

    clock.pass_(3.9)
    right = attempt(client, TEST_USER, TEST_PASSWORD)
    wrong = attempt(client, TEST_USER, "wrong")

    error_of(right, 429, "login_held")
    assert right.json() == wrong.json()
    assert right.headers.keys() == wrong.headers.keys()
    assert "set-cookie" not in right.headers
    error_of(client.get("/api/rolls"), 401, "login_required")

    # When the time is up the right password works, and the count starts again.
    clock.pass_(0.2)
    assert attempt(client, TEST_USER, TEST_PASSWORD).status_code == 200
    client.delete("/api/session")
    assert fail(client, clock, 4).json()["error"]["retry_after_seconds"] == 0
    assert attempt(client, TEST_USER, "wrong").json()["error"]["retry_after_seconds"] == 1


@pytest.mark.parametrize("failures_first", [0, 4, 5, 9])
def test_the_wait_says_nothing_about_which_of_the_two_was_wrong(
    shared: Settings, failures_first: int
) -> None:
    """W23 criterion 3: after the same history, every kind of wrong login gets the same answer.

    Each kind gets a server of its own with the same failures behind it, so the answers
    compared are the ones a caller could tell apart: body, status and headers, wait included.
    """
    kinds = {
        "wrong password": (TEST_USER, "not the password"),
        "unknown user": ("nobody", TEST_PASSWORD),
        "both wrong": ("nobody", "not the password"),
        "empty": ("", ""),
        "too long": (TEST_USER, "p" * 1025),
    }
    failed: dict[str, Any] = {}
    held: dict[str, Any] = {}
    for kind, (username, password) in kinds.items():
        app = create_app(shared, static_dir=None)
        clock = Clock()
        app.state.login_throttle.clock = clock
        with TestClient(app, base_url=BASE_URL) as client:
            fail(client, clock, failures_first)
            failed[kind] = attempt(client, username, password)
            held[kind] = attempt(client, username, password)

    def seen(answer: Any) -> tuple[int, Any, dict[str, str]]:
        return answer.status_code, answer.json(), dict(answer.headers)

    first = seen(failed["wrong password"])
    assert first[0] == 401
    assert all(seen(answer) == first for answer in failed.values())
    second = seen(held["wrong password"])
    assert second[0] == (429 if failures_first >= 4 else 401)
    assert all(seen(answer) == second for answer in held.values())


def test_attempts_sent_together_are_checked_one_at_a_time_and_the_hold_refuses_the_rest() -> None:
    """Many attempts at the moment a hold ends buy one check, not one each."""

    async def scenario() -> tuple[int, list[str]]:
        checked = 0

        async def wrong() -> bool:
            nonlocal checked
            checked += 1
            await asyncio.sleep(0)
            return False

        clock = Clock()
        throttle = LoginThrottle(clock=clock)
        for _ in range(5):
            clock.pass_(60)
            await throttle.attempt(wrong)
        clock.pass_(60)
        checked = 0

        results = await asyncio.gather(
            *(throttle.attempt(wrong) for _ in range(6)), return_exceptions=True
        )
        return checked, [
            result.code if isinstance(result, ApiError) else str(result) for result in results
        ]

    checked, results = asyncio.run(scenario())

    assert checked == 1
    assert results == ["False"] + ["login_held"] * 5


def test_a_request_that_is_no_login_attempt_does_not_count(
    door: tuple[TestClient, Clock],
) -> None:
    client, _ = door
    for _ in range(3):
        attempt(client, TEST_USER, "wrong")

    error_of(client.post("/api/session", json={"username": TEST_USER}), 422, "invalid_request")
    error_of(
        client.post("/api/session", json={"password": 5, "username": 1}), 422, "invalid_request"
    )
    error_of(client.post("/api/session", content=b"x"), 415, "unsupported_media_type")
    error_of(client.get("/api/rolls"), 401, "login_required")
    fourth = error_of(attempt(client, TEST_USER, "wrong"), 401, "login_failed")
    assert fourth["retry_after_seconds"] == 0
    fifth = error_of(attempt(client, TEST_USER, "wrong"), 401, "login_failed")
    assert fifth["retry_after_seconds"] == 1


def test_a_held_login_ties_up_no_request(door: tuple[TestClient, Clock]) -> None:
    """The server answers a held login at once: nothing sleeps, and other requests go on."""
    client, clock = door
    fail(client, clock, 10)
    attempt(client, TEST_USER, "wrong")
    throttle: LoginThrottle = client.app.state.login_throttle  # type: ignore[attr-defined]
    assert throttle.wait() == 30

    # The clock stands still. A server that slept for the hold would never answer these.
    for _ in range(20):
        error_of(attempt(client, TEST_USER, TEST_PASSWORD), 429, "login_held")
    assert client.get("/api/health").status_code == 200


def test_a_refused_body_names_no_password(door: tuple[TestClient, Clock]) -> None:
    """A validation error quotes the value it refused. The password is never among them."""
    client, _ = door

    response = client.post(
        "/api/session",
        json={"username": TEST_USER, "password": TEST_PASSWORD, "remember": True},
    )

    error = error_of(response, 422, "invalid_request")
    assert "remember" in error["message"]
    assert TEST_PASSWORD not in response.text


def test_a_failed_login_is_logged_without_the_user_name_or_the_password(
    door: tuple[TestClient, Clock], caplog: pytest.LogCaptureFixture
) -> None:
    client, _ = door
    caplog.set_level("WARNING", logger="image_roll.web")

    attempt(client, "typed-the-password-here", "hunter2-secret")

    assert "Failed login" in caplog.text
    assert "1 in a row" in caplog.text
    assert "typed-the-password-here" not in caplog.text
    assert "hunter2-secret" not in caplog.text


def test_when_eight_attempts_wait_for_a_check_the_next_is_turned_away_unchecked() -> None:
    async def scenario() -> tuple[ApiError, int, list[bool]]:
        release = asyncio.Event()
        checked = 0

        async def slow() -> bool:
            nonlocal checked
            checked += 1
            await release.wait()
            return True

        throttle = LoginThrottle(clock=Clock())
        waiting = [asyncio.create_task(throttle.attempt(slow)) for _ in range(8)]
        await asyncio.sleep(0)
        with pytest.raises(ApiError) as turned_away:
            # A ninth attempt that queued instead would wait for ever: fail in a second.
            await asyncio.wait_for(throttle.attempt(slow), timeout=1)
        release.set()
        results = [await task for task in waiting]
        # With the queue empty again, an attempt is taken.
        await throttle.attempt(slow)
        return turned_away.value, checked, results

    error, checked, results = asyncio.run(scenario())

    assert (error.status, error.code) == (429, "login_busy")
    assert "try again" in (error.hint or "")
    assert results == [True] * 8
    assert checked == 8 + 1


# --- other sites ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site", "Origin": "http://127.0.0.1:8420"},
        {"Origin": "null"},
    ],
)
def test_another_site_can_neither_log_a_browser_in_nor_out(
    shared: Settings, headers: dict[str, str]
) -> None:
    """The origin check of the guard covers POST and DELETE /api/session."""
    with logged_in(create_app(shared, static_dir=None)) as client:
        log_out = client.delete("/api/session", headers=headers)
        log_in_again = client.post(
            "/api/session",
            json={"username": TEST_USER, "password": TEST_PASSWORD},
            headers=headers,
        )
        still = client.get("/api/session")

    error_of(log_out, 403, "cross_site_request")
    error_of(log_in_again, 403, "cross_site_request")
    assert "set-cookie" not in log_out.headers
    assert "set-cookie" not in log_in_again.headers
    assert still.json()["username"] == TEST_USER


def test_the_apps_own_page_logs_in_and_out(shared: Settings) -> None:
    own = {"Origin": "http://127.0.0.1:8420", "Sec-Fetch-Site": "same-origin"}
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        assert log_in(client, **own).status_code == 200
        assert client.delete("/api/session", headers=own).status_code == 200


def test_a_form_cannot_log_in(shared: Settings) -> None:
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        response = client.post(
            "/api/session", data={"username": TEST_USER, "password": TEST_PASSWORD}
        )

    error_of(response, 415, "unsupported_media_type")
    assert "set-cookie" not in response.headers


# --- a server with no login -------------------------------------------------------------------


def test_a_server_with_no_login_answers_and_says_that_none_is_needed(demo: Settings) -> None:
    """This machine only: what the front end's end-to-end tests run against until W12."""
    with TestClient(create_app(demo, static_dir=None), base_url=BASE_URL) as client:
        who = client.get("/api/session")
        rolls = client.get("/api/rolls")
        log_in_response = attempt(client, "anyone", "anything")
        out = client.delete("/api/session")

    assert who.json() == {"username": None, "login_required": False}
    assert rolls.status_code == 200
    assert "set-cookie" not in rolls.headers
    error = error_of(log_in_response, 409, "login_not_set_up")
    assert "IMAGE_ROLL_LOGIN_USER" in error["hint"]
    assert out.json() == {"username": None, "login_required": False}
