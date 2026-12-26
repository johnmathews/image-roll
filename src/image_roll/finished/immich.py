"""What the sending of finished photos asks of Immich, over its HTTP API.

Read in the server's source at the tag v3.4.3 (``docs/promote-upload.md`` §17.4). The key needs the
five permissions of :data:`PERMISSIONS`. No message holds the key, or a password of the address.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import image_roll
from image_roll.upload.immich_check import (
    ImmichCheckError,
    NoRedirect,
    address_of,
    key_for_a_header,
    redact,
    without_userinfo,
)

PERMISSIONS = ("asset.upload", "asset.read", "tag.create", "tag.asset", "stack.create")
#: How long a request waits for Immich, in seconds. A photo is hashed and filed before it answers.
TIMEOUT = 120.0
_ANSWER_LIMIT = 8 * 1024 * 1024
_CHUNK = 1024 * 1024
_QUOTED = 200


class NoAnswerError(Exception):
    """Immich gave no answer, or none that is Immich's. The text says why, in a sentence."""

    def __init__(self, why: str, *, choked: bool = False) -> None:
        super().__init__(why)
        #: It answered this photo's requests until this one, and to this one with an error of its
        #: own (HTTP 5xx). So it is there, and can be ill or have trouble with this photo.
        self.choked = choked


class RefusedError(Exception):
    """Immich said no. The text says why, in a sentence."""

    def __init__(self, why: str, status: int) -> None:
        super().__init__(why)
        self.status = status


@dataclass(frozen=True, slots=True)
class Held:
    """A photo that Immich has the bytes of."""

    asset_id: str
    trashed: bool


@dataclass(frozen=True, slots=True)
class Asset:
    """A photo of Immich's as it is now."""

    asset_id: str
    trashed: bool
    stack_id: str | None = None
    #: The cover of the stack it is in.
    cover: str | None = None


