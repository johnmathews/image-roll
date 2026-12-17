"""Video posters: one frame of each video, cached like a photo's proxies (ADR-0021).

Every clip is written in the test with PyAV. No camera file is involved.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest
from PIL import Image

from image_roll.analysis.preview import EDGES, ProxySize, proxy_path, read_video_frame
from image_roll.analysis.run import RollSummary, analyse_roll, rerank_roll
from image_roll.analysis.scoring import default_tuning, save_tuning
from image_roll.catalogue.analysis_models import GroupKind, ShotAnalysis, Suggestion
from image_roll.catalogue.models import FileKind, Roll, Shot, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import (
    MakeRoll,
    NewFile,
    NewShot,
    at,
    blurred,
    clip_bytes,
    clip_level,
    heic_bytes,
    jpeg_shot,
    scene,
    sound_only_bytes,
    video_shot,
)

ROLL = "2026-12-01_video_01"


def shot_named(catalogue: Catalogue, roll: Roll, key: str) -> Shot:
    return next(shot for shot in catalogue.list_shots(roll.id) if shot.key == key)


def result_of(catalogue: Catalogue, roll: Roll, key: str) -> ShotAnalysis:
    result = catalogue.get_shot_analysis(shot_named(catalogue, roll, key).id)
    assert result is not None, f"shot {key} has no analysis row"
    return result


def poster(settings: Settings, catalogue: Catalogue, roll: Roll, key: str) -> Image.Image:
    path = proxy_path(settings, catalogue, shot_named(catalogue, roll, key).id, ProxySize.PREVIEW)
    assert path is not None, f"shot {key} has no poster"
    with Image.open(path) as image:
        return image.convert("RGB")


def grey_of(image: Image.Image) -> float:
    """The mean of the frame's grey part: its right half, clear of the white quarter."""
    pixels = np.asarray(image.convert("L"), dtype=np.float64)
    return float(pixels[:, pixels.shape[1] // 2 :].mean())


class Opens:
    """Every path PyAV was asked to open."""

    def __init__(self) -> None:
        self.paths: list[str] = []


@pytest.fixture
def av_opens(monkeypatch: pytest.MonkeyPatch) -> Opens:
    recorder = Opens()
    real = av.open

    def counting(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, str | Path):  # a clip written in memory by the test is no read
            recorder.paths.append(str(file))
        return real(file, *args, **kwargs)

    monkeypatch.setattr(av, "open", counting)
    return recorder


# --- a poster for a readable clip ----------------------------------------------------------


@pytest.mark.parametrize("container", ["mov", "mp4", "matroska", "avi"])
def test_a_clip_gets_a_poster_cached_under_its_checksum_like_a_photos_proxy(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, container: str
) -> None:
    roll = make_roll(ROLL, [video_shot("clip", at(0), clip_bytes(container=container))])

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    result = result_of(catalogue, roll, "clip")
    (video,) = catalogue.list_files(shot_id=result.shot_id)
    assert video.kind is FileKind.VIDEO
    assert result.has_preview
    assert result.source_file_id == video.id
    assert result.no_preview_reason is None
    for size in ProxySize:
        path = proxy_path(settings, catalogue, result.shot_id, size)
        assert path is not None and path.is_file()
        assert path.name == f"{video.sha256}.{size.value}.jpg"
        assert path.is_relative_to(settings.previews)
    assert (summary.videos, summary.videos_no_poster, summary.previews_made) == (1, 0, 1)


def test_the_poster_is_the_frame_one_second_in(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [video_shot("clip", at(0), clip_bytes(frames=15))])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    image = poster(settings, catalogue, roll, "clip")
    assert image.size == (64, 48)  # never larger than the clip
    # Frame 10 starts at 1.0 s. Its neighbours are 8 levels away.
    assert abs(grey_of(image) - clip_level(10)) < 4


def test_a_clip_shorter_than_a_second_gives_its_first_frame(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [video_shot("short", at(0), clip_bytes(frames=5))])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert abs(grey_of(poster(settings, catalogue, roll, "short")) - clip_level(0)) < 4


def test_a_clip_whose_frames_end_before_a_second_gives_its_last_frame(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # Ten frames: the header says 1.0 s, and the last frame starts at 0.9 s.
    roll = make_roll(ROLL, [video_shot("edge", at(0), clip_bytes(frames=10))])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert abs(grey_of(poster(settings, catalogue, roll, "edge")) - clip_level(9)) < 4


@pytest.mark.parametrize(
    ("rotation", "white"),
    [
        (0, "left"),
        (-90, "top"),  # a phone's portrait clip: exiftool reads Rotation 90
        (90, "bottom"),
        (180, "right"),
    ],
)
def test_a_rotated_clip_gives_an_upright_poster(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, rotation: int, white: str
) -> None:
    roll = make_roll(ROLL, [video_shot("turned", at(0), clip_bytes(rotation=rotation))])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    image = poster(settings, catalogue, roll, "turned")
    quarter = abs(rotation) == 90
    assert image.size == ((48, 64) if quarter else (64, 48))
    pixels = np.asarray(image.convert("L"), dtype=np.float64)
    height, width = pixels.shape
    edges = {
        "left": pixels[:, : width // 8],
        "right": pixels[:, -width // 8 :],
        "top": pixels[: height // 8, :],
        "bottom": pixels[-height // 8 :, :],
    }
    brightest = max(edges, key=lambda name: float(edges[name].mean()))
    assert brightest == white
    assert float(edges[white].mean()) > 240


def test_a_large_clip_gives_proxies_at_the_photo_sizes(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, tmp_path: Path
) -> None:
    data = clip_bytes(frames=3, size=(2560, 1440))
    (tmp_path / "wide.MOV").write_bytes(data)
    assert read_video_frame(tmp_path / "wide.MOV").size == (2560, 1440)
    roll = make_roll(ROLL, [video_shot("wide", at(0), data)])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    shot = shot_named(catalogue, roll, "wide")
    for size in ProxySize:
        path = proxy_path(settings, catalogue, shot.id, size)
        assert path is not None
        with Image.open(path) as image:
            assert max(image.size) == EDGES[size]
            assert image.width > image.height


def test_a_second_run_reuses_the_poster_without_opening_the_video(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, av_opens: Opens
) -> None:
    make_roll(ROLL, [video_shot("clip", at(0), clip_bytes())])
    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)
    assert len(av_opens.paths) == 1
    av_opens.paths.clear()

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert av_opens.paths == []
    assert (summary.previews_made, summary.previews_reused) == (0, 1)


def test_a_live_photos_clip_is_never_read(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, av_opens: Opens
) -> None:
    roll = make_roll(
        ROLL,
        [
            NewShot(
                "live",
                (
                    NewFile("live.HEIC", heic_bytes(scene(4)), format="heic"),
                    NewFile("live.MOV", clip_bytes(), FileKind.VIDEO, "mov"),
                ),
                shape=ShotShape.LIVE_PHOTO,
                capture_time=at(0),
            )
        ],
    )

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert av_opens.paths == []
    result = result_of(catalogue, roll, "live")
    assert catalogue.get_file(result.source_file_id or 0).rel_path.name == "live.HEIC"
    assert result.score is not None


# --- a video PyAV cannot read --------------------------------------------------------------


def test_a_corrupt_clip_keeps_no_preview_with_a_reason_and_the_roll_is_analysed(
    settings: Settings,
    catalogue: Catalogue,
    make_roll: MakeRoll,
    caplog: pytest.LogCaptureFixture,
) -> None:
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("photo", scene(1), at(0)),
            video_shot("broken", at(10), b"not a movie at all " * 40),
            video_shot("good", at(20), clip_bytes()),
        ],
    )

    with caplog.at_level(logging.WARNING, logger="image_roll.analysis"):
        summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    broken = result_of(catalogue, roll, "broken")
    assert not broken.has_preview
    assert broken.no_preview_reason is not None
    assert broken.no_preview_reason.startswith("broken.MOV could not be read: ")
    assert "Invalid data" in broken.no_preview_reason
    assert str(settings.photos_root) not in broken.no_preview_reason
    assert proxy_path(settings, catalogue, broken.shot_id, ProxySize.THUMBNAIL) is None
    # The rest of the roll is analysed.
    assert result_of(catalogue, roll, "photo").score is not None
    assert result_of(catalogue, roll, "good").has_preview
    assert (summary.videos, summary.videos_no_poster) == (2, 1)
    (record,) = [r for r in caplog.records if r.name == "image_roll.analysis"]
    assert record.levelno == logging.WARNING
    assert ROLL in record.getMessage() and "broken" in record.getMessage()
    assert broken.no_preview_reason in record.getMessage()


def test_a_file_with_no_video_stream_keeps_no_preview_and_says_so(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [video_shot("sound", at(0), sound_only_bytes())])

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    result = result_of(catalogue, roll, "sound")
    assert result.no_preview_reason == "sound.MOV could not be read: it holds no video stream."


def test_a_video_missing_from_the_roll_folder_keeps_no_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(ROLL, [video_shot("gone", at(0), clip_bytes())])
    folder = settings.inbox / ROLL
    folder.chmod(0o755)
    (folder / "gone.MOV").unlink()

    analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    result = result_of(catalogue, roll, "gone")
    assert result.no_preview_reason == (
        "gone.MOV could not be read: the file is missing from the roll folder."
    )


# --- never scored, ranked or suggested (README decision 12) --------------------------------


def test_a_video_is_never_measured_scored_ranked_suggested_or_grouped_with_photos(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    picture = scene(1)
    roll = make_roll(
        ROLL,
        [
            jpeg_shot("sharp", picture, at(0)),
            video_shot("clip", at(0.5), clip_bytes()),  # inside the burst gap of both photos
            jpeg_shot("soft", blurred(picture, 3.0), at(1.0)),
        ],
    )

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    video = result_of(catalogue, roll, "clip")
    assert video.has_preview
    assert (video.rank, video.score, video.suggestion, video.suggestion_reason) == (
        None,
        None,
        Suggestion.NONE,
        None,
    )
    assert (video.signals, video.dhash, video.proxy_digest) == ((), None, None)
    groups = catalogue.list_analysis_groups(roll.id)
    photos, alone = groups
    assert {catalogue.get_shot(r.shot_id).key for r in photos.shots} == {"sharp", "soft"}
    assert (alone.kind, [r.shot_id for r in alone.shots]) == (GroupKind.SINGLE, [video.shot_id])
    assert alone.position > photos.position
    assert alone.pick is None
    assert (summary.shots, summary.groups, summary.picks) == (2, 1, 1)

    # A re-rank leaves the video unranked.
    save_tuning(settings.weights_file, default_tuning())
    reranked = rerank_roll(settings, catalogue, ROLL)
    again = result_of(catalogue, roll, "clip")
    assert (again.rank, again.score, again.suggestion) == (None, None, Suggestion.NONE)
    assert reranked == RollSummary(
        roll=ROLL,
        shots=2,
        groups=1,
        no_preview=0,
        videos=1,
        videos_no_poster=0,
        picks=1,
        suggested_rejects=reranked.suggested_rejects,
    )


def test_a_roll_of_only_videos_gets_posters_and_no_photo_groups(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        ROLL, [video_shot("a", at(0), clip_bytes()), video_shot("b", at(5), b"junk" * 50)]
    )

    summary = analyse_roll(settings, catalogue, ROLL, model_signals=(), look_alikes=None)

    assert summary == RollSummary(
        roll=ROLL, videos=2, videos_no_poster=1, previews_made=1, previews_reused=0
    )
    groups = catalogue.list_analysis_groups(roll.id)
    assert [group.kind for group in groups] == [GroupKind.SINGLE, GroupKind.SINGLE]
    assert [catalogue.get_shot(g.shots[0].shot_id).key for g in groups] == ["a", "b"]
    assert rerank_roll(settings, catalogue, ROLL) == RollSummary(
        roll=ROLL, videos=2, videos_no_poster=1
    )


class _Damaged:
    """A PyAV container whose decoding breaks after ``good`` frames."""

    def __init__(self, container: Any, good: int) -> None:
        self._container = container
        self._good = good

    def __getattr__(self, name: str) -> Any:
        return getattr(self._container, name)

    def __enter__(self) -> _Damaged:
        return self

    def __exit__(self, *exc: object) -> None:
        self._container.close()

    def decode(self, *streams: Any) -> Any:
        for index, frame in enumerate(self._container.decode(*streams)):
            if index == self._good:
                raise av.error.InvalidDataError(1094995529, "Invalid data")
            yield frame


def damaged_open(monkeypatch: pytest.MonkeyPatch, good: int) -> None:
    real_open = av.open
    monkeypatch.setattr(
        "image_roll.analysis.preview.av.open",
        lambda *args, **kwargs: _Damaged(real_open(*args, **kwargs), good),
    )


def test_a_clip_damaged_after_its_first_frames_still_gets_the_last_good_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A clip whose decoding breaks before one second keeps the frame it already had.
    path = tmp_path / "damaged.mov"
    path.write_bytes(clip_bytes(frames=20))
    damaged_open(monkeypatch, good=3)

    assert abs(grey_of(read_video_frame(path)) - clip_level(2)) < 4


def test_a_clip_damaged_before_any_frame_still_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "damaged.mov"
    path.write_bytes(clip_bytes(frames=20))
    damaged_open(monkeypatch, good=0)

    with pytest.raises(av.error.InvalidDataError):
        read_video_frame(path)
