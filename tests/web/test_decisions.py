"""Decisions and undo: ``PUT …/decision``, ``PUT …/decisions`` and ``POST …/undo``."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision, RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.build import DEMO_KEEPERS, DEMO_SOURCE
from image_roll.web.app import create_app
from image_roll.web.review import DECISION_ACTION, DECISION_UNDONE
from tests.support.decisions import store_old_reject, stored_decisions
from tests.web.support import (
    add_plain_roll,
    decisions,
    error_of,
    events,
    logged_in,
    roll_of,
    shots_of,
    stills,
)

DECISION_CHANGED = "decision_changed"
#: The shots the demo roll starts with kept (ADR-0022). The stills these tests use are not.
KEPT_AT_START = len(DEMO_KEEPERS)


def changes(settings: Settings) -> list[tuple[int | None, str | None, str | None, str]]:
    """Every decision change since the demo was built: shot, old, new and actor, oldest first."""
    return [
        (event.shot_id, event.old, event.new, event.actor)
        for event in events(settings, DECISION_CHANGED)
        if event.actor != DEMO_SOURCE
    ]


def change(shot: int, old: str, new: str) -> dict[str, Any]:
    """A change of decision as the API reports it, for a shot with no stars before or after."""
    return {"shot_id": shot, "from": old, "to": new, "from_rating": None, "to_rating": None}


def logged(shot: int, old: str, new: str) -> dict[str, Any]:
    """A change of decision as an action's event holds it, for a shot with no stars."""
    return {"shot_id": shot, "old": old, "new": new, "old_rating": None, "new_rating": None}


def approve_directly(settings: Settings) -> None:
    """Put the roll past review without going through promote."""
    roll = roll_of(settings)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")


# --- one shot ------------------------------------------------------------------------------


def test_a_decision_is_set_logged_and_reported(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)

    response = client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})

    assert response.status_code == 200
    body = response.json()
    total = len(shots_of(dataset))
    assert body == {
        "roll": roll.name,
        "action": body["action"],
        "decision": "keep",
        "changed": [change(shot, "undecided", "keep")],
        "unchanged": [],
        "counts": {
            "shots": total,
            "kept": 1 + KEPT_AT_START,
            "not_kept": total - 1 - KEPT_AT_START,
            "deleted": 0,
            "videos": body["counts"]["videos"],
        },
        "undoable": 1,
    }
    assert isinstance(body["action"], str) and body["action"]
    assert decisions(dataset)[shot] is Decision.KEEP
    assert changes(dataset) == [(shot, "undecided", "keep", "web")]
    (action,) = events(dataset, DECISION_ACTION)
    assert action.actor == "web"
    assert action.detail == {
        "id": body["action"],
        "decision": "keep",
        "changes": [logged(shot, "undecided", "keep")],
    }
    assert client.get(f"/api/rolls/{roll.name}").json()["roll"]["undoable"] == 1


def test_the_same_decision_again_changes_nothing_and_leaves_nothing_to_undo(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})
    before = events(dataset)

    body = client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"}).json()

    assert body["action"] is None
    assert body["changed"] == []
    assert body["unchanged"] == [shot]
    assert body["undoable"] == 1
    assert events(dataset) == before


