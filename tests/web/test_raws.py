"""A shot's RAW file for the Edit view (``docs/api.md`` §4.21)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import time
from typing import Any, NamedTuple

import numpy as np
import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import FileKind
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.progress.record import Phase, RunKind
from image_roll.progress.writer import save_record
from image_roll.promote.promote import promote_roll
from image_roll.render.errors import Why
from image_roll.render.queue import Queue
from image_roll.render.reasons import reason
from image_roll.render.reduced import Ready, ready_picture, reduced_file, write_reduced
from image_roll.retention.remove import remove_roll
from tests.progress.support import a_record
from tests.render.stub import picture, write_tiff
from tests.web.support import Json, error_of, keep_shots, roll_of, stills

NOTHING_YET = {
    "state": "not_asked",
    "analysis": None,
    "reason": None,
    "picture": None,
    "drawing": None,
}


class Raw(NamedTuple):
    """A shot with a RAW file, and what is known about that file."""

    shot_id: int
    roll: str
    sha256: str
    name: str

    @property
    def url(self) -> str:
        return f"/api/shots/{self.shot_id}/raw"


@pytest.fixture
def raw(dataset: Settings) -> Raw:
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        record = next(
            each for each in catalogue.list_files(roll_id=roll.id) if each.kind is FileKind.RAW
        )
    assert record.shot_id is not None
    return Raw(record.shot_id, roll.name, record.sha256, record.rel_path.name)


def make_ready(settings: Settings, raw: Raw, tmp_path: Path) -> Path:
    write_tiff(tmp_path / "render.tif", picture(40, 60))
    path = reduced_file(settings, raw.roll, raw.sha256)
    write_reduced(tmp_path / "render.tif", path, None)
    return path


def state_of(client: TestClient, raw: Raw) -> Json:
    response = client.get(raw.url)
    assert response.status_code == 200, response.text
    answer: Json = response.json()
    return answer


def test_a_raw_nobody_asked_for(client: TestClient, dataset: Settings, raw: Raw) -> None:
    assert state_of(client, raw) == {**NOTHING_YET, "file": raw.name}
    assert not dataset.render_queue.exists()  # Reading asks for nothing.


def test_asking_puts_it_in_the_queue_once(client: TestClient, dataset: Settings, raw: Raw) -> None:
    for _ in range(2):
        response = client.post(raw.url, json={})
        assert response.status_code == 200
        assert response.json()["state"] == "waiting"
    assert [path.name for path in dataset.render_queue.glob("*.request")] == [
        f"{raw.sha256}.{raw.roll}.request"
    ]


def test_the_states_from_waiting_to_ready(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    client.post(raw.url, json={})
    queue = Queue(dataset)
    with queue.at_work():
        assert state_of(client, raw)["state"] == "waiting"
        request = queue.take()
        assert request is not None
        assert state_of(client, raw)["state"] == "preparing"
        make_ready(dataset, raw, tmp_path)
        ready = {
            **NOTHING_YET,
            "state": "ready",
            "file": raw.name,
            "picture": {"url": f"{raw.url}/picture", "width": 60, "height": 40},
        }
        # Ready as soon as the picture is there, whatever the queue still says.
        first = state_of(client, raw)
        assert first.pop("drawing") is not None  # tests/web/test_raw_drawing.py
        assert {**first, "drawing": None} == ready
        queue.done(request)
    assert state_of(client, raw)["state"] == "ready"


def test_one_that_is_ready_is_not_asked_for_again(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    assert client.post(raw.url, json={}).json()["state"] == "ready"
    assert not dataset.render_queue.exists()


def test_it_says_how_far_the_analysis_is_that_it_waits_for(
    client: TestClient, dataset: Settings, raw: Raw
) -> None:
    now = datetime.now(UTC)
    ingest = a_record(started_at=now, updated_at=now)
    analysis = a_record(
        run_id="20261213T100000Z-analysis-000001",
        kind=RunKind.ANALYSIS,
        roll="2026-12-12_other_01",
        started_at=now,
        updated_at=now,
        phase=Phase.ANALYSING,
        files_done=4,
        files_total=10,
    )
    dataset.progress_dir.mkdir(parents=True, exist_ok=True)
    client.post(raw.url, json={})
    save_record(dataset.progress_dir, ingest)
    assert state_of(client, raw)["state"] == "waiting"
    save_record(dataset.progress_dir, analysis)
    answer = state_of(client, raw)
    assert answer["state"] == "waiting_for_analysis"
    assert answer["analysis"] == {
        "roll": "2026-12-12_other_01",
        "done": 4,
        "total": 10,
        "eta_seconds": None,
    }


def test_an_analysis_that_died_is_not_waited_for(
    client: TestClient, dataset: Settings, raw: Raw
) -> None:
    long_ago = datetime.now(UTC) - timedelta(hours=1)
    dead = a_record(
        kind=RunKind.ANALYSIS,
        started_at=long_ago,
        updated_at=long_ago,
        phase=Phase.ANALYSING,
    )
    dataset.progress_dir.mkdir(parents=True, exist_ok=True)
    save_record(dataset.progress_dir, dead)
    client.post(raw.url, json={})
    answer = state_of(client, raw)
    assert (answer["state"], answer["analysis"]) == ("waiting", None)


def test_one_that_gets_ready_between_two_looks_is_ready(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The picture comes first and the request goes after it, so between them it is ready."""

    def look(self: Queue, roll: str, sha256: str) -> None:
        make_ready(dataset, raw, tmp_path)

    monkeypatch.setattr(Queue, "look", look)
    assert state_of(client, raw)["state"] == "ready"


