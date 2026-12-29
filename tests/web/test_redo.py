"""Redo: ``POST /api/rolls/{name}/redo`` (ADR-0055, ``docs/api.md`` §4.7 and §5)."""

from __future__ import annotations

import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision, RollState, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web import review
from tests.web.support import Json, decisions, error_of, events, roll_of, shots_of, stills
from tests.web.test_edits import SHAPE, TONES, edit_in, marked, saved, shot_with


@pytest.fixture
def both(dataset: Settings) -> int:
    """A shot with a RAW and a JPG."""
    return shot_with(dataset, ShotShape.RAW_RENDERED, "jpeg", "dng")


def step(client: TestClient, dataset: Settings, verb: str) -> Any:
    return client.post(f"/api/rolls/{roll_of(dataset).name}/{verb}", json={})


def undo(client: TestClient, dataset: Settings) -> Json:
    response = step(client, dataset, "undo")
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def redo(client: TestClient, dataset: Settings) -> Json:
    response = step(client, dataset, "redo")
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def decide(client: TestClient, shot: int, decision: str, **stars: int | None) -> Json:
    response = client.put(f"/api/shots/{shot}/decision", json={"decision": decision, **stars})
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def left(body: Json) -> tuple[int, int]:
    return body["undoable"], body["redoable"]


def test_a_redo_brings_back_the_keep_with_its_stars(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)
    first = decide(client, shot, "keep", rating=3)
    undone = undo(client, dataset)
    assert left(undone) == (0, 1)

    body = redo(client, dataset)

    assert body["restored"] == [
        {
            "shot_id": shot,
            "from": "undecided",
            "to": "keep",
            "from_rating": None,
            "to_rating": 3,
            "from_viewed": False,
            "to_viewed": True,
        }
    ]
    assert body["edit"] is None
    assert body["counts"]["kept"] == 1
    assert left(body) == (1, 0)
    assert body["action"] not in (first["action"], None)
    *_, again = events(dataset, review.DECISION_ACTION)
    assert (again.detail["id"], again.detail["redoes"]) == (body["action"], first["action"])
    assert again.actor == "web"


def test_steps_go_back_and_forth_in_order(client: TestClient, dataset: Settings) -> None:
    first, second, third = stills(dataset, 3)
    for shot in (first, second, third):
        decide(client, shot, "keep")

    assert [undo(client, dataset)["restored"][0]["shot_id"] for _ in range(3)] == [
        third,
        second,
        first,
    ]
    assert [redo(client, dataset)["restored"][0]["shot_id"] for _ in range(2)] == [first, second]
    # An undo of what a redo brought back, and once more.
    assert undo(client, dataset)["restored"][0]["shot_id"] == second
    assert left(redo(client, dataset)) == (2, 1)
    assert left(redo(client, dataset)) == (3, 0)
    assert decisions(dataset)[third] is Decision.KEEP
    error = error_of(step(client, dataset, "redo"), 409, "nothing_to_redo")
    assert roll_of(dataset).name in error["message"]


def test_a_new_action_ends_what_a_redo_can_bring_back(
    client: TestClient, dataset: Settings, both: int
) -> None:
    first, second = stills(dataset, 2)
    decide(client, first, "keep")
    undo(client, dataset)
    # One that changes nothing is none.
    assert left(decide(client, second, "undecided")) == (0, 1)

    assert left(decide(client, second, "keep")) == (1, 0)
    before = events(dataset)
    error_of(step(client, dataset, "redo"), 409, "nothing_to_redo")
    assert events(dataset) == before

    undo(client, dataset)
    assert left(saved(client, both, TONES)) == (1, 0)


