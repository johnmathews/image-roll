"""Ask Immich, by SHA-1 checksum, whether it holds the files an upload sent (ADR-0019).

immich-go exits 0 after it leaves a file out, and its log names such a file only
under the messages upload knows (ADR-0014). So after a clean run upload asks
Immich itself: ``POST <server>/api/assets/bulk-upload-check`` with each file's
id and SHA-1, as Immich's OpenAPI spec defines it (4.0.0-rc.0 on ``main``, read
2026-12-16; the same endpoint in 3.x). The key needs the ``asset.upload``
permission, which an upload key has.

Immich answers each file with ``action: reject`` and ``reason: duplicate`` when
it holds that checksum, with ``isTrashed`` when only its trash holds it, and with
``action: accept`` when it does not. :func:`check_in_immich` returns the files
Immich does not hold, and those it holds only in its trash, each with why.

A check that cannot be made (no answer, a timeout, a status other than 2xx, an
answer of the wrong shape, a file that cannot be read) raises
:class:`ImmichCheckError`. No message holds the API key, or a password in the
server's address.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import image_roll
from image_roll.config import ENV_IMMICH_API_KEY, ENV_IMMICH_SERVER
from image_roll.errors import ImageRollError

#: Where Immich answers the check, under its server address.
CHECK_PATH = "/api/assets/bulk-upload-check"
#: How many files one request asks about.
BATCH = 500
#: How long one request waits for Immich, in seconds.
TIMEOUT = 30.0

#: Why a file is not in Immich, as the catalogue records it.
NOT_FOUND = "not found in Immich by checksum"
TRASHED = "in Immich's trash"

#: The most of an answer that is read. 500 results take some 75 KB.
_ANSWER_LIMIT = 8 * 1024 * 1024
#: How much of a file is read at a time for its checksum.
_CHUNK = 1024 * 1024
#: How long a message from Immich may be once quoted.
_QUOTED = 200
_REDACTED = "***"


class ImmichCheckError(ImageRollError):
    """Immich could not be asked whether it holds the files, so nothing is known."""

    def __init__(self, reason: str) -> None:
        super().__init__(
            f"Couldn't check that Immich holds the uploaded files: {reason}.",
            hint=f"Check that Immich is up and that {ENV_IMMICH_SERVER} and "
            f"{ENV_IMMICH_API_KEY} are right, then try again.",
        )
        #: What failed and why, in one clause. No key and no password is in it.
        self.reason = reason


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is not Immich's answer: a login page in front of it, say."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def sha1_of(path: Path) -> str:
    """The SHA-1 of the file's bytes, in hex, as Immich keeps an asset's checksum."""
    digest = hashlib.sha1(usedforsecurity=False)
    with path.open("rb") as source:
        while chunk := source.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def check_in_immich(
    server: str | None, key: str | None, files: Sequence[tuple[str, Path]]
) -> dict[str, str]:
    """Ask the Immich at ``server`` about each file, :data:`BATCH` at a time.

    ``files`` are pairs of an id, unique among them, and the path of the bytes
    that were sent. Returns, by id, each file Immich does not hold
    (:data:`NOT_FOUND`) or holds only in its trash (:data:`TRASHED`). A file
    Immich holds is not in it. Raises :class:`ImmichCheckError` when Immich
    cannot be asked or gives an answer of the wrong shape.
    """
    if not server or not key:
        missing = "the Immich server address" if not server else "the API key"
        raise ImmichCheckError(f"{missing} is not set")
    url, key = address_of(server) + CHECK_PATH, key_for_a_header(key)
    shown = without_userinfo(server.strip())
    found: dict[str, str] = {}
    for start in range(0, len(files), BATCH):
        batch = files[start : start + BATCH]
        assets = [{"id": file_id, "checksum": _checksum(path)} for file_id, path in batch]
        answer = _ask(url, shown, key, {"assets": assets})
        found.update(_verdicts(answer, [file_id for file_id, _ in batch], key))
    return found


def key_for_a_header(key: str) -> str:
    """The API key, for a header. Raises :class:`ImmichCheckError` for one that can be none: the
    errors of the HTTP library quote it whole."""
    if not key.isascii() or not key.isprintable():
        raise ImmichCheckError(
            f"the API key in {ENV_IMMICH_API_KEY} has a line break or another character that no "
            "key has. Copy it from Immich again"
        )
    return key


def address_of(server: str) -> str:
    """The server's address, for a path to follow. Raises :class:`ImmichCheckError` for one that
    can't be used."""
    try:
        parts = urllib.parse.urlsplit(server.strip())
        usable = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        usable = False
    if not usable:
        raise ImmichCheckError(
            f"the Immich server address {without_userinfo(server.strip())!r} is not an http "
            "or https address"
        )
    if "@" in parts.netloc:
        # urllib sends no credentials from an address, and its errors quote the netloc whole.
        raise ImmichCheckError(
            "the Immich server address holds a user name or password, which the check cannot "
            f"send; the API key is what logs in. Take the user name or password out of "
            f"{ENV_IMMICH_SERVER}"
        )
    return server.strip().rstrip("/")


