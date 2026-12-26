"""``GET /api/shots/{id}`` and ``GET /api/shots/{id}/preview``."""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from image_roll.analysis.preview import ProxySize, proxy_path
from image_roll.catalogue.analysis_models import AnalysisGroupDraft, ShotAnalysisDraft
from image_roll.catalogue.models import Shot, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.preview_cache import inside
from image_roll.web.app import create_app
from tests.web.support import add_plain_roll, error_of, logged_in, roll_of, shots_of


def shot_of(settings: Settings, shape: ShotShape) -> Shot:
    """The first shot of this shape, in capture order."""
    return next(shot for shot in shots_of(settings) if shot.shape is shape)


def cached(settings: Settings, shot_id: int, size: ProxySize) -> Path:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        path = proxy_path(settings, catalogue, shot_id, size)
    assert path is not None
    return path


# --- one shot in full ----------------------------------------------------------------------


def test_a_shot_in_full_has_its_files_metadata_and_every_signal(
    reader: TestClient, shared: Settings
) -> None:
    shot = shot_of(shared, ShotShape.RAW_RENDERED)
    with Catalogue.open(shared.catalogue_db) as catalogue:
        records = catalogue.list_files(shot_id=shot.id)
        analysis = catalogue.get_shot_analysis(shot.id)
    assert analysis is not None

    response = reader.get(f"/api/shots/{shot.id}")

    assert response.status_code == 200
    body = response.json()["shot"]
    assert body["id"] == shot.id
    assert body["roll"] == roll_of(shared).name
    assert body["frame"] == 1 + [s.id for s in shots_of(shared)].index(shot.id)
    assert body["make"] == shot.make
    assert body["model"] == shot.model
    assert body["format_label"] == "RAW+JPG"
    assert [entry["path"] for entry in body["files"]] == [str(r.rel_path) for r in records]
    for entry, record in zip(body["files"], records, strict=True):
        assert set(entry) == {
            "id",
            "path",
            "name",
            "kind",
            "format",
            "size",
            "stage",
            "sha256",
            "metadata",
        }
        assert entry["name"] == record.rel_path.name
        assert (entry["kind"], entry["format"]) == (record.kind.value, record.format)
        assert entry["size"] == record.size
        assert entry["stage"] == "inbox"
        assert entry["sha256"] == record.sha256
    rendered = body["files"][0]["metadata"]
    assert set(rendered) == {
        "capture_time",
        "utc_offset_minutes",
        "make",
        "model",
        "width",
        "height",
        "duration_seconds",
        "codec",
        "content_identifier",
        "extra",
    }
    assert rendered["capture_time"] == body["capture_time"]
    assert rendered["width"] > rendered["height"] > 0
    signals = body["analysis"]["signals"]
    assert [signal["name"] for signal in signals] == ["sharpness", "exposure"]
    for signal, stored in zip(signals, analysis.signals, strict=True):
        assert set(signal) == {"name", "value", "score", "reasons"}
        assert signal["value"] == pytest.approx(stored.value)
        assert signal["score"] == pytest.approx(stored.score)
        assert 0 <= signal["score"] <= 1
    assert body["analysis"]["analysed_at"] == analysis.analysed_at.isoformat()
    assert body["analysis"]["reasons"] == list(analysis.reasons)
    assert body["analysis"]["score"] == analysis.score


def videos_of(settings: Settings) -> tuple[Shot, Shot]:
    """The demo's two videos: the clip with a poster, then the stand-in with none."""
    first, second = (shot for shot in shots_of(settings) if shot.shape is ShotShape.VIDEO)
    return first, second


