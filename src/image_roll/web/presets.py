"""The Presets page's data: ``GET /api/presets``, its pictures and the look of a preset
(``docs/api.md`` §4.19).

What ``image-roll presets check`` wrote is only read. Nothing here starts a check, opens an
export or takes a path from the request: a picture is asked for by the key of a result and one
of seven names, and its file, with every link followed, must lie in the folder of the results.

A look, the sliders, the curve and the black and white points of a preset, is the reviewer's
choice on top of the check (ADR-0039, ADR-0041, ADR-0042). The catalogue holds it, by the
preset's name, and the check never reads it. A request names the preset by its id.

The names of presets and photos are what somebody called a folder or a file. They are data in
the JSON and never part of an address.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Request, Response
from fastapi import Path as PathParameter
from fastapi.responses import FileResponse

from image_roll.catalogue.look import NO_LOOK, Look, as_json, checked
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.lut.validate import limits
from image_roll.lut.words import NO_DIRECTION
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import (
    PictureKind,
    ReducedKind,
    picture_path,
    reduced_picture,
    results_folder,
)
from image_roll.presets.record import (
    Check,
    PhotoCheck,
    PresetCheck,
    Result,
    left_unfinished,
    read_check,
    running_step,
)
from image_roll.web.errors import ApiError
from image_roll.web.guard import require_json
from image_roll.web.preferences import WEB_ACTOR
from image_roll.web.previews import CACHE_CONTROL, etags

type Json = dict[str, Any]
type PresetId = Annotated[str, PathParameter(pattern="^[0-9a-f]{16}$")]
type ResultKey = Annotated[str, PathParameter(pattern="^[0-9a-f]{64}$")]

PRESETS_PATH = "/api/presets"
UNREADABLE = "preset_check_unreadable"
NO_PICTURE = "no_picture"
UNKNOWN_PRESET = "unknown_preset"
TAKES_NO_LOOK = "preset_takes_no_look"


def install_presets(
    app: FastAPI, settings: Settings, *, open_catalogue: Callable[[], Catalogue]
) -> None:
    """Add the routes of the Presets page. ``open_catalogue`` is the app's own."""

    def last_check() -> Check | None:
        try:
            return read_check(settings)
        except PresetCheckError as error:
            raise ApiError(503, UNREADABLE, error.message, hint=error.hint) from error

    def saved_looks() -> dict[str, Look]:
        # The check needs no catalogue, so a dataset without one has its results all the same.
        if not settings.catalogue_db.is_file():
            return {}
        with open_catalogue() as catalogue:
            return catalogue.preset_looks()

    @app.get(PRESETS_PATH)
    def get_presets() -> Json:
        # First whether one runs: one that ends in between has written its last results by then.
        step = running_step(settings)
        check = last_check()
        return _payload(settings, check, None if step is None else step.value, saved_looks())

    @app.put(PRESETS_PATH + "/{preset_id}/look", dependencies=[Depends(require_json)])
    def put_look(preset_id: PresetId, body: Annotated[dict[str, Any], Body()]) -> Json:
        # Checked before anything is opened, as a preference is.
        look = checked(body)
        preset = _preset_to_adjust(last_check(), preset_id)
        with open_catalogue() as catalogue:
            return as_json(catalogue.set_preset_look(preset, look, actor=WEB_ACTOR))

    @app.get(PRESETS_PATH + "/pictures/{key}/{kind}")
    def get_picture(key: ResultKey, kind: PictureKind | ReducedKind, request: Request) -> Response:
        return _picture(settings, key, kind, request)


def _preset_to_adjust(check: Check | None, preset_id: str) -> str:
    """The name of the preset with this id in the last check. The one with none is no preset."""
    for preset in () if check is None else check.presets:
        if preset.id != preset_id:
            continue
        if preset.name is None:
            raise ApiError(
                422,
                TAKES_NO_LOOK,
                "Couldn't save the changes: these are the photos with no preset, and only a "
                "preset has a look. Nothing was changed.",
                hint="Choose a preset, then define its look.",
            )
        return preset.name
    raise ApiError(
        404,
        UNKNOWN_PRESET,
        "Couldn't save the changes: the last preset check has no preset with this address. "
        "Nothing was changed.",
        hint="Load the presets again and choose one. Run the preset check again if the preset's "
        "folder is there.",
    )


def _payload(
    settings: Settings, check: Check | None, step: str | None, looks: Mapping[str, Look]
) -> Json:
    stopped = None if check is None or step is not None else left_unfinished(check)
    finished = None if check is None else check.finished
    return {
        "folder": settings.preset_exports.name,
        "running": step,
        "finished_at": None if finished is None else finished.isoformat(),
        "stopped": None if stopped is None else asdict(stopped),
        "limits": limits(),
        "presets": [] if check is None else [_preset(each, looks) for each in check.presets],
    }


def _preset(preset: PresetCheck, saved: Mapping[str, Look]) -> Json:
    tally = preset.tally
    name = preset.name
    return {
        "id": preset.id,
        "name": preset.name,
        "state": preset.state.value,
        "verdict": None if tally.verdict is None else tally.verdict.value,
        "count": tally.photos,
        "not_passing": tally.not_passing,
        "may_fail": tally.may_fail,
        "unjudged": preset.unjudged,
        "remarks": list(preset.remarks),
        "reason": preset.reason,
        "hint": preset.hint,
        "look": None if name is None else as_json(saved.get(name, NO_LOOK)),
        "photos": [_photo(photo) for photo in preset.photos],
    }


def _photo(photo: PhotoCheck) -> Json:
    return {
        "name": photo.name,
        "state": photo.state.value,
        "badly": photo.badly,
        "reason": photo.reason,
        "hint": photo.hint,
        "result": None if photo.result is None else _result(photo.result),
    }


def _result(result: Result) -> Json:
    data = asdict(result)
    for kind in data["kinds"]:
        if kind["direction"] == NO_DIRECTION:
            kind["direction"] = None
    return data


def _picture(
    settings: Settings, key: str, kind: PictureKind | ReducedKind, request: Request
) -> Response:
    path = picture_path(settings, key, kind.whole if isinstance(kind, ReducedKind) else kind)
    folder = results_folder(settings).resolve()
    if path.resolve().parent != folder or not path.is_file():
        raise ApiError(
            404,
            NO_PICTURE,
            "This picture of the preset check is not there any more. A newer check replaced it.",
            hint="Load the page again.",
        )
    # A key stands for one picture for good, so the tag needs nothing of the file.
    etag = f'"{key[:32]}-{kind.value}"'
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
    if etag in etags(request.headers.get("if-none-match", "")):
        return Response(status_code=304, headers=headers)
    if isinstance(kind, ReducedKind):
        try:
            content = reduced_picture(path)
        except OSError as error:
            raise ApiError(
                404,
                NO_PICTURE,
                "This picture of the preset check can't be read.",
                hint="Run the preset check again on the server.",
            ) from error
        return Response(content, media_type=kind.media_type, headers=headers)
    return FileResponse(path, media_type=kind.media_type, headers=headers)