def test_a_batch_comes_back_as_one(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    first, second, third = stills(dataset, 3)
    decide(client, first, "keep")
    batch = {"decision": "keep", "shot_ids": [first, second, third]}
    client.put(f"/api/rolls/{roll.name}/decisions", json=batch)
    undo(client, dataset)

    body = redo(client, dataset)

    assert [change["shot_id"] for change in body["restored"]] == [second, third]
    assert left(body) == (2, 0)
    assert left(undo(client, dataset)) == (1, 1)
    assert decisions(dataset)[first] is Decision.KEEP


def test_edits_and_decisions_come_back_in_one_series(
    client: TestClient, dataset: Settings, both: int
) -> None:
    states = [edit_in(client, both)]
    for document in (TONES, SHAPE, None):
        states.append(saved(client, both, document)["edit"])
    decide(client, both, "keep")
    for _ in range(4):
        undo(client, dataset)
    assert edit_in(client, both) == states[0]

    for index in (1, 2, 3):
        body = redo(client, dataset)
        assert body["restored"] == []
        assert (body["edit"]["shot_id"], body["edit"]["edited"]) == (both, index < 3)
        assert left(body) == (index, 4 - index)
        assert edit_in(client, both) == states[index]
        assert marked(client, dataset) == ({both} if index < 3 else set())
    assert redo(client, dataset)["restored"][0]["to"] == "keep"


def test_a_turn_comes_back(client: TestClient, dataset: Settings, both: int) -> None:
    assert client.post(f"/api/shots/{both}/edit/turn", json={}).is_success
    undo(client, dataset)
    assert edit_in(client, both)["document"]["turn"] == 0
    redo(client, dataset)
    assert edit_in(client, both)["document"]["turn"] == 1


@pytest.mark.parametrize("damaged", ["now", "logged"])
def test_a_redo_passes_over_an_edit_it_cannot_read(
    client: TestClient, dataset: Settings, both: int, damaged: str
) -> None:
    """The next redo reaches the action after it, and an undo the one before."""
    (shot,) = [each for each in stills(dataset, 3) if each != both][:1]
    decide(client, shot, "keep")
    saved(client, both, SHAPE)
    if damaged == "now":
        saved(client, both, TONES)
        decide(client, shot, "undecided")
        undo(client, dataset)
        undo(client, dataset)
        with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as plain:
            plain.execute("""UPDATE edits SET document = '{"blur": 1}'""")
    else:
        detail = {"id": "bad", "shot_id": both, "old": SHAPE, "new": {"blur": 1}}
        with Catalogue.open(dataset.catalogue_db) as catalogue:
            catalogue.record_event(
                review.EDIT_ACTION, actor="web", roll_id=roll_of(dataset).id, detail=detail
            )
        decide(client, shot, "undecided")
        undo(client, dataset)
        undo(client, dataset)

    error = error_of(step(client, dataset, "redo"), 409, "edit_unreadable")

    assert "redo" in error["message"]
    assert "left as it is" in error["message"]
    body = redo(client, dataset)
    assert [change["to"] for change in body["restored"]] == ["undecided"]
    assert left(body) == (3, 0)


def test_an_older_release_reads_a_redo_as_an_action(client: TestClient, dataset: Settings) -> None:
    """It took every action that no undo names for one to undo, and knew no ``redoes``. The server
    can go back to such a release, so the log has to say the same to it."""
    first, second = stills(dataset, 2)
    decide(client, first, "keep")
    decide(client, second, "keep")
    undo(client, dataset)
    redo(client, dataset)
    undo(client, dataset)
    body = redo(client, dataset)

    undone = {event.detail["undoes"] for event in events(dataset, review.DECISION_UNDONE)}
    actions = events(dataset, review.DECISION_ACTION)
    pending = [event for event in actions if event.detail["id"] not in undone]
    assert len(pending) == body["undoable"] == 2
    assert pending[-1].detail["changes"][0]["shot_id"] == second
    assert pending[-1].detail["decision"] == "keep"


def test_a_roll_past_review_has_nothing_to_redo(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    decide(client, shot, "keep")
    undo(client, dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")

    error = error_of(step(client, dataset, "redo"), 409, "roll_not_reviewable")

    assert "redo" in error["message"]
    detail = client.get(f"/api/rolls/{roll.name}").json()["roll"]
    assert left(detail) == (0, 0)
    assert decisions(dataset)[shot] is Decision.UNDECIDED


def test_two_redos_at_once_never_bring_back_the_same_action(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    shots = stills(dataset, 6)
    for shot in shots:
        decide(client, shot, "keep")
    for _ in shots:
        undo(client, dataset)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [
            pool.submit(client.post, f"/api/rolls/{roll.name}/redo", json={}) for _ in range(8)
        ]
        responses = [future.result(timeout=60) for future in futures]

    assert Counter(response.status_code for response in responses) == {200: 6, 409: 2}
    kept = [each.id for each in shots_of(dataset) if each.decision is Decision.KEEP]
    assert sorted(kept) == sorted(shots)