class Immich:
    """One server and its key. Raises :class:`NoAnswerError` when the settings name none."""

    def __init__(self, server: str | None, key: str | None) -> None:
        if not server or not key:
            missing = "server address" if not server else "API key"
            raise NoAnswerError(f"The settings of image-roll have no Immich {missing}.")
        try:
            self._address, self._key = address_of(server), key_for_a_header(key)
        except ImmichCheckError as error:
            raise NoAnswerError(f"Immich can't be asked: {error.reason}.") from error
        self._shown = without_userinfo(self._address)
        self._answered = False

    def find(self, checksums: Mapping[str, str]) -> dict[str, Held]:
        """The files that Immich has, by the caller's id. ``checksums`` are their SHA-1."""
        asked = [{"id": name, "checksum": sha1} for name, sha1 in checksums.items()]
        answer = self._json("POST", "/api/assets/bulk-upload-check", {"assets": asked})
        results = answer.get("results") if isinstance(answer, dict) else None
        if not isinstance(results, list) or {_text(each, "id") for each in results} != {*checksums}:
            raise self._odd("the check of the checksums")
        return {
            _text(each, "id"): Held(_text(each, "assetId"), each.get("isTrashed") is True)
            for each in results
            if each.get("action") == "reject" and each.get("reason") == "duplicate"
        }

    def upload(self, path: Path, name: str, sha1: str, taken: datetime) -> str:
        """Send a photo, unless Immich has its bytes. The asset's id. Raises ``OSError`` when the
        file can't be read."""
        fields = {
            "fileCreatedAt": taken.isoformat(),
            "fileModifiedAt": taken.isoformat(),
            "filename": name,
        }
        mark = uuid.uuid4().hex
        head = "".join(
            f'--{mark}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'
            for field, value in fields.items()
        )
        # Our own name: no quote and no line break of a stranger's.
        safe = "".join("_" if each in '"\\' or not each.isprintable() else each for each in name)
        head += (
            f'--{mark}\r\nContent-Disposition: form-data; name="assetData"; filename="{safe}"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        )
        before, after = head.encode(), f"\r\n--{mark}--\r\n".encode()
        with path.open("rb") as file:
            size = len(before) + path.stat().st_size + len(after)

            def body() -> Iterator[bytes]:
                yield before
                while chunk := file.read(_CHUNK):
                    yield chunk
                yield after

            answer = self._ask(
                "POST",
                "/api/assets",
                body(),
                {
                    "Content-Type": f"multipart/form-data; boundary={mark}",
                    "Content-Length": str(size),
                    "x-immich-checksum": sha1,
                },
            )
        return self._id_in(answer, "an upload")

    def tag(self, name: str, asset_id: str) -> None:
        """Put a tag on a photo. One that has it keeps it."""
        tags = self._json("PUT", "/api/tags", {"tags": [name]})
        if not isinstance(tags, list) or len(tags) != 1:
            raise self._odd("a tag")
        tag_id = self._id_in(tags[0], "a tag")
        answer = self._json("PUT", f"/api/tags/{tag_id}/assets", {"ids": [asset_id]})
        if not isinstance(answer, list) or len(answer) != 1 or not isinstance(answer[0], dict):
            raise self._odd("a tag")
        if answer[0].get("success") is not True and answer[0].get("error") != "duplicate":
            said = redact(str(answer[0].get("error")), self._key)[:_QUOTED]
            raise RefusedError(f"Immich at {self._shown} did not tag the photo: {said}.", 200)

    def look(self, asset_id: str) -> Asset | None:
        """A photo as it is now. ``None`` when Immich lets this key see none with this id: it is
        deleted, or in the locked folder."""
        try:
            answer = self._json("GET", f"/api/assets/{asset_id}")
        except RefusedError as error:
            if error.status in (400, 404):
                return None
            raise
        found, stack = self._id_in(answer, "a photo"), answer.get("stack")
        if stack is None:
            return Asset(found, answer.get("isTrashed") is True)
        return Asset(
            found,
            answer.get("isTrashed") is True,
            self._id_in(stack, "a stack"),
            _text(stack, "primaryAssetId"),
        )

    def stack(self, asset_ids: Sequence[str]) -> str:
        """Make one stack of these, the first on top. The stack's id."""
        answer = self._json("POST", "/api/stacks", {"assetIds": list(asset_ids)})
        return self._id_in(answer, "a stack")

    # --- the requests --------------------------------------------------------------------------

    def _json(self, method: str, path: str, body: object = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        return self._ask(method, path, data, {"Content-Type": "application/json"})

    def _ask(
        self, method: str, path: str, data: bytes | Iterator[bytes] | None, headers: dict[str, str]
    ) -> Any:
        request = urllib.request.Request(
            self._address + path,
            data=data,
            method=method,
            headers={
                "Accept": "application/json",
                "User-Agent": f"image-roll/{image_roll.__version__}",
                "x-api-key": self._key,
                **headers,
            },
        )
        opener = urllib.request.build_opener(NoRedirect())
        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                raw = response.read(_ANSWER_LIMIT)
        except urllib.error.HTTPError as error:
            with error:  # It holds the connection.
                raise self._refusal(error) from error
        except (OSError, http.client.HTTPException) as error:
            # URLError and TimeoutError are kinds of OSError.
            why = redact(str(getattr(error, "reason", None) or error), self._key)
            said = why or type(error).__name__
            raise NoAnswerError(f"Immich at {self._shown} did not answer: {said}.") from error
        try:
            answer = json.loads(raw)
        except ValueError as error:
            raise self._odd("a request") from error
        self._answered = True
        return answer

    def _refusal(self, error: urllib.error.HTTPError) -> NoAnswerError | RefusedError:
        try:
            body = json.loads(error.read(64 * 1024))
        except (OSError, ValueError, http.client.HTTPException):
            body = None
        message = body.get("message") if isinstance(body, dict) else None
        said = redact(str(message or error.reason), self._key).strip()[:_QUOTED].rstrip(".")
        if error.code >= 500 or 300 <= error.code < 400:
            return NoAnswerError(
                f"Immich at {self._shown} can't answer now: HTTP {error.code}, {said}.",
                choked=self._answered and error.code >= 500,
            )
        hint = ""
        if error.code in (401, 403):
            hint = f" The API key needs these permissions: {', '.join(PERMISSIONS)}."
        why = f"Immich at {self._shown} refused: HTTP {error.code}, {said}.{hint}"
        return RefusedError(why, error.code)

    def _id_in(self, answer: Any, what: str) -> str:
        found = answer.get("id") if isinstance(answer, dict) else None
        if not isinstance(found, str) or not found:
            raise self._odd(what)
        return found

    def _odd(self, what: str) -> NoAnswerError:
        return NoAnswerError(
            f"What answers at {self._shown} does not answer as Immich 3 does, on {what}."
        )


def _text(values: Any, name: str) -> str:
    found = values.get(name) if isinstance(values, dict) else None
    return found if isinstance(found, str) else ""
