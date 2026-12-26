"""The login: one user, a signed session cookie, and a gate in front of the API.

1. **Who.** One user name and one scrypt password hash, from the settings
   (:func:`login_from`). Once the password is changed, the catalogue's hash
   replaces the settings' (ADR-0016), and :meth:`Login.current` reads it at every
   check, so a change ends every other session through the cookie's stamp at once.
   A check always runs the same scrypt work, whether the user name is right or
   not, and compares both in constant time.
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
   refusal says how many seconds are left. A hold that refused any is logged
   once, when it is over, with how many.

``docs/api.md`` §1.2 states the same rules for the person running the server.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import logging
import math
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from image_roll.catalogue.models import StoredPassword
from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_ALLOWED_HOSTS,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.demo.login import DEMO_PASSWORD
from image_roll.errors import ConfigError, ImageRollError
from image_roll.web.errors import ApiError, error_response, expected_error
from image_roll.web.guard import ANY_HOST, host_name
from image_roll.web.passwords import PasswordHash
from image_roll.web.static import is_api_path

logger = logging.getLogger("image_roll.web")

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
#: The fewest characters a new password has (NIST SP 800-63B rev. 4, for a password that is
#: the only factor). No other rule: no kinds of character, no list. ADR-0016.
MIN_PASSWORD_CHARACTERS = 15
#: The most a new password has, and the longest one the login checks as typed.
MAX_PASSWORD_CHARACTERS = 1024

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


def length_problem(password: str) -> str | None:
    """Why a new password is refused for its length, or ``None``. It never repeats the password.

    Characters are Unicode code points, as NIST SP 800-63B counts them.
    """
    count = len(password)
    if count < MIN_PASSWORD_CHARACTERS:
        return (
            f"the new password has {_characters(count)}, and it needs at least "
            f"{MIN_PASSWORD_CHARACTERS}"
        )
    if count > MAX_PASSWORD_CHARACTERS:
        return (
            f"the new password has {_characters(count)}, and it may have at most "
            f"{MAX_PASSWORD_CHARACTERS}"
        )
    return None


def _characters(count: int) -> str:
    return "1 character" if count == 1 else f"{count} characters"


class PasswordSource(StrEnum):
    """Where the password that logs in now came from."""

    SETTINGS_FILE = "settings_file"  # IMAGE_ROLL_LOGIN_PASSWORD_HASH
    CATALOGUE = "catalogue"  # changed in the app or with reset-password (ADR-0016)


@dataclass(frozen=True, slots=True)
class Credentials:
    """The password that logs in now, and where it came from."""

    password: PasswordHash = field(repr=False)
    source: PasswordSource
    #: When and by what the catalogue's password was set. ``None`` for the settings file's.
    changed_at: datetime | None = None
    changed_by: str | None = None


class StoredPasswordError(ImageRollError):
    """The catalogue holds a password hash that cannot be read. No login is let through."""


def read_stored_password(path: Path) -> StoredPassword | None:
    """The password the catalogue at ``path`` holds. ``None`` when there is no catalogue file.

    Never creates a catalogue: on a dataset that is not mounted there is none, and
    the settings file's password applies. A catalogue that is there and cannot be
    read raises its error, and the caller lets nobody in.
    """
    if not path.is_file():
        return None
    with Catalogue.open(path) as catalogue:
        return catalogue.stored_password()


def _nothing_stored() -> StoredPassword | None:
    return None


@dataclass(frozen=True, slots=True)
class Login:
    """The one account, and what a session of it looks like."""

    user: str
    #: The settings file's password: the one that logs in until the catalogue holds another.
    password: PasswordHash = field(repr=False)
    secret: str = field(repr=False)
    #: Whether the cookie is marked ``Secure``: true when another machine can use a host name.
    secure: bool
    #: Reads the password the catalogue holds. It runs at every check, so it blocks.
    stored: Callable[[], StoredPassword | None] = field(
        default=_nothing_stored, repr=False, compare=False
    )

    def current(self) -> Credentials:
        """The password that logs in now. Reads the catalogue.

        Raises the catalogue's own error when it cannot be read, and
        :class:`StoredPasswordError` when its hash cannot be: neither falls back to
        the settings file's password.
        """
        return self.credentials(self.stored())

    def credentials(self, stored: StoredPassword | None) -> Credentials:
        """The password that logs in while the catalogue holds ``stored``.

        A password stored for another user name is not this account's, so the
        settings file's applies.
        """
        if stored is None or stored.user != self.user:
            return Credentials(self.password, PasswordSource.SETTINGS_FILE)
        try:
            password = PasswordHash.parse(stored.password_hash)
        except ValueError:
            raise StoredPasswordError(
                f"Couldn't check the password: the catalogue's password hash for {self.user} is "
                "not one this image-roll can read, so nobody can log in until it is replaced.",
                hint="Set a new password on the server with: image-roll reset-password. Or "
                "remove the catalogue's with: image-roll reset-password --forget, and the "
                "settings file's logs in again (docs/runbook.md §7.7).",
            ) from None
        return Credentials(password, PasswordSource.CATALOGUE, stored.changed_at, stored.changed_by)

    def stamp_for(self, credentials: Credentials) -> str:
        """What ties a session to this password and this secret. Changing either ends it."""
        return hmac.new(
            self.secret.encode(), credentials.password.encode().encode(), hashlib.sha256
        ).hexdigest()

    def check(self, username: str, password: str, credentials: Credentials | None = None) -> bool:
        """Whether this is the account. The password is hashed first, whoever asks.

        ``credentials`` is the password to check against, read now when left out. A
        login passes the same ones to :meth:`session`, so the session it starts is
        tied to the password it checked.
        """
        against = self.current() if credentials is None else credentials
        password_ok = against.password.matches(password)
        user_ok = _same(username, self.user)
        return user_ok and password_ok

    def session(self, now: float, credentials: Credentials | None = None) -> dict[str, Any]:
        """What the cookie of a session that starts now holds. Nothing in it is secret."""
        against = self.current() if credentials is None else credentials
        return {"user": self.user, "stamp": self.stamp_for(against), "since": int(now)}

    def claims(self, session: Mapping[str, Any], now: float) -> bool:
        """Whether a cookie's content has a session's shape, this user and time left.

        Reads nothing. :meth:`holds` adds the stamp, which needs the password.
        """
        user, stamp, since = session.get("user"), session.get("stamp"), session.get("since")
        if not isinstance(user, str) or not isinstance(stamp, str):
            return False
        if isinstance(since, bool) or not isinstance(since, int | float):
            return False
        if not _same(user, self.user):
            return False
        return now - since <= SESSION_LIFETIME_SECONDS

    def holds(
        self, session: Mapping[str, Any], now: float, credentials: Credentials | None = None
    ) -> bool:
        """Whether a cookie's content is a session of this account that has not run out.

        Its stamp must be the stamp of the password that logs in now, so a new
        password ends every session made before it.
        """
        if not self.claims(session, now):
            return False
        against = self.current() if credentials is None else credentials
        return _same(session["stamp"], self.stamp_for(against))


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
        stored=partial(read_stored_password, settings.catalogue_db),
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

    A cookie that claims a session is checked against the password that logs in
    now, which means a read of the catalogue, on a worker thread. A catalogue that
    cannot be read answers with its error: the gate never falls back to the
    settings file's password. The two open requests read nothing.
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
        if scope["type"] == "http" and is_open(scope["method"], scope["path"]):
            await self._app(scope, receive, send)
            return
        session = scope.get("session") or {}
        now = self._clock()
        held = False
        if self._login.claims(session, now):
            try:
                held = await run_in_threadpool(self._login.holds, session, now)
            except ImageRollError as error:
                if scope["type"] != "http":
                    await send({"type": "websocket.close", "code": 1011})
                    return
                await expected_error(Request(scope), error)(scope, receive, send)
                return
        if held:
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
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


@dataclass(frozen=True, slots=True)
class Attempted:
    """What a refused attempt was, in the words its refusal uses."""

    #: Completes "Couldn't ...".
    doing: str
    #: What the server does not do during a hold.
    paused: str
    #: What ends the hold.
    ends: str
    #: What stayed as it was.
    unchanged: str


LOGGING_IN = Attempted("log in", "takes no login", "a login that works", "No session was started.")
#: A password change checks the current password as a login: through the same count.
CHANGING_PASSWORD = Attempted(
    "change the password", "checks no password", "a right password", "The password is as it was."
)


class LoginThrottle:
    """One count of failed logins for the whole server, and the hold it earns.

    Attempts are checked one at a time. A failure that brings the count to
    :attr:`FREE_FAILURES` starts a hold of :attr:`FIRST_DELAY` seconds, and each
    further failure one of double that, up to :attr:`MAX_DELAY`. During a hold
    no attempt is checked, right or wrong: it is refused at once with the
    seconds left (:meth:`wait`), so a hold ties up no request. A refused
    attempt changes neither the count nor the hold. A success sets the count
    back to zero. A password change checks the current password through the
    same count (:data:`CHANGING_PASSWORD`).

    The rate of guesses is what it was when the server slept before each check:
    one per hold. ``clock`` is replaced in tests.

    A hold that refused attempts gets one line in the log once it is over: from a
    timer set by the first of them, or from the next attempt that is checked when
    that comes first. A flood therefore costs one number, one timer and one line.
    The line gives counts only, and a server that stops during the hold loses it.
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
        #: How many attempts the hold has refused, and the timer that logs them.
        self._refused = 0
        self._timer: asyncio.TimerHandle | None = None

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

    def _refuse_while_held(self, words: Attempted) -> None:
        wait = self.wait()
        if not wait:
            return
        self._refused += 1
        if self._timer is None:
            self._timer = asyncio.get_running_loop().call_later(wait, self._timer_ran)
        seconds = "1 second" if wait == 1 else f"{wait} seconds"
        raise ApiError(
            429,
            LOGIN_HELD,
            f"Couldn't {words.doing}: after {self.FREE_FAILURES} or more failed logins in a "
            f"row the server {words.paused} for another {seconds}, so this one was not "
            f"checked. {words.unchanged}",
            hint=f"Wait {seconds}, then try again. Each further failure doubles the wait, up "
            f"to {self.MAX_DELAY:.0f} seconds, and {words.ends} ends it.",
            details=self.told(wait),
            headers=self.headers(wait),
        )

    def _timer_ran(self) -> None:
        """Log the hold if it is over. A loop's timer can be a little early: then wait again."""
        wait = self.wait()
        if wait:
            self._timer = asyncio.get_running_loop().call_later(wait, self._timer_ran)
        else:
            self._log_refused()

    def _log_refused(self) -> None:
        """Write the one line of a hold that is over, if it refused any attempt.

        Runs before the next check, so the failures and the hold are still that hold's.
        """
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if not self._refused:
            return
        held = round(self.delay())
        logger.warning(
            "Refused %d login %s unchecked during a hold of %d %s, after %d failures in a row.",
            self._refused,
            "attempt" if self._refused == 1 else "attempts",
            held,
            "second" if held == 1 else "seconds",
            self.failures,
        )
        self._refused = 0

    async def attempt(
        self, check: Callable[[], Awaitable[bool]], *, words: Attempted = LOGGING_IN
    ) -> bool:
        """Run one password check in its turn, unless a hold runs: then refuse it unchecked.

        ``words`` names what was tried, for the refusals. A ``check`` that raises
        changes neither the count nor the hold.
        """
        self._refuse_while_held(words)
        if self._waiting >= self.MAX_WAITING:
            raise ApiError(
                429,
                LOGIN_BUSY,
                f"Couldn't {words.doing}: {self._waiting} login attempts are already waiting "
                "their turn on this server, so this one was not checked.",
                hint="Wait a few seconds, then try again.",
            )
        self._waiting += 1
        try:
            async with self._turn:
                # The attempt before this one may have failed and started a hold.
                self._refuse_while_held(words)
                self._log_refused()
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
