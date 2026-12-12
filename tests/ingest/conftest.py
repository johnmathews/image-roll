"""Fixtures for the ingest tests: an initialised dataset and a read-only synthetic card."""

from __future__ import annotations

import threading
import time
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.ingest.support import FakeNtfy, Received, lock
from tests.support.rolls import Card, make_card


@pytest.fixture
def dataset(settings: Settings) -> Settings:
    """Settings for a dataset as ``image-roll init`` leaves it: folders and an empty catalogue."""
    with Catalogue.open(settings.catalogue_db):
        pass
    return settings


@pytest.fixture
def card(tmp_path: Path) -> Card:
    """The synthetic card, made read-only so that any write to the source fails loudly."""
    result = make_card(tmp_path / "card")
    lock(result.root)
    return result


@pytest.fixture
def ntfy(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeNtfy]:
    """A fake ntfy server on 127.0.0.1 with a port the system picks. No real server is used."""
    # A proxy configured on the test machine must not see requests meant for the fake.
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    fake = FakeNtfy(url="")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            fake.requests.append(
                Received("POST", self.path, self.rfile.read(length), self.headers["Content-Type"])
            )
            time.sleep(fake.delay)
            self.send_response(fake.status)
            self.end_headers()

        def do_GET(self) -> None:
            fake.requests.append(Received("GET", self.path, b"", None))
            self.send_response(405)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    fake.url = f"http://127.0.0.1:{server.server_port}/secret-topic"
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
