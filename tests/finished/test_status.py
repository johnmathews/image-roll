"""How the finished photos stand, by the command and the API, and another try."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

import image_roll.cli
from image_roll.catalogue.edit import Edit
from image_roll.catalogue.finished import Fault, FinishedPhoto, PhotoState
from image_roll.catalogue.store import FINISHED_PHOTO_CHANGED, Catalogue
from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.finished import make as make_module
from image_roll.finished.cli import run_finish
from image_roll.finished.make import on, photo_file
from image_roll.finished.send import follow_up
from image_roll.finished.status import retry
from image_roll.lut.cube import Lut
from image_roll.presets.files import luts_folder
from image_roll.quiet_hours import QuietHours
from image_roll.render import queue as queue_module
from image_roll.render.queue import Queue
from image_roll.render.recipe import RECIPE
from image_roll.web.app import create_app
from tests.finished.rolls import (
    BRIGHTER,
    CROPPED,
    JPG_ONLY,
    PAIR,
    RAW_ONLY,
    ROLL,
    build,
    closed,
    edit,
    keep,
)
from tests.finished.test_make import make_all
from tests.presets.luts import leave_lut
from tests.render.stub import StubEngine
from tests.web.support import error_of, logged_in, with_login

RETRY = f"/api/rolls/{ROLL}/finished-photos/retry"


def finish(settings: Settings, *arguments: str) -> int:
    args = image_roll.cli.build_parser().parse_args(["finish", *arguments])
    return run_finish(args, settings)


def quiet_now(settings: Settings) -> Settings:
    now = datetime.now(UTC)
    hours = f"{now - timedelta(hours=1):%H:%M}-{now + timedelta(hours=1):%H:%M}"
    return replace(settings, quiet_hours=QuietHours.read(hours, "UTC"))


def failed(
    catalogue: Catalogue, photo: FinishedPhoto, fault: Fault, why: str = "It failed."
) -> None:
    catalogue.photo_failed(photo.id, fault, why, now=datetime.now(UTC), actor="test")


def older_recipe(settings: Settings, photo: FinishedPhoto) -> None:
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute(
            "UPDATE finished_photos SET frozen = json_set(frozen, '$.recipe', 'older') "
            "WHERE id = ?",
            (photo.id,),
        )


@pytest.fixture
def client(settings: Settings, catalogue: Catalogue) -> Iterator[TestClient]:
    with logged_in(create_app(with_login(settings), static_dir=None)) as opened:
        yield opened


def head(client: TestClient) -> dict[str, Any]:
    """The roll by itself. In the list it says the same."""
    roll: dict[str, Any] = client.get(f"/api/rolls/{ROLL}").json()["roll"]
    [listed] = client.get("/api/rolls").json()["rolls"]
    assert listed["finished_photos"] == roll["finished_photos"]
    return roll


# --- another try ---------------------------------------------------------------------------------


def test_another_try_puts_each_back_to_where_it_failed(
    settings: Settings, catalogue: Catalogue
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED})
    failed(catalogue, photos[PAIR], Fault.MEMORY)
    catalogue.photo_made(photos[JPG_ONLY].id, "a" * 40, actor="test")
    failed(catalogue, photos[JPG_ONLY], Fault.IN_TRASH)

    done = retry(settings, catalogue, ROLL, actor="someone")

    states = {photo.shot: photo.state for photo in done.again}
    assert states == {PAIR: PhotoState.WAITING, JPG_ONLY: PhotoState.MADE}
    assert done.left == []
    events = [e for e in catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-2:]
    assert [(e.actor, e.old, e.detail["retry"]) for e in events] == [
        ("someone", "failed", True)
    ] * 2
    # A second time changes nothing.
    count = len(catalogue.events())
    assert retry(settings, catalogue, ROLL, actor="someone").again == []
    assert len(catalogue.events()) == count


def test_a_photo_without_its_recipe_or_preset_needs_a_persons_choice(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    leave_lut(settings, "Warm", Lut.identity(3))
    _, photos = closed(settings, catalogue, {PAIR: Edit(preset="Warm"), RAW_ONLY: BRIGHTER})
    older_recipe(settings, photos[PAIR])
    shutil.rmtree(luts_folder(settings))
    make_all(settings)
    assert catalogue.finished_photo(photos[PAIR].id).fault is Fault.RECIPE

    # Neither a plain try nor one without a LUT for the preset can help.
    for chosen in (False, True):
        done = retry(settings, catalogue, ROLL, actor="someone", with_new_recipe=chosen)
        assert (done.again, [photo.id for photo in done.left]) == ([], [photos[PAIR].id])

    leave_lut(settings, "Warm", Lut(1 - Lut.identity(3).table))
    done = retry(settings, catalogue, ROLL, actor="someone", with_new_recipe=True)
    assert [photo.id for photo in done.again] == [photos[PAIR].id]
    event = [e for e in catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-1]
    assert (event.actor, event.detail["recipe"]) == ("someone", ["older", RECIPE.identity])
    before, after = event.detail["lut"]
    assert before != after == done.again[0].lut_sha256
    make_all(settings)
    assert catalogue.finished_photo(photos[PAIR].id).state is PhotoState.MADE


def test_the_first_recipe_again_makes_a_plain_try_enough(
    settings: Settings, catalogue: Catalogue
) -> None:
    """The release was put back. What was frozen is right for it."""
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    failed(catalogue, photos[PAIR], Fault.RECIPE)
    assert len(retry(settings, catalogue, ROLL, actor="someone").again) == 1


def test_a_preset_that_was_gone_at_the_approval_can_come_back(
    settings: Settings, catalogue: Catalogue
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: Edit(preset="Warm")})
    assert photos[PAIR].fault is Fault.PRESET_GONE
    assert retry(settings, catalogue, ROLL, actor="someone").again == []
    leave_lut(settings, "Warm", Lut.identity(3))
    assert retry(settings, catalogue, ROLL, actor="someone", with_new_recipe=True).left == []
    make_all(settings)
    assert catalogue.finished_photo(photos[PAIR].id).state is PhotoState.MADE


# --- the command ---------------------------------------------------------------------------------


def test_the_command_says_what_waits_and_what_failed(
    settings: Settings, catalogue: Catalogue, capsys: pytest.CaptureFixture[str]
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER, JPG_ONLY: CROPPED})
    failed(catalogue, photos[RAW_ONLY], Fault.NO_ROOM, "The disk is full.")
    assert finish(settings) == 0
    told = capsys.readouterr().out.splitlines()
    assert told[0] == f"Roll {ROLL}: 0 in Immich, 0 being made, 2 waiting, 1 failed."
    begins = (
        "  edited-DSCF0075.jpg: failed (no_room). The disk is full. Tried again by itself after "
    )
    assert told[1].startswith(begins)
    assert told[1].endswith((" CET.", " CEST."))
    # The crop of the JPG would come out the same from every version.
    assert told[2].startswith("Still to be made with this version's recipe: 2.")

    assert finish(quiet_now(settings), ROLL) == 0
    told = capsys.readouterr().out.splitlines()
    assert told[-1].startswith("Nothing is made or sent before ")


def test_the_command_says_when_nothing_waits(
    settings: Settings, catalogue: Catalogue, capsys: pytest.CaptureFixture[str]
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    catalogue.photo_made(photos[PAIR].id, "a" * 40, actor="test")
    catalogue.photo_in_immich(photos[PAIR].id, "x", actor="test")
    assert finish(settings) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Every finished photo is in Immich.",
        "No photo waits for this version's recipe: a version with another one can be installed.",
    ]
    assert finish(settings, ROLL) == 0
    assert "1 in Immich" in capsys.readouterr().out


def test_the_command_tries_again_and_wakes_the_maker(
    settings: Settings, catalogue: Catalogue, capsys: pytest.CaptureFixture[str]
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: Edit(preset="Warm")})
    failed(catalogue, photos[PAIR], Fault.ORIGINAL)
    assert finish(settings, ROLL, "--retry") == 0
    told = capsys.readouterr().out.splitlines()
    assert told[0] == "To be tried again: 1. Still failed: 1."
    assert "Not tried again by itself." in told[2]
    assert Queue(settings).is_woken()
    event = [e for e in catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-1]
    assert (event.actor, event.new) == ("finish", "waiting")
    leave_lut(settings, "Warm", Lut.identity(3))
    assert finish(settings, ROLL, "--retry", "--with-new-recipe") == 0
    assert "To be tried again: 1. Still failed: 0." in capsys.readouterr().out


def test_the_command_refuses_what_makes_no_sense(
    settings: Settings, catalogue: Catalogue, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ImageRollError, match="needs a roll"):
        finish(settings, "--retry")
    with pytest.raises(ImageRollError, match="goes with --retry"):
        finish(settings, ROLL, "--with-new-recipe")
    with pytest.raises(ImageRollError, match=ROLL):
        finish(settings, ROLL)
    build(settings, catalogue)
    assert finish(settings, ROLL, "--retry") == 0
    assert "has no finished photos" in capsys.readouterr().out


# --- the API -------------------------------------------------------------------------------------


def test_the_api_says_how_the_photos_stand(
    settings: Settings, catalogue: Catalogue, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits = {PAIR: BRIGHTER, RAW_ONLY: Edit(preset="Warm"), JPG_ONLY: CROPPED}
    _, photos = closed(settings, catalogue, edits)
    catalogue.photo_made(photos[JPG_ONLY].id, "a" * 40, actor="test")
    seen: list[Any] = []

    def looks(*args: Any) -> None:
        seen.append(head(client)["finished_photos"])
        raise MemoryError

    monkeypatch.setattr(make_module, "_made", looks)
    make_all(settings)

    gone, state = photos[RAW_ONLY], seen[0]
    assert {name: state[name] for name in state if name != "failures"} == {
        **{"in_immich": 0, "making": 1, "waiting": 1, "failed": 1},
        "waits_until": None,
        "not_started": None,
    }
    assert state["failures"] == [
        {
            "id": gone.id,
            "shot_key": RAW_ONLY,
            "name": "DSCF0075",
            "kind": "preset_gone",
            "reason": gone.why,
            "next_try_at": None,
            "can_retry": False,
        }
    ]
    after = head(client)["finished_photos"]
    assert (after["making"], after["failed"]) == (0, 2)
    memory = after["failures"][0]
    assert (memory["kind"], memory["can_retry"]) == ("memory", True)
    assert datetime.fromisoformat(memory["next_try_at"]) > datetime.now(UTC)


def test_the_api_says_until_when_they_wait(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    closed(settings, catalogue, {PAIR: BRIGHTER})
    quiet = quiet_now(settings)
    with logged_in(create_app(with_login(quiet), static_dir=None)) as other:
        until = head(other)["finished_photos"]["waits_until"]
    assert datetime.fromisoformat(until) == quiet.quiet_hours.until()


def test_the_api_says_until_when_a_failed_photo_is_not_tried_again(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    """One that is tried again by itself waits for the end of the quiet hours too. One that is not
    waits for a person, at any hour."""
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED})
    quiet = quiet_now(settings)

    def at_night() -> Any:
        with logged_in(create_app(with_login(quiet), static_dir=None)) as other:
            return head(other)["finished_photos"]

    for photo in photos.values():
        failed(catalogue, photo, Fault.ORIGINAL)
    stays = at_night()
    assert (stays["waiting"], stays["failed"], stays["waits_until"]) == (0, 2, None)

    failed(catalogue, photos[PAIR], Fault.NO_ROOM)
    again = at_night()
    assert (again["waiting"], again["failed"]) == (0, 2)
    assert datetime.fromisoformat(again["waits_until"]) == quiet.quiet_hours.until()
    assert head(client)["finished_photos"]["waits_until"] is None  # not at night


def test_the_command_says_until_when_a_failed_photo_is_not_tried_again(
    settings: Settings, catalogue: Catalogue, capsys: pytest.CaptureFixture[str]
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    failed(catalogue, photos[PAIR], Fault.NO_ROOM)
    assert finish(quiet_now(settings), ROLL) == 0
    told = capsys.readouterr().out.splitlines()
    assert "Tried again by itself after " in told[1]
    assert told[-1].startswith("Nothing is made or sent before ")


def test_a_photo_that_no_service_makes_says_so_after_a_while(
    settings: Settings,
    catalogue: Catalogue,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The path unit is not installed, or lacks its second line."""
    closed(settings, catalogue, {PAIR: BRIGHTER})
    clock = [time.time()]
    monkeypatch.setattr(queue_module, "time", lambda: clock[0])

    def told() -> Any:
        return head(client)["finished_photos"]["not_started"]

    assert told() is None  # the upload has not asked for them yet
    follow_up(settings, print)
    assert told() is None
    for _ in range(3):  # each run of the upload asks again, and the wait goes on
        clock[0] += 100
        follow_up(settings, print)
    said = told()
    assert "has not started" in said["message"] and "§7.10" in said["hint"]
    assert finish(settings, ROLL) == 0
    assert "has not started" in capsys.readouterr().out
    with Queue(settings).at_work():
        assert told() is None  # it waits for its turn
    make_all(settings)
    assert told() is None


