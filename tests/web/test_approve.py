"""``POST /api/rolls/{name}/approve``: the review ends and promote runs."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from image_roll.catalogue.models import RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.demo.support import tree
from tests.web.support import error_of, events, roll_of, shots_of, stills


def files_of(settings: Settings, shot_ids: list[int]) -> dict[str, str]:
    """Path in the roll and checksum of every file of these shots."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return {
            str(record.rel_path): record.sha256
            for shot_id in shot_ids
            for record in catalogue.list_files(shot_id=shot_id)
        }


def outbox_files(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file() and path.name != "READY"
    }


def test_approve_promotes_the_kept_shots_and_returns_the_outbox_path(
    client: TestClient, dataset: Settings
) -> None:
    """Acceptance criterion 3, first half. Rule 1: the inbox is the same afterwards."""
    roll = roll_of(dataset)
    rejected = stills(dataset, 2)
    kept = [shot.id for shot in shots_of(dataset) if shot.id not in rejected]
    client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "reject", "shot_ids": rejected}
    )
    client.put(f"/api/shots/{kept[0]}/decision", json={"decision": "keep"})
    inbox_before = tree(dataset.inbox)

    response = client.post(f"/api/rolls/{roll.name}/approve", json={"keep_all": False})

    assert response.status_code == 200
    body = response.json()
    folder = dataset.outbox / roll.name
    expected = files_of(dataset, kept)
    assert set(body) == {"roll", "status", "outbox_path", "counts", "message"}
    assert body["status"] == "promoted"
    # The place in the dataset, never the server's full path.
    assert body["outbox_path"] == f"20_outbox/{roll.name}"
    assert str(dataset.photos_root) not in response.text
    assert body["counts"] == {
        "shots_promoted": len(kept),
        "shots_rejected": 2,
        "files_promoted": len(expected),
    }
    assert roll.name in body["message"]
    assert body["roll"]["state"] == "approved"
    assert body["roll"]["reviewable"] is False
    assert body["roll"]["upload"] == {"status": "ready", "reason": None}
    assert body["roll"]["counts"]["rejected"] == 2
    # The outbox holds exactly the kept shots' files, and READY.
    assert (folder / "READY").is_file()
    assert outbox_files(folder) == expected
    assert roll_of(dataset).state is RollState.APPROVED
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        stages = {record.shot_id: record.stage for record in catalogue.list_files(roll_id=roll.id)}
    assert {stages[shot_id] for shot_id in rejected} == {Stage.REJECTED}
    assert {stages[shot_id] for shot_id in kept} == {Stage.PROMOTED}
    assert [event.actor for event in events(dataset, "roll_promoted")] == ["promote"]
    assert tree(dataset.inbox) == inbox_before
    # The roll list shows it waiting for upload.
    assert client.get("/api/rolls").json()["rolls"][0]["upload"]["status"] == "ready"


def test_a_second_approve_is_a_409_that_says_where_the_roll_is(
    client: TestClient, dataset: Settings
) -> None:
    """Acceptance criterion 3, second half."""
    roll = roll_of(dataset)
    assert client.post(f"/api/rolls/{roll.name}/approve", json={}).status_code == 200
    outbox_before = tree(dataset.outbox)
    events_before = events(dataset)

    response = client.post(f"/api/rolls/{roll.name}/approve", json={"keep_all": True})

    error = error_of(response, 409, "already_approved")
    assert roll.name in error["message"]
    assert f"20_outbox/{roll.name}" in error["message"]
    assert str(dataset.photos_root) not in response.text
    assert "image-roll upload" in error["hint"]
    assert tree(dataset.outbox) == outbox_before
    assert events(dataset) == events_before


