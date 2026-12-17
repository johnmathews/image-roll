"""Serving a shot's cached proxy, and nothing else from the disk.

The path of a proxy is never taken from the request. It comes from the shot's
catalogue rows through :func:`image_roll.analysis.preview.proxy_path`. Before a
byte is read the path is resolved, links included, and must still lie inside
``Settings.previews``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import Request, Response
from fastapi.responses import FileResponse

from image_roll.analysis.preview import CACHE_VERSION, ProxySize, cache_path, proxy_path
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    REVIEWABLE_ROLL_STATES,
    Roll,
    RollState,
    Shot,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web.errors import ApiError

NO_PREVIEW = "no_preview"
#: The image is kept by the browser and checked against the server on every use.
CACHE_CONTROL = "private, no-cache"
_SAFE = "The original is safe in the inbox."
_DAYS = REJECT_RETENTION.days


def inside(settings: Settings, path: Path) -> bool:
    """Whether ``path``, with every link followed, is a file's place under the previews folder."""
    root = settings.previews.resolve()
    resolved = path.resolve()
    return resolved != root and resolved.is_relative_to(root)


def preview_response(
    settings: Settings, catalogue: Catalogue, shot_id: int, size: ProxySize, request: Request
) -> Response:
    """The shot's cached JPEG, a 304 when the caller already holds it, or a 404 that says why."""
    shot = catalogue.get_shot(shot_id)
    roll = catalogue.get_roll_by_id(shot.roll_id)
    # The server analyses through the deploy's helper, with no network (runbook §6).
    again = f"sudo image-roll-analyse {roll.name}"
    name = shot.key.rsplit("/", 1)[-1]
    analysis = catalogue.get_shot_analysis(shot.id)
    where = _originals(catalogue, roll, shot)
    # A roll past review is never analysed again, so its hints do not say to.
    reviewable = roll.state in REVIEWABLE_ROLL_STATES
    if where.stage is Stage.DELETED:
        raise _no_preview(
            f"{name} has no preview: the shot was not kept, and its files were deleted "
            f"{_DAYS} days after its roll was closed.",
            "Nothing is left of the shot on this dataset. The catalogue keeps the record "
            "that it was not kept and was deleted.",
        )
    if where.stage is Stage.SET_ASIDE:
        raise _no_preview(
            f"{name} has no preview: the shot was not kept, and it was set aside when its roll was "
            "closed, and its preview was removed then.",
            f"{where.sentence} Open the file itself to look at it.",
        )
    if analysis is None and shot.shape is ShotShape.VIDEO and roll.state is not RollState.INGESTED:
        # Rolls analysed before ADR-0021 have no row for a video.
        raise _no_preview(
            f"{name} has no poster: its roll {roll.name!r} was analysed before analysis made "
            "posters of videos.",
            f"{_SAFE} Analyse the roll again to make its posters: {again}"
            if reviewable
            else f"{where.sentence} The roll is past review, so no poster is made now. Open the "
            "video file itself to look at it.",
        )
    if analysis is None:
        raise _no_preview(
            f"{name} has no preview yet: its roll {roll.name!r} has not been analysed since "
            "the shot was ingested.",
            f"{_SAFE} Analyse the roll to make its previews: {again}"
            if reviewable
            else f"{where.sentence} The roll is past review, so no preview is made now.",
        )
    if analysis.source_sha256 is None:
        why = analysis.no_preview_reason or "No file of the shot gave an image."
        raise _no_preview(
            f"{name} has no preview: {why}",
            f"{_SAFE} Nothing needs doing unless the file should be readable. If it should, "
            f"check it and run: {again}"
            if reviewable
            else f"{where.sentence} Nothing needs doing: the roll is past review.",
        )
    path = proxy_path(settings, catalogue, shot.id, size)
    if path is None:
        raise _no_preview(
            f"The preview of {name} is missing from the cache: "
            f"{cache_path(settings, roll.name, analysis.source_sha256, size)} does not exist.",
            f"{_SAFE} Make the preview again: {again}"
            if reviewable
            else f"{where.sentence} The roll is past review, so the preview is not made "
            "again. Open the file itself to look at it.",
        )
    if not inside(settings, path):
        raise _no_preview(
            f"The preview of {name} was not served: its cache entry leads outside the previews "
            "folder through a link, and the server reads previews from that folder only.",
            f"{where.sentence} Remove the link from "
            f"{settings.previews / CACHE_VERSION / roll.name}"
            + (f", then run: {again}" if reviewable else "."),
        )
    stat = path.stat()
    etag = (
        f'"{CACHE_VERSION}-{analysis.source_sha256[:16]}-{size.value}-'
        f'{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    )
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
    if etag in _tags(request.headers.get("if-none-match", "")):
        return Response(status_code=304, headers=headers)
    return FileResponse(path, media_type="image/jpeg", headers=headers)


@dataclass(frozen=True, slots=True)
class _Originals:
    """Where a shot's original files are now."""

    #: ``DELETED``, ``SET_ASIDE``, ``ARCHIVED``, or ``INBOX`` for every stage before those.
    stage: Stage
    #: A sentence that says where, with paths relative to the photos root.
    sentence: str


def _originals(catalogue: Catalogue, roll: Roll, shot: Shot) -> _Originals:
    """Where the shot's files are, from their stages: the inbox is only their first home.

    A kept file moves to ``library/`` when its roll is archived. A file that was
    not kept moves to ``_rejected/<roll>/`` when the roll is closed and is deleted
    ``REJECT_RETENTION`` later (ADR-0010).
    """
    files = catalogue.list_files(shot_id=shot.id)
    stages = {record.stage for record in files}
    if stages == {Stage.DELETED}:
        return _Originals(Stage.DELETED, "The original was deleted.")
    if stages & {Stage.SET_ASIDE, Stage.DELETED}:
        return _Originals(
            Stage.SET_ASIDE,
            f"The original is set aside in _rejected/{roll.name}, and is deleted {_DAYS} days "
            "after the close.",
        )
    kept = [record.library_path for record in files if record.library_path is not None]
    if kept:
        return _Originals(
            Stage.ARCHIVED, f"The original is kept in the library, at library/{kept[0]}."
        )
    return _Originals(Stage.INBOX, f"The original is safe in the inbox, in 00_inbox/{roll.name}.")


def _tags(header: str) -> set[str]:
    """The entity tags of an ``If-None-Match`` header, weak ones included."""
    return {tag.strip().removeprefix("W/") for tag in header.split(",") if tag.strip()}


def _no_preview(message: str, hint: str) -> ApiError:
    return ApiError(404, NO_PREVIEW, message, hint=hint)
