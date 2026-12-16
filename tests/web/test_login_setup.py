"""Setting the login up: what the server refuses to start with, and the commands around it."""

from __future__ import annotations

import getpass
import io
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

import image_roll.cli
from image_roll.config import (
    ENV_ALLOWED_HOSTS,
    ENV_LOCAL_PORT_ONLY,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_PHOTOS_ROOT,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.demo.login import (
    DEMO_PASSWORD,
    DEMO_PASSWORD_HASH,
    DEMO_USER,
    with_demo_login,
)
from image_roll.errors import ConfigError, ImageRollError
from image_roll.web import cli as web_cli
from image_roll.web.app import create_app
from image_roll.web.auth import login_from, loopback_only
from image_roll.web.passwords import PasswordHash, hash_password
from tests.web.support import (
    BASE_URL,
    TEST_HASH,
    TEST_PASSWORD,
    TEST_SECRET,
    TEST_USER,
    error_of,
    with_login,
)

ENV_NAMES = (ENV_LOGIN_USER, ENV_LOGIN_PASSWORD_HASH, ENV_SESSION_SECRET)


@pytest.fixture
def plain(tmp_path: Path) -> Settings:
    """Settings with no login, for this machine only. No test here opens the dataset."""
    return Settings(photos_root=tmp_path / "photos")


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Stand in for ``uvicorn.run`` and record what it was asked to serve."""
    calls: list[dict[str, Any]] = []

    def fake_run(app: Any, **options: Any) -> None:
        calls.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", fake_run)
    return calls


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """An environment with a photos root and no other image-roll setting."""
    import os

    for name in list(os.environ):
        if name.startswith("IMAGE_ROLL_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(tmp_path / "photos"))
    return monkeypatch


# --- which host names are this machine's own --------------------------------------------------


@pytest.mark.parametrize(
    "hosts",
    [
        ("localhost",),
        ("localhost", "127.0.0.1", "::1"),
        ("LOCALHOST", "[::1]", "127.0.0.1:8420", "localhost."),
        ("127.8.9.10",),
    ],
)
def test_this_machines_own_names(hosts: tuple[str, ...]) -> None:
    assert loopback_only(hosts)


@pytest.mark.parametrize(
    "hosts",
    [
        ("*",),
        ("localhost", "*"),
        ("photos.example.com",),
        ("localhost", "photos.example.com"),
        ("192.0.2.10",),
        ("0.0.0.0",),
        ("::",),
        ("fd7a::1",),
        ("localhost.example.com",),
        ("127.0.0.1.example.com",),
        ("app.localhost",),
        ("",),
        (),
    ],
)
def test_names_another_machine_could_use(hosts: tuple[str, ...]) -> None:
    assert not loopback_only(hosts)


# --- criterion 5: what the server refuses to start with ---------------------------------------


def test_no_login_on_this_machine_only_is_allowed(plain: Settings) -> None:
    assert login_from(plain) is None
    create_app(plain, static_dir=None)


@pytest.mark.parametrize("hosts", [("photos.example.com",), ("localhost", "192.0.2.10"), ("*",)])
def test_the_app_is_not_built_for_another_machine_without_a_login(
    plain: Settings, hosts: tuple[str, ...]
) -> None:
    """Acceptance criterion 5, at the one place every server is built."""
    with pytest.raises(ConfigError) as refused:
        create_app(replace(plain, allowed_hosts=hosts), static_dir=None)

    error = refused.value
    assert "was not started" in error.message
    assert "no login" in error.message
    assert hosts[-1] in error.message
    assert error.hint is not None
    for name in ENV_NAMES:
        assert name in error.hint
    assert "image-roll hash-password" in error.hint
    assert ENV_ALLOWED_HOSTS in error.hint


def test_serve_on_a_host_that_is_not_loopback_without_a_login_exits_with_the_hint(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """Acceptance criterion 5, through the command."""
    env.setenv(ENV_ALLOWED_HOSTS, "localhost,photos.example.com")

    code = image_roll.cli.main(["serve"])

    err = capsys.readouterr().err
    assert code == 1
    assert served == []
    assert err.startswith("error: The review app was not started")
    assert "photos.example.com" in err
    assert "image-roll hash-password" in err
    assert "Traceback" not in err


def test_serve_with_the_login_set_starts_on_that_host(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    env.setenv(ENV_ALLOWED_HOSTS, "127.0.0.1,photos.example.com")
    env.setenv(ENV_LOGIN_USER, TEST_USER)
    env.setenv(ENV_LOGIN_PASSWORD_HASH, TEST_HASH)
    env.setenv(ENV_SESSION_SECRET, TEST_SECRET)

    assert image_roll.cli.main(["serve"]) == 0

    err = capsys.readouterr().err
    assert len(served) == 1
    assert "needs a login" in err
    assert TEST_HASH not in err
    assert TEST_SECRET not in err
    with TestClient(served[0]["app"], base_url=BASE_URL) as client:
        error_of(client.get("/api/rolls"), 401, "login_required")


@pytest.mark.parametrize("given", [(0,), (1,), (2,), (0, 1), (0, 2), (1, 2)])
@pytest.mark.parametrize("hosts", [("localhost",), ("photos.example.com",)])
def test_a_login_that_is_half_set_up_is_refused_and_the_missing_settings_named(
    plain: Settings, given: tuple[int, ...], hosts: tuple[str, ...]
) -> None:
    values = (TEST_USER, TEST_HASH, TEST_SECRET)
    fields = ("login_user", "login_password_hash", "session_secret")
    some: dict[str, Any] = {fields[index]: values[index] for index in given}
    settings = replace(plain, allowed_hosts=hosts, **some)

    with pytest.raises(ConfigError) as refused:
        create_app(settings, static_dir=None)

    error = refused.value
    assert "half set up" in error.message
    for index, name in enumerate(ENV_NAMES):
        assert (name in error.message) == (index not in given)
    assert error.hint is not None
    assert TEST_HASH not in str(error)
    assert TEST_SECRET not in str(error)


@pytest.mark.parametrize("value", ["demo-password", "scrypt:16:1:1:zz:zz", TEST_PASSWORD])
def test_a_hash_that_is_no_hash_is_refused_without_repeating_it(
    plain: Settings, value: str
) -> None:
    """A person may paste the password where the hash goes. It must not come back in an error."""
    with pytest.raises(ConfigError) as refused:
        create_app(with_login(plain, login_password_hash=value), static_dir=None)

    error = refused.value
    assert ENV_LOGIN_PASSWORD_HASH in error.message
    assert value not in str(error)
    assert "image-roll hash-password" in (error.hint or "")


@pytest.mark.parametrize("secret", ["short", "a" * 31])
def test_a_session_secret_shorter_than_32_characters_is_refused(
    plain: Settings, secret: str
) -> None:
    with pytest.raises(ConfigError) as refused:
        create_app(with_login(plain, session_secret=secret), static_dir=None)

    error = refused.value
    assert ENV_SESSION_SECRET in error.message
    assert "32" in error.message
    assert secret not in str(error)
    assert "openssl rand -hex 32" in (error.hint or "")


def test_a_32_character_secret_is_enough(plain: Settings) -> None:
    create_app(with_login(plain, session_secret="a" * 32), static_dir=None)


# --- the demo login ----------------------------------------------------------------------------


def test_the_demo_login_is_the_standard_one() -> None:
    assert (DEMO_USER, DEMO_PASSWORD) == ("demo", "demo-password")
    stored = PasswordHash.parse(DEMO_PASSWORD_HASH)
    assert stored.matches(DEMO_PASSWORD)
    assert not stored.matches("demo")


def test_with_the_demo_login_a_server_on_this_machine_takes_demo_and_demo_password(
    demo: Settings,
) -> None:
    """The mechanism the demo and the end-to-end fixtures turn on in W12."""
    settings = with_demo_login(demo)

    with TestClient(create_app(settings, static_dir=None), base_url=BASE_URL) as client:
        error_of(client.get("/api/rolls"), 401, "login_required")
        error_of(
            client.post("/api/session", json={"username": "demo", "password": "demo"}),
            401,
            "login_failed",
        )
        response = client.post(
            "/api/session", json={"username": "demo", "password": "demo-password"}
        )
        rolls = client.get("/api/rolls")

    assert response.json() == {"username": "demo", "login_required": True}
    assert len(rolls.json()["rolls"]) == 1


def test_each_demo_server_makes_its_own_session_secret(plain: Settings) -> None:
    first = with_demo_login(plain)
    second = with_demo_login(plain)

    assert first.session_secret != second.session_secret
    assert len(first.session_secret or "") >= 32
    assert (first.session_secret or "") not in repr(first)


def test_the_demo_login_does_not_replace_a_login_that_is_set(plain: Settings) -> None:
    with pytest.raises(ConfigError) as refused:
        with_demo_login(replace(plain, login_user="someone"))

    assert "--demo-login" in refused.value.message
    assert ENV_LOGIN_USER in refused.value.message


@pytest.mark.parametrize("hosts", [("photos.example.com",), ("localhost", "192.0.2.10"), ("*",)])
def test_the_demo_password_is_refused_when_another_machine_can_use_the_name(
    plain: Settings, hosts: tuple[str, ...]
) -> None:
    """The demo password is public, so it is for a server on this machine only."""
    by_flag = with_demo_login(replace(plain, allowed_hosts=hosts))
    by_hand = with_login(
        replace(plain, allowed_hosts=hosts),
        login_user="john",
        login_password_hash=hash_password(DEMO_PASSWORD, n=16, r=1, p=1).encode(),
    )

    for settings in (by_flag, by_hand):
        with pytest.raises(ConfigError) as refused:
            create_app(settings, static_dir=None)

        error = refused.value
        assert "demo password" in error.message
        assert hosts[-1] in error.message
        assert "image-roll hash-password" in (error.hint or "")


def test_the_demo_password_under_another_user_name_is_fine_on_this_machine(
    plain: Settings,
) -> None:
    settings = with_login(
        plain, login_password_hash=hash_password(DEMO_PASSWORD, n=16, r=1, p=1).encode()
    )

    create_app(settings, static_dir=None)


def test_serve_with_demo_login_serves_the_demo_login(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_roll.cli.main(["serve", "--demo-login"]) == 0

    err = capsys.readouterr().err
    assert "demo" in err
    assert "demo-password" in err
    with TestClient(served[0]["app"], base_url=BASE_URL) as client:
        error_of(client.get("/api/rolls"), 401, "login_required")
        response = client.post(
            "/api/session", json={"username": "demo", "password": "demo-password"}
        )
        assert response.status_code == 200


def test_serve_with_demo_login_on_a_host_that_is_not_loopback_exits(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    env.setenv(ENV_ALLOWED_HOSTS, "photos.example.com")

    assert image_roll.cli.main(["serve", "--demo-login"]) == 1

    err = capsys.readouterr().err
    assert served == []
    assert "demo password" in err
    assert "photos.example.com" in err


def test_without_the_flag_serve_on_this_machine_has_no_login_and_says_so(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """What the front end's end-to-end tests start, unchanged in this unit."""
    assert image_roll.cli.main(["serve", "--host", "127.0.0.1", "--port", "8431"]) == 0

    err = capsys.readouterr().err
    assert "no login" in err
    assert "listens on" not in err
    with TestClient(served[0]["app"], base_url=BASE_URL) as client:
        assert client.get("/api/session").json() == {"username": None, "login_required": False}


def test_serve_with_no_login_on_every_address_is_refused_with_the_two_ways_on(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0020: the host-name check is no wall around a port, so an open port is refused."""
    code = image_roll.cli.main(["serve", "--host", "0.0.0.0"])

    err = capsys.readouterr().err
    assert code == 1
    assert served == []
    assert err.startswith("error: The review app was not started")
    assert "0.0.0.0" in err
    assert "anyone who can reach" in err
    assert "read the photos and approve a roll" in err
    for name in (*ENV_NAMES, f"{ENV_LOCAL_PORT_ONLY}=1"):
        assert name in err
    assert "-p 127.0.0.1:8420:8420" in err
    assert "Traceback" not in err


def test_serve_with_no_login_on_every_address_starts_when_the_port_is_this_machines_only(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """What the container image does when run with -e IMAGE_ROLL_LOCAL_PORT_ONLY=1."""
    env.setenv(ENV_LOCAL_PORT_ONLY, "1")

    assert image_roll.cli.main(["serve", "--host", "0.0.0.0", "--port", "8432"]) == 0

    err = capsys.readouterr().err
    assert len(served) == 1
    assert (served[0]["host"], served[0]["port"]) == ("0.0.0.0", 8432)
    assert "warning:" not in err
    assert "note: the API has no login and listens on 0.0.0.0" in err
    assert f"{ENV_LOCAL_PORT_ONLY}=1" in err
    with TestClient(served[0]["app"], base_url=BASE_URL) as client:
        assert client.get("/api/session").json() == {"username": None, "login_required": False}


def test_serve_with_the_demo_login_on_every_address_is_refused(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    """The demo password is public, so its login keeps no one out of an open port."""
    code = image_roll.cli.main(["serve", "--demo-login", "--host", "0.0.0.0"])

    err = capsys.readouterr().err
    assert code == 1
    assert served == []
    assert err.startswith("error: The review app was not started")
    assert "demo password" in err
    assert "0.0.0.0" in err
    assert f"{ENV_LOCAL_PORT_ONLY}=1" in err
    assert "Traceback" not in err


def test_serve_with_the_demo_password_hash_on_every_address_is_refused(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    env.setenv(ENV_LOGIN_USER, TEST_USER)
    env.setenv(ENV_LOGIN_PASSWORD_HASH, DEMO_PASSWORD_HASH)
    env.setenv(ENV_SESSION_SECRET, TEST_SECRET)

    assert image_roll.cli.main(["serve", "--host", "0.0.0.0"]) == 1

    assert served == []
    assert "demo password" in capsys.readouterr().err


def test_serve_with_the_demo_login_on_every_address_starts_when_the_port_is_this_machines_only(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    env.setenv(ENV_LOCAL_PORT_ONLY, "1")

    assert image_roll.cli.main(["serve", "--demo-login", "--host", "0.0.0.0"]) == 0

    err = capsys.readouterr().err
    assert len(served) == 1
    assert "needs the demo login" in err
    with TestClient(served[0]["app"], base_url=BASE_URL) as client:
        error_of(client.get("/api/rolls"), 401, "login_required")


def test_serve_with_a_login_on_every_address_needs_no_setting(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    env.setenv(ENV_LOGIN_USER, TEST_USER)
    env.setenv(ENV_LOGIN_PASSWORD_HASH, TEST_HASH)
    env.setenv(ENV_SESSION_SECRET, TEST_SECRET)

    assert image_roll.cli.main(["serve", "--host", "0.0.0.0"]) == 0

    err = capsys.readouterr().err
    assert len(served) == 1
    assert "needs a login" in err
    assert ENV_LOCAL_PORT_ONLY not in err


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_serve_with_no_login_on_a_loopback_address_needs_no_setting(
    env: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
    host: str,
) -> None:
    assert image_roll.cli.main(["serve", "--host", host]) == 0

    err = capsys.readouterr().err
    assert len(served) == 1
    assert ENV_LOCAL_PORT_ONLY not in err


def test_serve_with_a_local_port_setting_that_is_not_1_is_refused(
    env: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    env.setenv(ENV_LOCAL_PORT_ONLY, "yes")

    assert image_roll.cli.main(["serve", "--host", "0.0.0.0"]) == 1

    err = capsys.readouterr().err
    assert served == []
    assert err.startswith(f"error: {ENV_LOCAL_PORT_ONLY} is set to 'yes'")
    assert f"{ENV_LOCAL_PORT_ONLY}=1" in err


# --- image-roll hash-password --------------------------------------------------------------------


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_hash_password_reads_the_password_from_standard_input_and_prints_the_hash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", Piped("a long pass phrase\n"))

    assert image_roll.cli.main(["hash-password"]) == 0

    out, err = capsys.readouterr()
    (line,) = out.splitlines()
    stored = PasswordHash.parse(line)
    assert stored.matches("a long pass phrase")
    assert (stored.n, stored.r, stored.p) == (2**15, 8, 1)
    assert "a long pass phrase" not in out + err
    assert ENV_LOGIN_PASSWORD_HASH in err


def test_hash_password_needs_no_photos_root(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """It runs before the settings file is written, as the runbook has it."""
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)
    monkeypatch.setattr("sys.stdin", Piped("a long pass phrase"))

    assert image_roll.cli.main(["hash-password"]) == 0
    assert capsys.readouterr().out.startswith("scrypt:")


def test_hash_password_takes_no_password_as_an_argument(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An argument would stay in the shell's history and show in the process list."""
    monkeypatch.setattr("sys.stdin", Piped("unused\n"))

    for argv in (["hash-password", "hunter2"], ["hash-password", "--password", "hunter2"]):
        with pytest.raises(SystemExit) as stopped:
            image_roll.cli.main(argv)
        assert stopped.value.code == 2

    assert capsys.readouterr().out == ""


def test_hash_password_asks_twice_at_a_terminal_and_never_echoes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[str] = []

    def typed(prompt: str) -> str:
        asked.append(prompt)
        return "typed at the prompt"

    monkeypatch.setattr("sys.stdin", Terminal(""))
    monkeypatch.setattr(getpass, "getpass", typed)

    assert image_roll.cli.main(["hash-password"]) == 0

    out, err = capsys.readouterr()
    assert len(asked) == 2
    assert PasswordHash.parse(out.strip()).matches("typed at the prompt")
    assert "typed at the prompt" not in out + err


def test_hash_password_refuses_two_passwords_that_differ(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = iter(["one password", "another password"])
    monkeypatch.setattr("sys.stdin", Terminal(""))
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))

    assert image_roll.cli.main(["hash-password"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "not the same" in err
    assert "one password" not in err


@pytest.mark.parametrize("typed", ["", "\n", "\r\n"])
def test_hash_password_refuses_an_empty_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], typed: str
) -> None:
    monkeypatch.setattr("sys.stdin", Piped(typed))

    assert image_roll.cli.main(["hash-password"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "empty" in err


def test_hash_password_says_when_the_password_is_the_demo_one_or_short(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", Piped("demo-password\n"))
    assert image_roll.cli.main(["hash-password"]) == 0
    out, demo_err = capsys.readouterr()
    assert PasswordHash.parse(out.strip()).matches("demo-password")

    monkeypatch.setattr("sys.stdin", Piped("short\n"))
    assert image_roll.cli.main(["hash-password"]) == 0
    _, short_err = capsys.readouterr()

    assert "demo password" in demo_err
    assert "15 characters" in short_err
    assert "15 characters" not in demo_err


def test_a_password_keeps_its_spaces(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", Piped("  spaces around  \n"))

    image_roll.cli.main(["hash-password"])

    stored = PasswordHash.parse(capsys.readouterr().out.strip())
    assert stored.matches("  spaces around  ")
    assert not stored.matches("spaces around")


def test_the_commands_are_listed_in_the_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert image_roll.cli.main([]) == 2

    err = capsys.readouterr().err
    assert "hash-password" in err
    assert "serve" in err


def test_an_expected_error_of_a_command_without_settings_is_printed_not_raised(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(args: Any) -> int:
        raise ImageRollError("No hash was made: a made-up failure.", hint="Do it again.")

    monkeypatch.setattr(web_cli, "run_hash_password", fail)
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)

    assert image_roll.cli.main(["hash-password"]) == 1
    assert "error: No hash was made: a made-up failure.\n  Do it again." in capsys.readouterr().err
