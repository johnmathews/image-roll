"""The login: one user, a signed session cookie, and a gate in front of the API.

1. **Who.** One user name and one scrypt password hash, from the settings
   (:func:`login_from`). A check always runs the same scrypt work, whether the
   user name is right or not, and compares both in constant time.
2. **Which requests.** :class:`LoginGate`, a middleware beside
   :class:`~image_roll.web.guard.RequestGuard`: every path under ``/api`` needs
   a session, except ``GET /api/health`` and ``POST /api/session``. Pages and
   the front end's files are not under ``/api``, so the login screen loads.
3. **When.** With the three settings set. With none set the API answers
   without a login, and only while every allowed host name is this machine's
   own. Otherwise :func:`login_from` refuses, and the server does not start.
4. **How often.** :class:`LoginThrottle`: one counter for the whole server.
   From the fifth failure in a row the server takes no login for a while,
   doubling to a cap. An attempt in that time is refused unchecked, and every
   refusal says how many seconds are left.

``docs/api.md`` §1.2 states the same rules for the person running the server.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import math
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from image_roll.config import (
    ENV_ALLOWED_HOSTS,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.demo.login import DEMO_PASSWORD
from image_roll.errors import ConfigError
from image_roll.web.errors import ApiError, error_response
from image_roll.web.guard import ANY_HOST, host_name
from image_roll.web.passwords import PasswordHash
from image_roll.web.static import is_api_path

LOGIN_REQUIRED = "login_required"
LOGIN_FAILED = "login_failed"
LOGIN_BUSY = "login_busy"
LOGIN_HELD = "login_held"

SESSION_COOKIE = "image_roll_session"
#: The cookie goes with requests for the API only. Pages and their files never carry it.
COOKIE_PATH = "/api"
SESSION_PATH = "/api/session"
HEALTH_PATH = "/api/health"
#: The cookie's age. Every response renews it, so this is how long a session lasts unused.
SESSION_IDLE_SECONDS = 7 * 24 * 3600
#: How long after the login a session ends, however much it is used.
SESSION_LIFETIME_SECONDS = 30 * 24 * 3600
#: The shortest session secret taken. ``openssl rand -hex 32`` gives 64 characters.
MIN_SECRET_CHARACTERS = 32

_NOT_STARTED = "The review app was not started"
_HOW = (
    f"Set {ENV_LOGIN_USER}, {ENV_LOGIN_PASSWORD_HASH} (make it with: image-roll hash-password) "
    f"and {ENV_SESSION_SECRET} (make it with: openssl rand -hex 32) in the settings. "
    "docs/runbook.md §4 has the steps."
)


def is_loopback(host: str) -> bool:
    """Whether a host name or address can only ever mean this machine."""
    name = host_name(host)
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def loopback_only(hosts: Iterable[str]) -> bool:
    """Whether every allowed host is this machine's own. An empty list and ``*`` are not."""
    names = list(hosts)
    return bool(names) and all(is_loopback(name) for name in names)


def is_open(method: str, path: str) -> bool:
    """The two requests a server with a login answers without a session."""
    if path == HEALTH_PATH:
        return method in ("GET", "HEAD")
    return path == SESSION_PATH and method == "POST"


def _same(a: str, b: str) -> bool:
    """Compare two strings in a time that depends on neither's content or length."""
    return hmac.compare_digest(
        hashlib.sha256(a.encode("utf-8", "surrogatepass")).digest(),
        hashlib.sha256(b.encode("utf-8", "surrogatepass")).digest(),
    )


@dataclass(frozen=True, slots=True)
class Login:
    """The one account, and what a session of it looks like."""

    user: str
    password: PasswordHash = field(repr=False)
    secret: str = field(repr=False)
    #: Whether the cookie is marked ``Secure``: true when another machine can use a host name.
    secure: bool

    @property
    def stamp(self) -> str:
        """What ties a session to this password and this secret. Changing either ends it."""
        return hmac.new(
            self.secret.encode(), self.password.encode().encode(), hashlib.sha256
        ).hexdigest()

    def check(self, username: str, password: str) -> bool:
        """Whether this is the account. The password is hashed first, whoever asks."""
        password_ok = self.password.matches(password)
        user_ok = _same(username, self.user)
        return user_ok and password_ok

    def session(self, now: float) -> dict[str, Any]:
        """What the cookie of a session that starts now holds. Nothing in it is secret."""
        return {"user": self.user, "stamp": self.stamp, "since": int(now)}

    def holds(self, session: Mapping[str, Any], now: float) -> bool:
        """Whether a cookie's content is a session of this account that has not run out."""
        user, stamp, since = session.get("user"), session.get("stamp"), session.get("since")
        if not isinstance(user, str) or not isinstance(stamp, str):
            return False
        if isinstance(since, bool) or not isinstance(since, int | float):
            return False
        if not (_same(user, self.user) and _same(stamp, self.stamp)):
            return False
        return now - since <= SESSION_LIFETIME_SECONDS


