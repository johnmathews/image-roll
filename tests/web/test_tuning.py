"""``GET /api/tuning``, ``PUT /api/tuning`` and ``POST /api/tuning/preview``."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_roll.analysis.run import ROLL_RERANKED
from image_roll.analysis.scoring import Candidate, default_tuning, rank_group, roll_scales
from image_roll.catalogue.models import RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web.app import TuningBody
from tests.web.support import Json, add_plain_roll, error_of, events, roll_of

DEFAULTS = default_tuning().as_json()
#: Exposure decides everything and sharpness nothing: the over-exposed frame drops.
EXPOSURE_ONLY = {
    "weights": {
        "sharpness": 0.0,
        "exposure": 1.0,
        "subject_sharpness": 0.0,
        "closed_eyes": 0.0,
        "placement": 0.0,
        "subject_size": 0.0,
        "subject_prominence": 0.0,
        "depth": 0.0,
        "aesthetic": 0.0,
    }
}


def ranking(detail: Json) -> list[list[tuple[int, int | None, float | None]]]:
    """Each group's shots as the response orders them: id, rank and score."""
    return [
        [
            (shot["id"], shot["analysis"]["rank"], shot["analysis"]["score"])
            for shot in group["shots"]
        ]
        for group in detail["groups"]
    ]


def stored(client: TestClient, settings: Settings) -> Json:
    body: Json = client.get(f"/api/rolls/{roll_of(settings).name}").json()
    return body


def test_tuning_reads_the_stored_values_the_defaults_and_the_signals(
    client: TestClient, dataset: Settings
) -> None:
    response = client.get("/api/tuning")

    assert response.status_code == 200
    assert response.json() == {
        "tuning": DEFAULTS,
        "defaults": DEFAULTS,
        "signals": [
            "sharpness",
            "exposure",
            "subject_sharpness",
            "closed_eyes",
            "placement",
            "subject_size",
            "subject_prominence",
            "depth",
            "aesthetic",
        ],
    }
    assert DEFAULTS["weights"] == {
        "sharpness": 0.8,
        "exposure": 0.2,
        "subject_sharpness": 2.4,
        "closed_eyes": 0.1,
        "placement": 0.2,
        "subject_size": 0.0,
        "subject_prominence": 0.2,
        "depth": 0.1,
        "aesthetic": 0.1,
    }


