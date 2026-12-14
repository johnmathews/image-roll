"""The account: where the password came from, and changing it (ADR-0016, docs/api.md §4.12).

A change stores the new hash in the catalogue. The login reads the catalogue at every
check, so the cookie's stamp, an HMAC of the hash, ends every other session, and the
changing browser gets a new cookie in the same answer.
"""

from __future__ import annotations

import json
from base64 import b64decode
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.store import PASSWORD_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.web.app import create_app
from image_roll.web.auth import SESSION_COOKIE, LoginThrottle
from image_roll.web.passwords import PasswordHash, hash_password
from tests.web.support import (
    BASE_URL,
    NEW_PASSWORD,
    TEST_HASH,
    TEST_PASSWORD,
    TEST_SECRET,
    TEST_USER,
    change_password,
    error_of,
    logged_in,
    with_login,
)

RULES = {"min_characters": 15, "max_characters": 1024}


class Clock:
    """The throttle's clock, moved by hand. No test here waits for real time."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def pass_(self, seconds: float) -> None:
        self.now += seconds


def attempt(client: TestClient, username: str, password: str) -> httpx.Response:
    """A login."""
    response: httpx.Response = client.post(
        "/api/session", json={"username": username, "password": password}
    )
    return response


def stored(settings: Settings) -> Any:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.stored_password()


def session_of(cookie_value: str) -> dict[str, Any]:
    """What a session cookie holds. It is signed, not encrypted, so anyone can read it."""
    data: dict[str, Any] = json.loads(b64decode(cookie_value.split(".")[0] + "=="))
    return data


@pytest.fixture
def app(dataset: Settings) -> Any:
    """The app on a dataset of the test's own, its login throttle on a clock moved by hand."""
    built = create_app(dataset, static_dir=None)
    built.state.login_throttle.clock = Clock()
    return built


def clock_of(app: Any) -> Clock:
    clock: Clock = app.state.login_throttle.clock
    return clock


# --- reading the account ----------------------------------------------------------------------


def test_the_account_says_the_settings_files_password_logs_in_until_it_is_changed(
    client: TestClient,
) -> None:
    assert client.get("/api/account").json() == {
        "username": TEST_USER,
        "login_required": True,
        "password": {"source": "settings_file", "changed_at": None, "changed_by": None},
        "password_rules": RULES,
    }


def test_a_change_moves_the_password_to_the_catalogue_and_says_when(
    app: Any, dataset: Settings
) -> None:
    with logged_in(app) as client:
        before = datetime.now(UTC)
        changed = change_password(client)
        after = datetime.now(UTC)
        read = client.get("/api/account")

    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body == read.json()
    assert body["username"] == TEST_USER
    assert body["password_rules"] == RULES
    password = body["password"]
    assert (password["source"], password["changed_by"]) == ("catalogue", "web")
    assert before <= datetime.fromisoformat(password["changed_at"]) <= after
    row = stored(dataset)
    assert row.user == TEST_USER
    hashed = PasswordHash.parse(row.password_hash)
    assert hashed.matches(NEW_PASSWORD)
    assert not hashed.matches(TEST_PASSWORD)
    # The cost a new hash gets, whatever the settings file's had.
    assert (hashed.n, hashed.r, hashed.p) == (2**15, 8, 1)


def test_a_change_is_logged_in_the_catalogue_with_the_user_and_no_hash(
    app: Any, dataset: Settings
) -> None:
    with logged_in(app) as client:
        assert change_password(client).status_code == 200

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        changes = [event for event in catalogue.events() if event.action == PASSWORD_CHANGED]
        row = catalogue.stored_password()
    (event,) = changes
    assert row is not None
    assert event.actor == "web"
    assert dict(event.detail) == {"user": TEST_USER}
    assert event.at == row.changed_at


# --- criterion 1: the new password logs in, and only the changing browser stays ---------------


