"""The photo with its saved edit: where a page finds it, and the answer to a request for it
(``docs/api.md`` §4.5.1).

An address has a key of everything the picture depends on, so a page never shows an old one. The
picture is made when it is first needed, by one thread (:mod:`image_roll.web.maker`), and kept in
the preview cache. A request for one that is not there waits without holding a worker thread, so
a hundred of them keep no save and no other picture waiting.

An edit that reads a RAW file that is not ready is shown on the JPG meanwhile: its quick version
(ADR-0054). Where the picture can't be made, the plain one is given with the reason, never without.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from time import monotonic
from typing import Any

from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool

from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.edit import (
    Edit,
    Originals,
    UnreadableEditError,
    originals,
    version_of,
)
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.catalogue.models import (
    REVIEWABLE_ROLL_STATES,
    FileRecord,
    Roll,
    Shot,
    Stage,
)
from image_roll.catalogue.store import Catalogue, KeptRaw, UnknownShotError
from image_roll.config import Settings
from image_roll.finished.freeze import changes_the_photo
from image_roll.presets.errors import LutsNotReadError
from image_roll.presets.fitted import Luts
from image_roll.preview_cache import through_a_link
from image_roll.render.ahead import Ahead
from image_roll.render.queue import Queue
from image_roll.web.edits import fits, frame_of_shot, is_edited, preview_of, reduced_of
from image_roll.web.errors import ApiError
from image_roll.web.maker import Hurry, Maker
from image_roll.web.picture import (
    DamagedError,
    FromPreview,
    FromRaw,
    Wanted,
    drop,
    drop_earlier,
    make,
    stamp_of,
)
from image_roll.web.previews import CACHE_CONTROL, etags, preview_response

type Json = dict[str, Any]

WAITING = "edited_picture_waiting"
#: The header of an answer that has the plain picture in place of the edited one.
PROBLEM_HEADER = "X-Edit-Problem"
#: A request waits so many seconds for a picture that is not made yet. It has one of the browser's
#: six connections meanwhile, and the server does not stop before it is answered.
LONGEST_WAIT = 2.5
#: Who asks again is told to do so after so many seconds at most, however many pictures wait.
_ASK_AGAIN = 15
#: A picture that a disk kept from being made is tried again after so many seconds.
_TRY_AGAIN = 60.0
_LOG = "The server's log has the details: journalctl -u image-roll-web."
_KEPT = "The edit itself is kept."

logger = logging.getLogger(__name__)


class Code(StrEnum):
    """Why a photo can't be shown with its edit."""

    RAW_NOT_READY = "raw_not_ready"
    PRESET_MISSING = "preset_missing"
    DAMAGED = "damaged"
    NOT_MADE = "not_made"


@dataclass(frozen=True, slots=True)
class _Failure:
    """A picture that could not be made. It holds until then, for the LUT's file as it was."""

    code: Code
    until: float
    lut_stamp: tuple[int, int] | None


@dataclass(frozen=True, slots=True)
class Problem:
    """A photo that can't be shown with its edit, and why."""

    code: Code
    message: str
    hint: str
    #: What the reason was found for, so that the address changes with it.
    found_for: str

    @property
    def key(self) -> str:
        return hashlib.sha256(f"{self.code} {self.found_for}".encode()).hexdigest()[:16]


class _Reads:
    """What one request reads once for all its photos: the looks, and the LUTs of each camera."""

    def __init__(self, settings: Settings, catalogue: Catalogue) -> None:
        self._settings, self._catalogue = settings, catalogue
        self._looks: Mapping[str, Look] | None = None
        self._luts: dict[tuple[str | None, ...], Luts | LutsNotReadError] = {}

    def look(self, preset: str | None) -> Look:
        if preset is None:
            return NO_LOOK
        if self._looks is None:
            self._looks = self._catalogue.preset_looks()
        return self._looks.get(preset, NO_LOOK)

    def luts(self, shot: Shot, raw: FileRecord) -> Luts:
        camera = (raw.metadata.make, raw.metadata.model, shot.make, shot.model)
        if camera not in self._luts:
            try:
                self._luts[camera] = fits(self._settings, shot, raw)
            except LutsNotReadError as error:
                self._luts[camera] = error
        found = self._luts[camera]
        if isinstance(found, LutsNotReadError):
            raise found
        return found


