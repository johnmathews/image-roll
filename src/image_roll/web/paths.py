"""Paths in responses are relative to the photos root.

A message such as "the outbox folder /mnt/tank/photos/20_outbox/x exists" tells
a caller how the server's disks are laid out. :class:`RelativePaths` cuts the
photos root off every path in a response, so the same message reads
"20_outbox/x". It works on the text of a finished response, so a message
written anywhere in the pipeline is covered without that code knowing.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi.responses import JSONResponse

from image_roll.config import Settings

PHOTOS_ROOT = "the photos root"
CATALOGUE_FOLDER = "the catalogue's folder"


class RelativePaths:
    """Rewrites the server's own folders out of text: the photos root, and the folder of a
    catalogue kept outside it (``IMAGE_ROLL_CATALOGUE_DB``)."""

    def __init__(self, settings: Settings) -> None:
        roots: dict[str, str] = {}
        for folder, label in (
            (settings.photos_root, PHOTOS_ROOT),
            (settings.catalogue_db.parent, CATALOGUE_FOLDER),
        ):
            # As configured and with links followed: messages are written with either.
            for form in (folder, folder.resolve()):
                text = str(form).rstrip("/")
                if text and not any(_within(text, known) for known in roots):
                    roots[text] = label
        self._labels = roots
        # Longest first, so a root inside another is cut whole. A root counts only where a
        # path starts: "/photos" is no part of "/mnt/photos" or of "/photos-old".
        names = "|".join(re.escape(root) for root in sorted(roots, key=len, reverse=True))
        self._pattern = re.compile(rf"(?<![\w./-])({names})(?:(/)(?=[\w.])|/?(?![\w./-]))")

    def text(self, value: str) -> str:
        """``value`` with every path under a known folder made relative to it."""
        # A root with a path after it is cut off. A root on its own is named in words.
        return self._pattern.sub(lambda match: "" if match[2] else self._labels[match[1]], value)

    def walk(self, value: Any) -> Any:
        """A JSON value with every string in it rewritten. Keys are left as they are."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.walk(item) for item in value]
        if isinstance(value, dict):
            return {key: self.walk(item) for key, item in value.items()}
        return value

    def response_class(self) -> type[JSONResponse]:
        """The JSON response the app's endpoints answer with: every string passes ``text``."""
        paths = self

        class RelativeJSONResponse(JSONResponse):
            def render(self, content: Any) -> bytes:
                return super().render(paths.walk(content))

        return RelativeJSONResponse


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root + "/")
