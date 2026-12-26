"""Sending the finished photos: one asset and one stack, whatever happens on the way."""

from __future__ import annotations

import fcntl
import hashlib
import shutil
import sqlite3
import urllib.error
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import image_roll.cli
from image_roll.catalogue.edit import Edit
from image_roll.catalogue.finished import Fault, FinishedPhoto, PhotoState
from image_roll.catalogue.store import FINISHED_PHOTO_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished import make as make_module
from image_roll.finished import send as send_module
from image_roll.finished.immich import PERMISSIONS, Immich, NoAnswerError
from image_roll.finished.make import PHOTOS, photo_file
from image_roll.finished.send import follow_up, send_due
from image_roll.quiet_hours import QuietHours
from image_roll.render.queue import WAKE_AHEAD, Queue
from image_roll.render.recipe import RECIPE
from image_roll.upload import cli as upload_cli
from image_roll.upload.immich_check import sha1_of
from tests.finished.immich import KEY, FakeImmich, Kept, running
from tests.finished.killed import kill_at
from tests.finished.rolls import (
    BRIGHTER,
    CROPPED,
    JPG_ONLY,
    NAMESAKE,
    PAIR,
    RAW_ONLY,
    ROLL,
    EditedRoll,
    build,
    closed,
    keep,
)
from tests.finished.test_make import make_all
from tests.promote.rolls import Snapshot, snapshot

UPLOAD, STACK = "POST /api/assets", "POST /api/stacks"
CHECK = "POST /api/assets/bulk-upload-check"
TAG, TAGGED = "PUT /api/tags", "PUT /api/tags/*/assets"
LOOK = "GET /api/assets/*"


@pytest.fixture
def immich() -> Iterator[FakeImmich]:
    with running() as fake:
        yield fake


@pytest.fixture
def settings(settings: Settings, immich: FakeImmich) -> Settings:
    return replace(settings, immich_server=immich.url, immich_api_key=KEY)


@dataclass(slots=True)
class Ready:
    """A closed roll with a pair whose finished photo is made, and the pair in Immich."""

    settings: Settings
    catalogue: Catalogue
    immich: FakeImmich
    built: EditedRoll
    photos: dict[str, FinishedPhoto]
    jpg: Kept
    raw: Kept
    library: Snapshot
    said: list[str]

    def now(self, key: str = PAIR) -> FinishedPhoto:
        return self.catalogue.finished_photo(self.photos[key].id)

    def send(self) -> None:
        send_due(self.settings, self.said.append)

    def finished(self, key: str = PAIR) -> list[Kept]:
        """The finished photo of a shot in Immich. More than one is a fault."""
        sha1 = self.now(key).sha1
        assert sha1 is not None
        return self.immich.by_sha1(sha1)

    def check_done(self, *others: str) -> None:
        """One asset with the roll's tag, on top of one stack with these, and no file left."""
        [asset] = self.finished()
        photo = self.now()
        assert (photo.state, photo.asset_id) == (PhotoState.IN_IMMICH, asset.asset_id)
        assert asset.tags == {f"image-roll/{ROLL}"}
        assert self.immich.in_stack(asset.stack_id) == {asset.name, *others}
        assert [*self.immich.stacks.items()] == [(asset.stack_id, asset.asset_id)]
        assert not photo_file(self.settings, photo.id).exists()
        assert snapshot(self.settings.library) == self.library


def ready_with(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich, edits: dict[str, Edit]
) -> Ready:
    built, photos = closed(settings, catalogue, edits)
    make_all(settings)
    jpg = immich.has(built.sha1(PAIR + ".JPG"), "DSCF0074.JPG")
    raw = immich.has(built.sha1(PAIR + ".RAF"), "DSCF0074.RAF")
    library = snapshot(settings.library)
    return Ready(settings, catalogue, immich, built, photos, jpg, raw, library, [])


@pytest.fixture
def ready(settings: Settings, catalogue: Catalogue, immich: FakeImmich) -> Ready:
    """The pair, stacked as immich-go does it."""
    made = ready_with(settings, catalogue, immich, {PAIR: BRIGHTER})
    immich.make_stack([made.jpg.asset_id, made.raw.asset_id])
    return made


# --- what a run does -----------------------------------------------------------------------------