def test_a_video_in_full_has_its_poster_a_duration_a_resolution_and_no_signal(
    reader: TestClient, shared: Settings
) -> None:
    video, _ = videos_of(shared)

    body = reader.get(f"/api/shots/{video.id}").json()["shot"]

    assert body["analysis"]["has_preview"] is True
    assert body["analysis"]["signals"] == []
    assert (body["analysis"]["score"], body["analysis"]["rank"]) == (None, None)
    assert body["thumb_url"] == f"/api/shots/{video.id}/preview?size=thumb"
    assert body["resolution"] == {"width": 1920, "height": 1080}
    assert body["files"][0]["kind"] == "video"
    assert body["files"][0]["metadata"]["duration_seconds"] == body["duration_seconds"] > 0


def test_an_unknown_shot_is_a_404_that_says_where_ids_come_from(reader: TestClient) -> None:
    error = error_of(reader.get("/api/shots/999999"), 404, "unknown_shot")

    assert "999999" in error["message"]
    assert "roll" in error["hint"]


@pytest.mark.parametrize("shot_id", ["abc", "1.5", "0", "-3", str(2**63), "9" * 40])
def test_a_shot_id_that_is_no_positive_whole_number_is_a_422(
    reader: TestClient, shot_id: str
) -> None:
    for path in (f"/api/shots/{shot_id}", f"/api/shots/{shot_id}/preview"):
        error = error_of(reader.get(path), 422, "invalid_request")
        assert "shot_id" in error["message"]


# --- previews ------------------------------------------------------------------------------


def test_a_preview_is_the_cached_jpeg_and_thumb_is_the_default(
    reader: TestClient, shared: Settings
) -> None:
    shot = shot_of(shared, ShotShape.RAW_RENDERED)
    thumb_file = cached(shared, shot.id, ProxySize.THUMBNAIL)
    preview_file = cached(shared, shot.id, ProxySize.PREVIEW)

    default = reader.get(f"/api/shots/{shot.id}/preview")
    thumb = reader.get(f"/api/shots/{shot.id}/preview?size=thumb")
    preview = reader.get(f"/api/shots/{shot.id}/preview?size=preview")

    for response in (default, thumb, preview):
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
    assert default.content == thumb.content == thumb_file.read_bytes()
    assert preview.content == preview_file.read_bytes()
    assert thumb.content != preview.content
    with (
        Image.open(io.BytesIO(thumb.content)) as small,
        Image.open(io.BytesIO(preview.content)) as large,
    ):
        assert max(small.size) == 640
        assert max(large.size) > 640


def test_a_preview_revalidates_with_an_etag(reader: TestClient, shared: Settings) -> None:
    shot = shot_of(shared, ShotShape.RENDERED)

    first = reader.get(f"/api/shots/{shot.id}/preview?size=thumb")
    etag = first.headers["etag"]
    again = reader.get(f"/api/shots/{shot.id}/preview?size=thumb", headers={"If-None-Match": etag})
    other_size = reader.get(f"/api/shots/{shot.id}/preview?size=preview")
    stale = reader.get(
        f"/api/shots/{shot.id}/preview?size=thumb", headers={"If-None-Match": '"something-else"'}
    )

    assert first.headers["cache-control"] == "private, no-cache"
    assert etag.startswith('"') and etag.endswith('"')
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers["etag"] == etag
    assert again.headers["cache-control"] == "private, no-cache"
    assert other_size.headers["etag"] != etag
    assert stale.status_code == 200
    assert stale.content == first.content


def test_a_rebuilt_proxy_is_not_served_stale(client: TestClient, dataset: Settings) -> None:
    shot = shot_of(dataset, ShotShape.RENDERED)
    path = cached(dataset, shot.id, ProxySize.THUMBNAIL)
    first = client.get(f"/api/shots/{shot.id}/preview")
    etag = first.headers["etag"]

    # A new analysis rebuilds the file: other bytes at the same path.
    replacement = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 30, 30)).save(replacement, "JPEG")
    path.write_bytes(replacement.getvalue())
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 5_000_000_000))

    after = client.get(f"/api/shots/{shot.id}/preview", headers={"If-None-Match": etag})

    assert after.status_code == 200
    assert after.content == replacement.getvalue()
    assert after.headers["etag"] != etag


