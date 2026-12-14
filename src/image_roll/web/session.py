"""``/api/session``: log in, log out, and say who is logged in.

:func:`install_login` adds the three routes to the app and, when the settings
ask for a login, the session cookie and the gate in front of the API
(:mod:`image_roll.web.auth`). ``docs/api.md`` §4.10 describes the routes.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from image_roll.config import ENV_LOGIN_PASSWORD_HASH, ENV_LOGIN_USER, ENV_SESSION_SECRET
from image_roll.web.auth import (
    COOKIE_PATH,
    LOGIN_FAILED,
    MAX_PASSWORD_CHARACTERS,
    SESSION_COOKIE,
    SESSION_IDLE_SECONDS,
    SESSION_PATH,
    Credentials,
    Login,
    LoginGate,
    LoginThrottle,
)
from image_roll.web.errors import ApiError
from image_roll.web.guard import require_json

logger = logging.getLogger("image_roll.web")

type Json = dict[str, Any]

#: The longest user name or password that is checked as typed. A longer one fails. It is the
#: longest password a change takes, so every password the app sets can log in.
MAX_FIELD_CHARACTERS = MAX_PASSWORD_CHARACTERS


class LoginBody(BaseModel):
    """What a login sends. Lengths are checked by hand so that no error quotes a password."""

    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


def install_login(app: FastAPI, login: Login | None) -> None:
    """Add the session routes, and the cookie and the gate when the app has a login.

    Call it after every other middleware of the app but the request guard and
    the body cap, which must stay outside: the gate's 401 then still gets the
    guard's headers, and a refused host or origin never reaches the login.
    """
    throttle = LoginThrottle()
    app.state.login_throttle = throttle

    def state(username: str | None) -> Json:
        return {"username": username, "login_required": login is not None}

    @app.get(SESSION_PATH)
    def who() -> Json:
        # On a server with a login the gate has already checked the session.
        return state(None if login is None else login.user)

    @app.post(SESSION_PATH, dependencies=[Depends(require_json)])
    async def log_in(body: LoginBody, request: Request) -> Json:
        if login is None:
            raise ApiError(
                409,
                "login_not_set_up",
                "Couldn't log in: this server has no login set up, and it answers every "
                "request without one.",
                hint="Nothing needs doing to use it. To make it ask for a login, set "
                f"{ENV_LOGIN_USER}, {ENV_LOGIN_PASSWORD_HASH} and {ENV_SESSION_SECRET} and "
                "start it again.",
            )
        usable = (
            len(body.username) <= MAX_FIELD_CHARACTERS
            and len(body.password) <= MAX_FIELD_CHARACTERS
        )
        account = login
        checked: list[Credentials] = []

        def check_now() -> bool:
            # The session is stamped with the password that was checked, read once: a
            # change made meanwhile cannot leave it holding the password it replaced.
            credentials = account.current()
            checked.append(credentials)
            return account.check(body.username, body.password if usable else "", credentials)

        async def check() -> bool:
            # scrypt takes tens of milliseconds and megabytes, and the password is read
            # from the catalogue, so it runs off the event loop. An unusable value is
            # hashed like any other and then refused.
            matched = await run_in_threadpool(check_now)
            return matched and usable

        if not await throttle.attempt(check):
            caller = request.client.host if request.client else "an unknown address"
            logger.warning("Failed login from %s: %d in a row.", caller, throttle.failures)
            wait = throttle.wait()
            seconds = "1 second" if wait == 1 else f"{wait} seconds"
            raise ApiError(
                401,
                LOGIN_FAILED,
                "Couldn't log in: the user name or the password is not right. No session "
                "was started.",
                hint=(
                    f"Check both, wait {seconds}, then try again. That was "
                    f"{throttle.FREE_FAILURES} or more failures in a row, so until then the "
                    "server takes no login, the right password included."
                    if wait
                    else f"Check both and try again. After {throttle.FREE_FAILURES} failures "
                    "in a row the server takes no login for a while, the right password "
                    f"included: 1 second, then double, up to {throttle.MAX_DELAY:.0f} seconds."
                ),
                details=throttle.told(wait),
                headers=throttle.headers(wait),
            )
        request.session.clear()
        request.session.update(account.session(time.time(), checked[-1]))
        return state(account.user)

    @app.delete(SESSION_PATH)
    def log_out(request: Request) -> Json:
        if login is not None:
            request.session.clear()
        return state(None)

    if login is None:
        return
    # Added last, so the session middleware wraps the gate and has read the cookie first.
    app.add_middleware(LoginGate, login=login)
    app.add_middleware(
        SessionMiddleware,
        secret_key=login.secret,
        session_cookie=SESSION_COOKIE,
        max_age=SESSION_IDLE_SECONDS,
        path=COOKIE_PATH,
        same_site="lax",
        https_only=login.secure,
    )
