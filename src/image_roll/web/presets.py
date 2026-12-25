"""The Presets page's data: ``GET /api/presets`` and its pictures (``docs/api.md`` §4.19).

Both only read what ``image-roll presets check`` wrote. Nothing here starts a check, opens an
export or takes a path from the request: a picture is asked for by the key of a result and one
of five names, and its file, with every link followed, must lie in the folder of the results.

The names of presets and photos are what somebody called a folder or a file. They are data in
the JSON and never part of an address.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import FastAPI, Request, Response
from fastapi import Path as PathParameter
from fastapi.responses import FileResponse

from image_roll.config import Settings
from image_roll.lut.validate import limits
from image_roll.lut.words import NO_DIRECTION
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import PictureKind, picture_path, results_folder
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
from image_roll.web.previews import CACHE_CONTROL, etags

type Json = dict[str, Any]
type ResultKey = Annotated[str, PathParameter(pattern="^[0-9a-f]{64}$")]

PRESETS_PATH = "/api/presets"
UNREADABLE = "preset_check_unreadable"
NO_PICTURE = "no_picture"


def install_presets(app: FastAPI, settings: Settings) -> None:
    @app.get(PRESETS_PATH)
    def get_presets() -> Json:
        # First whether one runs: one that ends in between has written its last results by then.
        step = running_step(settings)
        try:
            check = read_check(settings)
        except PresetCheckError as error:
            raise ApiError(503, UNREADABLE, error.message, hint=error.hint) from error
        return _payload(settings, check, None if step is None else step.value)

    @app.get(PRESETS_PATH + "/pictures/{key}/{kind}")
    def get_picture(key: ResultKey, kind: PictureKind, request: Request) -> Response:
        return _picture(settings, key, kind, request)


def _payload(settings: Settings, check: Check | None, step: str | None) -> Json:
    stopped = None if check is None or step is not None else left_unfinished(check)
    finished = None if check is None else check.finished
    return {
        "folder": settings.preset_exports.name,
        "running": step,
        "finished_at": None if finished is None else finished.isoformat(),
        "stopped": None if stopped is None else asdict(stopped),
        "limits": limits(),
        "presets": [] if check is None else [_preset(each) for each in check.presets],
    }


def _preset(preset: PresetCheck) -> Json:
    tally = preset.tally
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


def _picture(settings: Settings, key: str, kind: PictureKind, request: Request) -> Response:
    path = picture_path(settings, key, kind)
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
    return FileResponse(path, media_type=kind.media_type, headers=headers)
