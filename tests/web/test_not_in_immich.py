"""What the API says of a roll's kept files Immich does not hold (``docs/api.md`` §4.2.2)."""

from __future__ import annotations

from pathlib import PurePosixPath

from fastapi.testclient import TestClient

from image_roll.catalogue.models import RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import READY_MARKER, promote_roll
from image_roll.upload.archive import archive_roll
from image_roll.upload.close import close_roll
from tests.support.decisions import keep_all_but
from tests.web.support import Json, roll_of

REASON = "discovered unknown file: useless file"


def roll_objects(client: TestClient, name: str) -> list[Json]:
    """The roll as the list gives it and as its own page gives it."""
    (listed,) = [roll for roll in client.get("/api/rolls").json()["rolls"] if roll["name"] == name]
    return [listed, client.get(f"/api/rolls/{name}").json()["roll"]]


def upload_leaving_out(settings: Settings, name: str, count: int, *, close: bool) -> list[str]:
    """Keep every shot, promote, and record an upload in which immich-go left the roll's
    first ``count`` files out: what upload does after a clean run, without immich-go.
    Archives the roll, and closes it when ``close``. Returns the paths left out."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(name)
        keep_all_but(catalogue, roll.id)
        promote_roll(catalogue, settings, name)
        folder = settings.outbox / name
        (folder / READY_MARKER).unlink()
        folder.rename(settings.done / name)
        for shot in catalogue.list_shots(roll.id):
            catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="upload")
        left_out = catalogue.list_files(roll_id=roll.id)[:count]
        catalogue.record_upload(
            roll.id,
            {record.id: REASON for record in left_out},
            actor="upload",
            action="upload_succeeded",
        )
        archive_roll(catalogue, settings, name)
        if close:
            close_roll(catalogue, settings, name)
        assert catalogue.get_roll(name).state is (RollState.CLOSED if close else RollState.UPLOADED)
    return [str(record.rel_path) for record in left_out]


def test_a_roll_before_its_upload_has_no_list_of_files_not_in_immich(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    for roll in roll_objects(client, name):
        assert roll["not_in_immich"] is None
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        keep_all_but(catalogue, roll_of(dataset).id)

    approved = client.post(f"/api/rolls/{name}/approve", json={}).json()["roll"]

    assert approved["state"] == "approved"
    assert approved["not_in_immich"] is None


def test_an_uploaded_roll_lists_the_files_immich_go_left_out(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    (path,) = upload_leaving_out(dataset, name, 1, close=False)

    listing = client.get("/api/rolls")
    page = client.get(f"/api/rolls/{name}")

    for response in (listing, page):
        assert response.status_code == 200
        assert str(dataset.photos_root) not in response.text  # never an absolute path
    for roll in roll_objects(client, name):
        assert roll["state"] == "uploaded"
        (listed,) = roll["not_in_immich"]["files"]
        assert roll["not_in_immich"]["count"] == 1
        assert listed["path"] == path
        assert listed["reason"] == REASON
        library = PurePosixPath(listed["library_path"])
        assert library.parts[0] == "library"
        assert library.name == PurePosixPath(path).name
        assert (dataset.photos_root / library).is_file()


def test_a_closed_roll_keeps_its_list_in_catalogue_order(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    paths = upload_leaving_out(dataset, name, 3, close=True)

    for roll in roll_objects(client, name):
        assert roll["state"] == "closed"
        assert roll["not_in_immich"]["count"] == 3
        assert [listed["path"] for listed in roll["not_in_immich"]["files"]] == paths


def test_an_upload_that_left_nothing_out_says_so_with_an_empty_list(
    client: TestClient, dataset: Settings
) -> None:
    name = roll_of(dataset).name
    upload_leaving_out(dataset, name, 0, close=True)

    for roll in roll_objects(client, name):
        assert roll["not_in_immich"] == {"count": 0, "files": []}