def test_after_a_change_the_old_password_fails_the_new_one_logs_in_and_only_this_browser_stays(
    app: Any,
) -> None:
    with logged_in(app) as changer, logged_in(app) as other:
        before = changer.cookies.get(SESSION_COOKIE)
        changed = change_password(changer)
        after = changer.cookies.get(SESSION_COOKIE)
        here = changer.get("/api/rolls")
        there = other.get("/api/rolls")

    assert changed.status_code == 200, changed.text
    # The answer itself sets the new cookie: this browser needs no second request.
    assert changed.headers["set-cookie"].startswith(f"{SESSION_COOKIE}=")
    assert before and after and after != before
    assert session_of(after)["stamp"] != session_of(before)["stamp"]
    assert here.status_code == 200
    error_of(there, 401, "login_required")

    with TestClient(app, base_url=BASE_URL, cookies={SESSION_COOKIE: before}) as stale:
        error_of(stale.get("/api/rolls"), 401, "login_required")
    with TestClient(app, base_url=BASE_URL, cookies={SESSION_COOKIE: after}) as fresh:
        assert fresh.get("/api/rolls").status_code == 200
    with TestClient(app, base_url=BASE_URL) as door:
        error_of(attempt(door, TEST_USER, TEST_PASSWORD), 401, "login_failed")
        assert attempt(door, TEST_USER, NEW_PASSWORD).status_code == 200


def test_a_change_made_through_another_server_ends_this_servers_sessions_at_once(
    dataset: Settings,
) -> None:
    """The login reads the catalogue at every check: no restart, whichever process changed it."""
    first, second = create_app(dataset, static_dir=None), create_app(dataset, static_dir=None)
    with logged_in(first) as changer, logged_in(second) as elsewhere:
        assert elsewhere.get("/api/rolls").status_code == 200
        assert change_password(changer).status_code == 200
        error_of(elsewhere.get("/api/rolls"), 401, "login_required")
        assert attempt(elsewhere, TEST_USER, NEW_PASSWORD).status_code == 200
        assert elsewhere.get("/api/rolls").status_code == 200


def test_the_renewed_browser_changes_the_password_again_with_the_new_one(app: Any) -> None:
    third = "a third pass phrase, longer still"
    with logged_in(app) as client:
        assert change_password(client).status_code == 200
        error_of(change_password(client, new=third), 401, "current_password_wrong")
        assert change_password(client, current=NEW_PASSWORD, new=third).status_code == 200
        assert client.get("/api/rolls").status_code == 200
    with TestClient(app, base_url=BASE_URL) as door:
        assert attempt(door, TEST_USER, third).status_code == 200


def test_the_new_cookie_holds_no_password_no_hash_and_no_secret(
    app: Any, dataset: Settings
) -> None:
    with logged_in(app) as client:
        change_password(client)
        value = client.cookies.get(SESSION_COOKIE)
    assert value is not None
    row = stored(dataset)
    hashed = PasswordHash.parse(row.password_hash)

    session = session_of(value)
    assert sorted(session) == ["since", "stamp", "user"]
    readable = json.dumps(session)
    for secret in (NEW_PASSWORD, row.password_hash, hashed.key.hex(), hashed.salt.hex()):
        assert secret not in readable
        assert secret not in value
    assert TEST_SECRET not in value


# --- criterion 2: refused changes, each in its words, and nothing changes ---------------------


REFUSED: dict[str, tuple[dict[str, str], int, str, tuple[str, ...]]] = {
    "fourteen characters": (
        {"new": "x" * 14},
        422,
        "password_too_short",
        ("the new password has 14 characters", "at least 15"),
    ),
    "the two new passwords differ": (
        {"again": NEW_PASSWORD + "!"},
        422,
        "passwords_differ",
        ("are not the same",),
    ),
    "the current password empty": (
        {"current": ""},
        422,
        "password_empty",
        ("the current password is empty",),
    ),
    "the new password empty": (
        {"new": "", "again": ""},
        422,
        "password_empty",
        ("the new password and the new password again are empty",),
    ),
    "every field empty": (
        {"current": "", "new": "", "again": ""},
        422,
        "password_empty",
        ("the current password, the new password and the new password again are empty",),
    ),
    "a wrong current password": (
        {"current": "not the password at all"},
        401,
        "current_password_wrong",
        ("the current password is not right",),
    ),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_a_refused_change_says_why_and_changes_nothing(
    app: Any, dataset: Settings, case: str
) -> None:
    fields, status, code, words = REFUSED[case]
    with logged_in(app) as client:
        before = client.cookies.get(SESSION_COOKIE)
        refused = change_password(client, **fields)
        still = client.get("/api/rolls")
        account = client.get("/api/account").json()

    error = error_of(refused, status, code)
    assert error["message"].startswith("Couldn't change the password: ")
    for said in words:
        assert said in error["message"]
    assert error["message"].endswith("The password is as it was.")
    assert error["hint"]
    assert "set-cookie" not in refused.headers
    assert still.status_code == 200
    assert account["password"]["source"] == "settings_file"
    assert stored(dataset) is None
    with TestClient(app, base_url=BASE_URL, cookies={SESSION_COOKIE: before or ""}) as same:
        assert same.get("/api/rolls").status_code == 200
    with TestClient(app, base_url=BASE_URL) as door:
        assert attempt(door, TEST_USER, TEST_PASSWORD).status_code == 200


def test_a_short_password_carries_its_count_and_the_minimum(app: Any) -> None:
    with logged_in(app) as client:
        error = error_of(change_password(client, new="x" * 9), 422, "password_too_short")

    assert (error["characters"], error["min_characters"]) == (9, 15)
    assert "the new password has 9 characters" in error["message"]


def test_a_wrong_current_password_carries_the_wait_as_a_failed_login_does(app: Any) -> None:
    with logged_in(app) as client:
        error = error_of(change_password(client, current="wrong"), 401, "current_password_wrong")

    assert error["retry_after_seconds"] == 0
    assert error["failures_before_wait"] == LoginThrottle.FREE_FAILURES == 5
    assert "Type the current password again" in error["hint"]


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        ({"current": "", "new": "short", "again": "other"}, "password_empty"),
        ({"current": "wrong", "new": "short", "again": "other"}, "password_too_short"),
        ({"current": "wrong", "again": NEW_PASSWORD + "x"}, "passwords_differ"),
    ],
)
def test_the_first_check_that_fails_answers(app: Any, fields: dict[str, str], code: str) -> None:
    """Empty, then the length, then the match, then the current password (docs/api.md §4.12)."""
    with logged_in(app) as client:
        error_of(change_password(client, **fields), 422, code)


