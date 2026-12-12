"""``image-roll serve``: run the review API."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

import uvicorn

from image_roll.config import ENV_ALLOWED_HOSTS, Settings
from image_roll.web.app import create_app
from image_roll.web.guard import ANY_HOST

if TYPE_CHECKING:
    from image_roll.cli import Subparsers

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8420


def register(subparsers: Subparsers) -> None:
    parser = subparsers.add_parser(
        "serve",
        help="Run the review API. It has no login: keep it on localhost or behind a proxy.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Address to listen on (default {DEFAULT_HOST}). The API has no login, so listen "
        "on another address only behind a proxy or inside a container. The host names the "
        f"app answers to are a separate list, in {ENV_ALLOWED_HOSTS}.",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"Port to listen on (default {DEFAULT_PORT}).",
    )
    parser.set_defaults(handler=run_serve)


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
    uvicorn.run(create_app(settings), host=args.host, port=args.port)
    return 0
