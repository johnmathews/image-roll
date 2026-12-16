"""``image-roll serve``, ``image-roll hash-password`` and ``image-roll reset-password``: run
the review API, make the password hash its login needs, and set a new password on the server
for one that is forgotten (ADR-0016)."""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import TYPE_CHECKING

import uvicorn

from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_ALLOWED_HOSTS,
    ENV_LOCAL_PORT_ONLY,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.demo.login import DEMO_PASSWORD, DEMO_USER, with_demo_login
from image_roll.errors import ImageRollError
from image_roll.web.app import create_app
from image_roll.web.auth import (
    MIN_PASSWORD_CHARACTERS,
    Login,
    is_loopback,
    length_problem,
    login_from,
)
from image_roll.web.guard import ANY_HOST
from image_roll.web.passwords import hash_password

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8420
#: Below this many characters ``hash-password`` says that the password is short: the
#: length Profile asks of a new password (ADR-0016).
SHORT_PASSWORD = MIN_PASSWORD_CHARACTERS
#: Who a password set by ``reset-password`` is logged as, in the catalogue.
RESET_ACTOR = "reset-password"


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "serve",
        help="Run the review API. It needs a login unless it answers to this machine's own "
        f"names only and listens on this machine's own address, or {ENV_LOCAL_PORT_ONLY}=1.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Address to listen on (default {DEFAULT_HOST}). Without a login, serve refuses "
        "any other address unless the port is published on this machine alone and "
        f"{ENV_LOCAL_PORT_ONLY}=1 says so. The host names the app answers to are a separate "
        f"list, in {ENV_ALLOWED_HOSTS}.",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"Port to listen on (default {DEFAULT_PORT}).",
    )
    parser.add_argument(
        "--demo-login",
        action="store_true",
        help=f"Ask for the demo login: user {DEMO_USER}, password {DEMO_PASSWORD}. For a "
        "server that answers to this machine's own names only: the password is public.",
    )
    parser.set_defaults(handler=run_serve)

    hasher = subparsers.add_parser(
        "hash-password",
        help=f"Make the password hash for {ENV_LOGIN_PASSWORD_HASH}. Asks for the password, or "
        "reads one line from standard input. It is never given as an argument.",
    )
    hasher.set_defaults(plain_handler=run_hash_password)

    resetter = subparsers.add_parser(
        "reset-password",
        help="Set a new password for the review app's login and end every session: for a "
        "forgotten password. Run it on the server, as the service user, with the service's "
        "settings. Asks for the password twice, or reads one line from standard input. It is "
        "never given as an argument.",
    )
    resetter.add_argument(
        "--forget",
        action="store_true",
        help="Remove the password the catalogue holds instead, so the settings file's "
        f"({ENV_LOGIN_PASSWORD_HASH}) logs in again. Ends every session made with the "
        "catalogue's password; one from before the first change holds again until "
        f"{ENV_SESSION_SECRET} is replaced.",
    )
    resetter.set_defaults(handler=run_reset_password)


def _port(text: str) -> int:
    try:
        port = int(text)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"{text!r} is not a port: use a number from 1 to 65535")
    return port


def run_serve(args: argparse.Namespace, settings: Settings) -> int:
    """Serve until interrupted. One process: the API's undo lock lives in it."""
    if args.demo_login:
        settings = with_demo_login(settings)
    # Built first: settings that would leave the app open to another machine stop here.
    app = create_app(settings)
    login = login_from(settings)
    _refuse_an_open_port(args, settings, login)
    if not settings.catalogue_db.is_file():
        print(
            f"note: there is no catalogue at {settings.catalogue_db} yet, so the API answers "
            "503 until the dataset is set up. Run: image-roll init (or image-roll demo-roll "
            "for a development roll).",
            file=sys.stderr,
        )
    if ANY_HOST in settings.allowed_hosts:
        print(
            f"note: {ENV_ALLOWED_HOSTS} holds {ANY_HOST}, so the app answers whatever host name "
            "a request uses. Only a proxy that checks the name itself makes that safe.",
            file=sys.stderr,
        )
    else:
        print(
            f"note: the app answers requests for these host names only: "
            f"{', '.join(settings.allowed_hosts)}. To open it under another name, list the "
            f"name in {ENV_ALLOWED_HOSTS}.",
            file=sys.stderr,
        )
    _say_login(args, login)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


