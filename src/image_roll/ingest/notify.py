"""Tell a person what an ingest did, through an ntfy topic.

``send`` makes one plain-text HTTP POST with the standard library. The command
in ``cli.py`` calls it when ``IMAGE_ROLL_NTFY_URL`` is set, and turns a
:class:`NotificationError` into a warning: a notification that cannot be sent
never changes what the ingest did or how the command exits.
"""

from __future__ import annotations

import http.client
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from image_roll.config import ENV_NTFY_URL
from image_roll.errors import ImageRollError

if TYPE_CHECKING:
    from image_roll.ingest.run import IngestResult

#: Seconds to wait for the ntfy server. An ingest must not hang on a notification.
DEFAULT_TIMEOUT = 5.0


class NotificationError(ImageRollError):
    """A notification could not be sent. The ingest itself is not affected."""


def send(url: str, message: str, *, timeout: float = DEFAULT_TIMEOUT) -> None:
    """POST ``message`` as plain text to the ntfy topic at ``url``.

    Raises :class:`NotificationError` when the URL is not an http or https
    address, the server cannot be reached in ``timeout`` seconds, or it answers
    with an error. The error names the server's host and never the rest of the
    URL, because an ntfy topic name works as a password.
    """
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        host = None
    if host is None or parts.scheme not in ("http", "https"):
        raise NotificationError(
            "Couldn't send the notification: the ntfy URL is not an http or https address.",
            hint=f"Set {ENV_NTFY_URL} to the topic's full URL, for example "
            "https://ntfy.example.org/my-topic.",
        )
    request = urllib.request.Request(
        url,
        data=message.encode("utf-8"),
        method="POST",
        headers={"Content-Type": "text/plain; charset=utf-8"},
    )
    try:
        # A fresh opener reads the proxy settings in force now, not at first use.
        with urllib.request.build_opener().open(request, timeout=timeout):
            pass
    except urllib.error.HTTPError as error:
        with error:  # It holds the connection.
            raise _not_sent(host, f"the server answered {error.code} {error.reason}") from error
    except (OSError, http.client.HTTPException) as error:
        cause = getattr(error, "reason", error)
        if isinstance(cause, TimeoutError):
            raise _not_sent(host, f"the request timed out after {timeout:g} seconds") from error
        raise _not_sent(host, str(cause) or type(cause).__name__) from error


def roll_message(result: IngestResult) -> str | None:
    """The message for a run that ended well. ``None`` when there is nothing to say.

    A run says something when it completed a roll, and when a catalogued roll's
    folder is missing from the dataset, which it repeats on every run.
    """
    lines = [
        f"Roll {roll.name}, left unfinished by an earlier run, is now complete: "
        f"{_counts(roll.shots, roll.videos)}."
        for roll in result.finished
    ]
    if result.roll is not None:
        lines.append(f"New roll {result.roll.name}: {_counts(result.shots, result.videos)}.")
    left = len(result.not_copied)
    if lines and left == 1:
        lines.append("1 entry on the source was not copied. The command's output names it.")
    elif lines and left:
        lines.append(
            f"{left} entries on the source were not copied. The command's output names them."
        )
    lines.extend(
        f"Roll {name} is in the catalogue and its folder is missing from the dataset. "
        "The command's output has the details."
        for name in result.rolls_missing
    )
    return "\n".join(lines) or None


def failure_message(source: Path, reason: str) -> str:
    """The message for a run that failed: the source and why."""
    return f"Ingest of {source} failed. {reason}"


def _counts(shots: int, videos: int) -> str:
    total = "1 shot" if shots == 1 else f"{shots} shots"
    return f"{total}, {videos} of them {'a video' if videos == 1 else 'videos'}"


def _not_sent(host: str, why: str) -> NotificationError:
    return NotificationError(
        f"Couldn't send the notification to {host}: {why}.",
        hint=f"The ingest itself is not affected. Check that the ntfy server is reachable and "
        f"that {ENV_NTFY_URL} is right.",
    )
