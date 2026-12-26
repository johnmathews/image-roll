"""What a person in the app reads when a RAW file could not be prepared (``docs/render.md`` §10.5).

The commands print what they know, with paths and darktable's own log. The app gets one plain
sentence that says why, and one that says what to do.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from image_roll.render.errors import Why
from image_roll.render.recipe import ENGINE_VERSION
from image_roll.render.reduced import Unplaced

_AGAIN = "Try again."
_LOG = "The server's log has the details: journalctl -u image-roll-render-queue."


@dataclass(frozen=True, slots=True)
class Reason:
    """Why a RAW file is not ready, and what to do about it."""

    why: Why
    message: str
    hint: str


#: What follows "Couldn't prepare <file>: ", and the hint.
_WORDS: Mapping[Why, tuple[str, str]] = {
    Why.PROGRAM: (
        "darktable or exiftool, which the server needs for RAW files, is missing, does not "
        "start or is another version.",
        f"Install darktable {ENGINE_VERSION} and exiftool as docs/runbook.md §3 says, then try "
        f"again. {_LOG}",
    ),
    Why.NO_ROOM: (
        "a disk of the server is too full.",
        "Free some room on the server, then try again.",
    ),
    Why.DISK: (
        "a file or a folder on the server is missing or can't be used.",
        f"Check that the photos dataset is mounted, then try again. {_LOG}",
    ),
    Why.CHANGED: (
        "the file on the server is no longer the one that was copied from the card. It was not "
        "touched.",
        "Look at the file: it or its disk is damaged. Keep the card if it still has the photo.",
    ),
    Why.MEMORY: (
        "the server most likely ran out of memory.",
        _AGAIN,
    ),
    Why.NO_PICTURE: (
        "darktable made no whole picture of it. It may not know this kind of file.",
        _LOG,
    ),
    Why.NOT_STARTED: (
        "the server has not started on it.",
        "Check the service that prepares RAW files, as docs/runbook.md §7.9 says. Then try again.",
    ),
    Why.UNKNOWN: (
        "it was stopped before it was done.",
        f"{_AGAIN} {_LOG}",
    ),
}


def reason(why: Why, name: str) -> Reason:
    """What a person reads about the file called ``name``."""
    message, hint = _WORDS[why]
    return Reason(why, f"Couldn't prepare {name}: {message}", hint)


#: What follows "The <format> and the RAW file of <photo> couldn't be lined up".
_UNPLACED: Mapping[Unplaced, str] = {
    Unplaced.NO_MATCH: ".",
    Unplaced.NO_PREVIEW: ", because the {kind} has no preview.",
    Unplaced.PREVIEW_DAMAGED: ", because the preview of the {kind} can't be read.",
}


def why_unplaced(why: Unplaced, photo: str, kind: str) -> str:
    """Why nobody can tell where the RAW lies beside the camera's picture. ``kind`` is that
    file's format as a person says it."""
    rest = _UNPLACED[why].format(kind=kind)
    return f"The {kind} and the RAW file of {photo} couldn't be lined up{rest}"