def login_from(settings: Settings) -> Login | None:
    """The login the settings ask for, or ``None`` for a server that needs none.

    Raises :class:`ConfigError` for anything that would leave the app open to
    another machine: no login behind a name that is not this machine's own, a
    login that is half set, a hash that cannot be read, a short secret, and
    the public demo password.
    """
    given = {
        ENV_LOGIN_USER: settings.login_user,
        ENV_LOGIN_PASSWORD_HASH: settings.login_password_hash,
        ENV_SESSION_SECRET: settings.session_secret,
    }
    missing = [name for name, value in given.items() if not value]
    local = loopback_only(settings.allowed_hosts)
    others = _other_machines(settings.allowed_hosts)
    if len(missing) == len(given):
        if local:
            return None
        raise ConfigError(
            f"{_NOT_STARTED}: it would answer to {others} with no login, so anyone who can "
            "reach it could approve a roll, which deletes every shot not marked keep.",
            hint=f"{_HOW} Or leave {ENV_ALLOWED_HOSTS} at this machine's own names "
            "(localhost, 127.0.0.1, ::1) to run it with no login.",
        )
    if missing:
        raise ConfigError(
            f"{_NOT_STARTED}: the login is half set up. {' and '.join(missing)} "
            f"{'is' if len(missing) == 1 else 'are'} not set, and the login needs all three "
            "settings.",
            hint=_HOW,
        )
    assert settings.login_user and settings.login_password_hash and settings.session_secret
    try:
        password = PasswordHash.parse(settings.login_password_hash)
    except ValueError as reason:
        raise ConfigError(
            f"{_NOT_STARTED}: {ENV_LOGIN_PASSWORD_HASH} is not a password hash it can read: "
            f"{reason}.",
            hint="Set it to the line this command prints, whole and unchanged: image-roll "
            "hash-password. The setting takes the hash, never the password itself.",
        ) from None
    if len(settings.session_secret) < MIN_SECRET_CHARACTERS:
        raise ConfigError(
            f"{_NOT_STARTED}: {ENV_SESSION_SECRET} is {len(settings.session_secret)} characters "
            f"long, and a secret that signs sessions needs {MIN_SECRET_CHARACTERS} or more.",
            hint="Make one with: openssl rand -hex 32",
        )
    if not local and password.matches(DEMO_PASSWORD):
        raise ConfigError(
            f"{_NOT_STARTED}: the login's password is the demo password, which is public, and "
            f"the app would answer to {others}.",
            hint="Make a hash of a password of your own with: image-roll hash-password. The "
            f"demo login is for a server that answers to this machine's own names only "
            f"({ENV_ALLOWED_HOSTS}).",
        )
    return Login(
        user=settings.login_user,
        password=password,
        secret=settings.session_secret,
        secure=not local,
    )


def _other_machines(hosts: Iterable[str]) -> str:
    """The allowed hosts that are not this machine's own, for a message."""
    names = [name for name in hosts if not is_loopback(name)]
    if ANY_HOST in names:
        return f"any host name ({ANY_HOST})"
    return ", ".join(names) or "no host name at all"


class LoginGate:
    """ASGI middleware: refuse a request under ``/api`` that carries no session.

    It sits inside the session middleware, which has read the cookie into
    ``scope["session"]``, and inside :class:`~image_roll.web.guard.RequestGuard`,
    whose host and origin checks have already passed. It answers before any
    route runs, so no body is read for a caller who has not logged in.
    """

    def __init__(
        self, app: ASGIApp, *, login: Login, clock: Callable[[], float] = time.time
    ) -> None:
        self._app = app
        self._login = login
        self._clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or not is_api_path(scope["path"]):
            await self._app(scope, receive, send)
            return
        if self._login.holds(scope.get("session") or {}, self._clock()):
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        if is_open(scope["method"], scope["path"]):
            await self._app(scope, receive, send)
            return
        await _login_required(scope["method"], scope["path"])(scope, receive, send)


