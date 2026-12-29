"""Stars on keepers through the review API (ADR-0022): the contract the review app builds on.

``PUT /api/shots/{id}/decision`` takes an optional ``rating``. Each change carries
``from_rating`` and ``to_rating``, every shot read carries ``rating``, and an undo restores
the keep and the stars together.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision, RollState
from image_roll.catalogue.store import RATING_CHANGED, Catalogue
from image_roll.config import Settings
from tests.web.support import all_shots, error_of, events, roll_of, shots_of, stills


def ratings(settings: Settings) -> dict[int, tuple[Decision, int | None]]:
    """Each shot's decision and stars, as the catalogue holds them."""
    return {shot.id: (shot.decision, shot.rating) for shot in shots_of(settings)}


def put(client: TestClient, shot_id: int, body: dict[str, Any]) -> Any:
    return client.put(f"/api/shots/{shot_id}/decision", json=body)


def shot_json(client: TestClient, shot_id: int) -> dict[str, Any]:
    response = client.get(f"/api/shots/{shot_id}")
    assert response.status_code == 200, response.text
    shot: dict[str, Any] = response.json()["shot"]
    return shot


# --- contract item 1 and 2: one shot's keep and stars --------------------------------------


def test_keep_with_three_stars_on_an_undecided_shot_is_one_undoable_action(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    undoable = client.get(f"/api/rolls/{roll_of(dataset).name}").json()["roll"]["undoable"]

    response = put(client, shot, {"decision": "keep", "rating": 3})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] == [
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
    assert body["unchanged"] == []
    assert body["undoable"] == undoable + 1
    assert ratings(dataset)[shot] == (Decision.KEEP, 3)
    (action,) = [
        event
        for event in events(dataset, "decision_action")
        if event.detail["id"] == body["action"]
    ]
    assert action.detail["changes"] == [
        {
            "shot_id": shot,
            "old": "undecided",
            "new": "keep",
            "old_rating": None,
            "new_rating": 3,
            "old_viewed": False,
            "new_viewed": True,
        }
    ]

    undone = client.post(f"/api/rolls/{roll_of(dataset).name}/undo", json={})

    assert undone.status_code == 200, undone.text
    assert undone.json()["action"] == body["action"]
    assert undone.json()["restored"] == [
        {
            "shot_id": shot,
            "from": "keep",
            "to": "undecided",
            "from_rating": 3,
            "to_rating": None,
            "from_viewed": True,
            "to_viewed": False,
        }
    ]
    assert ratings(dataset)[shot] == (Decision.UNDECIDED, None)


def test_keep_with_no_stars_clears_the_stars_and_keeps(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    put(client, shot, {"decision": "keep", "rating": 4})

    response = put(client, shot, {"decision": "keep", "rating": None})

    assert response.json()["changed"] == [
        {
            "shot_id": shot,
            "from": "keep",
            "to": "keep",
            "from_rating": 4,
            "to_rating": None,
            "from_viewed": True,
            "to_viewed": True,
        }
    ]
    assert ratings(dataset)[shot] == (Decision.KEEP, None)


def test_keep_without_a_rating_keeps_the_stars_as_they_are(
    client: TestClient, dataset: Settings
) -> None:
    first, second = stills(dataset, 2)
    put(client, first, {"decision": "keep", "rating": 2})

    again = put(client, first, {"decision": "keep"})
    fresh = put(client, second, {"decision": "keep"})

    assert again.json()["changed"] == []
    assert again.json()["unchanged"] == [first]
    assert again.json()["action"] is None
    assert fresh.json()["changed"] == [
        {
            "shot_id": second,
            "from": "undecided",
            "to": "keep",
            "from_rating": None,
            "to_rating": None,
            "from_viewed": False,
            "to_viewed": True,
        }
    ]
    assert ratings(dataset)[first] == (Decision.KEEP, 2)


def test_a_change_of_stars_alone_is_a_change(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)
    put(client, shot, {"decision": "keep", "rating": 2})
    logged = len(events(dataset, RATING_CHANGED))

    response = put(client, shot, {"decision": "keep", "rating": 5})

    assert response.json()["changed"] == [
        {
            "shot_id": shot,
            "from": "keep",
            "to": "keep",
            "from_rating": 2,
            "to_rating": 5,
            "from_viewed": True,
            "to_viewed": True,
        }
    ]
    assert len(events(dataset, RATING_CHANGED)) == logged + 1


def test_the_same_decision_and_stars_again_are_unchanged(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    first = put(client, shot, {"decision": "keep", "rating": 3})
    logged = len(events(dataset))

    response = put(client, shot, {"decision": "keep", "rating": 3})

    body = response.json()
    assert (body["changed"], body["unchanged"], body["action"]) == ([], [shot], None)
    assert body["undoable"] == first.json()["undoable"]
    assert len(events(dataset)) == logged


def test_undecided_clears_the_keep_and_the_stars(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)
    put(client, shot, {"decision": "keep", "rating": 5})

    response = put(client, shot, {"decision": "undecided"})

    assert response.json()["changed"] == [
        {
            "shot_id": shot,
            "from": "keep",
            "to": "undecided",
            "from_rating": 5,
            "to_rating": None,
            "from_viewed": True,
            "to_viewed": True,
        }
    ]
    assert ratings(dataset)[shot] == (Decision.UNDECIDED, None)


def test_undo_restores_a_keeper_s_stars_after_its_keep_was_cleared(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    put(client, shot, {"decision": "keep", "rating": 4})
    put(client, shot, {"decision": "undecided"})

    undone = client.post(f"/api/rolls/{roll_of(dataset).name}/undo", json={})

    assert undone.json()["restored"] == [
        {
            "shot_id": shot,
            "from": "undecided",
            "to": "keep",
            "from_rating": None,
            "to_rating": 4,
            "from_viewed": True,
            "to_viewed": True,
        }
    ]
    assert ratings(dataset)[shot] == (Decision.KEEP, 4)


def test_undo_of_an_action_recorded_before_stars_existed_restores_no_stars(
    client: TestClient, dataset: Settings
) -> None:
    """An action from a release before 0007 has no rating in its changes."""
    (shot,) = stills(dataset, 1)
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.record_event(
            "decision_action",
            actor="web",
            roll_id=roll.id,
            detail={
                "id": "0123456789ab",
                "decision": "undecided",
                "changes": [{"shot_id": shot, "old": "keep", "new": "undecided"}],
            },
        )

    undone = client.post(f"/api/rolls/{roll.name}/undo", json={})

    assert undone.json()["restored"] == [
        {
            "shot_id": shot,
            "from": "undecided",
            "to": "keep",
            "from_rating": None,
            "to_rating": None,
            "from_viewed": False,
            "to_viewed": True,
        }
    ]
    assert ratings(dataset)[shot] == (Decision.KEEP, None)


def test_the_batch_route_reports_ratings_and_clears_them_with_a_keep(
    client: TestClient, dataset: Settings
) -> None:
    first, second = stills(dataset, 2)
    put(client, first, {"decision": "keep", "rating": 3})

    response = client.put(
        f"/api/rolls/{roll_of(dataset).name}/decisions",
        json={"decision": "undecided", "shot_ids": [first, second]},
    )

    assert response.json()["changed"] == [
        {
            "shot_id": first,
            "from": "keep",
            "to": "undecided",
            "from_rating": 3,
            "to_rating": None,
            "from_viewed": True,
            "to_viewed": True,
        }
    ]
    assert response.json()["unchanged"] == [second]


# --- contract items 1, 3 and 6: what is refused --------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "undecided", "rating": 3},
        {"decision": "undecided", "rating": None},
        {"decision": "keep", "rating": 0},
        {"decision": "keep", "rating": 6},
        {"decision": "keep", "rating": -1},
        {"decision": "keep", "rating": 3.5},
        {"decision": "keep", "rating": 3.0},
        {"decision": "keep", "rating": "3"},
        {"decision": "keep", "rating": True},
        {"decision": "keep", "rating": [3]},
    ],
)
def test_a_rating_that_is_not_allowed_is_a_422_and_changes_nothing(
    client: TestClient, dataset: Settings, body: dict[str, Any]
) -> None:
    (shot,) = stills(dataset, 1)
    before = ratings(dataset)
    logged = len(events(dataset))

    error = error_of(put(client, shot, body), 422, "invalid_request")

    assert "rating" in error["message"]
    assert ratings(dataset) == before
    assert len(events(dataset)) == logged


def test_a_rating_with_undecided_says_why(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)

    error = error_of(
        put(client, shot, {"decision": "undecided", "rating": 2}), 422, "invalid_request"
    )

    assert "only a kept shot has stars" in error["message"]


def test_the_batch_route_takes_no_rating(client: TestClient, dataset: Settings) -> None:
    first, second = stills(dataset, 2)
    before = ratings(dataset)

    response = client.put(
        f"/api/rolls/{roll_of(dataset).name}/decisions",
        json={"decision": "keep", "shot_ids": [first, second], "rating": 3},
    )

    error = error_of(response, 422, "invalid_request")
    assert "rating" in error["message"]
    assert ratings(dataset) == before


def test_a_rating_on_a_roll_past_review_is_refused_like_a_decision(
    client: TestClient, dataset: Settings
) -> None:
    (shot,) = stills(dataset, 1)
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
    before = ratings(dataset)

    for body in ({"decision": "keep", "rating": 3}, {"decision": "keep", "rating": None}):
        error_of(put(client, shot, body), 409, "roll_not_reviewable")

    assert ratings(dataset) == before


# --- contract items 4 and 7: what a read shows ---------------------------------------------


def test_every_shot_read_carries_its_stars(client: TestClient, dataset: Settings) -> None:
    first, second = stills(dataset, 2)
    put(client, first, {"decision": "keep", "rating": 4})
    put(client, second, {"decision": "keep"})

    detail = client.get(f"/api/rolls/{roll_of(dataset).name}").json()

    found = {shot["id"]: shot["rating"] for shot in all_shots(detail)}
    assert found[first] == 4
    assert found[second] is None
    held = ratings(dataset)
    assert {shot_id for shot_id, rating in found.items() if rating is not None} == {
        shot_id for shot_id, (_, rating) in held.items() if rating is not None
    }
    assert all(
        rating is None for shot_id, rating in found.items() if held[shot_id][0] is not Decision.KEEP
    )
    assert shot_json(client, first)["rating"] == 4
    assert shot_json(client, second)["rating"] is None


def test_a_roll_past_review_shows_its_keepers_stars(client: TestClient, dataset: Settings) -> None:
    (shot,) = stills(dataset, 1)
    put(client, shot, {"decision": "keep", "rating": 5})
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")

    detail = client.get(f"/api/rolls/{roll.name}").json()

    assert {each["id"]: each["rating"] for each in all_shots(detail)}[shot] == 5
    assert shot_json(client, shot)["rating"] == 5


def test_the_demo_roll_starts_with_no_keeper_and_no_stars(
    reader: TestClient, shared: Settings
) -> None:
    """Contract item 7 as revised: the demo roll starts untouched, and a test rates its own."""
    detail = reader.get(f"/api/rolls/{roll_of(shared).name}").json()

    assert {(shot["decision"], shot["rating"]) for shot in all_shots(detail)} == {
        ("undecided", None)
    }
    assert detail["roll"]["undoable"] == 0