def test_a_refused_new_password_checks_no_current_password_and_counts_no_failure(
    app: Any,
) -> None:
    throttle: LoginThrottle = app.state.login_throttle
    with logged_in(app) as client:
        for _ in range(10):
            error_of(
                change_password(client, current="wrong", new="short"), 422, "password_too_short"
            )
            error_of(change_password(client, current="wrong", again="x"), 422, "passwords_differ")

    assert throttle.failures == 0


def test_a_password_of_exactly_15_characters_is_taken(app: Any) -> None:
    fifteen = "fifteen chars!!"
    assert len(fifteen) == 15
    with logged_in(app) as client:
        assert change_password(client, new=fifteen).status_code == 200


def test_characters_are_counted_as_code_points(app: Any) -> None:
    """NIST SP 800-63B counts a code point as one character. A browser counts an emoji twice."""
    with logged_in(app) as client:
        short = error_of(change_password(client, new="🙂" * 14), 422, "password_too_short")
        taken = change_password(client, new="🙂" * 15)

    assert short["characters"] == 14
    assert taken.status_code == 200
    with TestClient(app, base_url=BASE_URL) as door:
        assert attempt(door, TEST_USER, "🙂" * 15).status_code == 200


def test_a_new_password_over_1024_characters_is_refused_and_1024_are_taken(app: Any) -> None:
    with logged_in(app) as client:
        error = error_of(change_password(client, new="p" * 1025), 422, "password_too_long")
        taken = change_password(client, new="p" * 1024)

    assert (error["characters"], error["max_characters"]) == (1025, 1024)
    assert taken.status_code == 200
    # The longest password the login checks as typed is the longest a change takes.
    with TestClient(app, base_url=BASE_URL) as door:
        assert attempt(door, TEST_USER, "p" * 1024).status_code == 200


def test_a_current_password_too_long_to_be_real_is_wrong_like_any_other(app: Any) -> None:
    throttle: LoginThrottle = app.state.login_throttle
    with logged_in(app) as client:
        error_of(change_password(client, current="p" * 5000), 401, "current_password_wrong")

    assert throttle.failures == 1


# --- the current password counts toward the login's failures ---------------------------------


def test_five_wrong_current_passwords_hold_the_next_try(app: Any, dataset: Settings) -> None:
    clock = clock_of(app)
    with logged_in(app) as client:
        waits = [
            error_of(change_password(client, current="wrong"), 401, "current_password_wrong")[
                "retry_after_seconds"
            ]
            for _ in range(5)
        ]
        held = change_password(client)
        assert stored(dataset) is None
        clock.pass_(1)
        after = change_password(client)

    assert waits == [0, 0, 0, 0, 1]
    error = error_of(held, 429, "login_held")
    assert error["retry_after_seconds"] == 1
    assert held.headers["retry-after"] == "1"
    assert error["message"].startswith("Couldn't change the password: ")
    assert "was not checked" in error["message"]
    assert error["message"].endswith("The password is as it was.")
    assert "Wait 1 second, then try again." in error["hint"]
    assert after.status_code == 200


