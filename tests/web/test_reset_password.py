"""``image-roll reset-password``: a new password from the server, for one that is forgotten.

It stores the hash in the catalogue as a change in the app does, so every session ends
at once, the running server's included (ADR-0016, docs/runbook.md §7.7).
"""

from __future__ import annotations

import getpass
import io
import os
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import image_roll.cli
from image_roll.catalogue.store import PASSWORD_CHANGED, PASSWORD_FORGOTTEN, Catalogue
from image_roll.config import (
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_PHOTOS_ROOT,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.web.app import create_app
from image_roll.web.passwords import PasswordHash
from tests.web.support import (
    BASE_URL,
    TEST_HASH,
    TEST_PASSWORD,
    TEST_SECRET,
    TEST_USER,
    error_of,
    logged_in,
)

RESET = "a reset pass phrase typed on the server"


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture
def env(dataset: Settings, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """The environment the web app of ``dataset`` reads, as the service user's would be."""
    for name in list(os.environ):
        if name.startswith("IMAGE_ROLL_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(dataset.photos_root))
    monkeypatch.setenv(ENV_LOGIN_USER, TEST_USER)
    monkeypatch.setenv(ENV_LOGIN_PASSWORD_HASH, TEST_HASH)
    monkeypatch.setenv(ENV_SESSION_SECRET, TEST_SECRET)
    return dataset


def attempt(client: TestClient, password: str) -> httpx.Response:
    response: httpx.Response = client.post(
        "/api/session", json={"username": TEST_USER, "password": password}
    )
    return response


def reset(monkeypatch: pytest.MonkeyPatch, typed: str, *argv: str) -> int:
    monkeypatch.setattr("sys.stdin", Piped(typed))
    return image_roll.cli.main(["reset-password", *argv])


def stored(settings: Settings) -> object:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.stored_password()


def events(settings: Settings, action: str) -> list[object]:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return [event for event in catalogue.events() if event.action == action]


# --- criterion 3 ------------------------------------------------------------------------------


def test_reset_password_sets_a_password_that_logs_in_and_ends_every_session(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(env, static_dir=None)
    with logged_in(app) as browser:
        assert browser.get("/api/rolls").status_code == 200

        assert reset(monkeypatch, RESET + "\n") == 0

        # The running server reads the catalogue at every check: no restart.
        ended = browser.get("/api/rolls")
    with TestClient(app, base_url=BASE_URL) as door:
        old = attempt(door, TEST_PASSWORD)
        new = attempt(door, RESET)
        account = door.get("/api/account").json()

    error_of(ended, 401, "login_required")
    error_of(old, 401, "login_failed")
    assert new.status_code == 200
    assert account["password"]["source"] == "catalogue"
    assert account["password"]["changed_by"] == "reset-password"
    out, err = capsys.readouterr()
    assert RESET not in out + err
    assert TEST_USER in out
    assert "every session has ended" in out
    (event,) = events(env, PASSWORD_CHANGED)
    assert event.actor == "reset-password"  # type: ignore[attr-defined]


def test_forget_gives_the_settings_files_password_back_and_ends_every_session(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert reset(monkeypatch, RESET + "\n") == 0
    capsys.readouterr()
    app = create_app(env, static_dir=None)
    with TestClient(app, base_url=BASE_URL) as browser:
        assert attempt(browser, RESET).status_code == 200

        assert reset(monkeypatch, "", "--forget") == 0

        ended = browser.get("/api/rolls")
        new = attempt(browser, RESET)
        old = attempt(browser, TEST_PASSWORD)
        account = browser.get("/api/account").json()

    error_of(ended, 401, "login_required")
    error_of(new, 401, "login_failed")
    assert old.status_code == 200
    assert account["password"]["source"] == "settings_file"
    assert stored(env) is None
    out, _ = capsys.readouterr()
    assert ENV_LOGIN_PASSWORD_HASH in out
    assert "every session made with the catalogue's password has ended" in out
    assert ENV_SESSION_SECRET in out
    (event,) = events(env, PASSWORD_FORGOTTEN)
    assert event.actor == "reset-password"  # type: ignore[attr-defined]


def test_forget_with_no_password_in_the_catalogue_changes_nothing_and_says_so(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert reset(monkeypatch, "", "--forget") == 0

    out, _ = capsys.readouterr()
    assert "Nothing changed" in out
    assert ENV_LOGIN_PASSWORD_HASH in out
    assert events(env, PASSWORD_FORGOTTEN) == []


# --- what it asks and what it refuses --------------------------------------------------------


def test_reset_password_asks_twice_at_a_terminal_and_never_echoes(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[str] = []

    def typed(prompt: str) -> str:
        asked.append(prompt)
        return RESET

    monkeypatch.setattr("sys.stdin", Terminal(""))
    monkeypatch.setattr(getpass, "getpass", typed)

    assert image_roll.cli.main(["reset-password"]) == 0

    out, err = capsys.readouterr()
    assert len(asked) == 2
    assert RESET not in out + err
    row = stored(env)
    assert PasswordHash.parse(row.password_hash).matches(RESET)  # type: ignore[attr-defined]


def test_reset_password_refuses_two_passwords_that_differ(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = iter([RESET, RESET + " but different"])
    monkeypatch.setattr("sys.stdin", Terminal(""))
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))

    assert image_roll.cli.main(["reset-password"]) == 1

    _, err = capsys.readouterr()
    assert "not the same" in err
    assert RESET not in err
    assert stored(env) is None


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("x" * 14 + "\n", "14 characters"),
        ("p" * 1025 + "\n", "1025 characters"),
        ("\n", "empty"),
        ("", "empty"),
    ],
)
def test_reset_password_refuses_a_password_the_app_would_refuse(
    env: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: str,
    said: str,
) -> None:
    assert reset(monkeypatch, typed) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("error: No password was reset: ")
    assert said in err
    assert stored(env) is None


def test_a_password_keeps_its_spaces(env: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    assert reset(monkeypatch, "  spaces around a long phrase  \n") == 0

    row = stored(env)
    hashed = PasswordHash.parse(row.password_hash)  # type: ignore[attr-defined]
    assert hashed.matches("  spaces around a long phrase  ")


def test_pin_reset_password_takes_no_password_as_an_argument(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An argument would stay in the shell's history and show in the process list."""
    monkeypatch.setattr("sys.stdin", Piped("unused\n"))

    for argv in (["reset-password", RESET], ["reset-password", "--password", RESET]):
        with pytest.raises(SystemExit) as stopped:
            image_roll.cli.main(argv)
        assert stopped.value.code == 2

    assert capsys.readouterr().out == ""
    assert stored(env) is None


def test_reset_password_without_a_login_says_there_is_none_to_reset(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in (ENV_LOGIN_USER, ENV_LOGIN_PASSWORD_HASH, ENV_SESSION_SECRET):
        monkeypatch.delenv(name)

    assert reset(monkeypatch, RESET + "\n") == 1

    _, err = capsys.readouterr()
    assert "no login" in err
    assert ENV_LOGIN_USER in err
    assert stored(env) is None


def test_reset_password_with_a_login_half_set_says_which_setting_is_missing(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(ENV_SESSION_SECRET)

    assert reset(monkeypatch, RESET + "\n") == 1

    assert ENV_SESSION_SECRET in capsys.readouterr().err
    assert stored(env) is None


def test_reset_password_with_no_catalogue_creates_none(
    env: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """An unmounted dataset stays empty: the password is never kept anywhere else."""
    elsewhere = tmp_path / "not-mounted"
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(elsewhere))

    assert reset(monkeypatch, RESET + "\n") == 1

    _, err = capsys.readouterr()
    assert "no catalogue" in err
    assert "image-roll init" in err
    assert not elsewhere.exists()


def test_reset_password_is_listed_in_the_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert image_roll.cli.main([]) == 2

    assert "reset-password" in capsys.readouterr().err
