"""A local stand-in for the documentation server's REST API.

It answers ``GET /api/search``, ``POST /api/chat/stream``, ``GET /api/session`` and
``GET /health`` the way the documentation server's code (``access.py``, ``server.py``
and ``public_limits.py``, read on 2026-12-14) does in ``enforce`` mode for a caller on
the network: a JSON list of passages, and server-sent events separated by CRLF with
``: ping`` comments.

Scope, as there: the bearer token :data:`TOKEN` gets the private scope. A wrong token
gets what no token gets, the public scope, and never a 401: a search sees only the
sources in ``public_sources``, and the chat is the public one, which refuses a message
over 2,000 characters with 400 and a visitor past ``chat_per_hour`` with 429. The
loopback rule is left out, so a test on 127.0.0.1 is a caller on the network, as the
guest is. The ``off`` and ``log`` modes, the public search gate and the daily total are
left out too: a test sets those statuses by hand, as it sets Cloudflare Access's 302.

Each test sets what it answers. Nothing here reaches the real server.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

#: The service token the fake knows. Made up here: it opens nothing real.
TOKEN = "fake-service-token-7d1f0c2a9b8e4d6f"
#: The documentation web app's address in the tests' settings.
LINK_BASE = "https://documentation.itsa-pizza.com"
#: Where an unknown caller is sent, as Cloudflare Access sends it.
ACCESS_LOGIN = "https://example.cloudflareaccess.com/cdn-cgi/access/login"
#: The sources the fake holds. image-roll is marked public, as the home server marks it.
SOURCES = ("image-roll", "other-project")
#: The longest message the public chat takes, as ``PUBLIC_CHAT_MAX_INPUT_CHARS``.
PUBLIC_MESSAGE_MAX = 2000
#: The seconds the fake's 429 says to wait.
RETRY_AFTER = 1800
#: What the public chat's 429 says, in the words of ``public_limits.py``.
LIMIT_MESSAGE = (
    "The demo chat has reached its limit for now: each visitor can send 10 messages an "
    "hour. Try again in 30 minutes."
)


@dataclass
class Seen:
    """One request the fake received, and the scope it gave it."""

    method: str
    path: str
    headers: dict[str, str]
    body: bytes
    scope: str


def row(
    doc: str,
    score: float,
    snippet: str,
    *,
    title: str = "Analysis",
    source: str = "image-roll",
) -> dict[str, Any]:
    """A passage as ``/api/search`` returns it."""
    return {
        "doc_id": f"{source}:{doc}",
        "source": source,
        "file_path": doc,
        "title": title,
        "created_at": "2026-12-11T10:00:00+00:00",
        "modified_at": "2026-12-13T10:00:00+00:00",
        "score": score,
        "snippet": snippet[:200],
        "type": "markdown",
    }


def event(name: str, data: dict[str, Any]) -> bytes:
    """One server-sent event as the documentation server writes it."""
    return f"event: {name}\r\ndata: {json.dumps(data)}\r\n\r\n".encode()


PING = b": ping - 2026-12-14 10:00:00.000000+00:00\r\n\r\n"


@dataclass
class FakeDocs:
    """What the fake answers, and what it saw."""

    url: str
    seen: list[Seen] = field(default_factory=list)
    #: The sources a public-scope caller sees, those marked ``public: true``.
    public_sources: set[str] = field(default_factory=lambda: {"image-roll"})
    #: ``/api/search``: the status, extra headers, the rows and a delay before answering.
    search_status: int = 200
    search_headers: dict[str, str] = field(default_factory=dict)
    search_rows: list[dict[str, Any]] = field(default_factory=list)
    search_body: bytes | None = None
    search_delay: float = 0.0
    #: The searches being answered now, and the most there have been at once.
    search_running: int = 0
    search_most: int = 0
    search_lock: threading.Lock = field(default_factory=threading.Lock)
    #: ``/api/chat/stream``: the status, the events in order and the pause between them.
    chat_status: int = 200
    chat_body: bytes = b'{"error": "Chat is misconfigured: invalid model"}'
    chat_content_type: str = "text/event-stream; charset=utf-8"
    chat_events: list[bytes] = field(default_factory=list)
    chat_gap: float = 0.0
    #: The public chats one caller's address may send before the 429.
    chat_per_hour: int = 10
    #: After the events, send pings until the caller goes.
    chat_hold: bool = False
    #: Set once the chat stream's caller has closed the connection.
    chat_closed: threading.Event = field(default_factory=threading.Event)
    #: Set once the chat stream has sent its events.
    chat_sent: threading.Event = field(default_factory=threading.Event)
    #: ``/api/session`` and ``/health``: a status other than 200, or a body, to answer with.
    check_status: int = 200
    check_body: bytes | None = None
    #: Public chats admitted, by the caller's address.
    public_chats: dict[str, int] = field(default_factory=dict)

    def requests(self, path: str) -> list[Seen]:
        return [each for each in self.seen if each.path.split("?", 1)[0] == path]

    def visible(self, scope: str) -> set[str]:
        return set(SOURCES) if scope == "private" else set(self.public_sources)


def _handler(fake: FakeDocs) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass  # the tests read ``fake.seen``

        def _record(self) -> Seen:
            """Record the request, with the scope its credential gets."""
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            authorization = self.headers.get("Authorization") or ""
            scheme, _, token = authorization.strip().partition(" ")
            known = scheme.lower() == "bearer" and token.strip() == TOKEN
            scope = "private" if known else "public"
            headers = {k.lower(): v for k, v in self.headers.items()}
            seen = Seen(self.command, self.path, headers, body, scope)
            fake.seen.append(seen)
            return seen

        def _plain(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: object, status: int = 200, **headers: str) -> None:
            self._plain(status, json.dumps(data).encode(), headers)

        def do_GET(self) -> None:
            scope = self._record().scope
            path = urlsplit(self.path).path
            if path in ("/api/session", "/health"):
                self._check(path, scope)
            elif path == "/api/search":
                self._search(scope)
            else:
                self._json({"error": "Not found"}, 404)

        def _check(self, path: str, scope: str) -> None:
            if fake.check_status != 200:
                self._json({"error": "Unavailable"}, fake.check_status)
            elif fake.check_body is not None:
                self._plain(200, fake.check_body)
            elif path == "/api/session":
                self._json({"scope": scope})
            else:
                sources = [{"source": name} for name in sorted(fake.visible(scope))]
                self._json({"status": "healthy", "chat_available": True, "sources": sources})

        def _search(self, scope: str) -> None:
            with fake.search_lock:
                fake.search_running += 1
                fake.search_most = max(fake.search_most, fake.search_running)
            try:
                time.sleep(fake.search_delay)
                self._search_reply(scope)
            finally:
                with fake.search_lock:
                    fake.search_running -= 1

        def _search_reply(self, scope: str) -> None:
            headers = dict(fake.search_headers)
            if fake.search_status in (301, 302, 303, 307, 308):
                headers.setdefault("Location", ACCESS_LOGIN)
            body = fake.search_body
            if body is None:
                # Only the scope's sources, and a source filter inside them (server.py).
                wanted = parse_qs(urlsplit(self.path).query).get("source", [None])[0]
                rows = [
                    each
                    for each in fake.search_rows
                    if each["source"] in fake.visible(scope)
                    and (wanted is None or each["source"] == wanted)
                ]
                body = json.dumps(rows).encode()
            self._plain(fake.search_status, body, headers)

        def do_POST(self) -> None:
            seen = self._record()
            if self.path != "/api/chat/stream":
                self._json({"error": "Not found"}, 404)
                return
            if fake.chat_status != 200:
                headers = {"Location": ACCESS_LOGIN} if fake.chat_status == 302 else {}
                self._plain(fake.chat_status, fake.chat_body, headers)
                return
            if seen.scope == "public" and self._public_refusal(seen.body):
                return
            self.send_response(200)
            self.send_header("Content-Type", fake.chat_content_type)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                for each in fake.chat_events:
                    self.wfile.write(each)
                    self.wfile.flush()
                    time.sleep(fake.chat_gap)
                fake.chat_sent.set()
                deadline = time.monotonic() + 10
                while fake.chat_hold and time.monotonic() < deadline:
                    self.wfile.write(PING)
                    self.wfile.flush()
                    time.sleep(0.02)
            except (BrokenPipeError, ConnectionResetError):
                fake.chat_closed.set()
                return
            self.close_connection = True

        def _public_refusal(self, body: bytes) -> bool:
            """The public chat's 400 and 429, as ``_prepare_chat_request`` gives them."""
            message = json.loads(body or b"{}").get("message", "")
            if len(message) > PUBLIC_MESSAGE_MAX:
                self._json({"error": "Your message is too long for the demo chat."}, 400)
                return True
            visitor = self.client_address[0]
            if fake.public_chats.get(visitor, 0) >= fake.chat_per_hour:
                self._json({"error": LIMIT_MESSAGE}, 429, **{"Retry-After": str(RETRY_AFTER)})
                return True
            fake.public_chats[visitor] = fake.public_chats.get(visitor, 0) + 1
            return False

    return Handler


@contextmanager
def fake_docs_server() -> Iterator[FakeDocs]:
    """A fake documentation server on 127.0.0.1, for the length of the block."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    fake = FakeDocs(url=f"http://127.0.0.1:{server.server_address[1]}")
    server.RequestHandlerClass = _handler(fake)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
