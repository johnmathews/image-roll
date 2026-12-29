"""Whether a shot was viewed, through the review API (ADR-0056, ``docs/api.md`` §4.3, §4.7 and
§4.27)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision, RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web import review
from image_roll.web.app import MAX_BATCH
from tests.support.decisions import store_old_reject
from tests.web.support import (
    Json,
    add_plain_roll,
    all_shots,
    error_of,
    events,
    keep_shots,
    roll_of,
    shots_of,
    stills,
)

SHOTS_VIEWED = "shots_viewed"


def post(client: TestClient, dataset: Settings, body: Any) -> httpx.Response:
    response: httpx.Response = client.post(f"/api/rolls/{roll_of(dataset).name}/viewed", json=body)
    return response


def mark(client: TestClient, dataset: Settings, *shot_ids: int, viewed: bool = True) -> Json:
    response = post(client, dataset, {"shot_ids": list(shot_ids), "viewed": viewed})
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def step(client: TestClient, dataset: Settings, verb: str) -> Json:
    response = client.post(f"/api/rolls/{roll_of(dataset).name}/{verb}", json={})
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def decide(client: TestClient, shot: int, decision: str, **stars: int | None) -> Json:
    response = client.put(f"/api/shots/{shot}/decision", json={"decision": decision, **stars})
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def sheet(client: TestClient, dataset: Settings) -> Json:
    body: Json = client.get(f"/api/rolls/{roll_of(dataset).name}").json()
    return body


def viewed(dataset: Settings, *shot_ids: int) -> list[bool]:
    by_id = {shot.id: shot.viewed for shot in shots_of(dataset)}
    return [by_id[shot_id] for shot_id in shot_ids]


def never_viewed(dataset: Settings) -> int:
    return sum(s.decision is not Decision.KEEP and not s.viewed for s in shots_of(dataset))


def moves(body: Json) -> dict[int, tuple[bool, bool]]:
    """What a decision, an undo or a redo did to each shot's mark."""
    listed = body["changed"] if "changed" in body else body["restored"]
    return {each["shot_id"]: (each["from_viewed"], each["to_viewed"]) for each in listed}


# --- what the answers carry ----------------------------------------------------------------


def test_every_answer_with_a_shot_or_counts_has_the_mark(
    client: TestClient, dataset: Settings
) -> None:
    """Contract §3 item 2."""
    roll = roll_of(dataset)
    first, second, third = stills(dataset, 3)
    before = never_viewed(dataset)
    decide(client, first, "keep")
    answer = mark(client, dataset, second)
    assert answer == {"counts": sheet(client, dataset)["roll"]["counts"], "kept": []}
    assert answer["counts"]["not_viewed"] == before - 2 == never_viewed(dataset)

    detail = sheet(client, dataset)
    by_id = {shot["id"]: shot["viewed"] for shot in all_shots(detail)}
    assert by_id == {shot.id: shot.viewed for shot in shots_of(dataset)}
    assert (by_id[first], by_id[second], by_id[third]) == (True, True, False)
    assert client.get("/api/rolls").json()["rolls"][0]["counts"] == answer["counts"]
    assert client.get(f"/api/shots/{second}").json()["shot"]["viewed"] is True
    found = client.get("/api/search/shots", params={"q": "demo", "roll": roll.name}).json()
    assert found["shots"]
    assert all(shot["viewed"] is by_id[shot["id"]] for shot in found["shots"])
    tuned = client.post("/api/tuning/preview", json={"tuning": {}, "roll": roll.name}).json()
    assert tuned["roll"]["counts"] == answer["counts"]


@pytest.mark.parametrize("sent", [True, False])
def test_the_answer_names_the_shots_that_are_kept(
    client: TestClient, dataset: Settings, sent: bool
) -> None:
    """Another window can have kept a shot that this page still shows as not kept. Kept shots that
    the request doesn't name are left out."""
    first, second, third = stills(dataset, 3)
    decide(client, first, "keep")
    decide(client, third, "keep")
    assert mark(client, dataset, second, first, viewed=sent)["kept"] == [first]
    assert viewed(dataset, first, second) == [True, sent]