def test_undo_restores_the_decision_and_the_log_shows_the_action_and_its_reversal(
    client: TestClient, dataset: Settings
) -> None:
    """Acceptance criterion 2."""
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})
    cleared = client.put(f"/api/shots/{shot}/decision", json={"decision": "undecided"}).json()
    total = len(shots_of(dataset))
    # Clearing a keep is a decision like any other: the row, the event, the counts, the undo.
    assert cleared["changed"] == [change(shot, "keep", "undecided")]
    assert (cleared["counts"]["kept"], cleared["counts"]["not_kept"]) == (
        KEPT_AT_START,
        total - KEPT_AT_START,
    )
    assert cleared["undoable"] == 2
    assert decisions(dataset)[shot] is Decision.UNDECIDED

    response = client.post(f"/api/rolls/{roll.name}/undo", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["roll"] == roll.name
    assert body["action"] == cleared["action"]
    assert body["restored"] == [change(shot, "undecided", "keep")]
    assert (body["counts"]["kept"], body["counts"]["not_kept"]) == (
        1 + KEPT_AT_START,
        total - 1 - KEPT_AT_START,
    )
    assert body["undoable"] == 1
    assert decisions(dataset)[shot] is Decision.KEEP
    assert changes(dataset) == [
        (shot, "undecided", "keep", "web"),
        (shot, "keep", "undecided", "web"),
        (shot, "undecided", "keep", "web"),
    ]
    (undone,) = events(dataset, DECISION_UNDONE)
    assert undone.actor == "web"
    assert undone.detail == {
        "undoes": cleared["action"],
        "changes": [logged(shot, "undecided", "keep")],
    }
    # Oldest first: the two actions, then the reversal of the second.
    assert [event.action for event in events(dataset, DECISION_ACTION, DECISION_UNDONE)] == [
        DECISION_ACTION,
        DECISION_ACTION,
        DECISION_UNDONE,
    ]


# --- several shots in one action -----------------------------------------------------------


def test_a_batch_is_one_action_and_one_undo_restores_all_of_it(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    first, second, third, fourth = stills(dataset, 4)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})

    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "keep", "shot_ids": [first, second, third]},
    )

    assert response.status_code == 200
    batch = response.json()
    assert batch["changed"] == [
        change(second, "undecided", "keep"),
        change(third, "undecided", "keep"),
    ]
    assert batch["unchanged"] == [first]
    assert batch["counts"]["kept"] == 3 + KEPT_AT_START
    assert batch["undoable"] == 2
    assert len(events(dataset, DECISION_ACTION)) == 2

    # A second batch clears all three keeps at once, and one undo brings all three back.
    cleared = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "undecided", "shot_ids": [first, second, third]},
    ).json()
    assert cleared["counts"]["kept"] == KEPT_AT_START
    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["action"] == cleared["action"]
    assert {change["shot_id"]: (change["from"], change["to"]) for change in undone["restored"]} == {
        first: ("undecided", "keep"),
        second: ("undecided", "keep"),
        third: ("undecided", "keep"),
    }
    assert len(undone["restored"]) == 3
    assert undone["undoable"] == 2

    # The next undo takes back the first batch: only the two shots it changed.
    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["action"] == batch["action"]
    assert len(undone["restored"]) == 2
    assert undone["undoable"] == 1
    now = decisions(dataset)
    assert (now[first], now[second], now[third], now[fourth]) == (
        Decision.KEEP,
        Decision.UNDECIDED,
        Decision.UNDECIDED,
        Decision.UNDECIDED,
    )


def test_each_undo_goes_one_action_further_back_until_nothing_is_left(
    client: TestClient, dataset: Settings
) -> None:
    start = decisions(dataset)
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    one = client.put(f"/api/shots/{first}/decision", json={"decision": "keep"}).json()
    two = client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "keep", "shot_ids": [second]}
    ).json()
    three = client.put(f"/api/shots/{first}/decision", json={"decision": "undecided"}).json()

    undone = [client.post(f"/api/rolls/{roll.name}/undo", json={}).json() for _ in range(3)]

    assert [body["action"] for body in undone] == [three["action"], two["action"], one["action"]]
    assert [body["undoable"] for body in undone] == [2, 1, 0]
    assert decisions(dataset) == start

    before = events(dataset)
    error = error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")
    assert roll.name in error["message"]
    assert events(dataset) == before


def test_an_undone_action_stays_undone_when_a_new_action_follows(
    client: TestClient, dataset: Settings
) -> None:
    start = decisions(dataset)
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    client.post(f"/api/rolls/{roll.name}/undo", json={})
    later = client.put(f"/api/shots/{second}/decision", json={"decision": "keep"}).json()

    assert later["undoable"] == 1
    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["action"] == later["action"]
    error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")
    assert decisions(dataset) == start


def test_a_batch_names_each_shot_once_and_reports_the_ones_already_there(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})

    body = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "keep", "shot_ids": [second, first, second]},
    ).json()

    assert body["changed"] == [change(second, "undecided", "keep")]
    assert body["unchanged"] == [first]


