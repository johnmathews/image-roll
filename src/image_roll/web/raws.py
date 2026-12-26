"""The RAW file of a shot for the Edit view: ask for it, see how it stands, and get it
(``docs/api.md`` §4.21).

Nothing here renders. Asking writes a request into the render queue, and a service of its own
prepares the file (``docs/render.md`` §10). Whether it is ready is read from the disk each time,
so there is no state here that a restart could lose. Once it is, the answer has what a page needs
to draw an edit without the server: the photo's own changes, the looks and the LUTs.

No path comes from the request: a shot's RAW is found through its rows in the catalogue, and the
picture that is served must lie inside the cache with every link followed. A LUT is asked for by
its checksum, and found among those the photo can have.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, NamedTuple

from fastapi import Depends, FastAPI, Request, Response
from fastapi import Path as PathParameter
from pydantic import BaseModel, ConfigDict

from image_roll.catalogue.look import NO_LOOK, as_json
from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, FileKind, FileRecord, Roll, Shot
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.edit.drawing import packed
from image_roll.lut.errors import LutError
from image_roll.lut.own_change import NO_CHANGE
from image_roll.presets.errors import LutsNotReadError
from image_roll.presets.fitted import Luts
from image_roll.preview_cache import REDUCED_RAWS, inside
from image_roll.progress.reader import read_progress
from image_roll.progress.record import RunKind
from image_roll.render.camera import CameraPicture, camera_picture
from image_roll.render.errors import Why
from image_roll.render.queue import Entry, Queue, Standing
from image_roll.render.reasons import reason, why_unplaced
from image_roll.render.recipe import RECIPE
from image_roll.render.reduced import Measured, measured_file, measured_with, reduced_file, size_of
from image_roll.web.edits import fits, names_of
from image_roll.web.errors import ApiError
from image_roll.web.guard import require_json
from image_roll.web.payloads import format_label
from image_roll.web.previews import CACHE_CONTROL, etags

type Json = dict[str, Any]
#: SQLite's largest row id. A larger number cannot be a shot's id.
type ShotId = Annotated[int, PathParameter(ge=1, le=2**63 - 1)]
#: The checksum of a LUT's file.
type LutKey = Annotated[str, PathParameter(pattern=r"^[0-9a-f]{64}$")]

RAW_PATH = "/api/shots/{shot_id}/raw"
NO_RAW_FILE = "no_raw_file"
RAW_NOT_READY = "raw_not_ready"
NO_LUT = "no_lut"
#: Plain numbers behind a short header. No media type names that.
MEDIA_TYPE = "application/octet-stream"
#: A LUT's address has its checksum in it, so what is behind it never changes.
FOR_GOOD = "private, max-age=31536000, immutable"


class _Raw(NamedTuple):
    """The RAW file of a shot."""

    shot: Shot
    roll: Roll
    record: FileRecord
    #: The JPG or HEIC beside it.
    camera: CameraPicture | None


class _Ready(NamedTuple):
    """A RAW file that a page can work on."""

    width: int
    height: int
    measured: Measured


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
            return _state(settings, queue, catalogue, _raw_of(settings, catalogue, shot_id))

    @app.post(RAW_PATH, dependencies=[Depends(require_json)])
    def ask_for_raw(shot_id: ShotId, body: _Nothing) -> Json:
        with open_catalogue() as catalogue:
            raw = _raw_of(settings, catalogue, shot_id)
            if _ready(settings, raw) is None:
                queue.ask(raw.roll.name, raw.record.sha256)
            return _state(settings, queue, catalogue, raw)

    @app.get(RAW_PATH + "/picture", response_class=Response)
    def get_raw_picture(shot_id: ShotId, request: Request) -> Response:
        with open_catalogue() as catalogue:
            raw = _raw_of(settings, catalogue, shot_id)
        return _served(settings, raw, request)

    @app.get(RAW_PATH + "/luts/{key}", response_class=Response)
    def get_raw_lut(shot_id: ShotId, key: LutKey) -> Response:
        with open_catalogue() as catalogue:
            raw = _raw_of(settings, catalogue, shot_id)
        content = _lut(settings, raw, key)
        return Response(content, media_type=MEDIA_TYPE, headers={"Cache-Control": FOR_GOOD})


def _raw_of(settings: Settings, catalogue: Catalogue, shot_id: int) -> _Raw:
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
    files = catalogue.list_files(shot_id=shot.id)
    for record in files:
        if record.kind is FileKind.RAW:
            return _Raw(shot, roll, record, camera_picture(settings, roll.name, shot, files))
    raise ApiError(
        409,
        NO_RAW_FILE,
        f"{name} has no RAW file, so there is none to prepare.",
        hint="Edit its JPG or HEIC. A preset needs a RAW file.",
    )


def _state(settings: Settings, queue: Queue, catalogue: Catalogue, raw: _Raw) -> Json:
    record = raw.record
    # The queue first: it lets go of a request only once the picture is there.
    entry = queue.look(raw.roll.name, record.sha256)
    if entry is not None and not settings.previews.is_dir():
        # The request waits for the dataset, however long it takes. A person should know.
        entry = Entry(Standing.FAILED, Why.DISK)
    ready = _ready(settings, raw)
    answer: Json = {
        "state": "not_asked",
        "file": record.rel_path.name,
        "analysis": None,
        "reason": None,
        "picture": None,
        "drawing": None,
    }
    if ready is not None:
        answer["state"] = "ready"
        answer["picture"] = {
            "url": f"/api/shots/{raw.shot.id}/raw/picture",
            "width": ready.width,
            "height": ready.height,
        }
        answer["drawing"] = _drawing(settings, catalogue, raw, ready.measured)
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


def _ready(settings: Settings, raw: _Raw) -> _Ready | None:
    """The reduced picture's size and what was measured, when both are there and whole."""
    path = reduced_file(settings, raw.roll.name, raw.record.sha256)
    if not (inside(settings, path) and inside(settings, measured_file(path))):
        return None
    camera = None if raw.camera is None else raw.camera.preview
    size = size_of(path)
    measured = None if size is None else measured_with(path, camera)
    return None if size is None or measured is None else _Ready(*size, measured)