def test_a_damaged_row_takes_no_page_down(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED})
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        plain.execute("UPDATE finished_photos SET frozen = '{}' WHERE shot = ?", (PAIR,))
    assert head(client)["finished_photos"]["waiting"] == 2
    make_all(settings)
    state = head(client)["finished_photos"]
    assert (state["waiting"], state["failed"]) == (1, 1)
    [failure] = state["failures"]
    assert (failure["name"], failure["can_retry"]) == ("DSCF0074", False)
    assert client.post(RETRY, json={}).json()["retried"] == 0
    assert finish(settings) == 0


#: What no release writes in most places.
ODD: list[Any] = [None, 5, -1.5, "x", "", [], {}, [1], ["a", "b"], {"a": 1}, True, 10**30]


def test_no_damage_of_a_row_takes_a_page_down(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    """Each field in turn gone, or something else than it is."""
    closed(settings, catalogue, {PAIR: BRIGHTER, JPG_ONLY: CROPPED})
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as plain:
        [text] = plain.execute("SELECT frozen FROM finished_photos WHERE id = 1").fetchone()
        good = json.loads(text)
        first, *others = good["originals"]
        variants = [{key: good[key] for key in good if key != gone} for gone in good]
        for odd in ODD:
            variants += [{**good, key: odd} for key in good]
            variants += [{**good, "lies": {**good["lies"], key: odd}} for key in good["lies"]]
            variants += [
                {**good, "originals": [{**first, key: odd}, *others]} for key in [*first, "more"]
            ]
        for variant in variants:
            plain.execute(
                "UPDATE finished_photos SET frozen = ? WHERE id = 1", (json.dumps(variant),)
            )
            for path in ("/api/rolls", f"/api/rolls/{ROLL}"):
                assert client.get(path).status_code == 200, variant
            assert not catalogue.finished_photo(2).damaged


def test_a_disk_that_fails_leaves_the_rolls_page_up_and_the_roll_under_review(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    built = build(settings, catalogue)
    leave_lut(settings, "Warm", Lut.identity(3))
    edit(catalogue, built.roll, {PAIR: Edit(preset="Warm")})
    keep(catalogue, built.roll)
    folder = luts_folder(settings)
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        [problem] = head(client)["cannot_be_finished"]
        answer = client.post(f"/api/rolls/{ROLL}/approve", json={})
    finally:
        folder.chmod(mode)
    assert (problem["kind"], "can't be approved now" in problem["reason"]) == ("disk", True)
    error = error_of(answer, 503, "luts_not_read")
    assert str(settings.photos_root) not in error["message"]
    assert head(client)["state"] == "ingested"
    assert client.post(f"/api/rolls/{ROLL}/approve", json={}).status_code == 200


def test_a_roll_without_edits_has_none(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    closed(settings, catalogue, {})
    roll = head(client)
    assert (roll["finished_photos"], roll["cannot_be_finished"]) == (None, None)
    assert client.post(RETRY, json={}).json() == {
        "roll": ROLL,
        "retried": 0,
        "finished_photos": None,
    }


def test_the_api_says_before_the_approval_what_cannot_be_finished(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    built = build(settings, catalogue)
    edit(catalogue, built.roll, {PAIR: Edit(preset="Warm"), RAW_ONLY: BRIGHTER})
    keep(catalogue, built.roll)
    roll = head(client)
    [problem] = roll["cannot_be_finished"]
    assert (problem["name"], problem["kind"]) == ("DSCF0074", "preset_gone")
    assert "'Warm'" in problem["reason"]
    assert roll["finished_photos"] is None
    leave_lut(settings, "Warm", Lut.identity(3))
    assert head(client)["cannot_be_finished"] == []


def test_try_again_in_the_app_puts_them_back_and_starts_nothing_itself(
    settings: Settings, catalogue: Catalogue, client: TestClient, stub: StubEngine
) -> None:
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER, RAW_ONLY: BRIGHTER})
    failed(catalogue, photos[PAIR], Fault.ORIGINAL)

    first = client.post(RETRY, json={}).json()

    assert (first["roll"], first["retried"]) == (ROLL, 1)
    assert first["finished_photos"] == head(client)["finished_photos"]
    assert first["finished_photos"]["waiting"] == 2
    event = [e for e in catalogue.events() if e.action == FINISHED_PHOTO_CHANGED][-1]
    assert (event.actor, event.detail["retry"]) == ("web", True)
    # The queue's service is woken, and darktable is its work.
    assert Queue(settings).is_woken() and stub.calls == []
    assert Queue(settings).working_on() is None
    count = len(catalogue.events())
    assert client.post(RETRY, json={}).json()["retried"] == 0
    assert len(catalogue.events()) == count
    make_all(settings)
    assert photo_file(settings, photos[PAIR].id).exists()
    assert on(photos[PAIR]) == f"finished.{photos[PAIR].id}"


def test_try_again_works_for_a_roll_that_was_retired(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    built, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    failed(catalogue, photos[PAIR], Fault.ORIGINAL)
    catalogue.retire_roll(built.roll.id, actor="test")
    assert client.post(RETRY, json={}).json()["retried"] == 1


def test_try_again_that_cannot_wake_the_service_still_counts(
    settings: Settings, catalogue: Catalogue, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """The upload's timer wakes it within the quarter of an hour."""
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    failed(catalogue, photos[PAIR], Fault.ORIGINAL)
    (Queue(settings).folder / "finished.wake").mkdir(parents=True)
    assert client.post(RETRY, json={}).json()["retried"] == 1
    assert "could not write to its queue" in caplog.text


def test_try_again_has_the_apps_protection(
    settings: Settings, catalogue: Catalogue, client: TestClient
) -> None:
    error_of(client.post(RETRY, json={}), 404, "unknown_roll")
    _, photos = closed(settings, catalogue, {PAIR: BRIGHTER})
    failed(catalogue, photos[PAIR], Fault.ORIGINAL)
    error_of(client.post(RETRY, json={"all": True}), 422, "invalid_request")
    evil = {"Origin": "https://evil.example"}
    assert client.post(RETRY, json={}, headers=evil).status_code == 403
    client.cookies.clear()
    assert client.post(RETRY, json={}).status_code == 401
    assert catalogue.finished_photo(photos[PAIR].id).state is PhotoState.FAILED
