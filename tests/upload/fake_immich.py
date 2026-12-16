"""A fake Immich that answers the checksum check on a local port. It is no real server.

It answers ``POST /api/assets/bulk-upload-check`` as Immich's OpenAPI spec
describes it (4.0.0-rc.0 on ``main``, read 2026-12-16; the same endpoint in
3.x): a body ``{"assets": [{"id", "checksum"}]}`` and an answer
``{"results": [{"id", "action", "reason", "assetId", "isTrashed"}]}``.

One server runs per test process, on ``127.0.0.1`` and a port the system
picks (:func:`url`). What it holds and how it answers are read from a folder,
the fake immich-go's, that the ``fake`` fixture names with :func:`serve_from`:

1. :data:`HOLDINGS`: ``{"<sha1 hex>": {"trashed": bool}}``. The fake immich-go
   adds each file it uploads.
2. :data:`BEHAVIOUR`: ``{"answer": ...}``, one of :data:`ANSWERS`.
3. :data:`CALLS`: each request, appended as one JSON line: its path, its
   ``x-api-key`` header and its body.

With no folder named, every request gets a 500 that says so.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CHECK_PATH = "/api/assets/bulk-upload-check"
HOLDINGS = "immich_holdings.json"
BEHAVIOUR = "immich_behaviour.json"
CALLS = "immich_calls.jsonl"

#: How the fake answers: as Immich would (``holdings``), with a 500, with nothing for
#: :data:`SILENCE` seconds, with a 200 that is not JSON, with a 302, with 200 and one
#: result missing, with 401 as for a key Immich does not know, or with a refusal of every
#: file for a reason other than a duplicate (``unsupported``), or with 200 and the JSON
#: the behaviour file gives as ``body`` (``given``). ``stall`` sends a 200's headers and then
#: nothing for :data:`SILENCE` seconds, and ``hangup`` closes the connection unanswered.
ANSWERS = (
    "holdings",
    "500",
    "silent",
    "not-json",
    "redirect",
    "short",
    "401",
    "unsupported",
    "given",
    "stall",
    "hangup",
)
#: How long a ``silent`` answer waits before it gives up, in seconds.
SILENCE = 3.0

_lock = threading.Lock()
_folder: Path | None = None
_server: ThreadingHTTPServer | None = None


def url() -> str:
    """The fake's address, as ``IMAGE_ROLL_IMMICH_SERVER`` takes it. Starts it on first use."""
    global _server
    with _lock:
        if _server is None:
            _server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
            _server.daemon_threads = True
            threading.Thread(target=_server.serve_forever, name="fake-immich", daemon=True).start()
        return f"http://127.0.0.1:{_server.server_address[1]}"


def serve_from(folder: Path | None) -> None:
    """Answer from ``folder`` from now on, or from nothing."""
    global _folder
    _folder = folder


def holdings(folder: Path) -> dict[str, dict[str, bool]]:
    path = folder / HOLDINGS
    held: dict[str, dict[str, bool]] = json.loads(path.read_text()) if path.exists() else {}
    return held


def calls(folder: Path) -> list[dict[str, Any]]:
    path = folder / CALLS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        """Quiet: a test reads :data:`CALLS` instead."""

    def do_POST(self) -> None:
        folder = _folder
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        if folder is None:
            self._send(500, {"message": "the fake Immich has no folder to answer from"})
            return
        try:
            body: Any = json.loads(raw)
        except ValueError:
            body = raw.decode(errors="replace")
        with (folder / CALLS).open("a") as record:
            record.write(
                json.dumps({"path": self.path, "key": self.headers.get("x-api-key"), "body": body})
                + "\n"
            )
        behaviour = folder / BEHAVIOUR
        told = json.loads(behaviour.read_text()) if behaviour.exists() else {}
        answer = told.get("answer", "holdings")
        if answer == "500":
            self._send(500, {"message": "Internal server error", "statusCode": 500})
        elif answer == "401":
            self._send(401, {"message": "Invalid API key", "statusCode": 401})
        elif answer == "silent":
            time.sleep(SILENCE)
        elif answer == "not-json":
            self._send(200, None, raw_body=b"<html>a login page</html>")
        elif answer == "redirect":
            self.send_response(302)
            self.send_header("Location", "/auth/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif answer == "stall":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.flush()
            time.sleep(SILENCE)
        elif answer == "hangup":
            self.close_connection = True
        elif answer == "given":
            self._send(200, told["body"])
        elif answer == "unsupported":
            self._send(
                200,
                {
                    "results": [
                        {"id": asset["id"], "action": "reject", "reason": "unsupported-format"}
                        for asset in body["assets"]
                    ]
                },
            )
        elif self.path != CHECK_PATH:
            self._send(404, {"message": f"Cannot POST {self.path}", "statusCode": 404})
        else:
            results = _results(body, holdings(folder))
            self._send(200, {"results": results[:-1] if answer == "short" else results})

    def _send(self, status: int, payload: object, *, raw_body: bytes | None = None) -> None:
        data = raw_body if raw_body is not None else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _results(body: Any, held: dict[str, dict[str, bool]]) -> list[dict[str, Any]]:
    """What Immich's ``bulkUploadCheck`` answers: a duplicate for a checksum it holds."""
    results: list[dict[str, Any]] = []
    for asset in body["assets"]:
        found = held.get(asset["checksum"].lower())
        if found is None:
            results.append({"id": asset["id"], "action": "accept"})
        else:
            results.append(
                {
                    "id": asset["id"],
                    "action": "reject",
                    "reason": "duplicate",
                    "assetId": str(uuid.uuid4()),
                    "isTrashed": found["trashed"],
                }
            )
    return results