class EditedPictures:
    """The edited pictures of one server."""

    def __init__(self, settings: Settings, *, open_catalogue: Callable[[], Catalogue]) -> None:
        self._settings, self._open_catalogue = settings, open_catalogue
        self._maker = Maker()
        #: The pictures that could not be made, by key.
        self._failed: dict[str, _Failure] = {}

    # --- what a page is told -----------------------------------------------------------------

    def of_roll(
        self, catalogue: Catalogue, roll: Roll, edits: Mapping[str, Edit | None]
    ) -> Callable[[Shot, Sequence[FileRecord]], Json | None]:
        """What gives ``edited_pictures`` for each shot of a roll with a picture to show.

        ``edits`` are the roll's, as the store has them.
        """
        reads = _Reads(self._settings, catalogue)
        return lambda shot, files: self._listed(reads, roll, shot, files, edits)

    def of_found(self, catalogue: Catalogue, shots: Sequence[tuple[Roll, Shot]]) -> dict[int, Json]:
        """``edited_pictures`` of shots of any rolls, by shot. One without them gets no entry.

        Each shot has a picture to show. Only the files of those with an edit are read: a search
        runs while its words are typed.
        """
        edits = catalogue.edits_of_shots(shot.id for _, shot in shots)
        reads = _Reads(self._settings, catalogue)
        found: dict[int, Json] = {}
        for roll, shot in shots:
            if shot.id in edits:
                files = catalogue.list_files(shot_id=shot.id)
                pictures = self._listed(reads, roll, shot, files, edits[shot.id])
                if pictures is not None:
                    found[shot.id] = pictures
        return found

    def _listed(
        self,
        reads: _Reads,
        roll: Roll,
        shot: Shot,
        files: Sequence[FileRecord],
        edits: Mapping[str, Edit | None],
    ) -> Json | None:
        found = originals(shot.shape, files)
        if found is None or not is_edited(found, edits):
            return None
        edit = edits[found.owner.sha256]
        return _json(shot, _told(shot, lambda: self._find(reads, roll, shot, found, edit)))

    def of_question(self, catalogue: Catalogue, roll: Roll, shots: Sequence[Shot]) -> Json:
        """``edited_pictures`` of these shots of a roll, and in how many seconds a page that waits
        for the RAW file of one of them may ask again. ``None`` for that when nothing changes soon.

        Nothing is read from the disk for a shot without an edit.
        """
        edits = catalogue.edits_of_shots(shot.id for shot in shots)
        reads = _Reads(self._settings, catalogue)
        told: dict[str, Json | None] = {}
        waiting: list[KeptRaw] = []
        for shot in shots:
            found = None
            if shot.id in edits:
                found = _told(shot, partial(self._current, catalogue, roll, shot, reads))
            told[str(shot.id)] = None if found is None else _json(shot, found)
            if isinstance(found, Wanted) and found.quick:
                waiting.append(KeptRaw(roll.name, shot.id, found.owner))
            elif isinstance(found, Problem) and found.code is Code.RAW_NOT_READY:
                edited = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
                assert edited is not None  # It has an edit.
                waiting.append(KeptRaw(roll.name, shot.id, edited.owner.sha256))
        again = None
        if waiting and roll.state in REVIEWABLE_ROLL_STATES:
            ahead = Ahead(self._settings, Queue(self._settings))
            again = ahead.look_again_in(catalogue, waiting)
        return {"edited_pictures": told, "ask_again_after": again}

    def of_shot(self, catalogue: Catalogue, shot: Shot) -> Json | None:
        """The shot's ``edited_pictures``, or ``None`` without an edit or without a picture."""
        roll = catalogue.get_roll_by_id(shot.roll_id)
        found = _told(shot, lambda: self._current(catalogue, roll, shot))
        return None if found is None else _json(shot, found)

    def after_a_change(self, catalogue: Catalogue, shot: Shot) -> Json | None:
        """:meth:`of_shot`, once the shot's edit was saved, removed or put back.

        The new picture is made now, behind those that somebody waits for. Without an edit the
        pictures of the old one go.
        """
        roll = catalogue.get_roll_by_id(shot.roll_id)
        found = _told(shot, lambda: self._current(catalogue, roll, shot))
        if isinstance(found, Wanted):
            if not found.file(self._settings, ProxySize.THUMBNAIL).is_file():
                self._ask(shot.id, found, Hurry.AHEAD)
        elif found is None:
            edited = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
            if edited is not None:
                drop_earlier(self._settings, roll.name, edited.owner.sha256)
        return None if found is None else _json(shot, found)

    # --- the picture -------------------------------------------------------------------------

    async def answer(
        self, shot_id: int, size: ProxySize, request: Request, *, behind: bool = False
    ) -> Response:
        """The photo as it is now: with its edit, or plain with the reason.

        Which edit the address was made for does not count. It may be an old one. ``behind``
        has a thumbnail made after those of the contact sheet.
        """
        ends = monotonic() + LONGEST_WAIT
        while True:
            found = await run_in_threadpool(self._look, shot_id, size, request)
            if isinstance(found, Response):
                return found
            if size is ProxySize.PREVIEW:
                hurry = Hurry.OPENED
            else:
                hurry = Hurry.IN_A_SEARCH if behind else Hurry.ON_THE_SHEET
            work, left = self._ask(shot_id, found, hurry), ends - monotonic()
            # A small one that will not be there in time gives its connection back at once, so
            # that the page comes round sooner to one that is.
            in_vain = hurry is not Hurry.OPENED and self._maker.seconds_until(_photo(found)) > left
            if in_vain or not await _ended(work, left):
                raise ApiError(
                    503,
                    WAITING,
                    "The photo with its edit is not made yet: the server makes one picture at a "
                    "time, and others came first.",
                    hint="Ask again in some seconds.",
                    headers={"Retry-After": self._ask_again(found), "Cache-Control": "no-store"},
                    logged=False,  # A sheet asks for a hundred, and this is how it waits.
                )

    def _ask_again(self, wanted: Wanted) -> str:
        """In how many seconds the picture may be there, by what is made before it."""
        seconds = math.ceil(self._maker.seconds_until(_photo(wanted)))
        return str(min(max(1, seconds), _ASK_AGAIN))

    def _look(self, shot_id: int, size: ProxySize, request: Request) -> Response | Wanted:
        """The answer, or the picture that has to be made for it first."""
        with self._open_catalogue() as catalogue:
            shot = catalogue.get_shot(shot_id)
            found = self._current(catalogue, catalogue.get_roll_by_id(shot.roll_id), shot)
            if not isinstance(found, Wanted):
                plain = preview_response(self._settings, catalogue, shot_id, size, request)
                if found is not None:
                    plain.headers[PROBLEM_HEADER] = found.code.value
                return plain
        etag = f'"{found.key}-{size.value}"'
        headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
        if etag in etags(request.headers.get("if-none-match", "")):
            return Response(status_code=304, headers=headers)
        path = found.file(self._settings, size)
        if through_a_link(self._settings, path):
            return found  # Making it finds the same, and says so.
        try:
            # Read whole, so that a clean-up meanwhile cannot cut the answer short.
            content = path.read_bytes()
        except FileNotFoundError:
            return found
        return Response(content, media_type="image/jpeg", headers=headers)

    # --- which picture -----------------------------------------------------------------------

    def _current(
        self, catalogue: Catalogue, roll: Roll, shot: Shot, reads: _Reads | None = None
    ) -> Wanted | Problem | None:
        """What the shot has now. ``None`` without an edit that changes the photo, and without any
        picture to show.

        Raises ``LutsNotReadError`` when the disk does not give the LUTs. Whoever asks for the
        picture asks again then: the plain look would pass for the photo's own."""
        files = catalogue.list_files(shot_id=shot.id)
        found = originals(shot.shape, files)
        if found is None or all(each.stage in _DISCARDED for each in files):
            return None
        analysis = catalogue.get_shot_analysis(shot.id)
        if analysis is None or not analysis.has_preview:
            return None
        reads = reads or _Reads(self._settings, catalogue)
        try:
            edit = catalogue.edit_of(shot.id)
        except UnreadableEditError:
            return self._find(reads, roll, shot, found, None)
        if edit is None or not changes_the_photo(edit, found):
            return None
        return self._find(reads, roll, shot, found, edit)

    def _find(
        self, reads: _Reads, roll: Roll, shot: Shot, found: Originals, edit: Edit | None
    ) -> Wanted | Problem:
        """The picture of this edit, or why there is none. ``None`` is an edit nobody can read."""
        name = shot.key.rsplit("/", 1)[-1]
        shown = f"{name} is shown without its edit"
        reviewable = roll.state in REVIEWABLE_ROLL_STATES
        if edit is None:
            return Problem(
                Code.DAMAGED,
                f"{shown}: what the catalogue holds is no edit that this version of image-roll "
                "can read.",
                "It was left as it is. Restore the catalogue from its backup, or update "
                "image-roll (docs/runbook.md).",
                found.owner.sha256,
            )
        version = version_of(edit) or ""
        read = found.read_by(edit)

        def no_preview_of(file: FileRecord) -> Problem:
            return Problem(
                Code.DAMAGED,
                f"{shown}: there is no preview of {file.rel_path.name}, which the edit needs.",
                f"{_KEPT} "
                + (
                    f"Analyse the roll again: sudo image-roll-analyse {roll.name}"
                    if reviewable
                    else "The roll is past review, so no preview is made now."
                ),
                version,
            )

        source: FromRaw | FromPreview
        reads_raw = read == found.raw
        reduced = reduced_of(self._settings, roll.name, shot, found) if reads_raw else None
        if reads_raw and reduced is None:
            # A preset's colours are made for the RAW, so it has no quick version.
            jpg = preview_of(self._settings, roll.name, found) if edit.preset is None else None
            if jpg is None:
                return Problem(
                    Code.RAW_NOT_READY,
                    f"{shown}: the edit needs the RAW file {read.rel_path.name}, which is not "
                    "ready.",
                    f"{_KEPT} Open Edit, and the server prepares the RAW file."
                    if reviewable
                    else f"{_KEPT} A RAW file is prepared only while its roll is under review.",
                    version,
                )
            frame = frame_of_shot(self._settings, roll.name, shot, found)
            source = FromPreview(*jpg, frame, quick=True)
        elif reduced is not None:
            luts = reads.luts(shot, read)
            damaged = luts.problem(edit.preset)
            if damaged is not None:
                which = "without a preset" if edit.preset is None else f"of {edit.preset!r}"
                return Problem(
                    Code.DAMAGED,
                    f"{shown}: the LUT for the look {which} is damaged on the server ({damaged}).",
                    f"{_KEPT} Run the preset check again on the server.",
                    f"{version} {damaged}",
                )
            if edit.preset is not None and edit.preset not in luts.fitted:
                return Problem(
                    Code.PRESET_MISSING,
                    f"{shown}: its preset {edit.preset!r} doesn't fit this photo any more.",
                    f"{_KEPT} "
                    + ("Choose another preset, or run" if reviewable else "Run")
                    + " the preset check again on the server.",
                    version,
                )
            source = FromRaw(
                reduced.picture,
                reduced.stamp,
                reduced.measured,
                reduced.camera,
                None if reduced.camera is None else stamp_of(reduced.camera),
                luts.fitted.get(edit.preset),
                reads.look(edit.preset),
            )
            if source.lined_up is not None and source.camera_stamp is None:
                assert found.rendered is not None
                return no_preview_of(found.rendered)
        else:
            picture = cache_path(self._settings, roll.name, read.sha256, ProxySize.PREVIEW)
            stamp = stamp_of(picture)
            if stamp is None:
                return no_preview_of(read)
            source = FromPreview(
                picture, stamp, frame_of_shot(self._settings, roll.name, shot, found)
            )
        wanted = Wanted(roll.name, found.owner.sha256, edit, source)
        code = self._why_failed(wanted)
        if code is None:
            return wanted
        if code is Code.DAMAGED:
            why = "a file that the picture is made from can't be read"
        else:
            why = "the server couldn't make the picture. It tries again after a minute"
        return Problem(code, f"{shown}: {why}.", f"{_KEPT} {_LOG}", wanted.key)

    # --- making it ---------------------------------------------------------------------------

    def _ask(self, shot_id: int, wanted: Wanted, hurry: Hurry) -> Future[None]:
        work = partial(self._make, shot_id, wanted)
        return self._maker.ask(_photo(wanted), wanted.key, work, hurry, quick=wanted.quick)

    def _make(self, shot_id: int, wanted: Wanted) -> None:
        lut = wanted.lut_stamp
        try:
            make(self._settings, wanted)
        except DamagedError as error:
            # Other files give another key or another stamp, so these need no second try.
            self._failed[wanted.key] = _Failure(Code.DAMAGED, math.inf, lut)
            logger.warning("the edited picture of shot %d can't be made: %s", shot_id, error)
            raise
        except Exception:
            # Most likely a disk, which may be back in a moment. Never taken for damage.
            self._failed[wanted.key] = _Failure(Code.NOT_MADE, monotonic() + _TRY_AGAIN, lut)
            logger.exception("the edited picture of shot %d was not made", shot_id)
            raise
        # The edit may have changed meanwhile, or the roll was closed or removed and its cache
        # cleaned up. Then nobody would clean up this one.
        with self._open_catalogue() as catalogue:
            try:
                shot = catalogue.get_shot(shot_id)
                now = self._current(catalogue, catalogue.get_roll_by_id(shot.roll_id), shot)
            except UnknownShotError:
                now = None
            except LutsNotReadError:
                return  # Nobody knows whether it is still wanted. The next change drops it if not.
        if not isinstance(now, Wanted) or now.key != wanted.key:
            drop(self._settings, wanted)

    def _why_failed(self, wanted: Wanted) -> Code | None:
        failure = self._failed.get(wanted.key)
        if failure is None:
            return None
        if monotonic() < failure.until and failure.lut_stamp == wanted.lut_stamp:
            return failure.code
        self._failed.pop(wanted.key, None)
        return None


