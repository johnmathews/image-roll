"""The one log line of a login hold that refused attempts (issue 30, ``docs/api.md`` §4.10)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from starlette.testclient import TestClient

from image_roll.config import Settings
from image_roll.web.app import create_app
from image_roll.web.auth import CHANGING_PASSWORD, LoginThrottle
from image_roll.web.errors import ApiError
from tests.web.support import BASE_URL, TEST_PASSWORD, TEST_USER


class Clock:
    """The throttle's clock, moved by hand. Nothing here waits for real time."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Timers:
    """The event loop's timers, kept in place of started, so a test runs them by hand."""

    def __init__(self) -> None:
        self.set: list[tuple[float, Callable[[], object]]] = []

    def call_later(self, delay: float, callback: Callable[[], object]) -> Any:
        entry = (delay, callback)
        self.set.append(entry)
        timers = self

        class Handle:
            def cancel(self) -> None:
                if entry in timers.set:
                    timers.set.remove(entry)

        return Handle()

    def run(self) -> None:
        """Run what is due, each once. What a callback sets waits for the next call."""
        due, self.set = self.set, []
        for _, callback in due:
            callback()


async def wrong() -> bool:
    return False


async def right() -> bool:
    return True


@pytest.fixture
def lines(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    caplog.set_level(logging.DEBUG, logger="image_roll.web")

    def read() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.name == "image_roll.web"]

    return read


def played(
    monkeypatch: pytest.MonkeyPatch,
    scene: Callable[[LoginThrottle, Clock, Timers], Awaitable[None]],
) -> None:
    """Run ``scene`` with a throttle that has just started its first hold, of 1 second."""

    async def scenario() -> None:
        clock, timers = Clock(), Timers()
        monkeypatch.setattr(
            asyncio.get_running_loop(), "call_later", timers.call_later, raising=False
        )
        throttle = LoginThrottle(clock=clock)
        for _ in range(LoginThrottle.FREE_FAILURES):
            await throttle.attempt(wrong)
        await scene(throttle, clock, timers)

    asyncio.run(scenario())


async def refused(throttle: LoginThrottle, times: int, **options: Any) -> None:
    for _ in range(times):
        with pytest.raises(ApiError) as caught:
            await throttle.attempt(right, **options)
        assert caught.value.code == "login_held"


def test_a_hold_nobody_comes_back_after_is_logged_once_when_it_ends(
    monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[str]]
) -> None:
    """A flood of 1000 sets one timer and writes one line."""

    async def scene(throttle: LoginThrottle, clock: Clock, timers: Timers) -> None:
        await refused(throttle, 1000)
        assert len(timers.set) == 1
        assert lines() == []
        clock.now += 1
        timers.run()
        assert timers.set == []

    played(monkeypatch, scene)

    assert lines() == [
        "Refused 1000 login attempts unchecked during a hold of 1 second, after 5 failures in a "
        "row."
    ]


def test_an_attempt_that_comes_before_the_timer_writes_the_line_and_stops_the_timer(
    monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[str]]
) -> None:
    async def scene(throttle: LoginThrottle, clock: Clock, timers: Timers) -> None:
        await refused(throttle, 1)
        clock.now += 1
        assert await throttle.attempt(right)
        assert timers.set == []

    played(monkeypatch, scene)

    assert lines() == [
        "Refused 1 login attempt unchecked during a hold of 1 second, after 5 failures in a row."
    ]


def test_each_hold_counts_its_own(
    monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[str]]
) -> None:
    """A password change checks the password through the same count, so it is counted too."""

    async def scene(throttle: LoginThrottle, clock: Clock, timers: Timers) -> None:
        await refused(throttle, 3)
        clock.now += 1
        assert not await throttle.attempt(wrong)  # the sixth failure: a hold of 2 seconds
        await refused(throttle, 2)
        await refused(throttle, 2, words=CHANGING_PASSWORD)
        clock.now += 2
        timers.run()

    played(monkeypatch, scene)

    assert lines() == [
        "Refused 3 login attempts unchecked during a hold of 1 second, after 5 failures in a row.",
        "Refused 4 login attempts unchecked during a hold of 2 seconds, after 6 failures in a row.",
    ]


def test_a_timer_that_fires_before_the_hold_is_over_waits_for_the_rest_of_it(
    monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[str]]
) -> None:
    """Two lines for one hold otherwise: a loop's timer can be a millisecond early."""

    async def scene(throttle: LoginThrottle, clock: Clock, timers: Timers) -> None:
        await refused(throttle, 1)
        clock.now += 0.999
        timers.run()
        assert lines() == []
        await refused(throttle, 1)
        assert len(timers.set) == 1
        clock.now += 0.001
        timers.run()

    played(monkeypatch, scene)

    assert [line.split(" unchecked")[0] for line in lines()] == ["Refused 2 login attempts"]


def test_a_hold_that_refused_nothing_is_not_logged(
    monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[str]]
) -> None:
    async def scene(throttle: LoginThrottle, clock: Clock, timers: Timers) -> None:
        assert timers.set == []
        clock.now += 1
        assert await throttle.attempt(right)

    played(monkeypatch, scene)

    assert lines() == []


def test_the_line_of_a_real_login_holds_no_password_user_name_or_session(
    shared: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    app = create_app(shared, static_dir=None)
    clock = Clock()
    app.state.login_throttle.clock = clock
    with TestClient(app, base_url=BASE_URL) as client:

        def attempt(username: str, password: str) -> int:
            body = {"username": username, "password": password}
            status: int = client.post("/api/session", json=body).status_code
            return status

        for _ in range(LoginThrottle.FREE_FAILURES):
            assert attempt("tried-user", "tried-password") == 401
        for _ in range(4):
            assert attempt("tried-user", "tried-password") == 429
        assert attempt(TEST_USER, TEST_PASSWORD) == 429
        clock.now += 1
        assert attempt(TEST_USER, TEST_PASSWORD) == 200
        cookie = client.cookies.get("image_roll_session")

    ours = [r.getMessage() for r in caplog.records if r.name == "image_roll.web"]
    assert [line for line in ours if line.startswith("Refused")] == [
        "Refused 5 login attempts unchecked during a hold of 1 second, after 5 failures in a row."
    ]
    assert cookie
    for secret in ("tried-user", "tried-password", TEST_USER, TEST_PASSWORD, cookie):
        assert all(secret not in line for line in ours)