@pytest.mark.parametrize("state", [RollState.APPROVED, RollState.UPLOADED])
def test_past_review_no_shot_counts_as_not_viewed(
    client: TestClient, dataset: Settings, state: RollState
) -> None:
    (shot,) = stills(dataset, 1)
    keep_shots(client, dataset, [shot])
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        for each in (RollState.APPROVED, state):
            catalogue.set_roll_state(roll_of(dataset).id, each, actor="test")

    detail = sheet(client, dataset)

    assert detail["roll"]["counts"]["not_viewed"] == 0
    # Each shot still says what it was.
    assert {shot["viewed"] for shot in all_shots(detail)} == {True, False}


def test_an_old_reject_that_nobody_viewed_since_counts_as_not_viewed(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    before = sheet(client, dataset)["roll"]["counts"]
    store_old_reject(dataset, shot)
    assert sheet(client, dataset)["roll"]["counts"] == before


# --- POST …/viewed -------------------------------------------------------------------------


def test_marks_are_saved_in_one_event_with_the_ids_that_changed(
    client: TestClient, dataset: Settings
) -> None:
    """Contract §3 item 3."""
    first, second, third = stills(dataset, 3)
    mark(client, dataset, second)

    mark(client, dataset, first, second, third, first)

    assert viewed(dataset, first, second, third) == [True, True, True]
    *_, event = events(dataset, SHOTS_VIEWED)
    assert event.actor == "web"
    assert event.detail == {"viewed": True, "shot_ids": [first, third]}
    assert {shot.decision for shot in shots_of(dataset)} == {Decision.UNDECIDED}

    mark(client, dataset, first, viewed=False)
    assert viewed(dataset, first, second) == [False, True]


def test_what_is_so_already_and_false_for_a_kept_shot_change_nothing(
    client: TestClient, dataset: Settings
) -> None:
    kept, passed, fresh = stills(dataset, 3)
    decide(client, kept, "keep")
    mark(client, dataset, passed)
    before = events(dataset)

    mark(client, dataset, passed, kept)
    mark(client, dataset, fresh, kept, viewed=False)
    assert events(dataset) == before
    assert viewed(dataset, kept, passed, fresh) == [True, True, False]

    # The other shots of such a request still change.
    mark(client, dataset, kept, passed, viewed=False)
    assert viewed(dataset, kept, passed) == [True, False]
    assert events(dataset, SHOTS_VIEWED)[-1].detail["shot_ids"] == [passed]


def test_a_mark_is_no_action_and_a_redo_stays_possible(
    client: TestClient, dataset: Settings
) -> None:
    kept, passed = stills(dataset, 2)
    decide(client, kept, "keep")
    step(client, dataset, "undo")

    mark(client, dataset, passed)

    roll = sheet(client, dataset)["roll"]
    assert (roll["undoable"], roll["redoable"]) == (0, 1)
    assert step(client, dataset, "redo")["restored"][0]["shot_id"] == kept
    # An undo passes over the mark.
    assert step(client, dataset, "undo")["restored"][0]["shot_id"] == kept
    assert viewed(dataset, kept, passed) == [False, True]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"shot_ids": [1]},
        {"viewed": True},
        {"shot_ids": [], "viewed": True},
        {"shot_ids": list(range(1, MAX_BATCH + 2)), "viewed": True},
        {"shot_ids": [0], "viewed": True},
        {"shot_ids": [2**63], "viewed": True},
        {"shot_ids": ["1"], "viewed": True},
        {"shot_ids": [1.0], "viewed": True},
        {"shot_ids": [True], "viewed": True},
        {"shot_ids": 1, "viewed": True},
        {"shot_ids": [1], "viewed": 1},
        {"shot_ids": [1], "viewed": "true"},
        {"shot_ids": [1], "viewed": None},
        {"shot_ids": [1], "viewed": True, "decision": "keep"},
        [1],
    ],
)
def test_a_wrong_body_is_a_422_and_marks_nothing(
    client: TestClient, dataset: Settings, body: Any
) -> None:
    before = events(dataset)
    error_of(post(client, dataset, body), 422, "invalid_request")
    assert events(dataset) == before