def test_the_photo_is_on_top_of_one_stack_with_its_originals(ready: Ready) -> None:
    content = photo_file(ready.settings, ready.now().id).read_bytes()

    ready.send()

    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")
    [asset] = ready.finished()
    assert (asset.name, asset.content) == ("edited-DSCF0074.jpg", content)
    # Immich shows the time of capture until it has read the file.
    taken = "2026-12-01T23:30:15.250000+01:00"
    wanted = {"fileCreatedAt": taken, "fileModifiedAt": taken, "filename": asset.name}
    assert asset.fields == wanted
    event = [e for e in ready.catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-1]
    assert (event.old, event.new, event.actor) == ("made", "in_immich", "upload")
    assert (event.detail["left_out"], event.detail["stack_id"]) == ([], asset.stack_id)
    assert ready.said == [f"finished photo 1, edited-DSCF0074.jpg of roll {ROLL}: in Immich."]


def test_a_run_with_nothing_to_send_asks_nothing(ready: Ready) -> None:
    ready.send()
    ready.immich.calls.clear()
    ready.send()
    assert ready.immich.calls == []


def test_originals_without_a_stack_get_one(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich
) -> None:
    made = ready_with(settings, catalogue, immich, {PAIR: BRIGHTER})
    made.send()
    made.check_done("DSCF0074.JPG", "DSCF0074.RAF")


@pytest.mark.parametrize("why", ["trashed", "locked", "deleted"])
def test_an_original_that_is_not_to_be_seen_is_left_out(ready: Ready, why: str) -> None:
    if why == "deleted":
        del ready.immich.assets[ready.raw.asset_id]
    else:
        setattr(ready.raw, why, True)
    ready.send()
    [asset] = ready.finished()
    assert ready.now().state is PhotoState.IN_IMMICH
    assert ready.immich.stacks[asset.stack_id or ""] == asset.asset_id
    assert ready.jpg.stack_id == asset.stack_id
    event = [e for e in ready.catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-1]
    assert event.detail["left_out"] == ["DSCF0074.RAF"]


def test_without_any_original_the_photo_is_there_alone(ready: Ready) -> None:
    ready.immich.assets.clear()
    ready.immich.stacks.clear()
    ready.send()
    [asset] = ready.finished()
    assert (ready.now().state, asset.stack_id) == (PhotoState.IN_IMMICH, None)
    assert STACK not in ready.immich.calls


@pytest.mark.parametrize("cover", ["another photo", "the RAW"])
def test_a_stack_that_the_owner_made_is_taken_in_whole(ready: Ready, cover: str) -> None:
    other = ready.immich.has("f" * 40, "other")
    ids = [ready.jpg.asset_id, ready.raw.asset_id]
    ready.immich.stacks.clear()
    ready.immich.make_stack(
        [other.asset_id, *ids] if cover == "another photo" else [ids[1], ids[0], other.asset_id]
    )
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF", "other")


def test_a_cover_that_the_key_cannot_see_is_no_reason_to_fail(ready: Ready) -> None:
    other = ready.immich.has("f" * 40, "other")
    ready.immich.stacks.clear()
    ready.immich.make_stack([other.asset_id, ready.jpg.asset_id, ready.raw.asset_id])
    other.locked = True
    ready.send()
    [asset] = ready.finished()
    assert ready.immich.in_stack(asset.stack_id) == {asset.name, "DSCF0074.JPG", "DSCF0074.RAF"}