def test_a_videos_poster_is_served_as_a_jpeg(reader: TestClient, shared: Settings) -> None:
    video, _ = videos_of(shared)

    thumb = reader.get(f"/api/shots/{video.id}/preview?size=thumb")
    large = reader.get(f"/api/shots/{video.id}/preview?size=preview")

    for response in (thumb, large):
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(thumb.content)).size == (640, 360)
    assert Image.open(io.BytesIO(large.content)).size == (1920, 1080)


def test_a_video_that_gave_no_poster_is_a_404_with_the_stored_reason(
    reader: TestClient, shared: Settings
) -> None:
    _, standin = videos_of(shared)
    with Catalogue.open(shared.catalogue_db) as catalogue:
        analysis = catalogue.get_shot_analysis(standin.id)
    assert analysis is not None and analysis.no_preview_reason

    error = error_of(reader.get(f"/api/shots/{standin.id}/preview"), 404, "no_preview")

    assert analysis.no_preview_reason in error["message"]
    assert f"sudo image-roll-analyse {roll_of(shared).name}" in error["hint"]


def test_a_video_of_a_roll_analysed_before_posters_says_to_analyse_again(
    client: TestClient, dataset: Settings
) -> None:
    video, _ = videos_of(dataset)
    roll = roll_of(dataset)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        # What an earlier release stored: every group but the videos' own.
        groups = [
            AnalysisGroupDraft(
                kind=group.kind,
                shots=tuple(
                    ShotAnalysisDraft(
                        shot_id=result.shot_id,
                        source_file_id=result.source_file_id,
                        no_preview_reason=result.no_preview_reason,
                    )
                    for result in group.shots
                ),
            )
            for group in catalogue.list_analysis_groups(roll.id)
            if all(catalogue.get_shot(r.shot_id).shape is not ShotShape.VIDEO for r in group.shots)
        ]
        catalogue.replace_roll_analysis(roll.id, groups)

    error = error_of(client.get(f"/api/shots/{video.id}/preview"), 404, "no_preview")

    assert "before analysis made posters of videos" in error["message"]
    assert f"sudo image-roll-analyse {roll.name}" in error["hint"]
    shot = client.get(f"/api/shots/{video.id}").json()["shot"]
    assert (shot["analysis"], shot["thumb_url"]) == (None, None)


def test_a_raw_alone_has_no_preview_and_the_body_gives_the_reason_analysis_stored(
    reader: TestClient, shared: Settings
) -> None:
    raw = shot_of(shared, ShotShape.RAW)
    with Catalogue.open(shared.catalogue_db) as catalogue:
        analysis = catalogue.get_shot_analysis(raw.id)
    assert analysis is not None
    assert analysis.no_preview_reason

    error = error_of(reader.get(f"/api/shots/{raw.id}/preview"), 404, "no_preview")

    assert analysis.no_preview_reason in error["message"]
    assert "inbox" in error["hint"]


def test_a_shot_of_a_roll_that_is_not_analysed_has_no_preview_yet(
    client: TestClient, dataset: Settings
) -> None:
    plain = add_plain_roll(dataset)
    shot = shots_of(dataset, plain)[0]

    error = error_of(client.get(f"/api/shots/{shot.id}/preview"), 404, "no_preview")

    assert "not been analysed" in error["message"]
    assert f"sudo image-roll-analyse {plain.name}" in error["hint"]


def test_a_missing_cache_file_is_a_404_that_says_to_analyse_again(
    client: TestClient, dataset: Settings
) -> None:
    shot = shot_of(dataset, ShotShape.RENDERED)
    cached(dataset, shot.id, ProxySize.THUMBNAIL).unlink()

    error = error_of(client.get(f"/api/shots/{shot.id}/preview"), 404, "no_preview")

    assert "cache" in error["message"]
    assert f"sudo image-roll-analyse {roll_of(dataset).name}" in error["hint"]
    # The other size is still there.
    assert client.get(f"/api/shots/{shot.id}/preview?size=preview").status_code == 200