def test_the_most_ids_one_request_may_name_are_taken(client: TestClient, dataset: Settings) -> None:
    shots = [shot.id for shot in shots_of(dataset)]
    ids = [shots[index % len(shots)] for index in range(MAX_BATCH)]
    assert mark(client, dataset, *ids)["counts"]["not_viewed"] == 0


def test_a_shot_or_roll_that_does_not_fit_is_refused_and_marks_nothing(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    plain = add_plain_roll(dataset)
    stranger = shots_of(dataset, plain)[0].id
    before = events(dataset)

    other = post(client, dataset, {"shot_ids": [shot, stranger], "viewed": True})
    unknown = post(client, dataset, {"shot_ids": [shot, 99999], "viewed": True})
    no_roll = client.post("/api/rolls/none/viewed", json={"shot_ids": [shot], "viewed": True})

    message = error_of(other, 422, "invalid_request")["message"]
    assert plain.name in message and str(stranger) in message
    error_of(unknown, 404, "unknown_shot")
    error_of(no_roll, 404, "unknown_roll")
    assert events(dataset) == before
    assert viewed(dataset, shot) == [False]


def test_a_roll_past_review_is_refused_as_a_decision_is(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll_of(dataset).id, RollState.APPROVED, actor="test")
    before = events(dataset)

    for wanted in (True, False):
        response = post(client, dataset, {"shot_ids": [shot], "viewed": wanted})
        error_of(response, 409, "roll_not_reviewable")

    assert events(dataset) == before


# --- undo and redo -------------------------------------------------------------------------


@pytest.mark.parametrize("was", [False, True])
def test_undo_of_each_action_gives_back_what_the_shot_had(
    client: TestClient, dataset: Settings, was: bool
) -> None:
    """Contract §3 item 4, for a keep, stars and a clear."""
    (shot,) = stills(dataset, 1)
    if was:
        mark(client, dataset, shot)

    assert moves(decide(client, shot, "keep")) == {shot: (was, True)}
    assert moves(decide(client, shot, "keep", rating=3)) == {shot: (True, True)}
    assert moves(decide(client, shot, "undecided")) == {shot: (True, True)}
    *_, event = events(dataset, review.DECISION_ACTION)
    assert event.detail["changes"][0]["old_viewed"] is True

    assert moves(step(client, dataset, "undo")) == {shot: (True, True)}
    assert moves(step(client, dataset, "undo")) == {shot: (True, True)}
    last = step(client, dataset, "undo")
    assert moves(last) == {shot: (True, was)}
    assert viewed(dataset, shot) == [was]
    assert last["counts"]["not_viewed"] == never_viewed(dataset)

    assert moves(step(client, dataset, "redo")) == {shot: (was, True)}
    assert viewed(dataset, shot) == [True]
    assert moves(step(client, dataset, "undo")) == {shot: (True, was)}


def test_a_batch_gives_each_shot_its_own_back(client: TestClient, dataset: Settings) -> None:
    first, second, third = stills(dataset, 3)
    mark(client, dataset, second)
    keep_shots(client, dataset, [first, second, third])
    assert viewed(dataset, first, second, third) == [True, True, True]

    step(client, dataset, "undo")
    assert viewed(dataset, first, second, third) == [False, True, False]
    step(client, dataset, "redo")
    assert viewed(dataset, first, second, third) == [True, True, True]
    step(client, dataset, "undo")
    assert viewed(dataset, first, second, third) == [False, True, False]


def test_a_mark_after_an_undo_outlives_the_redo_and_its_undo(
    client: TestClient, dataset: Settings
) -> None:
    """The reviewer undid the keeps, then moved on from one. The redo records that mark."""
    first, second = stills(dataset, 2)
    keep_shots(client, dataset, [first, second])
    step(client, dataset, "undo")
    mark(client, dataset, first)

    step(client, dataset, "redo")
    step(client, dataset, "undo")

    assert viewed(dataset, first, second) == [True, False]


def test_an_undo_gives_back_the_earlier_mark_whatever_was_sent_since(
    client: TestClient, dataset: Settings
) -> None:
    """Contract §2 item 5: no cross on a photo that had none, and none lost where one was."""
    fresh, passed = stills(dataset, 2)
    mark(client, dataset, passed)
    keep_shots(client, dataset, [fresh, passed])
    for shot in (fresh, passed):
        decide(client, shot, "undecided")
    # X and its undo on the client, then moving on once more.
    mark(client, dataset, fresh, passed, viewed=False)
    mark(client, dataset, fresh)

    for _ in range(3):
        step(client, dataset, "undo")

    assert viewed(dataset, fresh, passed) == [False, True]


def test_an_undo_that_only_moves_the_mark_says_so(client: TestClient, dataset: Settings) -> None:
    """The keep was cleared without an action, by another program say."""
    (shot,) = stills(dataset, 1)
    decide(client, shot, "keep")
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_decision(shot, Decision.UNDECIDED, actor="test")

    body = step(client, dataset, "undo")

    assert body["restored"] == [
        {
            "shot_id": shot,
            "from": "undecided",
            "to": "undecided",
            "from_rating": None,
            "to_rating": None,
            "from_viewed": True,
            "to_viewed": False,
        }
    ]
    assert viewed(dataset, shot) == [False]


@pytest.mark.parametrize("was", [False, True])
def test_undo_of_an_action_from_before_0016_leaves_the_mark_alone(
    client: TestClient, dataset: Settings, was: bool
) -> None:
    kept, cleared = stills(dataset, 2)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        roll = roll_of(dataset)
        for number, (shot, old, new) in enumerate(
            [(cleared, "keep", "undecided"), (kept, "undecided", "keep")]
        ):
            change = {"shot_id": shot, "old": old, "new": new, "old_rating": None}
            catalogue.record_event(
                review.DECISION_ACTION,
                actor="web",
                roll_id=roll.id,
                detail={"id": f"old{number}", "decision": new, "changes": [change]},
            )
    if was:
        mark(client, dataset, kept)

    step(client, dataset, "undo")
    assert viewed(dataset, kept) == [was]
    # A shot that is kept again is viewed.
    step(client, dataset, "undo")
    assert viewed(dataset, cleared) == [True]

    # A redo is a decision made now: it marks, and its undo knows what was.
    step(client, dataset, "redo")
    step(client, dataset, "redo")
    assert viewed(dataset, kept) == [True]
    step(client, dataset, "undo")
    assert viewed(dataset, kept) == [was]


def test_a_redo_marks_the_shot_again_where_nothing_else_changes(
    client: TestClient, dataset: Settings
) -> None:
    """Clearing the reject of an old release reads as undecided to undecided (ADR-0013)."""
    (shot,) = stills(dataset, 1)
    store_old_reject(dataset, shot)
    assert moves(decide(client, shot, "undecided")) == {shot: (False, True)}
    assert moves(step(client, dataset, "undo")) == {shot: (True, False)}

    assert moves(step(client, dataset, "redo")) == {shot: (False, True)}
    assert viewed(dataset, shot) == [True]


def test_an_edit_and_its_undo_mark_nothing(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)
    before = viewed(dataset, *(each.id for each in shots_of(dataset)))
    assert client.post(f"/api/shots/{shot}/edit/turn", json={}).is_success
    step(client, dataset, "undo")
    step(client, dataset, "redo")
    assert viewed(dataset, *(each.id for each in shots_of(dataset))) == before


# --- the approval --------------------------------------------------------------------------


def test_an_approval_is_the_same_with_and_without_marks(
    client: TestClient, dataset: Settings
) -> None:
    """With no keep it still asks, and every shot counts as not kept, viewed or not."""
    roll = roll_of(dataset)
    mark(client, dataset, *(shot.id for shot in shots_of(dataset)))

    asked = client.post(f"/api/rolls/{roll.name}/approve", json={})
    error_of(asked, 409, "no_shot_kept")
    confirmed = client.post(f"/api/rolls/{roll.name}/approve", json={"keep_nothing": True})

    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["counts"]["shots_not_kept"] == len(shots_of(dataset))
    assert confirmed.json()["roll"]["counts"]["not_viewed"] == 0