def test_failed_logins_and_wrong_current_passwords_are_one_count(app: Any) -> None:
    """The form is no way round the wait, and the wait is no way round the form."""
    with logged_in(app) as client, TestClient(app, base_url=BASE_URL) as door:
        for _ in range(3):
            error_of(attempt(door, TEST_USER, "wrong"), 401, "login_failed")
        error_of(change_password(client, current="wrong"), 401, "current_password_wrong")
        last = error_of(change_password(client, current="wrong"), 401, "current_password_wrong")
        held_login = attempt(door, TEST_USER, TEST_PASSWORD)

    assert last["retry_after_seconds"] == 1
    error_of(held_login, 429, "login_held")


def test_a_hold_earned_by_failed_logins_holds_the_change_too(app: Any, dataset: Settings) -> None:
    clock = clock_of(app)
    with logged_in(app) as client, TestClient(app, base_url=BASE_URL) as door:
        for _ in range(5):
            wait = error_of(attempt(door, TEST_USER, "wrong"), 401, "login_failed")
        held = change_password(client)
        clock.pass_(wait["retry_after_seconds"])
        after = change_password(client)

    error_of(held, 429, "login_held")
    assert after.status_code == 200
    assert stored(dataset) is not None


def test_a_right_current_password_sets_the_count_back_to_zero(app: Any) -> None:
    throttle: LoginThrottle = app.state.login_throttle
    with logged_in(app) as client:
        for _ in range(4):
            change_password(client, current="wrong")
        assert throttle.failures == 4
        assert change_password(client).status_code == 200

    assert throttle.failures == 0


def test_a_wrong_current_password_is_logged_without_any_password(
    app: Any, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="image_roll.web")
    with logged_in(app) as client:
        change_password(client, current="typed-a-wrong-one-here")
        change_password(client)

    assert "Failed password change" in caplog.text
    assert "1 in a row" in caplog.text
    for secret in ("typed-a-wrong-one-here", NEW_PASSWORD, TEST_PASSWORD):
        assert secret not in caplog.text


# --- where the password lives --------------------------------------------------------------


def test_a_password_stored_for_another_user_does_not_replace_this_users(
    dataset: Settings,
) -> None:
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        other = hash_password(NEW_PASSWORD, n=16, r=1, p=1).encode()
        catalogue.store_password("someone-else", other, actor="reset-password")

    with logged_in(create_app(dataset, static_dir=None)) as client:
        account = client.get("/api/account").json()
        error_of(attempt(client, TEST_USER, NEW_PASSWORD), 401, "login_failed")

    assert account["password"]["source"] == "settings_file"


def test_with_the_catalogue_gone_the_settings_password_logs_in_until_it_is_back(
    app: Any, dataset: Settings
) -> None:
    """ADR-0016 consequence 4: no catalogue file, no catalogue password. Nothing to reach."""
    with logged_in(app) as client:
        assert change_password(client).status_code == 200
    hidden = dataset.catalogue_db.with_name("hidden.db")
    dataset.catalogue_db.rename(hidden)

    with TestClient(app, base_url=BASE_URL) as meanwhile:
        error_of(attempt(meanwhile, TEST_USER, NEW_PASSWORD), 401, "login_failed")
        assert attempt(meanwhile, TEST_USER, TEST_PASSWORD).status_code == 200
        source = meanwhile.get("/api/account").json()["password"]["source"]
        error_of(meanwhile.get("/api/rolls"), 503, "dataset_not_ready")
        hidden.rename(dataset.catalogue_db)
        back = meanwhile.get("/api/account")
        again = attempt(meanwhile, TEST_USER, NEW_PASSWORD)

    assert source == "settings_file"
    error_of(back, 401, "login_required")
    assert again.status_code == 200


def test_a_stored_password_the_login_cannot_read_refuses_every_session_and_login(
    app: Any, dataset: Settings
) -> None:
    """Fail closed: never fall back to the settings file's password."""
    unreadable = "scrypt:16:1:1:not-hex:not-hex-either"
    with logged_in(app) as client:
        with Catalogue.open(dataset.catalogue_db) as catalogue:
            catalogue.store_password(TEST_USER, unreadable, actor="web")
        refused = client.get("/api/rolls")
        login = attempt(client, TEST_USER, TEST_PASSWORD)

    error = error_of(refused, 500, "operation_failed")
    assert "catalogue" in error["message"]
    assert "reset-password" in error["hint"]
    error_of(login, 500, "operation_failed")
    assert unreadable not in refused.text + login.text
    assert app.state.login_throttle.failures == 0