def test_bytes_that_immich_has_are_not_sent_again(ready: Ready) -> None:
    """As after a restore of an older catalogue."""
    sha1 = ready.now().sha1
    assert sha1 is not None
    ready.immich.has(sha1, "edited-DSCF0074.jpg")
    ready.send()
    assert UPLOAD not in ready.immich.calls
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_a_photo_that_gets_there_between_the_question_and_the_sending_is_no_second_one(
    ready: Ready,
) -> None:
    sha1 = ready.now().sha1
    assert sha1 is not None

    def meanwhile(call: str) -> None:
        if call == UPLOAD:
            ready.immich.has(sha1, "edited-DSCF0074.jpg")

    ready.immich.meanwhile = meanwhile
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_the_originals_are_read_for_their_checksum_once(
    ready: Ready, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready.immich.answers[STACK] = (400, {"message": "no"})
    ready.send()
    ready.catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")
    del ready.immich.answers[STACK]
    read: list[str] = []

    def sha1(path: Path) -> str:
        read.append(path.name)
        return sha1_of(path)

    monkeypatch.setattr(send_module, "sha1_of", sha1)
    ready.send()
    # The finished photo went up the first time.
    assert read == []
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_an_original_that_the_library_lost_is_left_out(ready: Ready) -> None:
    sha256 = ready.built.sha256(PAIR + ".RAF")
    (ready.settings.library / ready.catalogue.library_copies([sha256])[sha256]).unlink()
    ready.send()
    assert ready.now().state is PhotoState.IN_IMMICH
    [asset] = ready.finished()
    # Its stack in Immich comes along whole.
    assert ready.immich.in_stack(asset.stack_id) >= {asset.name, "DSCF0074.JPG"}


# --- a kill --------------------------------------------------------------------------------------

SEND, CLIENT = "image_roll.finished.send", "image_roll.finished.immich:Immich"
STORE = "image_roll.catalogue.store:Catalogue"


@pytest.mark.parametrize(
    "step",
    [
        f"before {STORE}.note_sha1s",
        f"before {CLIENT}.find",
        f"after {CLIENT}.find",
        f"before {CLIENT}.upload",
        f"after {CLIENT}.upload",
        f"before {CLIENT}.tag",
        f"after {CLIENT}.tag",
        f"before {CLIENT}.look",
        f"before {CLIENT}.stack",
        f"after {CLIENT}.stack",
        f"before {SEND}:_confirm",
        f"after {SEND}:_confirm",
        f"before {STORE}.photo_in_immich",
        f"after {STORE}.photo_in_immich",
        f"before {SEND}:_drop",
        f"after {SEND}:_drop",
    ],
)
def test_a_kill_at_any_step_is_mended_by_the_next_run(ready: Ready, step: str) -> None:
    kill_at(ready.settings, "send", step)

    # Until Immich has it for certain, the photo stays on the disk.
    if ready.now().state is not PhotoState.IN_IMMICH:
        assert photo_file(ready.settings, ready.now().id).exists()
    ready.send()

    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")
    assert ready.immich.calls.count(UPLOAD) == 1
    assert ready.immich.calls.count(STACK) == 1


@pytest.mark.parametrize("call", [CHECK, UPLOAD, TAG, TAGGED, LOOK, STACK])
def test_a_kill_or_a_break_after_immich_did_it_is_mended_too(ready: Ready, call: str) -> None:
    """Immich did what it was asked, and nobody here heard so."""
    ready.immich.deaf_after = call
    ready.send()
    failed = ready.now()
    assert (failed.state, failed.fault) == (PhotoState.FAILED, Fault.NO_ANSWER)
    ready.catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


# --- what goes wrong ---------------------------------------------------------------------------


def test_a_photo_whose_file_is_gone_or_damaged_is_made_again(ready: Ready) -> None:
    path = photo_file(ready.settings, ready.now().id)
    for damage in ("gone", "damaged"):
        path.write_bytes(b"damaged") if damage == "damaged" else path.unlink()
        ready.send()
        assert ready.now().state is PhotoState.WAITING, damage
        assert UPLOAD not in ready.immich.calls
        assert Queue(ready.settings).is_woken()
        make_all(ready.settings)
        assert ready.now().state is PhotoState.MADE
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_a_photo_that_the_disk_does_not_give_is_not_made_again(
    ready: Ready, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = photo_file(ready.settings, ready.now().id)

    def fails(asked: Path) -> str:
        if asked == path:
            raise OSError(5, "Input/output error")
        return sha1_of(asked)

    monkeypatch.setattr(send_module, "sha1_of", fails)
    ready.send()
    failed = ready.now()
    assert (failed.fault, failed.sha1 is None, path.exists()) == (Fault.DISK, False, True)


def test_a_sent_photo_is_not_removed_through_a_link(ready: Ready, tmp_path: Path) -> None:
    folder, elsewhere = ready.settings.previews / PHOTOS, tmp_path / "elsewhere"
    folder.rename(elsewhere)
    folder.symlink_to(elsewhere)
    before = snapshot(elsewhere)
    ready.send()
    ready.send()
    assert ready.now().state is PhotoState.IN_IMMICH
    assert snapshot(elsewhere) == before


@pytest.mark.parametrize("when", ["before", "while its stack is made", "after its stack"])
def test_a_finished_photo_in_the_trash_is_the_owners_choice(ready: Ready, when: str) -> None:
    sha1 = ready.now().sha1
    assert sha1 is not None
    if when == "before":
        ready.immich.has(sha1).trashed = True
    at = {"while its stack is made": LOOK, "after its stack": STACK}.get(when)

    def meanwhile(call: str) -> None:
        if call == at:
            for kept in ready.immich.by_sha1(sha1):
                kept.trashed = True

    ready.immich.meanwhile = meanwhile
    ready.send()
    failed = ready.now()
    assert (failed.fault, failed.next_try_at) == (Fault.IN_TRASH, None)
    assert len(ready.finished()) == 1


def test_an_original_that_is_locked_meanwhile_is_left_out_of_the_next_try(ready: Ready) -> None:
    def meanwhile(call: str) -> None:
        if call == STACK:
            ready.raw.locked = True

    ready.immich.meanwhile = meanwhile
    ready.send()
    assert ready.now().fault is Fault.REFUSED
    ready.catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")
    ready.send()
    assert ready.now().state is PhotoState.IN_IMMICH
    assert ready.immich.calls.count(UPLOAD) == 1


@pytest.mark.parametrize(
    ("call", "answer", "fault", "words"),
    [
        (UPLOAD, (400, {"message": "Quota has been exceeded!"}), Fault.REFUSED, "Quota has"),
        (TAG, (403, {"message": "Missing required permission: tag.create"}), Fault.REFUSED, "perm"),
        (LOOK, (403, {"message": "Missing required permission"}), Fault.REFUSED, "asset.read"),
        (UPLOAD, (500, {"message": "Internal server error"}), Fault.NO_ANSWER, "HTTP 500"),
        (UPLOAD, (302, b""), Fault.NO_ANSWER, "HTTP 302"),
        (UPLOAD, (200, b"<html>"), Fault.NO_ANSWER, "does not answer as Immich"),
        (UPLOAD, (200, {}), Fault.NO_ANSWER, "does not answer as Immich"),
        (CHECK, (200, {"results": []}), Fault.NO_ANSWER, "does not answer as Immich"),
        (CHECK, (200, []), Fault.NO_ANSWER, "does not answer as Immich"),
        (TAG, (200, []), Fault.NO_ANSWER, "does not answer as Immich"),
        (TAGGED, (200, {}), Fault.NO_ANSWER, "does not answer as Immich"),
        (TAGGED, (200, [{"success": False, "error": "no_permission"}]), Fault.REFUSED, "no_perm"),
        (LOOK, (200, []), Fault.NO_ANSWER, "does not answer as Immich"),
        (STACK, None, Fault.NO_ANSWER, "did not answer"),
        (CHECK, (401, {"message": f"Bad key {KEY}"}), Fault.REFUSED, PERMISSIONS[-1]),
    ],
)
def test_what_immich_says_is_kept_and_tried_again(
    ready: Ready, call: str, answer: tuple[int, Any] | None, fault: Fault, words: str
) -> None:
    ready.immich.answers[call] = answer
    ready.send()
    failed = ready.now()
    assert (failed.state, failed.fault) == (PhotoState.FAILED, fault)
    assert failed.why is not None and words in failed.why and KEY not in failed.why
    assert failed.next_try_at is not None
    assert photo_file(ready.settings, failed.id).exists()
    ready.immich.answers.clear()
    ready.immich.calls.clear()
    if failed.next_try_at > datetime.now(UTC):
        # About this photo alone, so not before its pause.
        assert fault is Fault.REFUSED or words == "HTTP 500"
        ready.send()
        assert ready.immich.calls == []
        ready.catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_a_photo_that_immich_took_and_does_not_find_stays_on_the_disk(ready: Ready) -> None:
    def meanwhile(call: str) -> None:
        if call == CHECK and UPLOAD in ready.immich.calls:
            for kept in ready.finished():
                del ready.immich.assets[kept.asset_id]

    ready.immich.meanwhile = meanwhile
    ready.send()
    assert ready.now().fault is Fault.NO_ANSWER
    assert photo_file(ready.settings, ready.now().id).exists()


def test_when_immich_is_away_the_others_do_not_wait_for_it_one_by_one(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich
) -> None:
    made = ready_with(settings, catalogue, immich, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    immich.answers[CHECK] = None
    made.send()
    assert (made.now().state, made.now(RAW_ONLY).state) == (PhotoState.FAILED, PhotoState.MADE)
    assert immich.calls == [CHECK]
    # One that Immich refuses holds up no other.
    immich.answers = {CHECK: (400, {"message": "no"})}
    catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")
    made.send()
    assert [made.now(key).fault for key in (PAIR, RAW_ONLY)] == [Fault.REFUSED] * 2


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"immich_server": None}, "no Immich server address"),
        ({"immich_api_key": None}, "no Immich API key"),
        ({"immich_server": "ftp://x"}, "not an http or https address"),
    ],
)
def test_settings_that_reach_no_immich_are_told(
    ready: Ready, changes: dict[str, Any], words: str
) -> None:
    send_due(replace(ready.settings, **changes), ready.said.append)
    failed = ready.now()
    assert failed.fault is Fault.NO_ANSWER and failed.why is not None and words in failed.why


