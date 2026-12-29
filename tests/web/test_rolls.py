"""``GET /api/health``, ``GET /api/rolls`` and ``GET /api/rolls/{name}``."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path, PurePosixPath

import pytest
from fastapi.testclient import TestClient

import image_roll
from image_roll.analysis.models import MODEL_FILES
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    FileKind,
    FileMetadata,
    FileRecord,
    RollState,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.build import DEMO_SHOTS
from image_roll.web.app import create_app
from image_roll.web.payloads import format_label, video_resolution
from tests.demo.support import new_settings
from tests.web.support import BASE_URL, Json, add_plain_roll, all_shots, error_of, roll_of, shots_of

# --- health --------------------------------------------------------------------------------


def test_health_says_the_server_is_up(reader: TestClient) -> None:
    response = reader.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": image_roll.__version__,
        "dataset_ready": True,
        # The demo dataset has no model files: each is listed, and the server is still ok.
        "models_not_ready": [entry.name for entry in MODEL_FILES],
        "writes_in_progress": 0,
    }


def test_health_lists_the_model_files_missing_or_of_the_wrong_size(tmp_path: Path) -> None:
    settings = replace(new_settings(tmp_path / "photos"), models_dir_override=tmp_path / "models")
    settings.models_dir.mkdir()
    for entry in MODEL_FILES:
        # The right size and not the right bytes: health reads sizes and hashes nothing.
        with (settings.models_dir / entry.name).open("wb") as sparse:
            sparse.truncate(entry.size)
    first, second = MODEL_FILES[0], MODEL_FILES[1]
    (settings.models_dir / first.name).unlink()
    with (settings.models_dir / second.name).open("r+b") as short:
        short.truncate(second.size - 1)

    with TestClient(create_app(settings), base_url=BASE_URL) as client:
        body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["models_not_ready"] == [first.name, second.name]


def test_health_with_every_model_file_present_lists_none(tmp_path: Path) -> None:
    settings = replace(new_settings(tmp_path / "photos"), models_dir_override=tmp_path / "models")
    settings.models_dir.mkdir()
    for entry in MODEL_FILES:
        with (settings.models_dir / entry.name).open("wb") as sparse:
            sparse.truncate(entry.size)

    with TestClient(create_app(settings), base_url=BASE_URL) as client:
        assert client.get("/api/health").json()["models_not_ready"] == []


def test_health_on_a_dataset_that_is_not_set_up_creates_nothing(tmp_path: Path) -> None:
    settings = new_settings(tmp_path / "photos")

    with TestClient(create_app(settings), base_url=BASE_URL) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["dataset_ready"] is False
    assert not settings.photos_root.exists()


def test_a_dataset_with_no_catalogue_is_a_503_that_says_to_run_init(tmp_path: Path) -> None:
    settings = new_settings(tmp_path / "photos")

    with TestClient(create_app(settings), base_url=BASE_URL) as client:
        responses = [
            client.get("/api/rolls"),
            client.get("/api/rolls/anything"),
            client.get("/api/shots/1"),
            client.get("/api/shots/1/preview"),
            client.put("/api/shots/1/decision", json={"decision": "keep"}),
            client.post("/api/rolls/anything/undo", json={}),
            client.post("/api/rolls/anything/approve", json={}),
            client.get("/api/tuning"),
            client.put("/api/tuning", json={"tuning": {"blur_floor": 0.1}}),
            client.post("/api/tuning/preview", json={"tuning": {}, "roll": "anything"}),
        ]

    for response in responses:
        error = error_of(response, 503, "dataset_not_ready")
        assert "10_cull/catalogue.db" in error["message"]
        assert str(settings.photos_root) not in response.text
        assert "image-roll init" in error["hint"]
    # No request made the catalogue: on a dataset whose mount is down it would land underneath.
    assert not settings.photos_root.exists()


# --- the roll list -------------------------------------------------------------------------


def test_rolls_lists_the_demo_roll_with_its_state_and_counts(
    reader: TestClient, shared: Settings
) -> None:
    roll = roll_of(shared)

    response = reader.get("/api/rolls")

    assert response.status_code == 200
    (listed,) = response.json()["rolls"]
    videos = sum(1 for shot in shots_of(shared) if shot.shape is ShotShape.VIDEO)
    assert listed == {
        "name": roll.name,
        "source": "demo",
        "state": "analysed",
        "reviewable": True,
        "created_at": roll.created_at.isoformat(),
        "counts": {
            "shots": len(DEMO_SHOTS),
            "kept": 0,
            "not_kept": len(DEMO_SHOTS),
            "not_viewed": len(DEMO_SHOTS) - 9,
            "deleted": 0,
            "videos": videos,
        },
        "upload": {"status": "none", "reason": None},
        "closed": False,
        "retention_days": REJECT_RETENTION.days,
        "set_aside": None,
        "not_in_immich": None,
        "finished_photos": None,
    }
    assert videos >= 2


def test_rolls_come_newest_first_and_count_decisions(client: TestClient, dataset: Settings) -> None:
    demo = roll_of(dataset)
    newer = add_plain_roll(dataset, shots=3)
    first, second, third = (shot.id for shot in shots_of(dataset)[:3])
    client.put(f"/api/shots/{first}/decision", json={"decision": "keep"})
    client.put(f"/api/shots/{second}/decision", json={"decision": "keep"})
    client.put(f"/api/shots/{third}/decision", json={"decision": "keep"})
    client.put(f"/api/shots/{third}/decision", json={"decision": "undecided"})

    rolls = client.get("/api/rolls").json()["rolls"]

    assert [roll["name"] for roll in rolls] == [newer.name, demo.name]
    assert rolls[0]["state"] == "ingested"
    assert rolls[0]["counts"] == {
        "shots": 3,
        "kept": 0,
        "not_kept": 3,
        "not_viewed": 3,
        "deleted": 0,
        "videos": 0,
    }
    counts = rolls[1]["counts"]
    assert (counts["kept"], counts["deleted"]) == (2, 0)
    assert counts["not_kept"] == counts["shots"] - 2


@pytest.mark.parametrize(
    ("marker", "text", "status", "reason_holds"),
    [
        ("READY", "Roll promoted.\n", "ready", None),
        ("UPLOADING", "Started 2026-12-12T01:00:00Z, pid 4242\n", "uploading", "UPLOADING"),
        (
            "FAILED",
            "Reason: immich-go exited with code 1.\nExit code: 1\n",
            "failed",
            "immich-go exited with code 1",
        ),
        (None, "", "none", "promote did not finish"),
    ],
)
def test_the_upload_status_comes_from_the_marker_in_the_outbox(
    client: TestClient,
    dataset: Settings,
    marker: str | None,
    text: str,
    status: str,
    reason_holds: str | None,
) -> None:
    roll = roll_of(dataset)
    folder = dataset.outbox / roll.name
    folder.mkdir()
    if marker is not None:
        (folder / marker).write_text(text)

    upload = client.get("/api/rolls").json()["rolls"][0]["upload"]

    assert upload["status"] == status
    reason: str | None = upload["reason"]
    if reason_holds is None:
        assert reason is None
    else:
        assert reason is not None
        assert reason_holds in reason
        if status in ("failed", "uploading"):
            assert reason[0].isupper()
        if status == "failed":
            assert f"image-roll upload {roll.name} --retry" in reason
    # The roll's own page says the same.
    assert client.get(f"/api/rolls/{roll.name}").json()["roll"]["upload"] == upload


@pytest.mark.parametrize("place", ["outbox", "done"])
def test_an_upload_that_finished_and_was_not_recorded_shows_the_command_that_finishes_it(
    client: TestClient, dataset: Settings, place: str
) -> None:
    """UPLOADED is in the folder and the roll is still approved: the record did not finish."""
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        catalogue.set_roll_state(roll.id, RollState.APPROVED, actor="test")
    folder = (dataset.outbox if place == "outbox" else dataset.done) / roll.name
    folder.mkdir()
    (folder / "UPLOADED").write_text("Upload of the roll finished.\n")

    upload = client.get("/api/rolls").json()["rolls"][0]["upload"]

    assert upload["status"] == "uploading"
    assert upload["reason"].startswith("Its upload finished")
    assert f"image-roll upload {roll.name}" in upload["reason"]
    assert "--retry" not in upload["reason"]


# --- one roll ------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def detail(reader: TestClient, shared: Settings) -> Json:
    response = reader.get(f"/api/rolls/{roll_of(shared).name}")
    assert response.status_code == 200
    body: Json = response.json()
    return body


def test_a_roll_carries_its_summary_and_how_much_can_be_undone(
    detail: Json, reader: TestClient
) -> None:
    (listed,) = reader.get("/api/rolls").json()["rolls"]

    assert set(detail) == {"roll", "groups", "not_scored"}
    assert detail["roll"] == {**listed, "undoable": 0, "redoable": 0, "cannot_be_finished": []}


def test_groups_come_in_display_order_with_kind_time_and_pick(
    detail: Json, shared: Settings
) -> None:
    roll = roll_of(shared)
    shots = shots_of(shared)
    videos = {shot.id for shot in shots if shot.shape is ShotShape.VIDEO}
    with Catalogue.open(shared.catalogue_db) as catalogue:
        stored = catalogue.list_analysis_groups(roll.id)
    # Each video sits alone in a group after the photos' groups, and the sheet leaves it out.
    assert [{r.shot_id for r in g.shots} for g in stored[-len(videos) :]] == [
        {video} for video in sorted(videos)
    ]
    stored = stored[: -len(videos)]
    times = {shot.id: shot.capture_time for shot in shots}

    groups = detail["groups"]

    assert [group["position"] for group in groups] == list(range(len(stored)))
    assert [group["id"] for group in groups] == [group.id for group in stored]
    assert [group["kind"] for group in groups] == [group.kind.value for group in stored]
    assert {group["kind"] for group in groups} == {"burst", "similar", "single"}
    for group, expected in zip(groups, stored, strict=True):
        assert set(group) == {"id", "position", "kind", "capture_time", "pick_shot_id", "shots"}
        pick = expected.pick
        assert group["pick_shot_id"] == (None if pick is None else pick.shot_id)
        earliest = min(
            (time for result in expected.shots if (time := times[result.shot_id]) is not None),
            default=None,
        )
        assert group["capture_time"] == (None if earliest is None else earliest.isoformat())
        assert {shot["id"] for shot in group["shots"]} == {r.shot_id for r in expected.shots}


def test_shots_in_a_group_come_best_first_then_those_with_no_score(detail: Json) -> None:
    ranked_groups = 0
    for group in detail["groups"]:
        ranks = [shot["analysis"]["rank"] for shot in group["shots"]]
        scored = [rank for rank in ranks if rank is not None]
        assert scored == list(range(1, len(scored) + 1))
        assert ranks == scored + [None] * (len(ranks) - len(scored))
        scores = [shot["analysis"]["score"] for shot in group["shots"][: len(scored)]]
        assert scores == sorted(scores, reverse=True)
        assert all(0 <= score <= 100 for score in scores)
        unscored = [shot["analysis"]["position"] for shot in group["shots"][len(scored) :]]
        assert unscored == sorted(unscored)
        ranked_groups += len(scored) > 1
        if group["pick_shot_id"] is not None:
            picks = [s["id"] for s in group["shots"] if s["analysis"]["suggestion"] == "pick"]
            assert picks == [group["pick_shot_id"]]
    assert ranked_groups >= 4


def test_every_shot_is_listed_once_with_a_stable_frame_number(
    detail: Json, shared: Settings
) -> None:
    expected = {shot.id: number for number, shot in enumerate(shots_of(shared), start=1)}

    listed = all_shots(detail)

    assert {shot["id"]: shot["frame"] for shot in listed} == expected
    assert len(listed) == len(expected)


def test_a_shot_carries_what_the_contact_sheet_draws(detail: Json, shared: Settings) -> None:
    by_id = {shot.id: shot for shot in shots_of(shared)}

    for listed in all_shots(detail):
        shot = by_id[listed["id"]]
        assert set(listed) == {
            "id",
            "key",
            "name",
            "frame",
            "shape",
            "decision",
            "rating",
            "viewed",
            "edited_pictures",
            "edited",
            "outcome",
            "capture_time",
            "format_label",
            "formats",
            "duration_seconds",
            "resolution",
            "analysis",
            "thumb_url",
            "preview_url",
        }
        assert listed["key"] == shot.key
        assert listed["name"] == shot.key.rsplit("/", 1)[-1]
        assert listed["shape"] == shot.shape.value
        assert listed["decision"] == shot.decision.value
        assert listed["rating"] == shot.rating
        assert listed["edited"] is False
        assert listed["outcome"] is None  # the roll is under review
        assert listed["capture_time"] == (
            None if shot.capture_time is None else shot.capture_time.isoformat()
        )


def test_format_labels_cover_every_shape(detail: Json) -> None:
    labels: dict[str, set[str]] = {}
    for shot in all_shots(detail):
        labels.setdefault(shot["shape"], set()).add(shot["format_label"])
        kinds = [entry["kind"] for entry in shot["formats"]]
        assert all(set(entry) == {"kind", "format"} for entry in shot["formats"])
        if shot["shape"] == "raw+rendered":
            assert {"raw", "rendered"} <= set(kinds)

    assert labels["raw+rendered"] == {"RAW+JPG"}
    assert labels["raw"] == {"RAW"}
    assert labels["rendered"] == {"JPG", "HEIC"}
    assert labels["live_photo"] == {"JPG+MOV"}
    assert labels["video"] == {"MOV"}
    assert labels["other"] == {"BIN"}


def test_the_sidecar_is_in_formats_and_left_out_of_the_label(detail: Json) -> None:
    with_sidecar = [
        shot
        for shot in all_shots(detail)
        if any(entry["kind"] == "sidecar" for entry in shot["formats"])
    ]

    assert len(with_sidecar) == 1
    assert with_sidecar[0]["format_label"] == "RAW+JPG"
    assert {"kind": "sidecar", "format": "xmp"} in with_sidecar[0]["formats"]


def test_videos_are_listed_apart_with_a_poster_or_its_reason_and_never_a_score(
    detail: Json,
) -> None:
    not_scored = detail["not_scored"]
    grouped = [shot for group in detail["groups"] for shot in group["shots"]]

    assert len(not_scored) == 2
    assert {shot["shape"] for shot in not_scored} == {"video"}
    assert not any(shot["shape"] == "video" for shot in grouped)
    assert [shot["frame"] for shot in not_scored] == sorted(shot["frame"] for shot in not_scored)
    for shot in not_scored:
        analysis = shot["analysis"]
        assert (
            analysis["rank"],
            analysis["score"],
            analysis["reasons"],
            analysis["suggestion"],
            analysis["suggestion_reason"],
        ) == (None, None, [], "none", None)
        assert shot["duration_seconds"] > 0
        assert shot["resolution"] == {"width": 1920, "height": 1080}
    # The demo's first video is a clip PyAV wrote. The second is a stand-in no decoder reads.
    poster, standin = not_scored
    assert poster["analysis"]["has_preview"] is True
    assert poster["analysis"]["no_preview_reason"] is None
    assert poster["thumb_url"] == f"/api/shots/{poster['id']}/preview?size=thumb"
    assert poster["preview_url"] == f"/api/shots/{poster['id']}/preview?size=preview"
    assert standin["analysis"]["has_preview"] is False
    assert standin["thumb_url"] is None and standin["preview_url"] is None
    assert standin["analysis"]["no_preview_reason"].startswith(
        f"{standin['name']}.MOV could not be read: "
    )
    # A Live Photo's clip gives it a duration too. A still has none, and no resolution.
    assert all(
        (shot["duration_seconds"] is not None) == (shot["shape"] == "live_photo")
        for shot in grouped
    )
    assert all(shot["resolution"] is None for shot in grouped)


def _video(metadata: FileMetadata, kind: FileKind = FileKind.VIDEO) -> FileRecord:
    return FileRecord(
        id=1,
        roll_id=1,
        shot_id=1,
        rel_path=PurePosixPath("clip.MOV"),
        size=1,
        sha256="0" * 64,
        kind=kind,
        format="mov",
        stage=Stage.INBOX,
        metadata=metadata,
    )


@pytest.mark.parametrize(
    ("rotation", "shown"),
    [
        (None, (3840, 2160)),
        (0, (3840, 2160)),
        (90, (2160, 3840)),  # a phone's portrait clip
        (180, (3840, 2160)),
        (270, (2160, 3840)),
        (-90, (2160, 3840)),
    ],
)
def test_a_videos_resolution_is_its_size_as_shown(
    rotation: int | None, shown: tuple[int, int]
) -> None:
    extra = {} if rotation is None else {"Rotation": rotation}
    record = _video(FileMetadata(width=3840, height=2160, extra=extra))

    assert video_resolution([record]) == {"width": shown[0], "height": shown[1]}


def test_a_video_with_no_size_in_its_metadata_has_no_resolution() -> None:
    assert video_resolution([_video(FileMetadata(width=3840))]) is None
    assert video_resolution([_video(FileMetadata(width=4, height=3), FileKind.RENDERED)]) is None
    assert video_resolution([]) is None


def test_analysis_carries_score_reasons_suggestion_and_preview_state(detail: Json) -> None:
    grouped = [shot for group in detail["groups"] for shot in group["shots"]]

    for shot in grouped:
        analysis = shot["analysis"]
        assert set(analysis) == {
            "position",
            "rank",
            "score",
            "reasons",
            "suggestion",
            "suggestion_reason",
            "has_preview",
            "no_preview_reason",
        }
        if analysis["has_preview"]:
            assert shot["thumb_url"] == f"/api/shots/{shot['id']}/preview?size=thumb"
            assert shot["preview_url"] == f"/api/shots/{shot['id']}/preview?size=preview"
            assert analysis["no_preview_reason"] is None
        else:
            assert shot["thumb_url"] is None
            assert shot["preview_url"] is None
            assert analysis["no_preview_reason"]
            assert analysis["score"] is None
    assert any("Highlights clipped" in shot["analysis"]["reasons"] for shot in grouped)
    # The wire word for the suggestion is "skip": the stored one is still ``reject``.
    assert {shot["analysis"]["suggestion"] for shot in grouped} == {"pick", "skip", "none"}
    skips = {
        shot["analysis"]["suggestion_reason"]
        for shot in grouped
        if shot["analysis"]["suggestion"] == "skip"
    }
    assert skips == {"Blurry", "Exact duplicate"}
    blurry = [s["analysis"] for s in grouped if s["analysis"]["suggestion_reason"] == "Blurry"]
    assert blurry
    assert all("Soft" not in analysis["reasons"] for analysis in blurry)  # one word, never both
    assert any(not shot["analysis"]["has_preview"] for shot in grouped if shot["shape"] == "raw")


def test_a_roll_that_is_not_analysed_lists_every_shot_in_capture_order(
    client: TestClient, dataset: Settings
) -> None:
    plain = add_plain_roll(dataset, shots=4)

    body = client.get(f"/api/rolls/{plain.name}").json()

    assert body["roll"]["state"] == "ingested"
    assert body["roll"]["reviewable"] is True
    assert body["groups"] == []
    assert [shot["frame"] for shot in body["not_scored"]] == [1, 2, 3, 4]
    assert [shot["name"] for shot in body["not_scored"]] == [
        "PLAIN0001",
        "PLAIN0002",
        "PLAIN0003",
        "PLAIN0004",
    ]
    for shot in body["not_scored"]:
        assert shot["analysis"] is None
        assert shot["thumb_url"] is None
        assert shot["format_label"] == "JPG"


def test_an_unknown_roll_is_a_404_that_names_it_and_lists_the_rolls_there_are(
    reader: TestClient, shared: Settings
) -> None:
    response = reader.get("/api/rolls/2026-01-01_nothing_01")

    error = error_of(response, 404, "unknown_roll")
    assert "2026-01-01_nothing_01" in error["message"]
    assert roll_of(shared).name in error["hint"]


def record(name: str, kind: FileKind, format_name: str) -> FileRecord:
    return FileRecord(
        id=1,
        roll_id=1,
        shot_id=1,
        rel_path=PurePosixPath("DCIM") / name,
        size=1,
        sha256="0" * 64,
        kind=kind,
        format=format_name,
        stage=Stage.INBOX,
    )


@pytest.mark.parametrize(
    ("files", "label"),
    [
        ([("A.RAF", FileKind.RAW, "raf"), ("A.JPG", FileKind.RENDERED, "jpeg")], "RAW+JPG"),
        ([("A.HIF", FileKind.RENDERED, "heic"), ("A.RAF", FileKind.RAW, "raf")], "RAW+HEIC"),
        ([("A.CR3", FileKind.RAW, "cr3"), ("A.DNG", FileKind.RAW, "dng")], "RAW"),
        ([("A.TIF", FileKind.RENDERED, "tiff")], "TIFF"),
        ([("A.HEIC", FileKind.RENDERED, "heic"), ("A.MOV", FileKind.VIDEO, "mov")], "HEIC+MOV"),
        ([("A.MP4", FileKind.VIDEO, "mp4"), ("A.xmp", FileKind.SIDECAR, "xmp")], "MP4"),
        ([("A.JPG", FileKind.RENDERED, "jpeg"), ("A.JPEG", FileKind.RENDERED, "jpeg")], "JPG"),
        ([("A.xmp", FileKind.SIDECAR, "xmp")], "XMP"),
        ([("A", FileKind.OTHER, "unknown")], "UNKNOWN"),
    ],
)
def test_a_format_label_names_raw_once_then_each_format_and_no_sidecar(
    files: list[tuple[str, FileKind, str]], label: str
) -> None:
    assert format_label([record(*entry) for entry in files]) == label
