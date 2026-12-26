"""One JSON shape for every error the API returns.

    {"error": {"code": "...", "message": "...", "hint": "..."}}

``message`` says what failed and why. ``hint`` says what to do next. An error
may carry more named values beside the three, for a client that acts on them:
a refused login carries the seconds until the next one is taken. Expected
failures arrive as :class:`~image_roll.errors.ImageRollError`, whose text was
written for a person, and pass through. Anything unexpected becomes a 500 that
carries a reference and no detail: the detail goes to the server's log.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from image_roll.analysis.errors import RollNotAnalysableError, RollNotAnalysedError
from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.edit import InvalidEditError
from image_roll.catalogue.look import InvalidLookError
from image_roll.catalogue.preferences import InvalidPreferenceError
from image_roll.catalogue.store import (
    EditConflictError,
    NoEditPossibleError,
    RollNotReviewableError,
    UnknownRollError,
    UnknownShotError,
)
from image_roll.errors import ImageRollError
from image_roll.presets.errors import LutsNotReadError
from image_roll.promote.promote import OutboxConflictError, PromoteRunningError

logger = logging.getLogger("image_roll.web")

NOT_FOUND = "not_found"
INVALID_REQUEST = "invalid_request"
OPERATION_FAILED = "operation_failed"
INTERNAL_ERROR = "internal_error"
#: A preference change the catalogue does not take (``InvalidPreferenceError``).
PREFERENCE_INVALID = "preference_invalid"
#: A look of a preset that the catalogue does not take (``InvalidLookError``).
PRESET_LOOK_INVALID = "preset_look_invalid"

#: The longest value quoted back from a request, in characters.
_QUOTED = 80


class ApiError(ImageRollError):
    """A failure the API itself reports, with its HTTP status and its code."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        hint: str | None = None,
        details: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        logged: bool = True,
    ) -> None:
        super().__init__(message, hint=hint)
        self.status = status
        self.code = code
        #: More values for the error's body, beside the code, the message and the hint.
        self.details: Mapping[str, Any] = details or {}
        #: Headers for the answer.
        self.headers: Mapping[str, str] = headers or {}
        #: Whether a 500 or a 503 goes into the log. Not for one that is no failure.
        self.logged = logged


#: The status and code of each named error. The first class that matches wins.
_MAPPED: tuple[tuple[type[ImageRollError], int, str], ...] = (
    (UnknownRollError, 404, "unknown_roll"),
    (UnknownShotError, 404, "unknown_shot"),
    (RollNotReviewableError, 409, "roll_not_reviewable"),
    (RollNotAnalysableError, 409, "roll_not_reviewable"),
    (RollNotAnalysedError, 409, "roll_not_analysed"),
    (OutboxConflictError, 409, "outbox_conflict"),
    (PromoteRunningError, 409, "promote_running"),
    (CatalogueBusyError, 503, "catalogue_busy"),
    (InvalidPreferenceError, 422, PREFERENCE_INVALID),
    (InvalidLookError, 422, PRESET_LOOK_INVALID),
    (InvalidEditError, 422, "edit_invalid"),
    (NoEditPossibleError, 422, "no_edit_possible"),
    (EditConflictError, 409, "edit_conflict"),
    (LutsNotReadError, 503, "luts_not_read"),
)


def error_response(
    status: int,
    code: str,
    message: str,
    hint: str | None,
    *,
    details: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        {"error": {**(details or {}), "code": code, "message": message, "hint": hint}},
        status_code=status,
        headers=dict(headers or {}),
    )


def expected_error(request: Request, error: Exception) -> JSONResponse:
    """An :class:`ImageRollError`: its own text, with the status its class maps to.

    The caller gets every path relative to the photos root. The log keeps the full text
    of a 500 or a 503, for the person who has to find the file.
    """
    assert isinstance(error, ImageRollError)
    status, code = _status_of(error)
    if status >= 500 and not (isinstance(error, ApiError) and not error.logged):
        what = f"{request.method} {request.url.path}"
        logger.warning("%s answered %d %s: %s", what, status, code, error)
    paths = getattr(request.app.state, "paths", None)
    message, hint = error.message, error.hint
    if paths is not None:
        message, hint = paths.text(message), None if hint is None else paths.text(hint)
    if isinstance(error, ApiError):
        return error_response(
            status, code, message, hint, details=error.details, headers=error.headers
        )
    return error_response(status, code, message, hint)


def _status_of(error: ImageRollError) -> tuple[int, str]:
    if isinstance(error, ApiError):
        return error.status, error.code
    for kind, status, code in _MAPPED:
        if isinstance(error, kind):
            return status, code
    return 500, OPERATION_FAILED


def unexpected_error(request: Request, error: Exception) -> JSONResponse:
    """Anything else: log it under a reference and tell the caller only the reference."""
    reference = uuid.uuid4().hex[:8]
    what = f"{request.method} {request.url.path}"
    logger.error("Unexpected error %s while handling %s", reference, what, exc_info=error)
    return error_response(
        500,
        INTERNAL_ERROR,
        f"The server hit an unexpected error while handling {what} and could not finish it "
        f"(reference {reference}). What went wrong is not known here.",
        f"Try again. If it happens again, look for reference {reference} in the server's log.",
    )


def invalid_request(request: Request, error: Exception) -> JSONResponse:
    """FastAPI's validation errors, as one sentence that names each field."""
    assert isinstance(error, RequestValidationError)
    problems = "; ".join(_problem(entry) for entry in error.errors())
    return error_response(
        422,
        INVALID_REQUEST,
        f"Couldn't use the request {request.method} {request.url.path}: {problems}.",
        "Correct what the message names and send the request again. Nothing was changed.",
    )


def _problem(entry: dict[str, Any]) -> str:
    """One validation error: where the field is, what is wrong and the value that was sent."""
    location: Sequence[Any] = entry.get("loc", ())
    where = {"body": "body field", "query": "query parameter", "path": "path parameter"}.get(
        str(location[0]) if location else "", "field"
    )
    name = ".".join(str(part) for part in location[1:])
    subject = f"{where} {name!r}" if name else "the body"
    message = str(entry.get("msg", "is not usable")).removeprefix("Value error, ")
    if entry.get("type") == "missing" or "input" not in entry:
        return f"{subject}: {message}"
    sent = repr(entry["input"])
    if len(sent) > _QUOTED:
        sent = sent[:_QUOTED] + "…"
    return f"{subject}: {message} (got {sent})"


def http_error(status: int, method: str, path: str) -> JSONResponse:
    """A 404 or 405 from the router, in the API's shape."""
    if status == 405:
        return error_response(
            405,
            "method_not_allowed",
            f"{path} does not take {method} requests, so nothing was done.",
            "The methods each path takes are listed in docs/api.md.",
        )
    if status == 404:
        return error_response(
            404,
            NOT_FOUND,
            f"Nothing is served at {path}: no endpoint or page has that path.",
            "The API's paths all start with /api. They are listed in docs/api.md.",
        )
    return error_response(
        status,
        f"http_{status}",
        f"The server answered {method} {path} with HTTP status {status} and gave no reason.",
        None,
    )