def _told[Found](shot: Shot, find: Callable[[], Found]) -> Found | Problem:
    """What a page is told, also while the disk does not give the LUTs: the page has more to show
    than this photo."""
    try:
        return find()
    except LutsNotReadError as error:
        return Problem(
            Code.NOT_MADE,
            f"{shot.key.rsplit('/', 1)[-1]} is shown without its edit: the server's disk did not "
            f"give the LUTs of the presets ({error.why}).",
            f"{_KEPT} Check that the photos dataset is mounted, then load the page again. {_LOG}",
            f"{shot.id} luts",
        )


def _photo(wanted: Wanted) -> str:
    """What the maker knows the photo by."""
    return f"{wanted.roll}/{wanted.owner}"


#: The stages of a file that was not kept and has left its roll: its previews are gone.
_DISCARDED = frozenset({Stage.SET_ASIDE, Stage.DELETED})


def _json(shot: Shot, found: Wanted | Problem) -> Json:
    def url(size: ProxySize) -> str:
        return f"/api/shots/{shot.id}/preview?size={size.value}&edit={found.key}"

    problem = None
    if isinstance(found, Problem):
        problem = {"code": found.code.value, "message": found.message, "hint": found.hint}
    return {
        "thumb_url": url(ProxySize.THUMBNAIL),
        "preview_url": url(ProxySize.PREVIEW),
        "problem": problem,
        "quick": isinstance(found, Wanted) and found.quick,
    }


async def _ended(work: Future[None], seconds: float) -> bool:
    """Wait for the end of ``work``, good or bad, so many seconds at most. Never cancels it."""
    loop, ended = asyncio.get_running_loop(), asyncio.Event()

    def tell(_: Future[None]) -> None:
        with suppress(RuntimeError):  # the server stopped meanwhile
            loop.call_soon_threadsafe(ended.set)

    work.add_done_callback(tell)
    try:
        async with asyncio.timeout(max(0.0, seconds)):
            await ended.wait()
    except TimeoutError:
        return work.done()
    return True