def test_a_busy_catalogue_refuses_the_session_and_never_falls_back(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(self: Catalogue) -> None:
        raise CatalogueBusyError(
            "Couldn't use the catalogue: another process kept it locked.",
            hint="Wait for the other command to finish, then try again.",
        )

    with logged_in(app) as client:
        monkeypatch.setattr(Catalogue, "stored_password", busy)
        rolls = client.get("/api/rolls")
        progress = client.get("/api/progress")
        login = attempt(client, TEST_USER, TEST_PASSWORD)
        health = client.get("/api/health")

    error_of(rolls, 503, "catalogue_busy")
    error_of(progress, 503, "catalogue_busy")
    error_of(login, 503, "catalogue_busy")
    # The health check is open, so it reads no password, session or not.
    assert health.status_code == 200
    assert app.state.login_throttle.failures == 0


# --- who may change it -------------------------------------------------------------------------


def test_a_server_with_no_login_has_no_password_to_change(demo: Settings) -> None:
    with TestClient(create_app(demo, static_dir=None), base_url=BASE_URL) as client:
        account = client.get("/api/account")
        refused = change_password(client)

    assert account.json() == {
        "username": None,
        "login_required": False,
        "password": None,
        "password_rules": RULES,
    }
    error = error_of(refused, 409, "login_not_set_up")
    assert "no login" in error["message"]
    assert "IMAGE_ROLL_LOGIN_USER" in error["hint"]


def test_a_change_with_no_catalogue_is_refused_and_creates_none(tmp_path: Path) -> None:
    settings = with_login(Settings(photos_root=tmp_path / "photos"))
    with logged_in(create_app(settings, static_dir=None)) as client:
        account = client.get("/api/account")
        refused = change_password(client)

    assert account.json()["password"]["source"] == "settings_file"
    error_of(refused, 503, "dataset_not_ready")
    assert not settings.catalogue_db.exists()


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"}],
)
def test_pin_another_site_cannot_change_the_password(
    app: Any, dataset: Settings, headers: dict[str, str]
) -> None:
    with logged_in(app) as client:
        refused = change_password(client, **headers)

    error_of(refused, 403, "cross_site_request")
    assert stored(dataset) is None


def test_a_form_cannot_change_the_password(app: Any, dataset: Settings) -> None:
    with logged_in(app) as client:
        refused = client.post(
            "/api/account/password",
            data={"current": TEST_PASSWORD, "new": NEW_PASSWORD, "again": NEW_PASSWORD},
        )

    error_of(refused, 415, "unsupported_media_type")
    assert stored(dataset) is None


def test_a_refused_body_names_no_password(app: Any) -> None:
    with logged_in(app) as client:
        refused = client.post(
            "/api/account/password",
            json={
                "current": TEST_PASSWORD,
                "new": NEW_PASSWORD,
                "again": NEW_PASSWORD,
                "remember": True,
            },
        )

    error = error_of(refused, 422, "invalid_request")
    assert "remember" in error["message"]
    assert TEST_PASSWORD not in refused.text
    assert NEW_PASSWORD not in refused.text


# --- criterion 4: no secret in any answer or log line ----------------------------------------


def test_no_answer_and_no_log_line_holds_a_hash_the_secret_or_the_api_key(
    dataset: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    api_key = "immich-api-key-that-must-never-leave-the-server"
    settings = with_login(dataset, immich_server="http://127.0.0.1:9", immich_api_key=api_key)
    caplog.set_level("DEBUG")
    app = create_app(settings, static_dir=None)
    answers: list[httpx.Response] = []
    with logged_in(app) as client:
        answers.append(client.get("/api/account"))
        answers.append(client.get("/api/settings"))
        answers.append(change_password(client, current="wrong"))
        answers.append(change_password(client, new="short"))
        answers.append(change_password(client))
        answers.append(client.get("/api/account"))
        answers.append(client.get("/api/settings"))
    row = stored(settings)
    old, new = PasswordHash.parse(TEST_HASH), PasswordHash.parse(row.password_hash)

    seen = "\n".join(
        [answer.text for answer in answers]
        + [str(dict(answer.headers)) for answer in answers]
        + [caplog.text]
    )
    assert all(answer.status_code in (200, 401, 422) for answer in answers)
    for secret in (
        TEST_HASH,
        row.password_hash,
        old.key.hex(),
        old.salt.hex(),
        new.key.hex(),
        new.salt.hex(),
        TEST_SECRET,
        api_key,
        TEST_PASSWORD,
        NEW_PASSWORD,
    ):
        assert secret not in seen
