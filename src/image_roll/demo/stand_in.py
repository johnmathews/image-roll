"""The demo's stand-ins for immich-go and for Immich. Neither reaches past this machine.

``image-roll demo-upload`` writes a two-line script named ``immich-go`` into a
temporary folder that runs this module (:func:`script`), beside a :data:`LEFT_OUT_FILE` that
lists the files to leave out. The real upload runs that script as it runs
immich-go (``image_roll.upload.immich_go``), so the upload, the archive and the
close are the real ones.

The log has the shape immich-go v0.32.0 writes with ``--log-type=JSON``: one
object per line with ``time``, ``level`` and ``msg``. A file left out is a
``WARN`` entry whose ``msg`` is one of immich-go's file events and whose
``file`` is ``<roll folder>:<path in the folder>``, with a ``reason``, as the
real run of 2026-12-13 logged ``NOTES.TXT`` (docs/promote-upload.md §7.1).

After a clean run the upload asks Immich, by checksum, whether it holds each
file (ADR-0019). :func:`immich` answers that check on a port of ``127.0.0.1``
for as long as the upload runs, and it holds every file it is asked about: in the
demo's story immich-go uploads every file it does not log as left out.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import shlex
import sys
import threading
import uuid
from collections.abc import Iterator, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

#: The file beside the script that lists the files to leave out: a JSON list of
#: ``[path in the roll folder, event name, reason]``.
LEFT_OUT_FILE = "left_out.json"
#: Where the stand-in Immich answers the check, as Immich does.
CHECK_PATH = "/api/assets/bulk-upload-check"


def script(here: Path, python: str = sys.executable) -> str:
    """The text of the ``immich-go`` script: :func:`main` run by ``python``, reading ``here``.

    A shell script, so a folder whose path holds a space still works, which a
    ``#!`` line naming the interpreter would not.
    """
    return (
        "#!/bin/sh\n"
        f'exec {shlex.quote(python)} -m image_roll.demo.stand_in {shlex.quote(str(here))} "$@"\n'
    )


def _entry(level: str, msg: str, **fields: str) -> str:
    now = datetime.datetime.now().astimezone().isoformat()
    return json.dumps({"time": now, "level": level, "msg": msg, **fields})


def main(argv: Sequence[str], *, here: Path) -> int:
    """Write the log immich-go would write for the roll folder ``argv`` ends with, and exit 0.

    ``here`` is the folder that holds :data:`LEFT_OUT_FILE`. With no
    ``--log-file`` the stand-in writes nothing.
    """
    folder = Path(argv[-1])
    log_file = next((a.split("=", 1)[1] for a in argv if a.startswith("--log-file=")), None)
    if log_file is None:
        return 0
    listed = here / LEFT_OUT_FILE
    left_out: list[list[str]] = json.loads(listed.read_text()) if listed.exists() else []
    lines = [
        _entry("INFO", "immich-go version:0.32.0 (a stand-in that contacts no server)"),
        *(
            _entry("WARN", event, file=f"{folder.name}:{path}", reason=reason)
            for path, event, reason in left_out
        ),
        _entry("INFO", "Upload summary:"),
    ]
    log = Path(log_file)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as written:  # immich-go appends to an existing log
        written.write("".join(line + "\n" for line in lines))
    return 0


@contextlib.contextmanager
def immich(key: str) -> Iterator[str]:
    """A stand-in Immich on ``127.0.0.1`` for the ``with`` block. Yields its address.

    It answers ``POST`` :data:`CHECK_PATH` from a client that sends ``key`` as
    Immich answers for an asset it holds: ``reject``, ``duplicate``, not in the
    trash. Any other request gets 404, and a request with another key 401.
    """

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            """Quiet: the demo prints the upload's own message."""

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("x-api-key") != key:
                self._send(401, {"message": "Invalid API key", "statusCode": 401})
            elif self.path != CHECK_PATH:
                self._send(404, {"message": f"Cannot POST {self.path}", "statusCode": 404})
            else:
                assets = json.loads(body)["assets"]
                self._send(200, {"results": [_held(asset["id"]) for asset in assets]})

        def _send(self, status: int, payload: object) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    serving = threading.Thread(target=server.serve_forever, name="stand-in-immich", daemon=True)
    serving.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        serving.join()


def _held(asset_id: str) -> dict[str, object]:
    return {
        "id": asset_id,
        "action": "reject",
        "reason": "duplicate",
        "assetId": str(uuid.uuid4()),
        "isTrashed": False,
    }


if __name__ == "__main__":
    sys.exit(main(sys.argv[2:], here=Path(sys.argv[1])))
