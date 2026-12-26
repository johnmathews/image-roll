"""An Immich that keeps what it is sent, on a local port. It is no real server.

It does what Immich's source at v3.4.3 does with the seven requests that the sending makes: photos
are told apart by their SHA-1, a tag stays once it is on, and a stack takes in the whole of each
stack whose cover is in the request (``docs/promote-upload.md`` §17.4). A test looks in
:attr:`FakeImmich.assets`, and changes what the owner could change.
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

KEY = "s3cr3t-Api-Key-0123456789abcdef"


@dataclass(slots=True)
class Kept:
    """One photo in the fake."""

    asset_id: str
    sha1: str
    name: str
    content: bytes = b""
    fields: dict[str, str] = field(default_factory=dict)
    trashed: bool = False
    #: In the locked folder, where no API key sees it.
    locked: bool = False
    tags: set[str] = field(default_factory=set)
    stack_id: str | None = None


@dataclass(slots=True)
class FakeImmich:
    url: str = ""
    assets: dict[str, Kept] = field(default_factory=dict)
    #: The cover of each stack.
    stacks: dict[str, str] = field(default_factory=dict)
    tag_ids: dict[str, str] = field(default_factory=dict)
    #: Every request, as its method and its path without ids.
    calls: list[str] = field(default_factory=list)
    #: Answers of a test's own, by the same text: a status and a body, or ``None`` to hang up.
    answers: dict[str, tuple[int, Any] | None] = field(default_factory=dict)
    #: Where a test sends a request on to, by the same text.
    redirects: dict[str, str] = field(default_factory=dict)
    #: Do this request once, and hang up instead of saying so.
    deaf_after: str | None = None
    #: Runs before a request is answered.
    meanwhile: Callable[[str], None] = lambda call: None

    def has(self, sha1: str, name: str = "original") -> Kept:
        """Put a photo in, as immich-go did with an original."""
        kept = Kept(str(uuid.uuid4()), sha1, name)
        self.assets[kept.asset_id] = kept
        return kept

    def by_sha1(self, sha1: str) -> list[Kept]:
        return [kept for kept in self.assets.values() if kept.sha1 == sha1]

    def in_stack(self, stack_id: str | None) -> set[str]:
        """The names of the photos in a stack."""
        return {
            kept.name for kept in self.assets.values() if stack_id and kept.stack_id == stack_id
        }

    def make_stack(self, asset_ids: list[str]) -> str:
        """``stack.repository.ts``, ``create``: the first is the cover."""
        for stack_id, cover in list(self.stacks.items()):
            if cover in asset_ids:
                for kept in self.assets.values():
                    if kept.stack_id == stack_id and kept.asset_id not in asset_ids:
                        asset_ids = [*asset_ids, kept.asset_id]
                del self.stacks[stack_id]
        made = str(uuid.uuid4())
        self.stacks[made] = asset_ids[0]
        for asset_id in asset_ids:
            self.assets[asset_id].stack_id = made
        return made

    # --- the requests --------------------------------------------------------------------------

    def answer(self, call: str, ids: list[str], body: bytes, headers: Any) -> tuple[int, Any]:
        def json_body() -> Any:
            return json.loads(body)

        def visible(asset_id: str) -> Kept | None:
            kept = self.assets.get(asset_id)
            return None if kept is None or kept.locked else kept

        match call:
            case "POST /api/assets/bulk-upload-check":
                results = []
                for asked in json_body()["assets"]:
                    held = self.by_sha1(asked["checksum"])
                    result = {"id": asked["id"], "action": "accept"}
                    if held:
                        result |= {
                            "action": "reject",
                            "reason": "duplicate",
                            "assetId": held[0].asset_id,
                            "isTrashed": held[0].trashed,
                        }
                    results.append(result)
                return 200, {"results": results}
            case "POST /api/assets":
                said = headers.get("x-immich-checksum")
                if held := self.by_sha1(said):
                    return 200, {"id": held[0].asset_id, "status": "duplicate"}
                fields, name, content = _form(headers["Content-Type"], body)
                sha1 = hashlib.sha1(content, usedforsecurity=False).hexdigest()
                kept = self.has(sha1, name)
                kept.content, kept.fields = content, fields
                return 201, {"id": kept.asset_id, "status": "created"}
            case "GET /api/assets/*":
                seen = visible(ids[0])
                if seen is None:
                    return 400, {"message": "Not found or no asset.read access"}
                stack = None
                if seen.stack_id is not None:
                    members = self.in_stack(seen.stack_id)
                    stack = {
                        "id": seen.stack_id,
                        "primaryAssetId": self.stacks[seen.stack_id],
                        "assetCount": len(members),
                    }
                return 200, {"id": seen.asset_id, "isTrashed": seen.trashed, "stack": stack}
            case "PUT /api/tags":
                [tag] = json_body()["tags"]
                tag_id = self.tag_ids.setdefault(tag, str(uuid.uuid4()))
                return 200, [{"id": tag_id, "value": tag}]
            case "PUT /api/tags/*/assets":
                tag = next(name for name, tag_id in self.tag_ids.items() if tag_id == ids[0])
                results = []
                for asset_id in json_body()["ids"]:
                    kept = self.assets[asset_id]
                    if tag in kept.tags:
                        results.append({"id": asset_id, "success": False, "error": "duplicate"})
                    else:
                        kept.tags.add(tag)
                        results.append({"id": asset_id, "success": True})
                return 200, results
            case "POST /api/stacks":
                asked_ids = json_body()["assetIds"]
                if len(asked_ids) < 2 or len(set(asked_ids)) != len(asked_ids):
                    return 400, {"message": "assetIds must contain at least 2 unique ids"}
                if any(visible(asset_id) is None for asset_id in asked_ids):
                    return 400, {"message": "Not found or no asset.update access"}
                made = self.make_stack(asked_ids)
                return 201, {"id": made, "primaryAssetId": asked_ids[0]}
        return 404, {"message": f"Cannot {call}"}


def _form(content_type: str, body: bytes) -> tuple[dict[str, str], str, bytes]:
    """The fields, the file's name and its bytes of a multipart request."""
    head = f"Content-Type: {content_type}\r\n\r\n".encode()
    fields: dict[str, str] = {}
    name, content = "", b""
    parsed = BytesParser().parsebytes(head + body)
    parts = parsed.get_payload()
    assert isinstance(parts, list)
    for part in parts:
        assert not isinstance(part, str)
        value = part.get_payload(decode=True)
        assert isinstance(value, bytes)
        if part.get_filename():
            name, content = str(part.get_filename()), value
        else:
            fields[str(part.get_param("name", header="content-disposition"))] = value.decode()
    return fields, name, content


@contextmanager
def running() -> Iterator[FakeImmich]:
    """The server for one test."""
    immich = FakeImmich()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            """Quiet."""

        def _serve(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            ids, path = [], []
            for part in self.path.split("/"):
                is_id = len(part) == 36 and part.count("-") == 4
                ids += [part] if is_id else []
                path.append("*" if is_id else part)
            call = f"{self.command} {'/'.join(path)}"
            immich.calls.append(call)
            immich.meanwhile(call)
            if call in immich.redirects:
                self.send_response(302)
                self.send_header("Location", immich.redirects[call])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.headers.get("x-api-key") != KEY:
                answer: tuple[int, Any] | None = (401, {"message": "Invalid API key"})
            elif call in immich.answers:
                answer = immich.answers[call]
            else:
                answer = immich.answer(call, ids, body, self.headers)
                if call == immich.deaf_after:
                    answer, immich.deaf_after = None, None
            if answer is None:
                self.close_connection = True
                return
            status, said = answer
            data = said if isinstance(said, bytes) else json.dumps(said).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = _serve

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    immich.url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield immich
    finally:
        server.shutdown()
        server.server_close()
