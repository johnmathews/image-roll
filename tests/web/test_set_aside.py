"""What the API says becomes of a roll's rejects (``docs/api.md`` §4.2.1)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import REJECT_RETENTION, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web import payloads
from tests.ingest.support import delete_set_aside, finish_roll
from tests.web.support import Json, all_shots, roll_of, shots_of


def previewed(client: TestClient, name: str) -> list[Json]:
    """The roll's shots that have a preview, as the API lists them."""
    return [
        shot for shot in all_shots(client.get(f"/api/rolls/{name}").json()) if shot["thumb_url"]
    ]


def keys_of(settings: Settings, shots: list[Json]) -> list[str]:
    by_id = {shot.id: shot.key for shot in shots_of(settings)}
    return [by_id[shot["id"]] for shot in shots]


def roll_objects(client: TestClient, name: str) -> list[Json]:
    """The roll as the list gives it and as its own page gives it."""
    (listed,) = [roll for roll in client.get("/api/rolls").json()["rolls"] if roll["name"] == name]
    return [listed, client.get(f"/api/rolls/{name}").json()["roll"]]


def test_before_the_close_a_roll_says_how_long_rejects_will_be_kept(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    rejected = previewed(client, name)[:2]
    for shot in rejected:
        client.put(f"/api/shots/{shot['id']}/decision", json={"decision": "reject"})

    for roll in roll_objects(client, name):
        assert roll["closed"] is False
        assert roll["retention_days"] == REJECT_RETENTION.days
        assert roll["set_aside"] is None
        assert roll["counts"]["rejected"] == 2

    approved = client.post(f"/api/rolls/{name}/approve", json={}).json()["roll"]

    assert (approved["closed"], approved["retention_days"], approved["set_aside"]) == (
        False,
        REJECT_RETENTION.days,
        None,
    )


def test_a_closed_roll_says_where_its_rejects_are_and_when_they_go(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    rejected = previewed(client, name)[:2]
    finish_roll(dataset, name, reject=keys_of(dataset, rejected))
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        files = catalogue.list_files(roll_id=roll_of(dataset).id)
    aside = [record for record in files if record.stage is Stage.SET_ASIDE]
    assert aside
    (when,) = {record.set_aside_at for record in aside}
    assert when is not None

    listing = client.get("/api/rolls")
    page = client.get(f"/api/rolls/{name}")

    for response in (listing, page):
        assert response.status_code == 200
        assert str(dataset.photos_root) not in response.text  # never an absolute path
    for roll in roll_objects(client, name):
        assert roll["state"] == "closed"
        assert roll["closed"] is True
        assert roll["reviewable"] is False
        assert roll["retention_days"] == REJECT_RETENTION.days
        assert roll["set_aside"] == {
            "path": f"_rejected/{name}",
            "files": len(aside),
            "shots": 2,
            "set_aside_at": when.isoformat(),
            "delete_after": (when + REJECT_RETENTION).isoformat(),
        }
        assert datetime.fromisoformat(roll["set_aside"]["delete_after"]).utcoffset() == timedelta(0)
    assert (dataset.photos_root / "_rejected" / name).is_dir()


def test_the_number_of_days_comes_from_the_one_constant(
    client: TestClient, dataset: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No second 14: another retention changes both fields."""
    name = roll_of(dataset).name
    finish_roll(dataset, name, reject=keys_of(dataset, previewed(client, name)[:1]))
    monkeypatch.setattr(payloads, "REJECT_RETENTION", timedelta(days=30))

    for roll in roll_objects(client, name):
        assert roll["retention_days"] == 30
        when = datetime.fromisoformat(roll["set_aside"]["set_aside_at"])
        assert datetime.fromisoformat(roll["set_aside"]["delete_after"]) == when + timedelta(
            days=30
        )


def test_a_keep_all_roll_has_nothing_set_aside_whatever_its_decisions_say(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    finish_roll(dataset, name, reject=keys_of(dataset, previewed(client, name)[:2]), keep_all=True)

    for roll in roll_objects(client, name):
        assert roll["closed"] is True
        assert roll["counts"]["rejected"] == 2  # the decisions stand
        assert roll["set_aside"] is None
    assert not (dataset.photos_root / "_rejected" / name).exists()
    assert all(shot["thumb_url"] for shot in previewed(client, name))


def test_a_closed_roll_with_no_reject_has_nothing_set_aside(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    finish_roll(dataset, name)

    for roll in roll_objects(client, name):
        assert (roll["closed"], roll["set_aside"]) == (True, None)


def test_once_the_rejects_are_deleted_nothing_is_set_aside_any_more(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    finish_roll(dataset, name, reject=keys_of(dataset, previewed(client, name)[:2]))
    assert delete_set_aside(dataset, name) > 0

    for roll in roll_objects(client, name):
        assert (roll["closed"], roll["set_aside"]) == (True, None)


def test_a_set_aside_shot_has_no_preview_urls_and_a_kept_shot_keeps_its_own(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    before = previewed(client, name)
    rejected, kept = before[:2], before[2:]
    assert kept
    finish_roll(dataset, name, reject=keys_of(dataset, rejected))

    after = {shot["id"]: shot for shot in all_shots(client.get(f"/api/rolls/{name}").json())}

    for shot in rejected:
        listed = after[shot["id"]]
        assert (listed["thumb_url"], listed["preview_url"]) == (None, None)
        assert listed["analysis"]["has_preview"] is True  # analysis did make one
        page = client.get(f"/api/shots/{shot['id']}").json()["shot"]
        assert (page["thumb_url"], page["preview_url"]) == (None, None)
        assert {file["stage"] for file in page["files"]} == {"set_aside"}
    for shot in kept:
        listed = after[shot["id"]]
        assert listed["thumb_url"] == shot["thumb_url"]
        assert listed["preview_url"] == shot["preview_url"]
    # A kept shot's preview is still served: the close left it in the cache.
    assert client.get(kept[0]["thumb_url"]).status_code == 200