def test_undo_is_per_roll(client: TestClient, dataset: Settings) -> None:
    demo = roll_of(dataset)
    plain = add_plain_roll(dataset)
    plain_shot = shots_of(dataset, plain)[0].id
    (demo_shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{demo_shot}/decision", json={"decision": "keep"})
    client.put(f"/api/shots/{plain_shot}/decision", json={"decision": "keep"})

    undone = client.post(f"/api/rolls/{demo.name}/undo", json={}).json()

    assert undone["restored"] == [change(demo_shot, "keep", "undecided")]
    assert shots_of(dataset, plain)[0].decision is Decision.KEEP
    assert client.get(f"/api/rolls/{plain.name}").json()["roll"]["undoable"] == 1


# --- what is refused -----------------------------------------------------------------------


def test_a_shot_of_another_roll_in_a_batch_is_a_422_and_nothing_changes(
    client: TestClient, dataset: Settings
) -> None:
    start = decisions(dataset)
    roll = roll_of(dataset)
    plain = add_plain_roll(dataset)
    stranger = shots_of(dataset, plain)[0].id
    (shot,) = stills(dataset, 1)
    before = events(dataset)

    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "keep", "shot_ids": [shot, stranger]},
    )

    error = error_of(response, 422, "invalid_request")
    assert str(stranger) in error["message"]
    assert plain.name in error["message"]
    assert roll.name in error["message"]
    assert decisions(dataset) == start
    assert events(dataset) == before


def test_an_unknown_shot_in_a_batch_is_a_404_and_nothing_changes(
    client: TestClient, dataset: Settings
) -> None:
    start = decisions(dataset)
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)

    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "keep", "shot_ids": [shot, 987654]},
    )

    error = error_of(response, 404, "unknown_shot")
    assert "987654" in error["message"]
    assert decisions(dataset) == start


@pytest.mark.parametrize(
    ("body", "names"),
    [
        ({"decision": "maybe"}, ["decision", "keep", "undecided", "maybe"]),
        ({}, ["decision"]),
        ({"decision": None}, ["decision"]),
        ({"decision": "keep", "extra": 1}, ["extra"]),
        ([1, 2], ["body"]),
    ],
)
def test_a_decision_body_the_server_cannot_use_is_a_422_that_names_the_field(
    client: TestClient, dataset: Settings, body: Any, names: list[str]
) -> None:
    start = decisions(dataset)
    (shot,) = stills(dataset, 1)

    error = error_of(client.put(f"/api/shots/{shot}/decision", json=body), 422, "invalid_request")

    for name in names:
        assert name in error["message"]
    assert decisions(dataset) == start


def test_a_body_that_is_not_json_is_a_422(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)

    response = client.put(
        f"/api/shots/{shot}/decision",
        content=b"{decision: keep",
        headers={"Content-Type": "application/json"},
    )

    error_of(response, 422, "invalid_request")


@pytest.mark.parametrize(
    "shot_ids",
    [[], "all", [0], [-1], [1.5], ["1"], [2**63], list(range(1, 502))],
)
def test_a_batch_needs_one_to_five_hundred_positive_shot_ids(
    client: TestClient, dataset: Settings, shot_ids: Any
) -> None:
    roll = roll_of(dataset)

    response = client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "keep", "shot_ids": shot_ids}
    )

    error = error_of(response, 422, "invalid_request")
    assert "shot_ids" in error["message"]
    assert changes(dataset) == []


def test_a_decision_for_an_unknown_shot_or_roll_is_a_404(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)

    error_of(
        client.put("/api/shots/424242/decision", json={"decision": "keep"}), 404, "unknown_shot"
    )
    error_of(
        client.put(
            "/api/rolls/no-such-roll/decisions", json={"decision": "keep", "shot_ids": [shot]}
        ),
        404,
        "unknown_roll",
    )
    error_of(client.post("/api/rolls/no-such-roll/undo", json={}), 404, "unknown_roll")
    assert changes(dataset) == []


def test_a_decision_on_an_approved_roll_is_a_409_that_says_what_to_do(
    client: TestClient, dataset: Settings
) -> None:
    """Acceptance criterion 1: the 409 body says what happened and what to do."""
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    approve_directly(dataset)
    before = events(dataset)

    single = client.put(f"/api/shots/{second}/decision", json={"decision": "keep"})
    batch = client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "keep", "shot_ids": [second]}
    )
    undo = client.post(f"/api/rolls/{roll.name}/undo", json={})

    for response in (single, batch, undo):
        error = error_of(response, 409, "roll_not_reviewable")
        assert roll.name in error["message"]
        assert "approved" in error["message"]
        assert "Immich" in error["hint"]
    assert decisions(dataset)[first] is Decision.KEEP
    assert decisions(dataset)[second] is Decision.UNDECIDED
    assert events(dataset) == before


