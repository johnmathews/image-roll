"""Several requests at once: each opens its own ``Catalogue`` on its own thread."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web.review import DECISION_ACTION, DECISION_UNDONE
from tests.web.support import decisions, events, roll_of, stills


def test_reads_and_writes_at_the_same_time_all_succeed_and_none_is_lost(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    shots = stills(dataset, 16)
    # Half the writes mark a keep and half clear one, so every write is a real change.
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        for shot in shots:
            if shot % 2 == 0:
                catalogue.set_decision(shot, Decision.KEEP, actor="test")

    def write(shot: int) -> httpx.Response:
        decision = "keep" if shot % 2 else "undecided"
        response: httpx.Response = client.put(
            f"/api/shots/{shot}/decision", json={"decision": decision}
        )
        return response

    with ThreadPoolExecutor(max_workers=12) as pool:
        writes = [pool.submit(write, shot) for shot in shots]
        reads = [
            pool.submit(client.get, path)
            for _ in range(8)
            for path in (
                "/api/rolls",
                f"/api/rolls/{roll.name}",
                f"/api/shots/{shots[0]}",
                f"/api/shots/{shots[1]}/preview",
                "/api/tuning",
            )
        ]
        responses = [future.result(timeout=60) for future in (*writes, *reads)]

    assert Counter(response.status_code for response in responses) == {200: len(responses)}
    now = decisions(dataset)
    assert {shot: now[shot] for shot in shots} == {
        shot: Decision.KEEP if shot % 2 else Decision.UNDECIDED for shot in shots
    }
    changed = [event for event in events(dataset, "decision_changed") if event.actor == "web"]
    assert len(changed) == len(shots)
    # Every write is one action with an id of its own, and every one can be undone.
    actions = [event.detail["id"] for event in events(dataset, DECISION_ACTION)]
    assert len(set(actions)) == len(shots)
    assert client.get(f"/api/rolls/{roll.name}").json()["roll"]["undoable"] == len(shots)


def test_two_undos_at_once_never_undo_the_same_action(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    shots = stills(dataset, 6)
    for shot in shots:
        client.put(f"/api/shots/{shot}/decision", json={"decision": "keep"})

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [
            pool.submit(client.post, f"/api/rolls/{roll.name}/undo", json={}) for _ in range(8)
        ]
        responses = [future.result(timeout=60) for future in futures]

    assert Counter(response.status_code for response in responses) == {200: 6, 409: 2}
    undone = [response.json()["action"] for response in responses if response.status_code == 200]
    assert len(set(undone)) == 6
    assert [event.detail["undoes"] for event in events(dataset, DECISION_UNDONE)].count(
        undone[0]
    ) == 1
    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}
