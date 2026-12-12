"""Decisions and undo: ``PUT …/decision``, ``PUT …/decisions`` and ``POST …/undo``."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision, RollState
from image_roll.catalogue.store import Catalogue, RollNotReviewableError
from image_roll.config import Settings
from image_roll.web.review import DECISION_ACTION, DECISION_UNDONE
from tests.web.support import (
    add_plain_roll,
    decisions,
    error_of,
    events,
    roll_of,
    shots_of,
    stills,
)

DECISION_CHANGED = "decision_changed"


def changes(settings: Settings) -> list[tuple[int | None, str | None, str | None, str]]:
    """Every decision change in the log: shot, old, new and actor, oldest first."""
    return [
        (event.shot_id, event.old, event.new, event.actor)
        for event in events(settings, DECISION_CHANGED)
    ]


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
        "changed": [{"shot_id": shot, "from": "undecided", "to": "keep"}],
        "unchanged": [],
        "counts": {
            "shots": total,
            "kept": 1,
            "rejected": 0,
            "undecided": total - 1,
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
        "changes": [{"shot_id": shot, "old": "undecided", "new": "keep"}],
    }
    assert client.get(f"/api/rolls/{roll.name}").json()["roll"]["undoable"] == 1


def test_the_same_decision_again_changes_nothing_and_leaves_nothing_to_undo(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{shot}/decision", json={"decision": "reject"})
    before = events(dataset)

    body = client.put(f"/api/shots/{shot}/decision", json={"decision": "reject"}).json()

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
    set_reject = client.put(f"/api/shots/{shot}/decision", json={"decision": "reject"}).json()

    response = client.post(f"/api/rolls/{roll.name}/undo", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["roll"] == roll.name
    assert body["action"] == set_reject["action"]
    assert body["restored"] == [{"shot_id": shot, "from": "reject", "to": "keep"}]
    assert (body["counts"]["kept"], body["counts"]["rejected"]) == (1, 0)
    assert body["undoable"] == 1
    assert decisions(dataset)[shot] is Decision.KEEP
    assert changes(dataset) == [
        (shot, "undecided", "keep", "web"),
        (shot, "keep", "reject", "web"),
        (shot, "reject", "keep", "web"),
    ]
    (undone,) = events(dataset, DECISION_UNDONE)
    assert undone.actor == "web"
    assert undone.detail == {
        "undoes": set_reject["action"],
        "changes": [{"shot_id": shot, "old": "reject", "new": "keep"}],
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
        json={"decision": "reject", "shot_ids": [first, second, third]},
    )

    assert response.status_code == 200
    batch = response.json()
    assert batch["changed"] == [
        {"shot_id": first, "from": "keep", "to": "reject"},
        {"shot_id": second, "from": "undecided", "to": "reject"},
        {"shot_id": third, "from": "undecided", "to": "reject"},
    ]
    assert batch["counts"]["rejected"] == 3
    assert batch["undoable"] == 2
    assert len(events(dataset, DECISION_ACTION)) == 2

    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["action"] == batch["action"]
    assert {change["shot_id"]: (change["from"], change["to"]) for change in undone["restored"]} == {
        first: ("reject", "keep"),
        second: ("reject", "undecided"),
        third: ("reject", "undecided"),
    }
    assert len(undone["restored"]) == 3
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
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    one = client.put(f"/api/shots/{first}/decision", json={"decision": "keep"}).json()
    two = client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "reject", "shot_ids": [second]}
    ).json()
    three = client.put(f"/api/shots/{first}/decision", json={"decision": "reject"}).json()

    undone = [client.post(f"/api/rolls/{roll.name}/undo", json={}).json() for _ in range(3)]

    assert [body["action"] for body in undone] == [three["action"], two["action"], one["action"]]
    assert [body["undoable"] for body in undone] == [2, 1, 0]
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}

    before = events(dataset)
    error = error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")
    assert roll.name in error["message"]
    assert events(dataset) == before


def test_an_undone_action_stays_undone_when_a_new_action_follows(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    client.post(f"/api/rolls/{roll.name}/undo", json={})
    later = client.put(f"/api/shots/{second}/decision", json={"decision": "reject"}).json()

    assert later["undoable"] == 1
    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["action"] == later["action"]
    error_of(client.post(f"/api/rolls/{roll.name}/undo", json={}), 409, "nothing_to_undo")
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}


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

    assert body["changed"] == [{"shot_id": second, "from": "undecided", "to": "keep"}]
    assert body["unchanged"] == [first]


def test_undo_is_per_roll(client: TestClient, dataset: Settings) -> None:
    demo = roll_of(dataset)
    plain = add_plain_roll(dataset)
    plain_shot = shots_of(dataset, plain)[0].id
    (demo_shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{demo_shot}/decision", json={"decision": "keep"})
    client.put(f"/api/shots/{plain_shot}/decision", json={"decision": "reject"})

    undone = client.post(f"/api/rolls/{demo.name}/undo", json={}).json()

    assert undone["restored"] == [{"shot_id": demo_shot, "from": "keep", "to": "undecided"}]
    assert shots_of(dataset, plain)[0].decision is Decision.REJECT
    assert client.get(f"/api/rolls/{plain.name}").json()["roll"]["undoable"] == 1


# --- what is refused -----------------------------------------------------------------------


def test_a_shot_of_another_roll_in_a_batch_is_a_422_and_nothing_changes(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    plain = add_plain_roll(dataset)
    stranger = shots_of(dataset, plain)[0].id
    (shot,) = stills(dataset, 1)
    before = events(dataset)

    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "reject", "shot_ids": [shot, stranger]},
    )

    error = error_of(response, 422, "invalid_request")
    assert str(stranger) in error["message"]
    assert plain.name in error["message"]
    assert roll.name in error["message"]
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}
    assert events(dataset) == before


def test_an_unknown_shot_in_a_batch_is_a_404_and_nothing_changes(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)

    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "reject", "shot_ids": [shot, 987654]},
    )

    error = error_of(response, 404, "unknown_shot")
    assert "987654" in error["message"]
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}


@pytest.mark.parametrize(
    ("body", "names"),
    [
        ({"decision": "maybe"}, ["decision", "keep", "reject", "undecided", "maybe"]),
        ({}, ["decision"]),
        ({"decision": None}, ["decision"]),
        ({"decision": "keep", "extra": 1}, ["extra"]),
        ([1, 2], ["body"]),
    ],
)
def test_a_decision_body_the_server_cannot_use_is_a_422_that_names_the_field(
    client: TestClient, dataset: Settings, body: Any, names: list[str]
) -> None:
    (shot,) = stills(dataset, 1)

    error = error_of(client.put(f"/api/shots/{shot}/decision", json=body), 422, "invalid_request")

    for name in names:
        assert name in error["message"]
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}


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
    assert events(dataset, DECISION_CHANGED) == []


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
    assert events(dataset, DECISION_CHANGED) == []


def test_a_decision_on_an_approved_roll_is_a_409_that_says_what_to_do(
    client: TestClient, dataset: Settings
) -> None:
    """Acceptance criterion 1: the 409 body says what happened and what to do."""
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    approve_directly(dataset)
    before = events(dataset)

    single = client.put(f"/api/shots/{second}/decision", json={"decision": "reject"})
    batch = client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "reject", "shot_ids": [second]}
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


def test_a_batch_that_fails_part_way_records_what_it_changed_so_undo_reaches_it(
    client: TestClient, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No silent loss: a change that was made is in an action, whatever happened after it."""
    roll = roll_of(dataset)
    first, second, third = stills(dataset, 3)
    real = Catalogue.set_decision

    def fails_on_the_second(
        self: Catalogue, shot_id: int, decision: Decision, *, actor: str
    ) -> Any:
        if shot_id == second:
            raise RollNotReviewableError(
                "the roll was approved meanwhile", hint="It is too late to change it."
            )
        return real(self, shot_id, decision, actor=actor)

    monkeypatch.setattr(Catalogue, "set_decision", fails_on_the_second)
    response = client.put(
        f"/api/rolls/{roll.name}/decisions",
        json={"decision": "reject", "shot_ids": [first, second, third]},
    )
    monkeypatch.setattr(Catalogue, "set_decision", real)

    error_of(response, 409, "roll_not_reviewable")
    assert decisions(dataset)[first] is Decision.REJECT
    (action,) = events(dataset, DECISION_ACTION)
    assert action.detail["changes"] == [{"shot_id": first, "old": "undecided", "new": "reject"}]

    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["restored"] == [{"shot_id": first, "from": "reject", "to": "undecided"}]
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}


def test_undo_restores_the_recorded_value_whatever_the_shot_holds_now(
    client: TestClient, dataset: Settings
) -> None:
    """A decision changed by another tool since the action is still set back."""
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_decision(shot, Decision.REJECT, actor="another-tool")

    undone = client.post(f"/api/rolls/{roll.name}/undo", json={}).json()

    assert undone["restored"] == [{"shot_id": shot, "from": "reject", "to": "undecided"}]
    assert decisions(dataset)[shot] is Decision.UNDECIDED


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
