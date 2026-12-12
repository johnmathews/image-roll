"""The front end's place: built files served beside the API.

The review front end is a single-page app (ADR-0007). Its build is a folder
with an ``index.html`` and hashed assets. When that folder exists the app
serves it at ``/``. When it does not, ``/`` says so in one line of plain text.

Nothing under ``/api`` is ever answered from the folder.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from fastapi import Response
from fastapi.responses import FileResponse, PlainTextResponse

INDEX = "index.html"
API_PREFIX = "/api"

#: Types named here, because a slim container has no system table to guess them from.
MEDIA_TYPES = {".woff2": "font/woff2"}

NOT_BUILT = (
    "image-roll review API. The front end is not built into this install, so there is no "
    "page here. The API is under /api, and docs/api.md lists its endpoints.\n"
)


def is_api_path(path: str) -> bool:
    return path == API_PREFIX or path.startswith(API_PREFIX + "/")


def page_response(static_dir: Path, path: str) -> Response | None:
    """What to serve for a ``GET`` of ``path`` that is no API route, or ``None`` for a 404.

    A file of the build is served as it is. A path with no file extension is a
    client-side route, which gets ``index.html``. Without a build, only ``/``
    answers, with a line that says the front end is missing.
    """
    if is_api_path(path):
        return None
    index = static_dir / INDEX
    if not index.is_file():
        return PlainTextResponse(NOT_BUILT) if path == "/" else None
    relative = PurePosixPath(path.lstrip("/"))
    if "\x00" in path:
        return None  # no file and no route has such a name, and the file system refuses it
    if relative.parts and ".." not in relative.parts:
        root = static_dir.resolve()
        candidate = (root / relative).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate, media_type=MEDIA_TYPES.get(candidate.suffix))
    if PurePosixPath(path).suffix:
        return None
    # The page is small and names hashed assets, so a browser must always ask for it again.
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
