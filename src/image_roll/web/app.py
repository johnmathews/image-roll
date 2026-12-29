"""The review API.

``create_app`` builds the FastAPI app that ``image-roll serve`` runs and the
tests call. Every endpoint that reads the catalogue is a plain ``def``, which
FastAPI runs on a worker thread, and opens its own :class:`Catalogue` inside the
function: a ``Catalogue`` belongs to the thread that opened it, and a dependency
may run on another thread than the endpoint. The two that call the documentation
server are ``async`` and open no catalogue. So is a preview, because one with an edit may
have to be waited for: it opens its catalogue on a worker thread. With the documentation
server set, the app checks it at startup, beside the startup (``search/check.py``).
``docs/api.md`` describes every endpoint.
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi import Path as PathParameter
from fastapi.exceptions import RequestValidationError
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

import image_roll
from image_roll.analysis.grouping import HASH_BITS
from image_roll.analysis.models import not_ready
from image_roll.analysis.preview import ProxySize
from image_roll.analysis.run import rank_stored_roll, rerank_roll
from image_roll.analysis.scoring import (
    TUNED_SIGNALS,
    Tuning,
    default_tuning,
    load_tuning,
    save_tuning,
)
from image_roll.catalogue.edit import LATER_FIELDS
from image_roll.catalogue.edit import checked as checked_edit
from image_roll.catalogue.models import (
    MAX_RATING,
    MIN_RATING,
    REJECT_RETENTION,
    REVIEWABLE_ROLL_STATES,
    Decision,
    Roll,
    RollState,
    Shot,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.progress.reader import read_progress
from image_roll.promote.promote import (
    NoShotKeptError,
    PromoteStatus,
    ShotsKeptError,
    promote_roll,
)
from image_roll.render import ahead
from image_roll.search import ask, shots
from image_roll.search.check import check_docs_server
from image_roll.search.docs import (
    DocsSearches,
    DocsState,
    docs_server_from,
    search_passages,
    tab_of,
)
from image_roll.web import edits, payloads, review
from image_roll.web.account import install_account
from image_roll.web.auth import login_from
from image_roll.web.auto_exposure import auto_exposure, set_auto_exposure
from image_roll.web.edited import EditedPictures
from image_roll.web.errors import (
    INVALID_REQUEST,
    ApiError,
    expected_error,
    http_error,
    invalid_request,
    unexpected_error,
)
from image_roll.web.finished import install_finished
from image_roll.web.guard import RequestGuard, require_json
from image_roll.web.limits import BodyLimit
from image_roll.web.overlay import overlay_response
from image_roll.web.paths import RelativePaths
from image_roll.web.preferences import install_preferences
from image_roll.web.presets import install_presets
from image_roll.web.previews import preview_response
from image_roll.web.raws import install_raws
from image_roll.web.ready import install_ready
from image_roll.web.session import install_login
from image_roll.web.static import page_response
from image_roll.web.writes import CountWrites, WritesInProgress

#: Where the front end's build goes when ``create_app`` is given no folder.
DEFAULT_STATIC_DIR = Path(__file__).with_name("static")

#: The most shots one request may name.
MAX_BATCH = 500
#: SQLite's largest row id. A larger number cannot be a shot's id.
_MAX_ID = 2**63 - 1

type Json = dict[str, Any]
type ShotId = Annotated[int, PathParameter(ge=1, le=_MAX_ID)]
type _Weight = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]

_SIGNAL_NAMES = tuple(signal.name for signal in TUNED_SIGNALS)


class _Body(BaseModel):
    """A request body. A key the endpoint does not know is refused, never ignored."""

    model_config = ConfigDict(extra="forbid")


def _keep_or_undecided(value: object) -> object:
    """Refuse ``reject`` in words that say what replaced it. Any other value is checked as usual."""
    if value == Decision.REJECT.value:
        raise ValueError(
            "'reject' is no longer a decision. A shot is marked keep or left undecided, and "
            "every shot not marked keep is set aside when its roll is closed. Send 'keep', or "
            "'undecided' to clear a keep"
        )
    return value


#: The two decisions the API takes (ADR-0013).
type _Settable = Annotated[
    Literal[Decision.KEEP, Decision.UNDECIDED], BeforeValidator(_keep_or_undecided)
]


class DecisionBody(_Body):
    decision: _Settable
    #: A kept shot's stars, or ``None`` to clear them. Left out, the stars stay as they
    #: are while the shot stays kept (ADR-0022). A whole number only: not 3.0, "3" or true.
    rating: Annotated[int, Field(ge=MIN_RATING, le=MAX_RATING, strict=True)] | None = None

    @field_validator("rating")
    @classmethod
    def _rating_only_with_keep(cls, value: int | None, info: ValidationInfo) -> int | None:
        decision = info.data.get("decision")
        if decision is not None and decision is not Decision.KEEP:
            raise ValueError(
                f"a rating goes with 'keep' only, and this request sets {decision.value!r}: "
                "only a kept shot has stars. Send 'keep' with the rating, or leave 'rating' out "
                "to clear the keep and its stars"
            )
        return value


#: The shots that a write names.
type _Batch = Annotated[
    list[Annotated[int, Field(ge=1, le=_MAX_ID, strict=True)]],
    Field(min_length=1, max_length=MAX_BATCH),
]


class DecisionsBody(_Body):
    decision: _Settable
    shot_ids: _Batch


class ViewedBody(_Body):
    shot_ids: _Batch
    viewed: StrictBool


class EditBody(_Body):
    #: What ``GET /api/shots/{id}`` gave as the edit's version, ``None`` for a photo without one.
    version: str | None
    #: Every field of the edit (``catalogue/edit.py``), or ``None`` to remove it. Only a field of
    #: ``LATER_FIELDS`` may be missing.
    document: dict[str, Any] | None


class EmptyBody(_Body):
    """The body of a write with nothing to say: ``{}``."""


class ApproveBody(_Body):
    keep_all: StrictBool = False
    #: The confirmation that no shot of the roll is marked keep. It clears no keep itself.
    keep_nothing: StrictBool = False

    @model_validator(mode="after")
    def _one_or_the_other(self) -> ApproveBody:
        if self.keep_all and self.keep_nothing:
            raise ValueError(
                "keep_all and keep_nothing contradict each other: keep_all keeps every shot "
                "and keep_nothing confirms that no shot is kept. Send one of them"
            )
        return self


class TuningBody(_Body):
    """The values a person tunes. A key left out keeps its stored value."""

    weights: dict[str, _Weight] | None = None
    blur_floor: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)] | None = None
    burst_gap_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)] | None = None
    similar_distance: Annotated[int, Field(ge=0, le=HASH_BITS, strict=True)] | None = None
    look_alike_similarity: (
        Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)] | None
    ) = None

    @field_validator("weights")
    @classmethod
    def _known_signals(cls, weights: dict[str, float] | None) -> dict[str, float] | None:
        unknown = sorted(name for name in weights or {} if name not in _SIGNAL_NAMES)
        if unknown:
            raise ValueError(
                f"{unknown[0]!r} is not a signal. The signals are {', '.join(_SIGNAL_NAMES)}"
            )
        return weights

    def onto(self, stored: Tuning) -> Tuning:
        """The stored tuning with this body's values in place of its own."""
        return Tuning(
            weights={**stored.weights, **(self.weights or {})},
            blur_floor=stored.blur_floor if self.blur_floor is None else self.blur_floor,
            burst_gap_seconds=(
                stored.burst_gap_seconds
                if self.burst_gap_seconds is None
                else self.burst_gap_seconds
            ),
            similar_distance=(
                stored.similar_distance if self.similar_distance is None else self.similar_distance
            ),
            look_alike_similarity=(
                stored.look_alike_similarity
                if self.look_alike_similarity is None
                else self.look_alike_similarity
            ),
        )