def test_a_dataset_that_is_not_mounted_is_told_and_the_request_waits(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    away = dataset.previews.rename(tmp_path / "away")
    answer = client.post(raw.url, json={}).json()
    assert (answer["state"], answer["reason"]["code"]) == ("failed", "disk")
    assert "dataset is mounted" in answer["reason"]["hint"]
    away.rename(dataset.previews)
    assert state_of(client, raw)["state"] == "waiting"


def test_a_failure_says_why_in_plain_words_and_can_be_asked_for_again(
    client: TestClient, dataset: Settings, raw: Raw
) -> None:
    client.post(raw.url, json={})
    queue = Queue(dataset)
    with queue.at_work():
        request = queue.take()
        assert request is not None
        queue.fail(request, Why.MEMORY)
    answer = state_of(client, raw)
    assert answer["state"] == "failed"
    assert answer["reason"] == {
        "code": "memory",
        "message": f"Couldn't prepare {raw.name}: the server most likely ran out of memory.",
        "hint": "Try again.",
    }
    again = client.post(raw.url, json={}).json()
    assert (again["state"], again["reason"]) == ("waiting", None)


@pytest.mark.parametrize("why", list(Why))
def test_every_reason_says_what_and_what_to_do_without_a_path(why: Why) -> None:
    words = reason(why, "IMG_0001.RAF")
    assert words.message.startswith("Couldn't prepare IMG_0001.RAF: ")
    assert words.message.endswith(".")
    assert words.hint.endswith(".")
    assert "/mnt" not in words.message + words.hint


def test_a_request_no_service_starts_is_told(
    client: TestClient, raw: Raw, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post(raw.url, json={})
    now = time()
    monkeypatch.setattr("image_roll.render.queue.time", lambda: now + 1000)
    answer = state_of(client, raw)
    assert (answer["state"], answer["reason"]["code"]) == ("failed", "not_started")


# --- the picture ---------------------------------------------------------------------------


def test_the_picture_comes_byte_for_byte_with_the_caches_rules(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    path = make_ready(dataset, raw, tmp_path)
    response = client.get(state_of(client, raw)["picture"]["url"])
    assert response.status_code == 200
    assert response.content == path.read_bytes()
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "private, no-cache"
    shown = np.frombuffer(response.content[16:], dtype="<u2").reshape(40, 60, 3)
    assert np.array_equal(shown, picture(40, 60))

    etag = response.headers["etag"]
    same = client.get(f"{raw.url}/picture", headers={"If-None-Match": etag})
    assert (same.status_code, same.content, same.headers["etag"]) == (304, b"", etag)
    os.utime(path, (1, 1))
    assert client.get(f"{raw.url}/picture", headers={"If-None-Match": etag}).status_code == 200


def test_a_picture_that_is_not_ready_is_404(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    error_of(client.get(f"{raw.url}/picture"), 404, "raw_not_ready")
    path = make_ready(dataset, raw, tmp_path)
    path.write_bytes(path.read_bytes()[:-1])  # Cut short.
    error_of(client.get(f"{raw.url}/picture"), 404, "raw_not_ready")
    assert state_of(client, raw)["state"] == "not_asked"


def test_a_roll_cleaned_up_while_its_picture_is_asked_for_is_not_ready(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_ready(dataset, raw, tmp_path)

    def ready_then_gone(*args: Any) -> Ready | None:
        ready = ready_picture(*args)
        path.unlink()
        return ready

    monkeypatch.setattr("image_roll.web.raws.ready_picture", ready_then_gone)
    error_of(client.get(f"{raw.url}/picture"), 404, "raw_not_ready")
    assert not path.exists()


def test_a_link_out_of_the_cache_is_never_served(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    path = make_ready(dataset, raw, tmp_path)
    path.rename(tmp_path / "outside")
    path.symlink_to(tmp_path / "outside")
    assert state_of(client, raw)["state"] == "not_asked"
    error_of(client.get(f"{raw.url}/picture"), 404, "raw_not_ready")


# --- what is refused -----------------------------------------------------------------------


def refused(client: TestClient, url: str, status: int, code: str) -> None:
    error_of(client.get(url), status, code)
    error_of(client.post(url, json={}), status, code)
    error_of(client.get(f"{url}/picture"), status, code)


def test_a_shot_without_a_raw_is_refused(client: TestClient, dataset: Settings) -> None:
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        without = next(
            shot_id
            for shot_id in stills(dataset, 20)
            if all(f.kind is not FileKind.RAW for f in catalogue.list_files(shot_id=shot_id))
        )
    refused(client, f"/api/shots/{without}/raw", 409, "no_raw_file")
    assert not dataset.render_queue.exists()


def test_a_shot_nobody_knows_is_404(client: TestClient) -> None:
    for number in (999_999, 0, 2**70):
        assert client.get(f"/api/shots/{number}/raw").status_code in (404, 422)
        assert client.post(f"/api/shots/{number}/raw", json={}).status_code in (404, 422)


def test_a_roll_past_review_is_refused_even_with_its_picture_there(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    make_ready(dataset, raw, tmp_path)
    keep_shots(client, dataset, [raw.shot_id])
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        promote_roll(catalogue, dataset, raw.roll)
    refused(client, raw.url, 409, "roll_not_reviewable")


def test_a_removed_roll_takes_its_requests_and_pictures_along(
    client: TestClient, dataset: Settings, raw: Raw, tmp_path: Path
) -> None:
    client.post(raw.url, json={})
    path = make_ready(dataset, raw, tmp_path)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        remove_roll(catalogue, dataset, raw.roll)
    assert not path.exists()
    assert list(dataset.render_queue.glob("*.request")) == []
    assert client.get(raw.url).status_code == 404


def test_asking_takes_json_only(client: TestClient, raw: Raw) -> None:
    assert client.post(raw.url).status_code in (415, 422)
    assert client.post(raw.url, content="{}").status_code == 415
    assert client.post(raw.url, json={"priority": 1}).status_code == 422


def test_a_queue_that_cannot_be_written_says_so(
    client: TestClient, dataset: Settings, raw: Raw
) -> None:
    dataset.render_queue.write_text("in the way")
    response = client.post(raw.url, json={})
    assert response.status_code >= 500
    assert "Couldn't ask for the RAW file" in response.json()["error"]["message"]