def _login_required(method: str, path: str) -> JSONResponse:
    return error_response(
        401,
        LOGIN_REQUIRED,
        f"The request {method} {path[:80]} was not answered: it carries no login, or its "
        "session has ended. Nothing was done.",
        "Log in on the review app's login page, then try again. A script logs in with "
        f"POST {SESSION_PATH}.",
    )


class LoginThrottle:
    """One count of failed logins for the whole server, and the hold it earns.

    Attempts are checked one at a time. A failure that brings the count to
    :attr:`FREE_FAILURES` starts a hold of :attr:`FIRST_DELAY` seconds, and each
    further failure one of double that, up to :attr:`MAX_DELAY`. During a hold
    no attempt is checked, right or wrong: it is refused at once with the
    seconds left (:meth:`wait`), so a hold ties up no request. A refused
    attempt changes neither the count nor the hold. A success sets the count
    back to zero.

    The rate of guesses is what it was when the server slept before each check:
    one per hold. ``clock`` is replaced in tests.
    """

    FREE_FAILURES = 5
    FIRST_DELAY = 1.0
    MAX_DELAY = 30.0
    #: How many attempts may wait for the one being checked. One more is turned away.
    MAX_WAITING = 8

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.failures = 0
        self._held_until: float | None = None
        self._waiting = 0
        self._turn = asyncio.Lock()

    def delay(self) -> float:
        """The seconds of hold that the failures so far have earned."""
        over = self.failures - self.FREE_FAILURES
        if over < 0:
            return 0.0
        return min(self.MAX_DELAY, self.FIRST_DELAY * 2.0 ** min(over, 32))

    def wait(self) -> int:
        """Whole seconds until an attempt is checked again, rounded up. 0 when one is now.

        Rounded up, so a caller who waits this long is never early.
        """
        if self._held_until is None:
            return 0
        return max(0, math.ceil(self._held_until - self.clock()))

    def told(self, wait: int) -> dict[str, int]:
        """What every refused login carries: the wait, and the failures that start one.

        Neither depends on what the attempt sent, so neither says anything about it.
        """
        return {"retry_after_seconds": wait, "failures_before_wait": self.FREE_FAILURES}

    @staticmethod
    def headers(wait: int) -> dict[str, str]:
        """``Retry-After`` while a hold runs, for a caller that reads headers."""
        return {"Retry-After": str(wait)} if wait else {}

    def _refuse_while_held(self) -> None:
        wait = self.wait()
        if not wait:
            return
        seconds = "1 second" if wait == 1 else f"{wait} seconds"
        raise ApiError(
            429,
            LOGIN_HELD,
            f"Couldn't log in: after {self.FREE_FAILURES} or more failed logins in a row the "
            f"server takes no login for another {seconds}, so this one was not checked. No "
            "session was started.",
            hint=f"Wait {seconds}, then try again. Each further failure doubles the wait, up "
            f"to {self.MAX_DELAY:.0f} seconds, and a login that works ends it.",
            details=self.told(wait),
            headers=self.headers(wait),
        )

    async def attempt(self, check: Callable[[], Awaitable[bool]]) -> bool:
        """Run one login check in its turn, unless a hold runs: then refuse it unchecked."""
        self._refuse_while_held()
        if self._waiting >= self.MAX_WAITING:
            raise ApiError(
                429,
                LOGIN_BUSY,
                f"Couldn't log in: {self._waiting} login attempts are already waiting their "
                "turn on this server, so this one was not checked.",
                hint="Wait a few seconds, then try again.",
            )
        self._waiting += 1
        try:
            async with self._turn:
                # The attempt before this one may have failed and started a hold.
                self._refuse_while_held()
                passed = await check()
                if passed:
                    self.failures = 0
                    self._held_until = None
                else:
                    self.failures += 1
                    earned = self.delay()
                    self._held_until = self.clock() + earned if earned else None
                return passed
        finally:
            self._waiting -= 1
