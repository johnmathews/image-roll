"""How many kept photos of a roll are ready to edit (``docs/api.md`` §4.23)."""

from __future__ import annotations

import errno
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import FileKind
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import promote_roll
from image_roll.quiet_hours import QuietHours
from image_roll.render import ahead as ahead_module
from image_roll.render import reduced as reduced_module
from image_roll.render.errors import Why
from image_roll.render.queue import Queue
from image_roll.render.reduced import reduced_file, write_reduced
from image_roll.web.app import create_app
from tests.render.stub import picture, write_tiff
from tests.web.support import Json, error_of, keep_shots, logged_in, roll_of, shots_of


@pytest.fixture(autouse=True)
def _any_disk_at_any_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ahead_module, "ROOM_FOR_A_CARD", 0)
    monkeypatch.setattr(ahead_module, "ROOM_BESIDE_THE_CATALOGUE", 0)


@pytest.fixture
def dataset(dataset: Settings) -> Settings:
    return replace(dataset, quiet_hours=QuietHours.read("none"))


@pytest.fixture
def raws(dataset: Settings) -> dict[int, str]:
    """The checksum of each shot's RAW file, for the shots that have one."""
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        files = catalogue.list_files(roll_id=roll_of(dataset).id)
    found = {f.shot_id: f.sha256 for f in files if f.kind is FileKind.RAW and f.shot_id}
    assert 3 <= len(found) < len(shots_of(dataset))
    return found


def make_ready(settings: Settings, sha256: str, tmp_path: Path) -> None:
    write_tiff(tmp_path / "render.tif", picture(40, 60))
    target = reduced_file(settings, roll_of(settings).name, sha256)
    write_reduced(tmp_path / "render.tif", target, None)


def ask(client: TestClient, settings: Settings) -> httpx.Response:
    response: httpx.Response = client.get(f"/api/rolls/{roll_of(settings).name}/ready-to-edit")
    return response


def count(client: TestClient, settings: Settings) -> Json:
    response = ask(client, settings)
    assert response.status_code == 200, response.text
    answer: Json = response.json()
    return answer


def test_it_counts_the_kept_shots_with_a_raw_as_edit_opens_them(
    client: TestClient, dataset: Settings, raws: dict[int, str], tmp_path: Path
) -> None:
    keep_shots(client, dataset)  # Videos and shots without a RAW among them.
    nothing_else = {"given_up": 0, "waits_until": None, "held_up_by": None}
    assert count(client, dataset) == {"ready": 0, "of": len(raws), **nothing_else}
    first, second, *_ = raws.values()
    make_ready(dataset, first, tmp_path)
    make_ready(dataset, second, tmp_path)
    reduced_file(dataset, roll_of(dataset).name, second).write_bytes(b"half a pic")

    states = [client.get(f"/api/shots/{shot}/raw").json()["state"] for shot in raws]

    assert states.count("ready") == 1
    assert count(client, dataset) == {"ready": 1, "of": len(raws), **nothing_else}


def test_without_a_kept_raw_the_answer_is_null(
    client: TestClient, dataset: Settings, raws: dict[int, str]
) -> None:
    keep_shots(client, dataset, [shot.id for shot in shots_of(dataset) if shot.id not in raws])
    response = ask(client, dataset)
    assert (response.status_code, response.text) == (200, "null")


def test_past_review_the_answer_is_null(
    client: TestClient, dataset: Settings, raws: dict[int, str]
) -> None:
    keep_shots(client, dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        promote_roll(catalogue, dataset, roll_of(dataset).name)
    assert count(client, dataset) is None


def test_with_the_work_switched_off_the_answer_is_null(
    client: TestClient, dataset: Settings, raws: dict[int, str]
) -> None:
    keep_shots(client, dataset)
    with logged_in(create_app(replace(dataset, prepare_ahead=False))) as off:
        assert count(off, dataset) is None
        error_of(off.get("/api/rolls/nowhere/ready-to-edit"), 404, "unknown_roll")


def test_an_unknown_roll_is_a_404(client: TestClient) -> None:
    error_of(client.get("/api/rolls/nowhere/ready-to-edit"), 404, "unknown_roll")


def test_the_end_of_the_quiet_hours_has_the_offset_of_the_owner(
    client: TestClient, dataset: Settings, raws: dict[int, str]
) -> None:
    keep_shots(client, dataset)
    now = datetime.now(ZoneInfo("Etc/GMT-1"))  # One hour east of UTC, for all its name.
    hours = f"{now - timedelta(hours=1):%H:%M}-{now + timedelta(hours=1):%H:%M}"
    quiet = replace(dataset, quiet_hours=QuietHours.read(hours, "Etc/GMT-1"))
    with logged_in(create_app(quiet)) as at_night:
        until = count(at_night, dataset)["waits_until"]
    end = quiet.quiet_hours.until()
    assert end is not None and until == end.isoformat() and until.endswith("+01:00")


def test_what_holds_it_up_comes_by_its_code(
    client: TestClient, dataset: Settings, raws: dict[int, str]
) -> None:
    keep_shots(client, dataset)
    Queue(dataset).pause(Why.PROGRAM)
    assert count(client, dataset)["held_up_by"] == "program"


def test_a_dataset_that_is_away_is_an_error_and_no_count(
    client: TestClient, dataset: Settings, raws: dict[int, str], tmp_path: Path
) -> None:
    keep_shots(client, dataset)
    away = dataset.previews.rename(tmp_path / "away")
    error = error_of(ask(client, dataset), 503, "dataset_not_ready")
    assert "10_cull/previews" in error["message"] and str(tmp_path) not in error["message"]
    assert "dataset is mounted" in error["hint"]
    away.rename(dataset.previews)
    dataset.catalogue_db.unlink()
    error_of(client.get("/api/rolls/any/ready-to-edit"), 503, "dataset_not_ready")


def test_a_disk_that_fails_is_an_error_and_no_count(
    client: TestClient,
    dataset: Settings,
    raws: dict[int, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keep_shots(client, dataset)
    shot, sha256 = next(iter(raws.items()))
    make_ready(dataset, sha256, tmp_path)

    def failing(*_: Any) -> Any:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(reduced_module, "_size_in", failing)
    error = error_of(ask(client, dataset), 503, "dataset_not_ready")
    assert "Input/output error" in error["message"]
    # Edit asks for such a photo, as before.
    assert client.get(f"/api/shots/{shot}/raw").json()["state"] == "not_asked"