# --- a preview never reads outside the previews cache --------------------------------------


@pytest.mark.parametrize(
    "size",
    [
        "../../../../etc/passwd",
        "/etc/passwd",
        "..%2F..%2F..%2Fetc%2Fpasswd",
        "%2Fetc%2Fpasswd",
        "..\\..\\secret",
        "thumb/../../secret",
        "thumb%00.jpg",
        "full",
        "THUMB",
        "",
    ],
)
def test_a_size_that_is_not_one_of_the_two_names_is_a_422(
    reader: TestClient, shared: Settings, size: str
) -> None:
    shot = shot_of(shared, ShotShape.RENDERED)

    response = reader.get(f"/api/shots/{shot.id}/preview?size={size}")

    error = error_of(response, 422, "invalid_request")
    assert "size" in error["message"]
    assert "thumb" in error["message"]
    assert "preview" in error["message"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/shots/../../etc/passwd/preview",
        "/api/shots/..%2F..%2Fetc%2Fpasswd/preview",
        "/api/shots/%2Fetc%2Fpasswd/preview",
        "/api/shots/1%2F..%2F..%2Fsecret/preview",
        "/api/shots/1/preview/../../../secret.txt",
        "/api/shots/1/preview%2F..%2F..%2Fsecret.txt",
        "/api/shots/1/../../../../etc/passwd",
    ],
)
def test_a_path_that_climbs_out_serves_no_file(
    dataset: Settings, tmp_path: Path, path: str
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("the secret outside the cache")
    (dataset.photos_root / "secret.txt").write_text("the secret outside the cache")

    # No front end here: a built one would answer a path that leaves /api with its own page.
    app = create_app(dataset, static_dir=tmp_path / "not-built")
    with logged_in(app) as client:
        response = client.get(path)

    assert response.status_code in (404, 422)
    assert set(response.json()) == {"error"}
    assert b"secret outside" not in response.content
    assert b"root:" not in response.content


def test_a_link_in_the_cache_that_points_outside_is_refused(
    client: TestClient, dataset: Settings, tmp_path: Path
) -> None:
    """The path comes from the catalogue, and the file behind it must still lie in the cache."""
    shot = shot_of(dataset, ShotShape.RENDERED)
    outside = tmp_path / "outside.jpg"
    Image.new("RGB", (32, 32), (10, 200, 10)).save(outside, "JPEG")
    path = cached(dataset, shot.id, ProxySize.THUMBNAIL)
    path.unlink()
    path.symlink_to(outside)

    response = client.get(f"/api/shots/{shot.id}/preview")

    error = error_of(response, 404, "no_preview")
    assert "outside" in error["message"]
    assert response.content != outside.read_bytes()
    assert str(outside) not in response.text


def test_a_cache_folder_that_links_outside_is_refused(
    client: TestClient, dataset: Settings, tmp_path: Path
) -> None:
    shot = shot_of(dataset, ShotShape.RENDERED)
    path = cached(dataset, shot.id, ProxySize.THUMBNAIL)
    elsewhere = tmp_path / "elsewhere"
    path.parent.rename(elsewhere)
    path.parent.symlink_to(elsewhere, target_is_directory=True)

    error_of(client.get(f"/api/shots/{shot.id}/preview"), 404, "no_preview")


def test_inside_accepts_only_paths_under_the_previews_folder(settings: Settings) -> None:
    proxy = settings.previews / "v1" / "roll" / "abc.thumb.jpg"
    proxy.parent.mkdir(parents=True)
    proxy.write_bytes(b"jpeg")
    (settings.cull / "catalogue.db").write_bytes(b"db")

    assert inside(settings, proxy)
    assert not inside(settings, settings.previews / ".." / "catalogue.db")
    assert not inside(settings, settings.cull / "catalogue.db")
    assert not inside(settings, settings.previews)
    assert not inside(settings, Path("/etc/passwd"))