def test_a_dataset_that_is_away_and_a_fault_of_our_own_are_told(
    ready: Ready, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    away = ready.settings.library.with_name("away")
    ready.settings.library.rename(away)
    ready.send()
    assert ready.now().fault is Fault.DISK
    away.rename(ready.settings.library)
    ready.catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")

    def odd(*args: object) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(send_module, "_confirm", odd)
    ready.send()
    assert ready.now().fault is Fault.UNKNOWN
    assert "Traceback" in caplog.text


# --- when it runs --------------------------------------------------------------------------------


def test_nothing_is_sent_in_the_quiet_hours(ready: Ready) -> None:
    now = datetime.now(UTC)
    hours = f"{now - timedelta(hours=1):%H:%M}-{now + timedelta(hours=1):%H:%M}"
    quiet = replace(ready.settings, quiet_hours=QuietHours.read(hours, "UTC"))
    follow_up(quiet, ready.said.append)
    assert (ready.immich.calls, ready.now().state) == ([], PhotoState.MADE)


class Clock(datetime):
    at = datetime(2026, 12, 26, 12, tzinfo=UTC)

    @classmethod
    def now(cls, tz: Any = None) -> Any:
        return cls.at


#: Each comes out as another photo.
FOUR = {PAIR: BRIGHTER, NAMESAKE: Edit(exposure=2), RAW_ONLY: Edit(exposure=4), JPG_ONLY: CROPPED}


def test_a_run_that_reaches_the_quiet_hours_stops_there(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = ready_with(settings, catalogue, immich, FOUR)
    for module in (send_module, make_module):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(Clock, "at", datetime(2026, 12, 26, 22, 55, tzinfo=UTC))
    hours = QuietHours.read("00:00-09:00", "Europe/Amsterdam")

    def said(line: str) -> None:
        made.said.append(line)
        Clock.at += timedelta(minutes=4)

    send_due(replace(made.settings, quiet_hours=hours), said)
    states = [photo.state for photo in catalogue.finished_photos()]
    assert states == [PhotoState.IN_IMMICH] * 2 + [PhotoState.MADE] * 2


@pytest.mark.parametrize(
    ("call", "answer"),
    [
        (CHECK, None),
        (CHECK, (502, b"Bad gateway")),
        (CHECK, (401, {"message": "Invalid API key"})),
        (TAG, (403, {"message": "Missing required permission: tag.create"})),
        # It takes no photo at all: its disk is full, say.
        (UPLOAD, (500, {"message": "Internal server error"})),
    ],
)
def test_after_any_time_without_immich_the_first_run_that_finds_it_sends_them_all(
    settings: Settings,
    catalogue: Catalogue,
    immich: FakeImmich,
    monkeypatch: pytest.MonkeyPatch,
    call: str,
    answer: tuple[int, Any] | None,
) -> None:
    made = ready_with(settings, catalogue, immich, FOUR)
    for module in (send_module, make_module):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(Clock, "at", datetime.now(UTC))
    immich.answers[call] = answer
    for _ in range(48):  # 12 hours
        immich.calls.clear()
        made.send()
        assert immich.calls.count(call) == 1  # and not once for each photo
        Clock.at += timedelta(minutes=15)
    changes = [event for event in catalogue.events() if event.action == FINISHED_PHOTO_CHANGED]
    assert len([event for event in changes if event.new == "failed"]) == 4

    immich.answers.clear()
    made.send()
    assert {photo.state for photo in catalogue.finished_photos()} == {PhotoState.IN_IMMICH}


def choke(monkeypatch: pytest.MonkeyPatch, *sha1s: str | None, status: int = 500) -> None:
    """Have Immich answer each upload of these with an error."""
    real = FakeImmich.answer

    def answer(
        immich: FakeImmich, call: str, ids: list[str], body: bytes, headers: Any
    ) -> tuple[int, Any]:
        if call == UPLOAD and headers.get("x-immich-checksum") in sha1s:
            return status, {"message": "Internal server error"}
        return real(immich, call, ids, body, headers)

    monkeypatch.setattr(FakeImmich, "answer", answer)


def test_a_photo_that_immich_chokes_on_holds_up_no_other(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One that makes Immich fail each time comes last in every later run."""
    made = ready_with(settings, catalogue, immich, FOUR)
    choke(monkeypatch, made.now().sha1)
    made.send()
    made.send()
    states = {photo.shot: photo.state for photo in catalogue.finished_photos()}
    assert states.pop(PAIR) is PhotoState.FAILED
    assert set(states.values()) == {PhotoState.IN_IMMICH}


@pytest.mark.parametrize("bad", [(PAIR,), (PAIR, NAMESAKE)])
def test_a_photo_that_immich_chokes_on_is_tried_less_and_less(
    settings: Settings,
    catalogue: Catalogue,
    immich: FakeImmich,
    monkeypatch: pytest.MonkeyPatch,
    bad: tuple[str, ...],
) -> None:
    """After an outage too. Each upload is a whole photo."""
    made = ready_with(settings, catalogue, immich, FOUR)
    for module in (send_module, make_module):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(Clock, "at", datetime.now(UTC))
    choke(monkeypatch, *(made.now(key).sha1 for key in bad))
    immich.answers[CHECK] = None
    for _ in range(5):
        made.send()
        Clock.at += timedelta(minutes=15)
    immich.answers.clear()
    immich.calls.clear()
    for _ in range(4 * 24 * 4):  # four days
        made.send()
        Clock.at += timedelta(minutes=15)
    states = {photo.shot: photo.state for photo in catalogue.finished_photos()}
    assert {states.pop(key) for key in bad} == {PhotoState.FAILED}
    assert set(states.values()) == {PhotoState.IN_IMMICH}
    assert all(made.now(key).fault is Fault.NO_ANSWER for key in bad)
    # The first few find out whose fault it is. Then after 15 min, 1 h, 4 h and each day.
    assert immich.calls.count(UPLOAD) - len(states) <= 9 * len(bad)


def test_a_photo_that_is_refused_does_not_show_that_immich_is_well(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = ready_with(settings, catalogue, immich, {PAIR: BRIGHTER, RAW_ONLY: FOUR[RAW_ONLY]})
    choke(monkeypatch, made.now().sha1, status=400)
    choke(monkeypatch, made.now(RAW_ONLY).sha1)
    made.send()
    first, second = made.now(), made.now(RAW_ONLY)
    assert (first.fault, first.tries) == (Fault.REFUSED, 1)
    assert (second.fault, second.tries) == (Fault.NO_ANSWER, 0)


def test_one_photo_alone_that_immich_chokes_on_is_tried_less_and_less(
    ready: Ready, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (send_module, make_module):
        monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(Clock, "at", datetime.now(UTC))
    choke(monkeypatch, ready.now().sha1)
    for _ in range(4 * 24):
        ready.send()
        Clock.at += timedelta(minutes=15)
    assert ready.immich.calls.count(UPLOAD) == 4
    # Without any answer it is Immich's, and it is due again at once.
    tries = ready.now().tries
    ready.catalogue.retry_photos(ROLL, recipe=RECIPE.identity, actor="test")
    ready.immich.answers[CHECK] = (502, b"Bad gateway")
    ready.send()
    ready.immich.answers.clear()
    ready.immich.calls.clear()
    ready.send()
    assert ready.immich.calls.count(UPLOAD) == 1
    assert ready.now().tries <= tries + 1


def test_a_queue_that_cannot_be_woken_does_not_stop_the_sending(ready: Ready) -> None:
    closed(ready.settings, ready.catalogue, {RAW_ONLY: BRIGHTER}, "2026-12-09_test_01")
    ready.library = snapshot(ready.settings.library)
    folder = ready.settings.render_queue
    mode = folder.stat().st_mode
    folder.chmod(0o500)
    try:
        with pytest.raises(ImageRollError, match="Couldn't ask for the finished photos"):
            follow_up(ready.settings, ready.said.append)
    finally:
        folder.chmod(mode)
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_a_damaged_row_fails_alone(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich
) -> None:
    made = ready_with(settings, catalogue, immich, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE finished_photos SET frozen = '{}' WHERE shot = ?", (PAIR,))
    made.send()
    failed = made.now()
    assert (failed.fault, failed.next_try_at) == (Fault.NO_PICTURE, None)
    assert failed.why is not None and "backup" in failed.why
    # It would be in Immich without its originals under it.
    sent = [kept.name for kept in immich.assets.values() if kept.name.startswith("edited-")]
    assert sent == [made.now(RAW_ONLY).name]
    assert made.now(RAW_ONLY).state is PhotoState.IN_IMMICH


def test_a_roll_that_is_approved_meanwhile_goes_first(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich
) -> None:
    """The service ends, and systemd starts it again for the roll that is READY."""
    made = ready_with(settings, catalogue, immich, FOUR)
    ready = settings.outbox / "2026-12-10_test_01" / "READY"

    def said(line: str) -> None:
        made.said.append(line)
        if len(made.said) == 2:
            ready.parent.mkdir(parents=True)
            ready.touch()

    send_due(settings, said)
    states = [photo.state for photo in catalogue.finished_photos()]
    assert states == [PhotoState.IN_IMMICH] * 2 + [PhotoState.MADE] * 2
    assert "2026-12-10_test_01" in made.said[-1]
    ready.unlink()
    made.send()
    assert {photo.state for photo in catalogue.finished_photos()} == {PhotoState.IN_IMMICH}


def test_two_runs_at_once_send_it_once(ready: Ready) -> None:
    with ready.settings.finished_send_lock.open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ready.send()
        assert ready.immich.calls == []
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


def test_without_a_catalogue_nothing_is_sent(settings: Settings, immich: FakeImmich) -> None:
    follow_up(settings, print)
    assert not settings.catalogue_db.exists()


def test_a_photo_of_a_roll_without_a_time_says_when_it_was_approved(
    settings: Settings, catalogue: Catalogue, immich: FakeImmich, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = ready_with(settings, catalogue, immich, {JPG_ONLY: CROPPED})
    photo = made.now(JPG_ONLY)
    nothing = replace(photo, frozen=replace(photo.frozen, capture_time=None))
    assert send_module._taken(nothing) == photo.approved_at
    unknown = replace(photo, frozen=replace(photo.frozen, utc_offset=None))
    assert send_module._taken(unknown).isoformat() == "2026-12-01T23:30:15.250000+00:00"


def test_a_file_whose_folder_went_is_no_reason_to_stop(ready: Ready) -> None:
    ready.send()
    shutil.rmtree(ready.settings.previews / PHOTOS)
    ready.send()
    assert ready.now().state is PhotoState.IN_IMMICH


def test_no_redirect_is_followed_and_the_key_goes_nowhere_else(ready: Ready) -> None:
    with running() as elsewhere:
        for call in (CHECK, UPLOAD, TAG, TAGGED, LOOK, STACK):
            ready.immich.redirects = {call: f"{elsewhere.url}/api/elsewhere"}
            ready.send()
            failed = ready.now()
            assert failed.fault is Fault.NO_ANSWER, call
            assert failed.why is not None and "HTTP 302" in failed.why
        assert elsewhere.calls == []
    ready.immich.redirects = {}
    ready.send()
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")


@pytest.mark.parametrize("key", [KEY + "\nx", KEY + "\r", KEY + "\u2019", "\t" + KEY])
def test_a_key_that_is_none_is_told_and_never_shown(
    ready: Ready, caplog: pytest.LogCaptureFixture, key: str
) -> None:
    ready.settings = replace(ready.settings, immich_api_key=key)
    ready.send()
    failed = ready.now()
    assert failed.fault is Fault.NO_ANSWER
    assert failed.why is not None and "line break" in failed.why
    assert KEY not in failed.why + caplog.text + "".join(ready.said)
    assert ready.immich.calls == []


@pytest.mark.parametrize("seen_by", ["the check", "the look"])
def test_an_original_in_the_trash_by_either_answer_is_left_out(ready: Ready, seen_by: str) -> None:
    """The owner puts it there, or takes it back, between the two questions."""

    def meanwhile(call: str) -> None:
        if call == LOOK:
            ready.raw.trashed = seen_by == "the look"

    ready.raw.trashed = seen_by == "the check"
    ready.immich.stacks.clear()
    ready.immich.make_stack([ready.jpg.asset_id])
    ready.raw.stack_id = None
    ready.immich.meanwhile = meanwhile
    ready.send()
    assert ready.now().state is PhotoState.IN_IMMICH
    assert ready.raw.stack_id is None
    event = [e for e in ready.catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-1]
    assert event.detail["left_out"] == ["DSCF0074.RAF"]


def test_the_client_never_sends_a_name_that_breaks_the_request(
    immich: FakeImmich, settings: Settings
) -> None:
    path = settings.previews / "x.jpg"
    path.write_bytes(b"\r\n--photo")
    client = Immich(immich.url, KEY)
    client.upload(path, 'edited-"a\\b.jpg', "0" * 40, datetime.now(UTC))
    [kept] = immich.assets.values()
    assert (kept.name, kept.content) == ("edited-_a_b.jpg", b"\r\n--photo")
    assert hashlib.sha1(kept.content, usedforsecurity=False).hexdigest() == kept.sha1
    with pytest.raises(OSError, match="No such file"):
        client.upload(path.with_name("y.jpg"), "y.jpg", "1" * 40, datetime.now(UTC))
    immich.answers[TAG] = None
    with pytest.raises(NoAnswerError):
        client.tag("x", "y")


def test_an_answer_that_is_an_error_is_closed(immich: FakeImmich) -> None:
    immich.answers[CHECK] = (502, b"x" * 100_000)  # more than is read of it
    with pytest.raises(NoAnswerError) as caught:
        Immich(immich.url, KEY).find({"it": "0" * 40})
    answer = caught.value.__cause__
    assert isinstance(answer, urllib.error.HTTPError) and answer.closed


# --- the upload command --------------------------------------------------------------------------


def upload(settings: Settings, *arguments: str) -> int:
    args = image_roll.cli.build_parser().parse_args(["upload", *arguments])
    return upload_cli.run_upload(args, settings)


def test_the_upload_sends_them_after_its_rolls_and_wakes_the_maker(
    ready: Ready, capsys: pytest.CaptureFixture[str]
) -> None:
    closed(ready.settings, ready.catalogue, {RAW_ONLY: BRIGHTER}, "2026-12-09_test_01")
    assert upload(ready.settings, "--all-ready", "--dry-run") == 0
    assert ready.immich.calls == [] and not Queue(ready.settings).is_woken()
    assert upload(ready.settings, "--all-ready") == 0
    ready.library = snapshot(ready.settings.library)
    ready.check_done("DSCF0074.JPG", "DSCF0074.RAF")
    assert Queue(ready.settings).is_woken()
    said = capsys.readouterr().out.splitlines()
    assert said[-2:] == ["No roll is ready for upload.", ready_line(ready)]


def test_the_upload_has_the_kept_photos_prepared(
    ready: Ready,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Its timer is what runs when the quiet hours end. What goes wrong there fails no upload."""
    queue = Queue(ready.settings)
    review = build(ready.settings, ready.catalogue, "2026-12-09_test_01")
    keep(ready.catalogue, review.roll, RAW_ONLY)
    assert upload(ready.settings, "--all-ready", "--dry-run") == 0
    assert not queue.is_woken(WAKE_AHEAD)
    assert upload(ready.settings, "--all-ready") == 0
    assert queue.is_woken(WAKE_AHEAD)

    def cannot(error: Exception) -> Callable[[Settings], bool]:
        def wake(settings: Settings) -> bool:
            raise error

        return wake

    monkeypatch.setattr(upload_cli, "wake_if_due", cannot(OSError(5, "Input/output error")))
    assert upload(ready.settings, "--all-ready") == 0
    assert "kept photos are not prepared yet" in capsys.readouterr().err
    monkeypatch.setattr(upload_cli, "wake_if_due", cannot(ZeroDivisionError("a mistake")))
    assert upload(ready.settings, "--all-ready") == 0
    assert "ZeroDivisionError" in caplog.text


def ready_line(ready: Ready) -> str:
    return f"finished photo 1, edited-DSCF0074.jpg of roll {ready.built.roll.name}: in Immich."


def test_a_finished_photo_that_fails_is_no_failed_upload(ready: Ready) -> None:
    ready.immich.answers[CHECK] = None
    assert upload(ready.settings, "--all-ready") == 0
    assert ready.now().state is PhotoState.FAILED


def test_nothing_of_it_counts_against_the_rolls(
    ready: Ready,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    (ready.settings.catalogue_db.parent / "render-queue" / "finished.wake").mkdir(parents=True)
    closed(ready.settings, ready.catalogue, {RAW_ONLY: BRIGHTER}, "2026-12-09_test_01")
    assert upload(ready.settings, "--all-ready") == 0
    assert "Couldn't ask for the finished photos to be made" in capsys.readouterr().err

    def odd(*args: object) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(upload_cli, "follow_up", odd)
    assert upload(ready.settings, "--all-ready") == 0
    assert "Traceback" in caplog.text
