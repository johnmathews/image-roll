"""The account and the server's settings: ``/api/account`` and ``/api/settings``.

:func:`install_account` adds three routes (``docs/api.md`` §4.12 and §4.13):

1. ``GET /api/account``: the login's user, where the password that logs in came
   from (the settings file, or the catalogue once it was changed) and when it was
   changed.
2. ``POST /api/account/password``: change the password. The new hash goes into
   the catalogue (ADR-0016). The cookie's stamp is an HMAC of the hash, so every
   other session ends at once, and this browser gets a new cookie in the same
   answer. The current password is checked through the login's own count of
   failures, so the form is no way round its wait.
3. ``GET /api/settings``: what the server runs with, each fact with the setting
   that changes it, and whether Immich answered just now.

No answer and no log line holds a password, a hash, the session secret or the
Immich API key.
"""

from __future__ import annotations

import http.client
import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

import image_roll
from image_roll.catalogue.models import REJECT_RETENTION
from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_IMMICH_API_KEY,
    ENV_IMMICH_SERVER,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_PHOTOS_ROOT,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.search.docs import docs_server_fact
from image_roll.web.auth import (
    CHANGING_PASSWORD,
    MAX_PASSWORD_CHARACTERS,
    MIN_PASSWORD_CHARACTERS,
    SESSION_IDLE_SECONDS,
    SESSION_LIFETIME_SECONDS,
    Credentials,
    Login,
    LoginThrottle,
    length_problem,
)
from image_roll.web.errors import ApiError
from image_roll.web.guard import require_json
from image_roll.web.passwords import hash_password

logger = logging.getLogger("image_roll.web")

type Json = dict[str, Any]

ACCOUNT_PATH = "/api/account"
PASSWORD_PATH = "/api/account/password"
SETTINGS_PATH = "/api/settings"

#: Who a change made on the Profile page is logged as, in the catalogue.
WEB_ACTOR = "web"
#: How long the settings wait for Immich to answer, in seconds: long enough for a server on
#: the network, short enough for a page that waits for the answer.
IMMICH_TIMEOUT = 2.0
#: What Immich answers at this path when it is up. It needs no API key.
IMMICH_PING_PATH = "/api/server/ping"

CURRENT_WRONG = "current_password_wrong"
PASSWORD_EMPTY = "password_empty"
PASSWORD_TOO_SHORT = "password_too_short"
PASSWORD_TOO_LONG = "password_too_long"
PASSWORDS_DIFFER = "passwords_differ"

_UNCHANGED = "The password is as it was."
_DAY = 24 * 60 * 60


class PasswordBody(BaseModel):
    """What a password change sends. Lengths are checked by hand, so no error quotes one."""

    model_config = ConfigDict(extra="forbid")

    current: str = Field(repr=False)
    new: str = Field(repr=False)
    again: str = Field(repr=False)


def password_rules() -> Json:
    """The rules a new password meets: a length, and nothing else (NIST SP 800-63B)."""
    return {"min_characters": MIN_PASSWORD_CHARACTERS, "max_characters": MAX_PASSWORD_CHARACTERS}


def account_state(login: Login | None, credentials: Credentials | None) -> Json:
    """What ``GET /api/account`` answers. No hash: only where the password came from."""
    if login is None or credentials is None:
        return {
            "username": None,
            "login_required": False,
            "password": None,
            "password_rules": password_rules(),
        }
    changed_at = credentials.changed_at
    return {
        "username": login.user,
        "login_required": True,
        "password": {
            "source": credentials.source.value,
            "changed_at": None if changed_at is None else changed_at.isoformat(),
            "changed_by": credentials.changed_by,
        },
        "password_rules": password_rules(),
    }


def _refused(status: int, code: str, why: str, hint: str, **details: Any) -> ApiError:
    return ApiError(
        status,
        code,
        f"Couldn't change the password: {why}. {_UNCHANGED}",
        hint=hint,
        details=details or None,
    )