def _refuse_an_open_port(args: argparse.Namespace, settings: Settings, login: Login | None) -> None:
    """Stop a server with no login that would listen where another machine can reach it.

    The host-name check is no wall around a port: a request that sends ``Host: localhost``
    passes it. Only the person who publishes the port knows who reaches it, so
    ``IMAGE_ROLL_LOCAL_PORT_ONLY=1`` is the one way through (ADR-0020).
    """
    if is_loopback(args.host) or settings.local_port_only:
        return
    if login is not None:
        if login.password.matches(DEMO_PASSWORD):
            raise ImageRollError(
                f"The review app was not started: its login uses the demo password, which is "
                f"public, and it would listen on {args.host}, which is not this machine's own "
                f"address, so anyone who can reach port {args.port} could log in, read the "
                "photos and approve a roll.",
                hint=f"The demo login is for this machine only: listen on {DEFAULT_HOST}, or "
                f"publish the port on this machine only (as a container with -p "
                f"127.0.0.1:{args.port}:{args.port}) and set {ENV_LOCAL_PORT_ONLY}=1. For "
                "anything else, make a password of your own with: image-roll hash-password.",
            )
        return
    raise ImageRollError(
        f"The review app was not started: it has no login and would listen on {args.host}, "
        f"which is not this machine's own address, so anyone who can reach port {args.port} "
        "could send Host: localhost, read the photos and approve a roll, which deletes every "
        "shot not marked keep.",
        hint=f"Set {ENV_LOGIN_USER}, {ENV_LOGIN_PASSWORD_HASH} (make it with: image-roll "
        f"hash-password) and {ENV_SESSION_SECRET} (docs/runbook.md §4 has the steps). Or "
        f"publish the port on this machine only (as a container with -p "
        f"127.0.0.1:{args.port}:{args.port}) and set {ENV_LOCAL_PORT_ONLY}=1. Or listen on "
        f"{DEFAULT_HOST}.",
    )


def _say_login(args: argparse.Namespace, login: Login | None) -> None:
    """Say whether the API needs a login, and what keeps a port without one closed."""
    if args.demo_login:
        print(
            f"note: the API needs the demo login: user {DEMO_USER}, password {DEMO_PASSWORD}. "
            "Sessions end when this server stops.",
            file=sys.stderr,
        )
    elif login is not None:
        secure = (
            " Its session cookie is marked Secure, so browsers need HTTPS in front of it."
            if login.secure
            else ""
        )
        print(f"note: the API needs a login (user {login.user}).{secure}", file=sys.stderr)
    elif is_loopback(args.host):
        print(
            "note: the API has no login. It answers to this machine's own host names only.",
            file=sys.stderr,
        )
    else:
        # Only with IMAGE_ROLL_LOCAL_PORT_ONLY=1: _refuse_an_open_port stops it otherwise.
        print(
            f"note: the API has no login and listens on {args.host}. It answers to this "
            f"machine's own host names only, and {ENV_LOCAL_PORT_ONLY}=1 says its port is "
            "published on this machine only. Published anywhere else, anyone who can reach "
            "the port could read the photos and approve a roll.",
            file=sys.stderr,
        )