class TuningWrite(_Body):
    tuning: TuningBody
    #: The roll to re-rank with the new values. Left out, only the file is written.
    roll: str | None = None


class TuningPreview(_Body):
    tuning: TuningBody
    roll: str


class AskBody(_Body):
    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=ask.MAX_QUESTION, strict=True
        ),
    ]


#: A search query, as the panel sends it.
type _SearchQuery = Annotated[str, Query(max_length=shots.MAX_QUERY)]


def _split(value: object) -> object:
    """``1,2,3`` in an address as its parts."""
    return (
        [part for each in value for part in str(each).split(",")]
        if isinstance(value, list)
        else value
    )


#: The shots that a question is about: ``?shots=1,2,3``.
type _ShotIds = Annotated[
    list[Annotated[int, Field(ge=1, le=_MAX_ID)]],
    BeforeValidator(_split),
    Query(min_length=1, max_length=MAX_BATCH),
]
#: The key in the address of a photo with its edit.
type _EditKey = Annotated[str, Query(pattern="^[0-9a-f]{16}$")]


def create_app(settings: Settings, *, static_dir: Path | None = None) -> FastAPI:
    """Build the review API for the dataset ``settings`` names.

    ``static_dir`` is the folder of the front end's built files, served at
    ``/`` when it holds an ``index.html``. Left out, it is
    :data:`DEFAULT_STATIC_DIR` inside this package. ``/api`` paths never come
    from it.
    """
    # Refuses settings that would leave the app open to another machine (auth.py).
    login = login_from(settings)
    # Refuses a documentation server that is half set up, as the login does (search/docs.py).
    docs = docs_server_from(settings)
    paths = RelativePaths(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with anyio.create_task_group() as group:
            if docs is not None:
                # A wrong token isn't refused, so the log says so. Beside the startup, never
                # holding it up, and it never raises (search/check.py).
                group.start_soon(check_docs_server, docs)
            yield
            group.cancel_scope.cancel()

    app = FastAPI(
        lifespan=lifespan,
        title="image-roll review API",
        version=image_roll.__version__,
        # The docs page loads a script from a CDN, so it is served for debugging only. The
        # schema is also served by a server with no login, which answers this machine only.
        docs_url="/api/docs" if settings.debug else None,
        openapi_url="/api/openapi.json" if settings.debug or login is None else None,
        redoc_url=None,
        # FastAPI would serve this page of the docs outside /api, where no login is asked.
        swagger_ui_oauth2_redirect_url=None,
        # Every path in a response is relative to the photos root (paths.py).
        default_response_class=paths.response_class(),
    )
    app.state.paths = paths
    pages = DEFAULT_STATIC_DIR if static_dir is None else static_dir
    # One at a time for everything that writes: a decision, an undo or redo, a tuning write and an
    # approve each read the roll and then change it in several catalogue transactions.
    writing = threading.Lock()

    def open_catalogue() -> Catalogue:
        """This request's own catalogue. Never creates one: an unmounted dataset stays empty."""
        if not settings.catalogue_db.is_file():
            raise ApiError(
                503,
                "dataset_not_ready",
                f"The photos dataset is not set up: there is no catalogue at "
                f"{settings.catalogue_db}.",
                hint="Check that the dataset is mounted, then run: image-roll init. For a "
                "development roll, run: image-roll demo-roll",
            )
        return Catalogue.open(settings.catalogue_db)

    pictures = EditedPictures(settings, open_catalogue=open_catalogue)

    # Outermost first: the guard's host and origin checks, the body cap, then the session
    # cookie and the login (auth.py). The middleware added last runs first.
    install_login(app, login)
    install_account(app, login=login, settings=settings, open_catalogue=open_catalogue)
    install_preferences(app, open_catalogue=open_catalogue)
    install_presets(app, settings, open_catalogue=open_catalogue)
    install_raws(app, settings, open_catalogue=open_catalogue)
    install_finished(app, settings, open_catalogue=open_catalogue)
    install_ready(app, settings, open_catalogue=open_catalogue)
    app.add_middleware(BodyLimit)
    app.add_middleware(RequestGuard, allowed_hosts=settings.allowed_hosts)
    writes = WritesInProgress()
    app.add_middleware(CountWrites, writes=writes)
    json_only = [Depends(require_json)]

    app.add_exception_handler(ImageRollError, expected_error)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.add_exception_handler(Exception, unexpected_error)

    @app.exception_handler(StarletteHTTPException)
    def not_served(request: Request, error: StarletteHTTPException) -> Response:
        """A path no API route took: a page of the front end, or the error in the API's shape."""
        path = request.url.path
        if error.status_code == 404 and request.method in ("GET", "HEAD"):
            page = page_response(pages, path)
            if page is not None:
                return page
        return http_error(error.status_code, request.method, path)

    @app.get("/api/health")
    def health() -> Json:
        return {
            "status": "ok",
            "version": image_roll.__version__,
            "dataset_ready": settings.catalogue_db.is_file(),
            # Each file's size alone: no model file is opened or hashed (docs/api.md §4.1).
            "models_not_ready": not_ready(settings.models_dir),
            # An upgrade of the server waits for them (docs/self-upgrade.md §1).
            "writes_in_progress": writes.count,
        }

    @app.get("/api/progress")
    def progress() -> Json:
        # The runs' own files, beside the catalogue. No catalogue is opened (docs/api.md §4.11).
        runs = read_progress(settings.progress_dir, datetime.now(UTC))
        return {"runs": [run.as_json() for run in runs]}

    @app.get("/api/search/shots")
    def search_shots(q: _SearchQuery, roll: str | None = None) -> Json:
        with open_catalogue() as catalogue:
            scope = None if roll is None else catalogue.get_roll(roll)
            return payloads.shot_search(catalogue, q, scope, pictures)

    # One docs search at a time to the documentation server, the newest next. One object in
    # this process sees every search, since serve runs one uvicorn worker (search/docs.py).
    docs_searches = DocsSearches()

    @app.get("/api/search/docs")
    async def search_docs(q: _SearchQuery, request: Request) -> Json:
        # Opens no catalogue, and waits on the documentation server without a thread.
        if docs is None:
            return {"state": DocsState.NOT_SET.value, "passages": []}
        server = docs

        async def gone() -> bool:
            # Each look reads one message without waiting. The first may be the request's
            # own empty body, which this route never reads, so a second look finds a
            # disconnect behind it.
            return await request.is_disconnected() or await request.is_disconnected()

        # The panel's own id: a search supersedes only its own panel's (docs/api.md §4.15).
        tab = tab_of(request.headers.get("x-search-tab"))
        result = await docs_searches.run(lambda: search_passages(server, q), gone, tab)
        return result.as_json()

    @app.post("/api/search/ask", dependencies=json_only, response_model=None)
    async def ask_docs(body: AskBody) -> Response:
        if docs is None:
            raise ApiError(
                409,
                "docs_server_not_set",
                "The question was not asked: no documentation server is set, so there is "
                "nothing to ask.",
                hint="Set IMAGE_ROLL_DOCS_SERVER, IMAGE_ROLL_DOCS_TOKEN and "
                "IMAGE_ROLL_DOCS_LINK_BASE in the settings file and restart the app. "
                "docs/runbook.md §4 item 11 says how.",
            )
        return ask.EventStream(ask.relay(docs, body.question))

    @app.get("/api/rolls")
    def list_rolls() -> Json:
        with open_catalogue() as catalogue:
            return payloads.roll_list(settings, catalogue)

    @app.get("/api/rolls/{name}")
    def get_roll(name: str) -> Json:
        with open_catalogue() as catalogue:
            return payloads.roll_detail(settings, catalogue, catalogue.get_roll(name), pictures)

    @app.get("/api/shots/{shot_id}")
    def get_shot(shot_id: ShotId) -> Json:
        with open_catalogue() as catalogue:
            return payloads.shot_detail(settings, catalogue, catalogue.get_shot(shot_id), pictures)

    @app.get("/api/shots/{shot_id}/preview", response_class=Response)
    async def get_preview(
        shot_id: ShotId,
        request: Request,
        size: ProxySize = ProxySize.THUMBNAIL,
        edit: _EditKey | None = None,
        behind: bool = False,
    ) -> Response:
        # Not on a worker thread, because an edited picture may have to be waited for.
        if edit is not None:
            return await pictures.answer(shot_id, size, request, behind=behind)
        return await run_in_threadpool(plain_preview, shot_id, size, request)

    def plain_preview(shot_id: int, size: ProxySize, request: Request) -> Response:
        with open_catalogue() as catalogue:
            return preview_response(settings, catalogue, shot_id, size, request)

    @app.get("/api/shots/{shot_id}/overlay")
    def get_overlay(shot_id: ShotId) -> Json:
        # What the composition overlay draws, or null: never an error for a shot that exists.
        with open_catalogue() as catalogue:
            return overlay_response(settings, catalogue, shot_id)

    def prepare_the_kept(catalogue: Catalogue, changed: Sequence[review.Change]) -> None:
        # Saved already, so nothing about this may fail the request (render/ahead.py).
        kept = [change.shot_id for change in changed if change.new is Decision.KEEP]
        if kept:
            ahead.wake_for(settings, catalogue, kept)

    def decided(
        catalogue: Catalogue,
        roll: Roll,
        shots: list[Shot],
        decision: Decision,
        ratings: dict[int, int | None] | None = None,
    ) -> Json:
        result = review.set_decisions(catalogue, roll, shots, decision, ratings=ratings)
        prepare_the_kept(catalogue, result.changed)
        return {
            "roll": roll.name,
            "action": result.action,
            "decision": decision.value,
            "changed": [change.as_json() for change in result.changed],
            "unchanged": list(result.unchanged),
            "counts": payloads.counts(catalogue.list_shots(roll.id)),
            **review.steps(catalogue, roll),
        }

    # These routes, and the one for viewed, change a roll under review only, so their counts
    # need no file.

    @app.put("/api/shots/{shot_id}/decision", dependencies=json_only)
    def set_decision(shot_id: ShotId, body: DecisionBody) -> Json:
        with writing, open_catalogue() as catalogue:
            shot = catalogue.get_shot(shot_id)
            roll = catalogue.get_roll_by_id(shot.roll_id)
            # Only a rating the request names changes the stars: ``null`` clears them.
            rated = {shot.id: body.rating} if "rating" in body.model_fields_set else None
            return decided(catalogue, roll, [shot], body.decision, rated)

    @app.put("/api/shots/{shot_id}/edit", dependencies=json_only)
    def set_edit(shot_id: ShotId, body: EditBody) -> Json:
        # Checked before anything is opened, as a preference is.
        # A page that was open while the server was upgraded does not know the later fields.
        edit = None if body.document is None else checked_edit({**LATER_FIELDS, **body.document})
        with open_catalogue() as catalogue:
            shot = catalogue.get_shot(shot_id)
            with writing:
                answer = edits.save(settings, catalogue, shot, edit, body.version)
            return {**answer, "edited_pictures": pictures_after(catalogue, shot)}

    def pictures_after(catalogue: Catalogue, shot: Shot) -> Json | None:
        """The shot's pictures once its edit was saved or put back. Both they and its RAW file are
        prepared. A save calls it beside the lock: the next one need not wait for the disk."""
        ahead.wake_for_edit(settings, catalogue, shot.id)
        return pictures.after_a_change(catalogue, shot)

    @app.post("/api/shots/{shot_id}/edit/turn", dependencies=json_only)
    def turn(shot_id: ShotId, body: EmptyBody) -> Json:
        with open_catalogue() as catalogue:
            shot = catalogue.get_shot(shot_id)
            with writing:
                answer = edits.turn(settings, catalogue, shot)
            return {**answer, "edited_pictures": pictures_after(catalogue, shot)}

    @app.post("/api/shots/{shot_id}/edit/auto-exposure", dependencies=json_only)
    def post_auto_exposure(shot_id: ShotId, body: EmptyBody) -> Json:
        with open_catalogue() as catalogue:
            shot = catalogue.get_shot(shot_id)
            answer = set_auto_exposure(settings, catalogue, shot, writing)
            return {**answer, "edited_pictures": pictures_after(catalogue, shot)}

    @app.get("/api/shots/{shot_id}/auto-exposure")
    def get_auto_exposure(shot_id: ShotId) -> Json:
        with open_catalogue() as catalogue:
            return auto_exposure(settings, catalogue, catalogue.get_shot(shot_id))._asdict()

    def shots_in(
        catalogue: Catalogue, roll: Roll, shot_ids: Sequence[int], what: str
    ) -> list[Shot]:
        """These shots, each once. Refuses one of another roll."""
        shots = [catalogue.get_shot(shot_id) for shot_id in dict.fromkeys(shot_ids)]
        for shot in shots:
            if shot.roll_id != roll.id:
                other = catalogue.get_roll_by_id(shot.roll_id)
                raise ApiError(
                    422,
                    INVALID_REQUEST,
                    f"{what}: shot {shot.id} ({shot.key}) belongs to roll {other.name!r}, and "
                    f"this request is for roll {roll.name!r}. Nothing was changed.",
                    hint="One request is about shots of one roll. Send the shots of each roll to "
                    "that roll's own path.",
                )
        return shots

    @app.get("/api/rolls/{name}/edited-pictures")
    def get_edited_pictures(name: str, shots: _ShotIds) -> Json:
        with open_catalogue() as catalogue:
            roll = catalogue.get_roll(name)
            asked = shots_in(catalogue, roll, shots, "Couldn't look up the edited photos")
            return pictures.of_question(catalogue, roll, asked)

    @app.put("/api/rolls/{name}/decisions", dependencies=json_only)
    def set_decisions(name: str, body: DecisionsBody) -> Json:
        with writing, open_catalogue() as catalogue:
            roll = catalogue.get_roll(name)
            shots = shots_in(catalogue, roll, body.shot_ids, "Couldn't set the decisions")
            return decided(catalogue, roll, shots, body.decision)

    @app.post("/api/rolls/{name}/viewed", dependencies=json_only)
    def set_viewed(name: str, body: ViewedBody) -> Json:
        # No action, so no undo reaches it and a redo stays possible (docs/api.md §4.27).
        with writing, open_catalogue() as catalogue:
            roll = catalogue.get_roll(name)
            shots = shots_in(
                catalogue, roll, body.shot_ids, "Couldn't save which photos were viewed"
            )
            catalogue.set_viewed(
                roll.id, [shot.id for shot in shots], body.viewed, actor=review.ACTOR
            )
            # Read again: a page that still shows one of them as not kept learns it here.
            now = catalogue.list_shots(roll.id)
            asked = {shot.id for shot in shots}
            return {
                "counts": payloads.counts(now),
                "kept": [
                    shot.id for shot in now if shot.id in asked and shot.decision is Decision.KEEP
                ],
            }

    @app.post("/api/rolls/{name}/undo", dependencies=json_only)
    def undo(name: str, body: EmptyBody) -> Json:
        return stepped(name, review.undo)

    @app.post("/api/rolls/{name}/redo", dependencies=json_only)
    def redo(name: str, body: EmptyBody) -> Json:
        return stepped(name, review.redo)

    def stepped(name: str, step: Callable[[Catalogue, Roll], review.Stepped]) -> Json:
        with writing, open_catalogue() as catalogue:
            roll = catalogue.get_roll(name)
            made = step(catalogue, roll)
            prepare_the_kept(catalogue, made.restored)
            answer = made.as_json()
            if made.edit_of is not None:
                shot = catalogue.get_shot(made.edit_of)
                answer["edit"]["edited_pictures"] = pictures_after(catalogue, shot)
            return {
                "roll": roll.name,
                **answer,
                "counts": payloads.counts(catalogue.list_shots(roll.id)),
                **review.steps(catalogue, roll),
            }

    @app.get("/api/tuning")
    def get_tuning() -> Json:
        # Reading the tuning writes the file of defaults when there is none, so the dataset
        # has to be set up first. On a dataset whose mount is down, nothing may be created.
        with open_catalogue():
            return {
                "tuning": load_tuning(settings.weights_file).as_json(),
                "defaults": default_tuning().as_json(),
                "signals": list(_SIGNAL_NAMES),
            }

    def ranked_roll(catalogue: Catalogue, name: str, *, to_store: bool) -> Roll:
        """The roll, when it has stored readings to rank and, for a write, is still in review."""
        roll = catalogue.get_roll(name)
        if roll.state is RollState.INGESTED:
            raise ApiError(
                409,
                "roll_not_analysed",
                f"Couldn't rank roll {roll.name!r}: it has not been analysed yet, so there are "
                "no stored readings to rank.",
                hint=f"Analyse it first, on the server: sudo image-roll-analyse {roll.name}",
            )
        if to_store and roll.state not in REVIEWABLE_ROLL_STATES:
            raise ApiError(
                409,
                "roll_not_reviewable",
                f"Couldn't re-rank roll {roll.name!r}: it is {roll.state}, and a roll's "
                "ranking is fixed once the roll is approved. Nothing was changed.",
                hint="Leave the roll out of the request to change the tuning for the rolls "
                "still in review.",
            )
        return roll

    @app.put("/api/tuning", dependencies=json_only)
    def put_tuning(body: TuningWrite) -> Json:
        with writing, open_catalogue() as catalogue:
            tuning = body.tuning.onto(load_tuning(settings.weights_file))
            # Checked before the file is written, so a refused request changes nothing.
            roll = None if body.roll is None else ranked_roll(catalogue, body.roll, to_store=True)
            save_tuning(settings.weights_file, tuning)
            result: Json = {"tuning": tuning.as_json(), "saved": True}
            if roll is not None:
                rerank_roll(settings, catalogue, roll.name)
                result.update(payloads.roll_detail(settings, catalogue, roll, pictures))
            return result

    @app.post("/api/tuning/preview", dependencies=json_only)
    def preview_tuning(body: TuningPreview) -> Json:
        with open_catalogue() as catalogue:
            tuning = body.tuning.onto(load_tuning(settings.weights_file))
            roll = ranked_roll(catalogue, body.roll, to_store=False)
            ranked = rank_stored_roll(catalogue, roll, tuning)
            rankings = {ranking.shot_id: ranking for ranking in ranked.rankings}
            return {
                "tuning": tuning.as_json(),
                "saved": False,
                **payloads.roll_detail(settings, catalogue, roll, pictures, rankings),
            }

    @app.post("/api/rolls/{name}/approve", dependencies=json_only)
    def approve(name: str, body: ApproveBody) -> Json:
        with writing, open_catalogue() as catalogue:
            try:
                result = promote_roll(
                    catalogue,
                    settings,
                    name,
                    keep_all=body.keep_all,
                    keep_nothing=body.keep_nothing,
                )
            except NoShotKeptError as error:
                raise ApiError(
                    409,
                    "no_shot_kept",
                    error.message,
                    hint="To confirm that nothing of the roll is kept, send the approve again "
                    'with the body {"keep_nothing": true}.'
                    + ("" if error.approved else " To keep a shot, mark it keep first."),
                ) from error
            except ShotsKeptError as error:
                raise ApiError(
                    409,
                    "shots_kept",
                    error.message,
                    hint="Read the roll again to see its decisions. Send the approve without "
                    "keep_nothing to send the kept shots to Immich, or clear every keep first.",
                ) from error
            if result.status is PromoteStatus.ALREADY_PROMOTED:
                raise ApiError(
                    409,
                    "already_approved",
                    result.message,
                    hint=_already_approved_hint(result.roll),
                )
            shots = catalogue.list_shots(result.roll.id)
            return {
                "roll": payloads.roll_summary(settings, catalogue, result.roll, shots),
                "status": result.status.value,
                "outbox_path": None if result.outbox_path is None else str(result.outbox_path),
                "counts": {
                    "shots_promoted": result.shots_promoted,
                    "shots_not_kept": result.shots_not_kept,
                    "files_promoted": result.files_promoted,
                },
                "message": result.message,
            }

    return app


def _already_approved_hint(roll: Roll) -> str:
    """What happens next to a roll that was approved before, by the state it is in."""
    once = "A roll is approved once, and its decisions are then fixed."
    days = REJECT_RETENTION.days
    if roll.state is RollState.NOTHING_KEPT:
        return (
            f"{once} Nothing of this roll goes to Immich. The daily sweep closes it: its "
            f"files are set aside for {days} days and then deleted."
        )
    if roll.state is RollState.CLOSED:
        return (
            f"{once} This roll is finished: its kept files are in the library, and the files "
            f"of its shots that were not kept are deleted {days} days after the close. Read "
            "the roll again to see where they are."
        )
    if roll.state is RollState.UPLOADED:
        return (
            f"{once} This roll is in Immich. Its kept files move to the library and the roll "
            "is closed by the next upload run or the daily sweep."
        )
    return f"{once} An approved roll goes to Immich with: image-roll upload {roll.name}"