def _checksum(path: Path) -> str:
    try:
        return sha1_of(path)
    except OSError as error:
        raise ImmichCheckError(
            f"{path} could not be read for its checksum ({error.strerror or error})"
        ) from error


def _ask(url: str, shown: str, key: str, body: dict[str, Any]) -> Any:
    """POST ``body`` to ``url`` and return the JSON answer. ``shown`` is the server for
    messages."""
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": f"image-roll/{image_roll.__version__}",
            "x-api-key": key,
        },
    )
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            raw = response.read(_ANSWER_LIMIT + 1)
    except urllib.error.HTTPError as error:
        with error:  # It holds the connection.
            raise ImmichCheckError(_refusal(error, shown, key)) from error
    except TimeoutError as error:
        raise ImmichCheckError(_silent(shown)) from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise ImmichCheckError(_silent(shown)) from error
        raise ImmichCheckError(
            f"Immich at {shown} could not be reached ({redact(str(error.reason), key)})"
        ) from error
    except (OSError, http.client.HTTPException) as error:
        raise ImmichCheckError(
            f"the connection to Immich at {shown} broke off ({redact(str(error), key)})"
        ) from error
    if len(raw) > _ANSWER_LIMIT:
        raise _malformed(f"it is longer than {_ANSWER_LIMIT} bytes")
    try:
        return json.loads(raw)
    except ValueError as error:
        raise _malformed("it is not JSON") from error


def _refusal(error: urllib.error.HTTPError, shown: str, key: str) -> str:
    """What an answer with a status other than 2xx says, with Immich's message when it gives one."""
    said = ""
    try:
        body = json.loads(error.read(64 * 1024))
    except (OSError, ValueError, http.client.HTTPException):
        body = None
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        said = f": {redact(body['message'], key).strip()[:_QUOTED]}"
    status = f"HTTP {error.code}{said or f' ({error.reason})'}"
    if 300 <= error.code < 400:
        return f"Immich at {shown} answered with a redirect ({status}), and the check follows none"
    if error.code in (401, 403):
        return (
            f"Immich at {shown} refused the API key ({status}). The key needs the "
            "asset.upload permission"
        )
    return f"Immich at {shown} answered {status}"


def _verdicts(answer: Any, ids: list[str], key: str) -> dict[str, str]:
    """The files of one batch that Immich does not hold, each with why."""
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _malformed("it holds no list of results")
    asked = set(ids)
    found: dict[str, str] = {}
    answered: set[str] = set()
    for result in results:
        if not isinstance(result, dict):
            raise _malformed("a result is not an object")
        file_id, action = result.get("id"), result.get("action")
        if not isinstance(file_id, str) or file_id not in asked or file_id in answered:
            raise _malformed(f"a result names {redact(str(file_id), key)[:_QUOTED]!r}")
        answered.add(file_id)
        if action == "reject" and result.get("reason") == "duplicate":
            if result.get("isTrashed") is True:
                found[file_id] = TRASHED
        elif action in ("accept", "reject"):
            found[file_id] = NOT_FOUND
        else:
            raise _malformed(f"a result's action is {redact(str(action), key)[:_QUOTED]!r}")
    if answered != asked:
        raise _malformed(f"it answers {len(answered)} of the {len(asked)} files asked about")
    return found


def _silent(shown: str) -> str:
    return f"Immich at {shown} did not answer within {TIMEOUT:g} seconds"


def _malformed(why: str) -> ImmichCheckError:
    return ImmichCheckError(f"Immich's answer is not the answer the check expects: {why}")


def without_userinfo(address: str) -> str:
    """The address with any ``user:password@`` taken out."""
    try:
        parts = urllib.parse.urlsplit(address)
        if parts.username is None and parts.password is None:
            return address
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = f"{host}:{parts.port}" if parts.port is not None else host
    except ValueError:
        return "(an address that cannot be read)"
    return urllib.parse.urlunsplit(parts._replace(netloc=netloc))


def redact(text: str, key: str) -> str:
    return text.replace(key, _REDACTED) if key else text
