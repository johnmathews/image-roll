"""``image-roll serve`` and ``image-roll hash-password``: run the review API, and make the
password hash its login needs."""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import TYPE_CHECKING

import uvicorn

from image_roll.config import (
    ENV_ALLOWED_HOSTS,
    ENV_LOGIN_PASSWORD_HASH,
    ENV_LOGIN_USER,
    ENV_SESSION_SECRET,
    Settings,
)
from image_roll.demo.login import DEMO_PASSWORD, DEMO_USER, with_demo_login
from image_roll.errors import ImageRollError
from image_roll.web.app import create_app
from image_roll.web.auth import is_loopback, login_from
from image_roll.web.guard import ANY_HOST
from image_roll.web.passwords import hash_password

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8420
#: Below this many characters ``hash-password`` says that the password is short.
SHORT_PASSWORD = 12


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "serve",
        help="Run the review API. It needs a login unless it answers to this machine's own "
        "names only.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Address to listen on (default {DEFAULT_HOST}). Without a login, listen on "
        "another address only inside a container whose port is published on this machine "
        f"alone. The host names the app answers to are a separate list, in {ENV_ALLOWED_HOSTS}.",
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
    _say_login(args, settings)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


def _say_login(args: argparse.Namespace, settings: Settings) -> None:
    """Say whether the API needs a login, and warn when a port without one is open."""
    login = login_from(settings)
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
    else:
        print(
            "note: the API has no login. It answers to this machine's own host names only.",
            file=sys.stderr,
        )
        if not is_loopback(args.host):
            print(
                f"warning: with no login, the server listens on {args.host}, so anyone who can "
                "reach this port can read, reject and approve photos by sending "
                "Host: localhost. Publish the port on this machine only (as a container "
                f"with -p 127.0.0.1:{args.port}:{args.port}), or set {ENV_LOGIN_USER}, "
                f"{ENV_LOGIN_PASSWORD_HASH} and {ENV_SESSION_SECRET}.",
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
