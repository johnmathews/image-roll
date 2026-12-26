"""The RAW file of a shot for the Edit view: ask for it, see how it stands, and get it
(``docs/api.md`` §4.21).

Nothing here renders. Asking writes a request into the render queue, and a service of its own
prepares the file (``docs/render.md`` §10). Whether it is ready is read from the disk each time,
so there is no state here that a restart could lose.

No path comes from the request: a shot's RAW is found through its rows in the catalogue, and the
picture that is served must lie inside the cache with every link followed.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request, Response
from fastapi import Path as PathParameter
from pydantic import BaseModel, ConfigDict

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, FileKind, FileRecord, Roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.preview_cache import REDUCED_RAWS
from image_roll.progress.reader import read_progress
from image_roll.progress.record import RunKind
from image_roll.render.errors import Why
from image_roll.render.queue import Entry, Queue, Standing
from image_roll.render.reasons import reason
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import reduced_file, size_of
from image_roll.web.errors import ApiError
from image_roll.web.guard import require_json
from image_roll.web.previews import CACHE_CONTROL, etags, inside

type Json = dict[str, Any]
#: SQLite's largest row id. A larger number cannot be a shot's id.
type ShotId = Annotated[int, PathParameter(ge=1, le=2**63 - 1)]

RAW_PATH = "/api/shots/{shot_id}/raw"
NO_RAW_FILE = "no_raw_file"
RAW_NOT_READY = "raw_not_ready"
#: Plain numbers behind a short header. No media type names that.
MEDIA_TYPE = "application/octet-stream"


class _Nothing(BaseModel):
    """The body of the request for a RAW file: ``{}``."""

    model_config = ConfigDict(extra="forbid")


def install_raws(
    app: FastAPI, settings: Settings, *, open_catalogue: Callable[[], Catalogue]
) -> None:
    """Add the routes of a shot's RAW file. ``open_catalogue`` is the app's own."""
    queue = Queue(settings)

    @app.get(RAW_PATH)
    def get_raw(shot_id: ShotId) -> Json:
        with open_catalogue() as catalogue:
            roll, record = _raw_of(catalogue, shot_id)
        return _state(settings, queue, shot_id, roll, record)

    @app.post(RAW_PATH, dependencies=[Depends(require_json)])
    def ask_for_raw(shot_id: ShotId, body: _Nothing) -> Json:
        with open_catalogue() as catalogue:
            roll, record = _raw_of(catalogue, shot_id)
        if _picture(settings, roll, record) is None:
            queue.ask(roll.name, record.sha256)
        return _state(settings, queue, shot_id, roll, record)

    @app.get(RAW_PATH + "/picture", response_class=Response)
    def get_raw_picture(shot_id: ShotId, request: Request) -> Response:
        with open_catalogue() as catalogue:
            roll, record = _raw_of(catalogue, shot_id)
        return _served(settings, roll, record, request)


def _raw_of(catalogue: Catalogue, shot_id: int) -> tuple[Roll, FileRecord]:
    """The shot's RAW file and its roll. Refuses a roll past review and a shot without a RAW."""
    shot = catalogue.get_shot(shot_id)
    roll = catalogue.get_roll_by_id(shot.roll_id)
    name = shot.key.rsplit("/", 1)[-1]
    if roll.state not in REVIEWABLE_ROLL_STATES:
        raise ApiError(
            409,
            "roll_not_reviewable",
            f"The RAW file of {name} can't be edited: its roll {roll.name!r} is {roll.state}, and "
            "photos are edited only while their roll is under review.",
            hint="An approved roll stays as it is.",
        )
    for record in catalogue.list_files(shot_id=shot.id):
        if record.kind is FileKind.RAW:
            return roll, record
    raise ApiError(
        409,
        NO_RAW_FILE,
        f"{name} has no RAW file, so there is none to prepare.",
        hint="Edit its JPG or HEIC. A preset needs a RAW file.",
    )


def _state(settings: Settings, queue: Queue, shot_id: int, roll: Roll, record: FileRecord) -> Json:
    # The queue first: it lets go of a request only once the picture is there.
    entry = queue.look(roll.name, record.sha256)
    if entry is not None and not settings.previews.is_dir():
        # The request waits for the dataset, however long it takes. A person should know.
        entry = Entry(Standing.FAILED, Why.DISK)
    size = _picture(settings, roll, record)
    answer: Json = {
        "state": "not_asked",
        "file": record.rel_path.name,
        "analysis": None,
        "reason": None,
        "picture": None,
    }
    if size is not None:
        answer["state"] = "ready"
        answer["picture"] = {
            "url": f"/api/shots/{shot_id}/raw/picture",
            "width": size[0],
            "height": size[1],
        }
    elif entry is not None and entry.standing is Standing.FAILED:
        words = reason(entry.why or Why.UNKNOWN, record.rel_path.name)
        answer["state"] = "failed"
        answer["reason"] = {"code": words.why.value, "message": words.message, "hint": words.hint}
    elif entry is not None:
        answer["state"] = entry.standing.value
        if entry.standing is Standing.WAITING:
            answer["analysis"] = _analysis(settings)
            if answer["analysis"] is not None:
                answer["state"] = "waiting_for_analysis"
    return answer


def _analysis(settings: Settings) -> Json | None:
    """The analysis that runs or waits for its turn, and how far it is."""
    for run in read_progress(settings.progress_dir, datetime.now(UTC)):
        record = run.record
        if record.kind is RunKind.ANALYSIS and not record.ended and not run.stalled:
            return {
                "roll": record.roll,
                "done": record.files_done,
                "total": record.files_total,
                "eta_seconds": run.eta_seconds,
            }
    return None


def _picture(settings: Settings, roll: Roll, record: FileRecord) -> tuple[int, int] | None:
    """The size of the reduced picture, when a whole one is there."""
    path = reduced_file(settings, roll.name, record.sha256)
    return size_of(path) if inside(settings, path) else None


def _served(settings: Settings, roll: Roll, record: FileRecord, request: Request) -> Response:
    path: Path = reduced_file(settings, roll.name, record.sha256)
    not_ready = ApiError(
        404,
        RAW_NOT_READY,
        f"The RAW file {record.rel_path.name} is not ready, so there is no picture of it.",
        hint="Ask for the RAW file, and get the picture once its state is 'ready'.",
    )
    if _picture(settings, roll, record) is None:
        raise not_ready
    try:
        # Read whole, so that a clean-up meanwhile cannot cut the answer short.
        with path.open("rb") as file:
            stat, content = os.fstat(file.fileno()), file.read()
    except FileNotFoundError:
        raise not_ready from None
    recipe = RECIPE.identity.rpartition("-")[2]
    etag = f'"{REDUCED_RAWS}-{record.sha256[:16]}-{recipe}-{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
    if etag in etags(request.headers.get("if-none-match", "")):
        return Response(status_code=304, headers=headers)
    return Response(content, media_type=MEDIA_TYPE, headers=headers)