def test_a_batch_that_fails_part_way_changes_nothing_and_leaves_nothing_to_undo(
    dataset: Settings,
) -> None:
    """No silent loss: a batch is saved whole with its action, or not at all (issue #5)."""
    start = decisions(dataset)
    roll = roll_of(dataset)
    first, second, third = stills(dataset, 3)
    with closing(sqlite3.connect(dataset.catalogue_db, autocommit=True)) as connection:
        connection.execute(
            f"CREATE TRIGGER forced_failure BEFORE UPDATE ON shots WHEN NEW.id = {second} "
            "BEGIN SELECT RAISE(ABORT, 'forced failure'); END"
        )
    before = events(dataset)

    app = create_app(dataset, static_dir=None)
    with logged_in(app, raise_server_exceptions=False) as client:
        response = client.put(
            f"/api/rolls/{roll.name}/decisions",
            json={"decision": "keep", "shot_ids": [first, second, third]},
        )
        error_of(response, 500, "internal_error")
        assert client.get(f"/api/rolls/{roll.name}").json()["roll"]["undoable"] == 0
        error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")

    assert decisions(dataset) == start
    assert events(dataset) == before


def test_undo_restores_the_recorded_value_whatever_the_shot_holds_now(
    client: TestClient, dataset: Settings
) -> None:
    """A row changed behind the action is still set back. With two decisions, the one value a
    shot can hold beside them is the ``reject`` of an earlier release."""
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})
    store_old_reject(dataset, shot)

    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    # The stored reject reads as undecided, so the change reads from undecided to undecided.
    assert undone["restored"] == [change(shot, "undecided", "undecided")]
    assert decisions(dataset)[shot] is Decision.UNDECIDED
    assert changes(dataset)[-1] == (shot, "reject", "undecided", "web")


def test_an_undo_that_finds_every_shot_already_back_still_closes_the_action(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_decision(shot, Decision.UNDECIDED, actor="another-tool")

    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["restored"] == []
    assert undone["undoable"] == 0
    error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")


def test_undo_on_an_approved_roll_with_nothing_pending_says_the_roll_is_past_review(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    approve_directly(dataset)

    error = error_of(
        client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "roll_not_reviewable"
    )

    assert "approved" in error["message"]
    assert client.get(f"/api/rolls/{roll.name}").json()["roll"]["undoable"] == 0


# --- the decision that is gone (ADR-0013) ---------------------------------------------------


def test_reject_is_refused_for_one_shot_with_words_that_say_what_replaced_it(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    before = events(dataset)
    stored = stored_decisions(dataset, roll_of(dataset).id)

    response = client.put(f"/api/shots/{shot}/decision", json={"decision": "reject"})

    error = error_of(response, 422, "invalid_request")
    assert "body field 'decision'" in error["message"]
    assert "'reject' is no longer a decision" in error["message"]
    assert "marked keep or left undecided" in error["message"]
    assert "Send 'keep', or 'undecided' to clear a keep" in error["message"]
    assert "Nothing was changed" in error["hint"]
    assert stored_decisions(dataset, roll_of(dataset).id)[shots_of(dataset)[0].key] == "undecided"
    assert stored_decisions(dataset, roll_of(dataset).id) == stored
    assert events(dataset) == before


def test_reject_is_refused_for_a_batch_and_no_shot_of_it_changes(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    before = events(dataset)

    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "reject", "shot_ids": [first, second]},
    )

    error = error_of(response, 422, "invalid_request")
    assert "'reject' is no longer a decision" in error["message"]
    assert decisions(dataset)[first] is Decision.KEEP
    assert decisions(dataset)[second] is Decision.UNDECIDED
    assert events(dataset) == before


def test_an_undo_back_to_a_reject_of_an_earlier_release_leaves_the_shot_undecided(
    client: TestClient, dataset: Settings
) -> None:
    """The earlier release recorded "reject, then keep". Its undo goes back to what a stored
    reject now reads as."""
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    store_old_reject(dataset, shot)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_decisions(
            roll.id,
            [(shot, Decision.KEEP)],
            actor="web",
            action=DECISION_ACTION,
            detail={"id": "abc", "decision": "keep"},
        )
    (action,) = events(dataset, DECISION_ACTION)
    assert action.detail["changes"] == [logged(shot, "reject", "keep")]

    response = client.post(f"/api/rolls/{roll.name}/undo", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "abc"
    assert body["restored"] == [change(shot, "keep", "undecided")]
    key = next(each.key for each in shots_of(dataset) if each.id == shot)
    assert stored_decisions(dataset, roll.id)[key] == "undecided"