def test_approve_needs_no_body_and_keeps_undecided_shots(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    total = len(shots_of(dataset))

    body = client.post(f"/api/rolls/{roll.name}/approve", json={}).json()

    assert body["status"] == "promoted"
    assert body["counts"]["shots_promoted"] == total
    assert body["counts"]["shots_rejected"] == 0


def test_keep_all_promotes_rejected_shots_too(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    rejected = stills(dataset, 3)
    client.put(
        f"/api/rolls/{roll.name}/decisions", json={"decision": "reject", "shot_ids": rejected}
    )

    body = client.post(f"/api/rolls/{roll.name}/approve", json={"keep_all": True}).json()

    assert body["counts"]["shots_promoted"] == len(shots_of(dataset))
    assert body["counts"]["shots_rejected"] == 0
    for path in files_of(dataset, rejected):
        assert (dataset.outbox / roll.name / path).is_file()


def reject_every_shot(client: TestClient, dataset: Settings) -> list[int]:
    everything = [shot.id for shot in shots_of(dataset)]
    client.put(
        f"/api/rolls/{roll_of(dataset).name}/decisions",
        json={"decision": "reject", "shot_ids": everything},
    )
    return everything


def test_approving_a_roll_with_every_shot_rejected_is_a_409_that_asks_for_confirmation(
    client: TestClient, dataset: Settings
) -> None:
    """F2: the roll is not closed until the request says ``reject_all``."""
    roll = roll_of(dataset)
    everything = reject_every_shot(client, dataset)
    before = events(dataset)

    for body in ({}, {"keep_all": False}, {"reject_all": False}):
        error = error_of(
            client.post(f"/api/rolls/{roll.name}/approve", json=body), 409, "all_rejected"
        )

        assert roll.name in error["message"]
        assert f"every one of its {len(everything)} shots is rejected" in error["message"]
        assert "Nothing was changed" in error["message"]
        assert '{"reject_all": true}' in error["hint"]
    assert roll_of(dataset).state is RollState.ANALYSED
    assert events(dataset) == before
    assert not (dataset.outbox / roll.name).exists()
    # The roll is still under review, so a decision still changes.
    kept = client.put(f"/api/shots/{everything[0]}/decision", json={"decision": "keep"})
    assert kept.status_code == 200


def test_approving_with_reject_all_records_the_rejections_and_closes_the_roll(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    everything = reject_every_shot(client, dataset)

    response = client.post(f"/api/rolls/{roll.name}/approve", json={"reject_all": True})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "nothing_to_upload"
    assert body["outbox_path"] is None
    assert body["counts"] == {
        "shots_promoted": 0,
        "shots_rejected": len(everything),
        "files_promoted": 0,
    }
    assert body["roll"]["state"] == "nothing_kept"
    assert body["roll"]["upload"] == {"status": "none", "reason": None}
    assert not (dataset.outbox / roll.name).exists()
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        assert {record.stage for record in catalogue.list_files(roll_id=roll.id)} == {
            Stage.REJECTED
        }
    # The roll is closed, so a second approve has nothing to do either.
    error = error_of(
        client.post(f"/api/rolls/{roll.name}/approve", json={"reject_all": True}),
        409,
        "already_approved",
    )
    assert "nothing to upload" in error["message"]


def test_reject_all_on_a_roll_with_a_kept_shot_is_a_409_and_rejects_nothing(
    client: TestClient, dataset: Settings
) -> None:
    """The confirmation went stale: a shot was kept after the app asked for it."""
    roll = roll_of(dataset)
    everything = reject_every_shot(client, dataset)
    client.put(f"/api/shots/{everything[0]}/decision", json={"decision": "keep"})
    before = events(dataset)

    error = error_of(
        client.post(f"/api/rolls/{roll.name}/approve", json={"reject_all": True}),
        409,
        "not_all_rejected",
    )

    assert f"1 of its {len(everything)} shots is not rejected" in error["message"]
    assert "reject_all" in error["hint"]
    assert roll_of(dataset).state is RollState.ANALYSED
    assert events(dataset) == before
    assert not (dataset.outbox / roll.name).exists()


def test_a_roll_approved_before_every_shot_was_confirmed_rejected_waits_for_reject_all(
    client: TestClient, dataset: Settings
) -> None:
    """Every shot was rejected while a promote copied: the approved roll still asks."""
    roll = roll_of(dataset)
    reject_every_shot(client, dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="promote")

    error = error_of(client.post(f"/api/rolls/{roll.name}/approve", json={}), 409, "all_rejected")

    assert "approved already" in error["message"]
    assert '{"reject_all": true}' in error["hint"]
    assert "change its decision" not in error["hint"]
    assert roll_of(dataset).state is RollState.APPROVED

    confirmed = client.post(f"/api/rolls/{roll.name}/approve", json={"reject_all": True})

    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "nothing_to_upload"
    assert roll_of(dataset).state is RollState.NOTHING_KEPT


def test_keep_all_with_reject_all_is_a_422(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    reject_every_shot(client, dataset)

    for body in ({"keep_all": True, "reject_all": True}, {"reject_all": "yes"}):
        error = error_of(
            client.post(f"/api/rolls/{roll.name}/approve", json=body), 422, "invalid_request"
        )
        assert "reject_all" in error["message"]
    assert roll_of(dataset).state is RollState.ANALYSED


def test_approve_finishes_a_promote_that_was_interrupted(
    client: TestClient, dataset: Settings
) -> None:
    """An approved roll whose outbox folder has no marker: promote stopped before READY."""
    roll = roll_of(dataset)
    assert client.post(f"/api/rolls/{roll.name}/approve", json={}).status_code == 200
    (dataset.outbox / roll.name / "READY").unlink()

    response = client.post(f"/api/rolls/{roll.name}/approve", json={})

    assert response.status_code == 200
    assert response.json()["status"] == "promoted"
    assert (dataset.outbox / roll.name / "READY").is_file()


def test_after_approve_decisions_and_undo_are_refused(
    client: TestClient, dataset: Settings
) -> None:
    """Acceptance criterion 1: a decision on an approved roll is a 409 with a useful body."""
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    client.post(f"/api/rolls/{roll.name}/approve", json={})

    decision = client.put(f"/api/shots/{second}/decision", json={"decision": "reject"})
    undo = client.post(f"/api/rolls/{roll.name}/undo", json={})

    for response in (decision, undo):
        error = error_of(response, 409, "roll_not_reviewable")
        assert roll.name in error["message"]
        assert "approved" in error["message"]
        assert "Immich" in error["hint"]
    kept = {shot.id: shot.decision.value for shot in shots_of(dataset)}
    assert kept[first] == "keep"
    assert kept[second] == "undecided"


def test_approve_of_an_unknown_roll_is_a_404(client: TestClient) -> None:
    error_of(client.post("/api/rolls/no-such-roll/approve", json={}), 404, "unknown_roll")


def test_a_file_missing_from_the_inbox_stops_approve_with_an_error_that_names_it(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    (shot,) = stills(dataset, 1)
    path = next(iter(files_of(dataset, [shot])))
    victim = dataset.inbox / roll.name / path
    victim.parent.chmod(0o755)
    victim.unlink()

    response = client.post(f"/api/rolls/{roll.name}/approve", json={})

    error = error_of(response, 500, "operation_failed")
    assert path in error["message"]
    assert error["hint"]
    assert roll_of(dataset).state is RollState.ANALYSED
    assert not (dataset.outbox / roll.name).exists()


def test_an_outbox_the_catalogue_cannot_explain_is_a_409(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    folder = dataset.outbox / roll.name
    folder.mkdir()
    (folder / "READY").write_text("left by hand\n")

    response = client.post(f"/api/rolls/{roll.name}/approve", json={})

    error = error_of(response, 409, "outbox_conflict")
    assert f"20_outbox/{roll.name} already exists" in error["message"]
    assert str(dataset.photos_root) not in response.text
    assert roll_of(dataset).state is RollState.ANALYSED


def test_a_body_the_server_cannot_use_is_a_422(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)

    error = error_of(
        client.post(f"/api/rolls/{roll.name}/approve", json={"keep_all": "yes"}),
        422,
        "invalid_request",
    )

    assert "keep_all" in error["message"]
    assert roll_of(dataset).state is RollState.ANALYSED