def run_hash_password(args: argparse.Namespace) -> int:
    """Print the hash of a password read from a prompt or from standard input."""
    if sys.stdin.isatty():
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("The same password again: "):
            raise ImageRollError(
                "No hash was made: the two passwords typed are not the same.",
                hint="Run the command again and type the same password twice.",
            )
    else:
        password = sys.stdin.readline().rstrip("\r\n")
    if not password:
        raise ImageRollError(
            "No hash was made: the password is empty.",
            hint="Type a password at the prompt, or pipe one line in: "
            "printf '%s\\n' \"$PASSWORD\" | image-roll hash-password",
        )
    if password == DEMO_PASSWORD:
        print(
            "note: this is the demo password, which is public. A server that answers to any "
            "host name but this machine's own refuses to start with it.",
            file=sys.stderr,
        )
    elif len(password) < SHORT_PASSWORD:
        print(
            f"note: this password is shorter than {SHORT_PASSWORD} characters. A longer one "
            "is harder to guess.",
            file=sys.stderr,
        )
    print(hash_password(password).encode())
    print(
        f"Put the line above in the settings as {ENV_LOGIN_PASSWORD_HASH}, whole and unchanged.",
        file=sys.stderr,
    )
    return 0


def run_reset_password(args: argparse.Namespace, settings: Settings) -> int:
    """Store a new password's hash in the catalogue, or remove it with ``--forget``.

    The running server reads the catalogue at every check, so every session ends at
    once and it needs no restart.
    """
    login = login_from(settings)
    if login is None:
        raise ImageRollError(
            "No password was reset: this image-roll has no login set up, so there is no "
            "password to reset.",
            hint=f"Run it with the service's settings, where {ENV_LOGIN_USER}, "
            f"{ENV_LOGIN_PASSWORD_HASH} and {ENV_SESSION_SECRET} are set "
            "(docs/runbook.md §7.7).",
        )
    if not settings.catalogue_db.is_file():
        # Never creates one: an unmounted dataset stays empty.
        raise ImageRollError(
            f"No password was reset: there is no catalogue at {settings.catalogue_db}, and the "
            "catalogue is where the password is kept.",
            hint="Check that the dataset is mounted and that the settings are the service's, "
            "then run it again. A new dataset needs: image-roll init",
        )
    if args.forget:
        return _forget(login.user, settings)
    password = _read_new_password()
    new_hash = hash_password(password).encode()
    with Catalogue.open(settings.catalogue_db) as catalogue:
        catalogue.store_password(login.user, new_hash, actor=RESET_ACTOR)
    print(
        f"Password changed for {login.user}. The catalogue holds it now, and every session "
        "has ended: log in again with the new password. The settings file's password "
        f"({ENV_LOGIN_PASSWORD_HASH}) no longer logs in."
    )
    return 0


def _forget(user: str, settings: Settings) -> int:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        removed = catalogue.forget_password(actor=RESET_ACTOR)
    if removed is None:
        print(
            "Nothing changed: the catalogue holds no password, so the settings file's "
            f"({ENV_LOGIN_PASSWORD_HASH}) logs in already."
        )
    elif removed.user != user:
        print(
            f"Removed the catalogue's password for {removed.user}. It was not {user}'s, so the "
            f"login is as it was: the settings file's password ({ENV_LOGIN_PASSWORD_HASH}) "
            "logs in, and no session ended."
        )
    else:
        print(
            f"Removed the catalogue's password for {user}. The settings file's password "
            f"({ENV_LOGIN_PASSWORD_HASH}) logs in again, and every session made with the "
            "catalogue's password has ended. A session made with the settings file's password "
            "before the first change holds again until it runs out. To end those too, replace "
            f"{ENV_SESSION_SECRET} and restart the web unit."
        )
    return 0


def _read_new_password() -> str:
    """A new password from the prompt, typed twice, or one line of standard input."""
    if sys.stdin.isatty():
        password = getpass.getpass("New password: ")
        if password != getpass.getpass("The same password again: "):
            raise ImageRollError(
                "No password was reset: the two passwords typed are not the same.",
                hint="Run the command again and type the same password twice.",
            )
    else:
        password = sys.stdin.readline().rstrip("\r\n")
    if not password:
        raise ImageRollError(
            "No password was reset: the password is empty.",
            hint="Type a password at the prompt, or pipe one line in: "
            "printf '%s\\n' \"$PASSWORD\" | image-roll reset-password",
        )
    problem = length_problem(password)
    if problem is not None:
        raise ImageRollError(
            f"No password was reset: {problem}.",
            hint="A few plain words make a long password that is easy to remember. No other "
            "rule applies.",
        )
    return password
