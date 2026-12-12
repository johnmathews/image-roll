"""The demo login: one account every local demo of the app shares.

    demo / demo-password

The values are public on purpose, so nobody has to look a login up to try the
app. That makes them usable on this machine only: the app refuses to start with
this password when it answers to a name another machine can use
(``image_roll.web.auth``). The app logs in by user name. The demo account's
email, ``demo@example.com``, is not used.
"""

from __future__ import annotations

import secrets
from dataclasses import replace

from image_roll.config import (
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.errors import ConfigError

DEMO_USER = "demo"
DEMO_PASSWORD = "demo-password"
#: ``DEMO_PASSWORD`` as ``image-roll hash-password`` stores a password, at a lower cost.
DEMO_PASSWORD_HASH = (
    "scrypt:16384:8:1:64656d6f2d6c6f67696e2d73616c7421:"
    "2374c00877b878b94a8045583b719c4121fab35362c98ee357e8786b1834acc7"
)


def with_demo_login(settings: Settings) -> Settings:
    """The settings with the demo login, and a session secret made for this run.

    Sessions end when the server stops, because the next run makes a new secret.
    """
    already = [
        name
        for name, value in (
            (ENV_LOGIN_USER, settings.login_user),
            (ENV_LOGIN_PASSWORD_HASH, settings.login_password_hash),
            (ENV_SESSION_SECRET, settings.session_secret),
        )
        if value
    ]
    if already:
        raise ConfigError(
            "The review app was not started: --demo-login was given, and a login is already "
            f"set in the settings ({', '.join(already)}). The app has one login.",
            hint="Leave --demo-login out to use the login in the settings, or unset those "
            "settings to use the demo login.",
        )
    return replace(
        settings,
        login_user=DEMO_USER,
        login_password_hash=DEMO_PASSWORD_HASH,
        session_secret=secrets.token_hex(32),
    )