def _drawing(settings: Settings, catalogue: Catalogue, raw: _Raw, measured: Measured) -> Json:
    """What a page needs to draw any edit of the photo by itself.

    Only for a RAW that is ready, for the LUTs are listed on the dataset. A page that waits asks
    every second or two, and a page that has this asks no more. When the disk does not give the
    LUTs there is no answer (``LutsNotReadError``): the page would draw the plain look as if that
    were the photo's own.
    """
    found, looks = fits(settings, raw.shot, raw.record), catalogue.preset_looks()
    luts = found.fitted

    def entry(preset: str | None) -> Json:
        fitted = luts.get(preset)
        # Without a LUT for no preset, the photo starts from the plain render (ADR-0043 §2).
        own = NO_CHANGE if fitted is None else fitted.change_for(measured.tones)
        url = None if fitted is None else f"/api/shots/{raw.shot.id}/raw/luts/{fitted.sha256}"
        look = NO_LOOK if preset is None else looks.get(preset, NO_LOOK)
        return {
            "preset": preset,
            "lut": url,
            "stops": own.stops,
            "contrast": own.contrast,
            "look": as_json(look),
        }

    return {
        "tones": asdict(measured.tones),
        "looks": [entry(preset) for preset in (None, *names_of(luts))],
        "looks_problem": _looks_problem(found),
        "place": None if measured.place is None else asdict(measured.place),
        "place_reason": _place_reason(raw, measured),
    }


def _looks_problem(luts: Luts) -> str | None:
    """What a page can't draw because a LUT is damaged, in sentences it can show."""
    said = []
    plain = luts.problem(None)
    if plain is not None:
        said.append(f"The photo is drawn without the LUT for no preset, which is damaged: {plain}.")
    left_out = names_of(luts.damaged)
    if left_out:
        said.append(f"The LUT of these presets is damaged: {', '.join(left_out)}.")
    if luts.unnamed is not None and plain != luts.unnamed:
        said.append(f"A LUT that can be any preset's is damaged: {luts.unnamed}.")
    if not said:
        return None
    return " ".join([*said, "Run the preset check again on the server."])


def _place_reason(raw: _Raw, measured: Measured) -> Json | None:
    """Why the page can't tell where the RAW lies in the frame, in a sentence it can show."""
    if measured.unplaced is None or raw.camera is None:
        return None
    photo, kind = raw.shot.key.rsplit("/", 1)[-1], format_label([raw.camera.file])
    return {
        "code": measured.unplaced.value,
        "message": why_unplaced(measured.unplaced, photo, kind),
    }


def _lut(settings: Settings, raw: _Raw, key: str) -> bytes:
    """The LUT with this checksum, when the photo can still have it. Never another one."""
    for fitted in fits(settings, raw.shot, raw.record).fitted.values():
        if fitted.sha256 == key:
            try:
                return packed(fitted.lut())
            except LutError as error:
                cause = error.__cause__
                if isinstance(cause, OSError) and not isinstance(cause, FileNotFoundError):
                    raise LutsNotReadError(cause, fitted.cube) from error
                raise ApiError(
                    404,
                    NO_LUT,
                    "The colours of this preset can't be read: its file on the server is damaged "
                    "or was just replaced.",
                    hint="Open the photo again. If that doesn't help, run the preset check again "
                    "on the server.",
                ) from error
    raise ApiError(
        404,
        NO_LUT,
        "The colours of this preset are not there any more: a newer preset check replaced or "
        "removed them.",
        hint="Open the photo again to get the presets as they are now.",
    )


def _served(settings: Settings, raw: _Raw, request: Request) -> Response:
    record = raw.record
    path: Path = reduced_file(settings, raw.roll.name, record.sha256)
    not_ready = ApiError(
        404,
        RAW_NOT_READY,
        f"The RAW file {record.rel_path.name} is not ready, so there is no picture of it.",
        hint="Ask for the RAW file, and get the picture once its state is 'ready'.",
    )
    if _ready(settings, raw) is None:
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