def _listed(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def check_new_password(body: PasswordBody) -> None:
    """Refuse a change the server would refuse whatever the current password: in this order.

    Empty fields, then the new password's length, then whether the two new
    passwords are the same. None of these checks the current password, so none
    counts as a failed login.
    """
    empty = [
        name
        for name, value in (
            ("the current password", body.current),
            ("the new password", body.new),
            ("the new password again", body.again),
        )
        if not value
    ]
    if empty:
        raise _refused(
            422,
            PASSWORD_EMPTY,
            f"{_listed(empty)} {'is' if len(empty) == 1 else 'are'} empty",
            "Fill in all three fields, then change the password.",
        )
    problem = length_problem(body.new)
    if problem is not None:
        short = len(body.new) < MIN_PASSWORD_CHARACTERS
        raise _refused(
            422,
            PASSWORD_TOO_SHORT if short else PASSWORD_TOO_LONG,
            problem,
            "Choose a longer one: a few plain words make a long password that is easy to "
            "remember. No other rule applies."
            if short
            else f"Choose one of {MAX_PASSWORD_CHARACTERS} characters or fewer.",
            characters=len(body.new),
            **(
                {"min_characters": MIN_PASSWORD_CHARACTERS}
                if short
                else {"max_characters": MAX_PASSWORD_CHARACTERS}
            ),
        )
    if body.new != body.again:
        raise _refused(
            422,
            PASSWORDS_DIFFER,
            "the two new passwords are not the same",
            "Type the new password in both fields again.",
        )


def _wrong_current(throttle: LoginThrottle) -> ApiError:
    wait = throttle.wait()
    seconds = "1 second" if wait == 1 else f"{wait} seconds"
    return ApiError(
        401,
        CURRENT_WRONG,
        f"Couldn't change the password: the current password is not right. {_UNCHANGED}",
        hint=(
            f"Wait {seconds}, then type the current password again. That was "
            f"{throttle.FREE_FAILURES} or more failures in a row, failed logins included, so "
            "until then the server checks no password."
            if wait
            else "Type the current password again, then change the password. It counts with "
            f"failed logins: after {throttle.FREE_FAILURES} in a row the server checks no "
            f"password for a while, 1 second, then double, up to {throttle.MAX_DELAY:.0f} "
            "seconds."
        ),
        details=throttle.told(wait),
        headers=throttle.headers(wait),
    )


# --- the settings -----------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer, but not Immich's: a login page in front of it, say."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def ping_url(server: str) -> str | None:
    """Where Immich answers that it is up, or ``None`` for an address that is not http(s)."""
    try:
        parts = urllib.parse.urlsplit(server.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
    except ValueError:
        return None
    return server.strip().rstrip("/") + IMMICH_PING_PATH


def _pings(url: str, timeout: float) -> bool:
    opener = urllib.request.build_opener(_NoRedirect())
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": f"image-roll/{image_roll.__version__}",
        },
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200:
                return False
            body = json.loads(response.read(1024))
    except (OSError, http.client.HTTPException, ValueError):
        return False
    return isinstance(body, dict) and body.get("res") == "pong"


def immich_answers(server: str, timeout: float) -> bool:
    """Whether the Immich at ``server`` answers its ping within ``timeout`` seconds.

    The request carries no API key. It is asked on a thread of its own, and given
    up on after ``timeout`` seconds in all, so a server that sends a byte now and
    then holds the answer no longer than one that sends nothing.
    """
    url = ping_url(server)
    if url is None:
        return False
    answered: list[bool] = []
    asking = threading.Thread(
        target=lambda: answered.append(_pings(url, timeout)), name="immich-ping", daemon=True
    )
    asking.start()
    asking.join(timeout)
    return bool(answered and answered[0])


def _without_userinfo(address: str) -> str:
    """The address with any ``user:password@`` taken out, so the page never shows one."""
    parts = urllib.parse.urlsplit(address)
    if parts.username is None and parts.password is None:
        return address
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    netloc = f"{host}:{parts.port}" if parts.port is not None else host
    return urllib.parse.urlunsplit(parts._replace(netloc=netloc))


def immich_fact(server: str | None) -> Json:
    """The Immich server, and whether it answered when it was asked just now."""
    if server is None:
        return {"value": None, "setting": ENV_IMMICH_SERVER, "answered": None, "checked_at": None}
    checked_at = datetime.now(UTC)
    answered = immich_answers(server, IMMICH_TIMEOUT)
    return {
        "value": _without_userinfo(server),
        "setting": ENV_IMMICH_SERVER,
        "answered": answered,
        "checked_at": checked_at.isoformat(),
    }


def settings_facts(settings: Settings, login: Login | None) -> Json:
    """What ``GET /api/settings`` answers. Each fact names the setting that changes it.

    ``"setting": null`` is a fact fixed in image-roll. Opens no catalogue, so it
    answers on a dataset that is not mounted (the login's own read finds no file there
    and uses the settings file's password).
    """
    facts: Json = {
        "version": image_roll.__version__,
        "photos_root": {"value": str(settings.photos_root), "setting": ENV_PHOTOS_ROOT},
        "immich_server": immich_fact(settings.immich_server),
        # Whether it is set, never what it is.
        "immich_api_key": {"set": bool(settings.immich_api_key), "setting": ENV_IMMICH_API_KEY},
        "login_user": {"value": None if login is None else login.user, "setting": ENV_LOGIN_USER},
        "session": {
            "idle_days": SESSION_IDLE_SECONDS // _DAY,
            "lifetime_days": SESSION_LIFETIME_SECONDS // _DAY,
            "setting": None,
        },
        "retention": {"days": REJECT_RETENTION.days, "setting": None},
        # Set or not, the link address and the three settings: never the address or the token.
        "docs_server": docs_server_fact(settings),
    }
    # More facts join here, each naming the setting that changes it, and in docs/api.md §4.13.
    return facts


# --- the routes -------------------------------------------------------------------------------


def install_account(
    app: FastAPI,
    *,
    login: Login | None,
    settings: Settings,
    open_catalogue: Callable[[], Catalogue],
) -> None:
    """Add the account and settings routes. Call it after ``install_login``, whose count it uses.

    ``open_catalogue`` is the app's own: it refuses with ``dataset_not_ready`` when
    there is no catalogue, and never creates one.
    """
    throttle: LoginThrottle = app.state.login_throttle

    @app.get(ACCOUNT_PATH)
    def account() -> Json:
        # On a server with a login the gate has checked the session already.
        return account_state(login, None if login is None else login.current())

    @app.post(PASSWORD_PATH, dependencies=[Depends(require_json)])
    async def change_password(body: PasswordBody, request: Request) -> Json:
        if login is None:
            raise ApiError(
                409,
                "login_not_set_up",
                "Couldn't change the password: this server has no login set up, so there is "
                "no password to change. It answers every request without one.",
                hint="Nothing needs doing to use it. To make it ask for a login, set "
                f"{ENV_LOGIN_USER}, {ENV_LOGIN_PASSWORD_HASH} and {ENV_SESSION_SECRET} and "
                "start it again.",
            )
        check_new_password(body)
        # The new password goes into the catalogue, so a dataset with none takes no change.
        await run_in_threadpool(lambda: open_catalogue().close())
        account = login
        changed: list[Credentials] = []

        def change_now() -> bool:
            current = account.current()
            # Too long to be real: hashed like any other, so it costs the same, then refused.
            usable = len(body.current) <= MAX_PASSWORD_CHARACTERS
            matched = account.check(account.user, body.current if usable else "", current)
            if not (matched and usable):
                return False
            new_hash = hash_password(body.new).encode()
            with open_catalogue() as catalogue:
                stored = catalogue.store_password(account.user, new_hash, actor=WEB_ACTOR)
            changed.append(account.credentials(stored))
            return True

        async def check() -> bool:
            # Two scrypt runs and a catalogue write: off the event loop.
            return await run_in_threadpool(change_now)

        if not await throttle.attempt(check, words=CHANGING_PASSWORD):
            caller = request.client.host if request.client else "an unknown address"
            logger.warning(
                "Failed password change from %s: %d in a row.", caller, throttle.failures
            )
            raise _wrong_current(throttle)
        # Every other session ended with the old hash's stamp. This one starts again.
        request.session.clear()
        request.session.update(account.session(time.time(), changed[-1]))
        return account_state(account, changed[-1])

    @app.get(SETTINGS_PATH)
    def server_settings() -> JSONResponse:
        # A plain JSONResponse: the photos folder is the one path the API names in full.
        return JSONResponse(settings_facts(settings, login))