def test_a_write_saves_the_file_reranks_the_roll_and_returns_the_new_order(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    before = stored(client, dataset)

    response = client.put("/api/tuning", json={"tuning": EXPOSURE_ONLY, "roll": roll.name})

    assert response.status_code == 200
    body = response.json()
    expected = {**DEFAULTS, **EXPOSURE_ONLY}
    assert set(body) == {"tuning", "saved", "roll", "groups", "not_scored"}
    assert body["tuning"] == expected
    assert body["saved"] is True
    assert json.loads(dataset.weights_file.read_text()) == expected
    assert client.get("/api/tuning").json()["tuning"] == expected
    # The response is the roll as it is now stored, and the order moved.
    after = stored(client, dataset)
    assert {key: body[key] for key in ("roll", "groups", "not_scored")} == after
    assert ranking(after) != ranking(before)
    assert [g["id"] for g in after["groups"]] == [g["id"] for g in before["groups"]]
    (reranked,) = events(dataset, ROLL_RERANKED)
    assert reranked.actor == "analysis"


def test_a_weight_on_exposure_alone_puts_the_over_exposed_frame_last(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    before = stored(client, dataset)
    clipped = next(
        shot
        for group in before["groups"]
        for shot in group["shots"]
        if "Highlights clipped" in shot["analysis"]["reasons"]
    )

    body = client.put("/api/tuning", json={"tuning": EXPOSURE_ONLY, "roll": roll.name}).json()

    group = next(g for g in body["groups"] if clipped["id"] in [s["id"] for s in g["shots"]])
    assert len(group["shots"]) > 1
    scored = [shot for shot in group["shots"] if shot["analysis"]["rank"] is not None]
    assert scored[-1]["id"] == clipped["id"]
    assert scored[-1]["analysis"]["score"] < scored[0]["analysis"]["score"]


def test_a_write_keeps_what_the_request_leaves_out(client: TestClient, dataset: Settings) -> None:
    client.put("/api/tuning", json={"tuning": {"blur_floor": 0.3, "weights": {"exposure": 0.5}}})

    body = client.put(
        "/api/tuning", json={"tuning": {"similar_distance": 12, "look_alike_similarity": 0.9}}
    ).json()

    assert body == {
        "tuning": {
            "weights": {
                "sharpness": 0.8,
                "exposure": 0.5,
                "subject_sharpness": 2.4,
                "closed_eyes": 0.1,
                "placement": 0.2,
                "subject_size": 0.0,
                "subject_prominence": 0.2,
                "depth": 0.1,
                "aesthetic": 0.1,
            },
            "blur_floor": 0.3,
            "burst_gap_seconds": 2.0,
            "similar_distance": 12,
            "look_alike_similarity": 0.9,
        },
        "saved": True,
    }
    assert events(dataset, ROLL_RERANKED) == []


def test_a_higher_blur_floor_suggests_skipping_more_shots(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)

    def blurred(detail: Json) -> int:
        return sum(
            shot["analysis"]["suggestion_reason"] == "Blurry"
            for group in detail["groups"]
            for shot in group["shots"]
        )

    before = blurred(stored(client, dataset))
    body = client.put("/api/tuning", json={"tuning": {"blur_floor": 0.6}, "roll": roll.name}).json()

    assert blurred(body) > before


def test_a_preview_ranks_with_unsaved_values_and_writes_nothing(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    client.get("/api/tuning")  # the first read writes the file with the defaults
    file_before = dataset.weights_file.read_bytes()
    before = stored(client, dataset)
    events_before = events(dataset)

    response = client.post("/api/tuning/preview", json={"tuning": EXPOSURE_ONLY, "roll": roll.name})

    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is False
    assert body["tuning"] == {**DEFAULTS, **EXPOSURE_ONLY}
    assert ranking(body) != ranking(before)
    assert body["roll"] == before["roll"]
    assert body["not_scored"] == before["not_scored"]
    # Nothing moved on disk or in the catalogue.
    assert dataset.weights_file.read_bytes() == file_before
    assert stored(client, dataset) == before
    assert events(dataset) == events_before
    # What the preview shows is what a write then stores.
    written = client.put("/api/tuning", json={"tuning": EXPOSURE_ONLY, "roll": roll.name}).json()
    assert ranking(written) == ranking(body)


def test_a_preview_with_the_stored_values_is_the_stored_order(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)

    body = client.post("/api/tuning/preview", json={"tuning": {}, "roll": roll.name}).json()

    assert ranking(body) == ranking(stored(client, dataset))


@pytest.mark.parametrize(
    "tuning",
    [
        {},
        EXPOSURE_ONLY,
        {"weights": {"sharpness": 3.0, "exposure": 0.1}},
        {"blur_floor": 0.6},
        {"blur_floor": 0.0, "weights": {"sharpness": 0.0}},
    ],
)
def test_the_preview_and_the_saved_ranking_are_the_groups_ranked_on_the_rolls_scale(
    client: TestClient, dataset: Settings, tuning: Json
) -> None:
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        groups = [
            [Candidate(shot.shot_id, shot.signals, shot.proxy_digest) for shot in group.shots]
            for group in catalogue.list_analysis_groups(roll.id)
        ]
    # Assembled here by hand: every group on one pair of scales, built from the whole roll.
    scales = roll_scales(candidate for members in groups for candidate in members)
    values = TuningBody(**tuning).onto(default_tuning())
    expected = {
        ranking.shot_id: (
            ranking.rank,
            ranking.score,
            {"reject": "skip"}.get(ranking.suggestion.value, ranking.suggestion.value),
            ranking.suggestion_reason,
        )
        for members in groups
        for ranking in rank_group(members, values, scales)
    }
    keys = ("rank", "score", "suggestion", "suggestion_reason")

    def shown(detail: Json) -> dict[int, tuple[Any, ...]]:
        shots = [shot for group in detail["groups"] for shot in group["shots"]]
        shots += [shot for shot in detail["not_scored"] if shot["analysis"] is not None]
        return {shot["id"]: tuple(shot["analysis"][key] for key in keys) for shot in shots}

    request = {"tuning": tuning, "roll": roll.name}
    preview = client.post("/api/tuning/preview", json=request).json()
    saved = client.put("/api/tuning", json=request).json()

    assert len({len(members) for members in groups}) > 1  # singles and a burst
    assert shown(preview) == expected
    assert {**preview, "saved": True} == saved
    assert shown(stored(client, dataset)) == expected


def test_a_preview_works_on_an_approved_roll(client: TestClient, dataset: Settings) -> None:
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")

    response = client.post("/api/tuning/preview", json={"tuning": EXPOSURE_ONLY, "roll": roll.name})

    assert response.status_code == 200
    assert response.json()["roll"]["state"] == "approved"


@pytest.mark.parametrize(
    ("tuning", "names"),
    [
        ({"weights": {"sharpness": -0.1}}, ["weights.sharpness", "-0.1"]),
        ({"weights": {"smile": 1}}, ["weights", "smile", "sharpness", "exposure"]),
        ({"weights": {"sharpness": "high"}}, ["weights.sharpness", "high"]),
        ({"weights": {"sharpness": True}}, ["weights.sharpness"]),
        ({"weights": [0.8, 0.2]}, ["weights"]),
        ({"blur_floor": 7}, ["blur_floor", "7", "1"]),
        ({"blur_floor": -0.01}, ["blur_floor"]),
        ({"burst_gap_seconds": -1}, ["burst_gap_seconds", "-1"]),
        ({"similar_distance": 1.5}, ["similar_distance", "1.5"]),
        ({"similar_distance": 65}, ["similar_distance", "64"]),
        ({"similar_distance": "8"}, ["similar_distance"]),
        ({"look_alike_similarity": 1.5}, ["look_alike_similarity", "1.5", "1"]),
        ({"look_alike_similarity": -0.5}, ["look_alike_similarity", "-0.5"]),
        ({"look_alike_similarity": "0.9"}, ["look_alike_similarity"]),
        ({"sharpness": 1}, ["sharpness"]),
    ],
)
def test_a_value_out_of_range_is_a_422_that_names_the_field_and_writes_nothing(
    client: TestClient, dataset: Settings, tuning: Json, names: list[str]
) -> None:
    roll = roll_of(dataset)
    client.get("/api/tuning")
    file_before = dataset.weights_file.read_bytes()
    before = stored(client, dataset)

    for response in (
        client.put("/api/tuning", json={"tuning": tuning, "roll": roll.name}),
        client.post("/api/tuning/preview", json={"tuning": tuning, "roll": roll.name}),
    ):
        error = error_of(response, 422, "invalid_request")
        for name in names:
            assert name in error["message"]
        assert error["hint"]

    assert dataset.weights_file.read_bytes() == file_before
    assert stored(client, dataset) == before
    assert events(dataset, ROLL_RERANKED) == []


def test_a_number_json_cannot_carry_is_a_422(client: TestClient, dataset: Settings) -> None:
    for literal in ("NaN", "Infinity"):
        response = client.put(
            "/api/tuning",
            content=f'{{"tuning": {{"blur_floor": {literal}}}}}'.encode(),
            headers={"Content-Type": "application/json"},
        )
        error = error_of(response, 422, "invalid_request")
        assert "blur_floor" in error["message"]


@pytest.mark.parametrize("body", [{}, {"roll": "x"}, {"tuning": None}, {"tuning": {}, "more": 1}])
def test_a_write_needs_a_tuning_object(client: TestClient, body: Any) -> None:
    error_of(client.put("/api/tuning", json=body), 422, "invalid_request")


def test_a_preview_needs_a_roll(client: TestClient) -> None:
    error = error_of(
        client.post("/api/tuning/preview", json={"tuning": EXPOSURE_ONLY}), 422, "invalid_request"
    )

    assert "roll" in error["message"]


def test_a_write_for_a_roll_that_cannot_be_reranked_leaves_the_file_alone(
    client: TestClient, dataset: Settings
) -> None:
    client.get("/api/tuning")
    file_before = dataset.weights_file.read_bytes()
    plain = add_plain_roll(dataset)

    unknown = client.put("/api/tuning", json={"tuning": EXPOSURE_ONLY, "roll": "no-such-roll"})
    not_analysed = client.put("/api/tuning", json={"tuning": EXPOSURE_ONLY, "roll": plain.name})
    preview = client.post("/api/tuning/preview", json={"tuning": EXPOSURE_ONLY, "roll": plain.name})

    error_of(unknown, 404, "unknown_roll")
    for response in (not_analysed, preview):
        error = error_of(response, 409, "roll_not_analysed")
        assert plain.name in error["message"]
        assert f"sudo image-roll-analyse {plain.name}" in error["hint"]
    assert dataset.weights_file.read_bytes() == file_before


def test_a_write_for_an_approved_roll_is_a_409_and_leaves_the_file_alone(
    client: TestClient, dataset: Settings
) -> None:
    roll = roll_of(dataset)
    client.get("/api/tuning")
    file_before = dataset.weights_file.read_bytes()
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")

    response = client.put("/api/tuning", json={"tuning": EXPOSURE_ONLY, "roll": roll.name})

    error = error_of(response, 409, "roll_not_reviewable")
    assert roll.name in error["message"]
    assert "approved" in error["message"]
    assert dataset.weights_file.read_bytes() == file_before


def test_a_tuning_file_a_person_broke_is_an_error_that_names_the_file(
    client: TestClient, dataset: Settings
) -> None:
    dataset.weights_file.write_text("{not json")

    error = error_of(client.get("/api/tuning"), 500, "operation_failed")

    assert "10_cull/weights.json" in error["message"]
    assert str(dataset.photos_root) not in error["message"]
    assert "delete the file" in error["hint"]
