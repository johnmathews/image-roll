"""What the API says becomes of a roll's shots that were not kept (``docs/api.md`` §4.2.1)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import REJECT_RETENTION, Shot, ShotShape, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web import payloads
from tests.ingest.support import delete_set_aside, finish_roll
from tests.web.support import Json, all_shots, clear_keeps, error_of, keep_shots, roll_of, shots_of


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


def test_before_the_close_a_roll_says_how_long_shots_not_kept_will_be_held(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    left = {shot["id"] for shot in previewed(client, name)[:2]}
    keep_shots(client, dataset, [shot.id for shot in shots_of(dataset) if shot.id not in left])

    for roll in roll_objects(client, name):
        assert roll["closed"] is False
        assert roll["retention_days"] == REJECT_RETENTION.days
        assert roll["set_aside"] is None
        assert roll["counts"]["not_kept"] == 2

    approved = client.post(f"/api/rolls/{name}/approve", json={}).json()["roll"]

    assert (approved["closed"], approved["retention_days"], approved["set_aside"]) == (
        False,
        REJECT_RETENTION.days,
        None,
    )


def test_a_closed_roll_says_where_its_shots_not_kept_are_and_when_they_go(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    left = previewed(client, name)[:2]
    finish_roll(dataset, name, not_kept=keys_of(dataset, left))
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
    finish_roll(dataset, name, not_kept=keys_of(dataset, previewed(client, name)[:1]))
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
    undecided = previewed(client, name)[:2]
    finish_roll(dataset, name, not_kept=keys_of(dataset, undecided), keep_all=True)

    for roll in roll_objects(client, name):
        assert roll["closed"] is True
        # The counts say what the approval did, not what the decisions say.
        assert (roll["counts"]["not_kept"], roll["counts"]["deleted"]) == (0, 0)
        assert roll["counts"]["kept"] == roll["counts"]["shots"]
        assert roll["set_aside"] is None
    after = {shot["id"]: shot for shot in all_shots(client.get(f"/api/rolls/{name}").json())}
    for shot in undecided:
        assert after[shot["id"]]["decision"] == "undecided"  # the decisions stand
        assert after[shot["id"]]["outcome"] == "kept"
    assert not (dataset.photos_root / "_rejected" / name).exists()
    assert all(shot["thumb_url"] for shot in previewed(client, name))


def test_a_closed_roll_with_every_shot_kept_has_nothing_set_aside(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    finish_roll(dataset, name)

    for roll in roll_objects(client, name):
        assert (roll["closed"], roll["set_aside"]) == (True, None)


def test_once_the_set_aside_files_are_deleted_nothing_is_set_aside_any_more(
    client: TestClient, dataset: Settings
) -> None:
    """``set_aside`` is null here as it is for a roll that kept everything. The counts tell
    the two apart: this roll says how many shots were deleted."""
    name = roll_of(dataset).name
    finish_roll(dataset, name, not_kept=keys_of(dataset, previewed(client, name)[:2]))
    assert delete_set_aside(dataset, name) > 0

    for roll in roll_objects(client, name):
        assert (roll["closed"], roll["set_aside"]) == (True, None)
        assert (roll["counts"]["not_kept"], roll["counts"]["deleted"]) == (2, 2)


def test_a_set_aside_shot_has_no_preview_urls_and_a_kept_shot_keeps_its_own(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    before = previewed(client, name)
    left, kept = before[:2], before[2:]
    assert kept
    finish_roll(dataset, name, not_kept=keys_of(dataset, left))

    after = {shot["id"]: shot for shot in all_shots(client.get(f"/api/rolls/{name}").json())}

    for shot in left:
        listed = after[shot["id"]]
        assert listed["outcome"] == "set_aside"
        assert (listed["thumb_url"], listed["preview_url"]) == (None, None)
        assert listed["analysis"]["has_preview"] is True  # analysis did make one
        page = client.get(f"/api/shots/{shot['id']}").json()["shot"]
        assert (page["thumb_url"], page["preview_url"]) == (None, None)
        assert {file["stage"] for file in page["files"]} == {"set_aside"}
    for shot in kept:
        listed = after[shot["id"]]
        assert listed["outcome"] == "kept"
        assert listed["thumb_url"] == shot["thumb_url"]
        assert listed["preview_url"] == shot["preview_url"]
    # A kept shot's preview is still served: the close left it in the cache.
    assert client.get(kept[0]["thumb_url"]).status_code == 200


# --- what a missing preview says once the originals have left the inbox --------------------


def shape_shots(settings: Settings, shape: ShotShape) -> list[Shot]:
    return [shot for shot in shots_of(settings) if shot.shape is shape]


def test_a_missing_preview_says_where_the_original_is_at_each_stage(
    client: TestClient, dataset: Settings
) -> None:
    """The original is in the inbox, then in ``library/`` or ``_rejected/``, then deleted."""
    name = roll_of(dataset).name
    # The demo's second video is a stand-in with no poster.
    videos = shape_shots(dataset, ShotShape.VIDEO)[1:]
    raws = shape_shots(dataset, ShotShape.RAW)
    left = previewed(client, name)[0]
    left_key = keys_of(dataset, [left])[0]

    video = error_of(client.get(f"/api/shots/{videos[0].id}/preview"), 404, "no_preview")
    assert "The original is safe in the inbox." in video["hint"]
    raw = error_of(client.get(f"/api/shots/{raws[0].id}/preview"), 404, "no_preview")
    assert "The original is safe in the inbox." in raw["hint"]
    assert f"image-roll analyse {name}" in raw["hint"]

    finish_roll(dataset, name, not_kept=[left_key])

    for shot in (videos[0], raws[0]):
        error = error_of(client.get(f"/api/shots/{shot.id}/preview"), 404, "no_preview")
        assert "inbox" not in error["hint"] and "analyse" not in error["hint"]
        assert "kept in the library, at library/" in error["hint"]
    aside = error_of(client.get(f"/api/shots/{left['id']}/preview"), 404, "no_preview")
    assert (
        "the shot was not kept, and it was set aside when its roll was closed" in aside["message"]
    )
    assert f"_rejected/{name}" in aside["hint"]
    assert "inbox" not in aside["hint"] and "analyse" not in aside["hint"]
    assert str(dataset.photos_root) not in str(aside)

    assert delete_set_aside(dataset, name) > 0

    gone = error_of(client.get(f"/api/shots/{left['id']}/preview"), 404, "no_preview")
    assert "the shot was not kept, and its files were deleted" in gone["message"]
    assert f"{REJECT_RETENTION.days} days" in gone["message"]
    assert "inbox" not in gone["hint"] and "_rejected" not in gone["hint"]


@pytest.mark.parametrize("keep_nothing", [False, True])
def test_a_second_approve_says_what_happens_next_for_the_state_the_roll_is_in(
    client: TestClient, dataset: Settings, keep_nothing: bool
) -> None:
    name = roll_of(dataset).name
    if keep_nothing:
        clear_keeps(client, dataset)
    else:
        keep_shots(client, dataset)
    body = {"keep_nothing": True} if keep_nothing else {}
    assert client.post(f"/api/rolls/{name}/approve", json=body).status_code == 200

    error = error_of(client.post(f"/api/rolls/{name}/approve", json=body), 409, "already_approved")

    if keep_nothing:
        assert "image-roll upload" not in error["hint"]
        assert "Nothing of this roll goes to Immich" in error["hint"]
        assert f"{REJECT_RETENTION.days} days" in error["hint"]
    else:
        assert f"image-roll upload {name}" in error["hint"]


def test_an_approve_of_a_closed_roll_says_where_its_files_are(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    finish_roll(dataset, name, not_kept=keys_of(dataset, previewed(client, name)[:1]))

    closed = error_of(client.post(f"/api/rolls/{name}/approve", json={}), 409, "already_approved")

    assert "is closed" in closed["message"]
    assert "image-roll upload" not in closed["hint"]
    assert "its kept files are in the library" in closed["hint"]
    assert "not kept are deleted" in closed["hint"]
    assert f"{REJECT_RETENTION.days} days" in closed["hint"]
