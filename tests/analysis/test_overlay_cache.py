"""The overlay's data in the preview cache: written by a run, rewritten by the next, safe to lose.

The overlay's parts are shared results (the subject's mask, the detector's boxes, the depth
bands). A run writes each photo's beside its previews before it lets them go (#81, D24).
``docs/analysis.md`` §2.6.
"""

from __future__ import annotations

import gc
import logging
import os
import warnings
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis import preview as preview_module
from image_roll.analysis.depth import DEPTH_BANDS
from image_roll.analysis.detection import DETECTIONS, Box, Detected, Role, pack, unpack
from image_roll.analysis.errors import PreviewCacheError
from image_roll.analysis.models import ModelFile, OnnxSession
from image_roll.analysis.preview import (
    CACHE_VERSION,
    OVERLAY_PARTS,
    ProxySize,
    cache_path,
    overlay_cache_path,
    overlay_path,
    proxy_path,
    read_overlay,
    write_overlay,
)
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.signals import Reading, Weighted
from image_roll.analysis.subject import MASK_EDGE, SUBJECT_MASK
from image_roll.catalogue.models import Shot, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import (
    MakeRoll,
    at,
    clip_bytes,
    jpeg_shot,
    raw_shot,
    scene,
    video_shot,
)

SHA = "ab" * 32


def mask_of(value: int = 255, shape: tuple[int, int] = (48, 64)) -> NDArray[np.uint8]:
    mask = np.zeros(shape, dtype=np.uint8)
    mask[10:30, 20:40] = value
    return mask


def bands_of(shape: tuple[int, int] = (48, 64)) -> NDArray[np.uint8]:
    bands = np.full(shape, 1, dtype=np.uint8)
    bands[:12] = 2
    bands[36:] = 0
    return bands


def boxes() -> NDArray[np.float32]:
    return pack(
        [
            Detected(Box(0.3, 0.2, 0.6, 0.65, 0.91, 0), Role.SUBJECT),
            Detected(Box(0.0, 0.5, 0.2, 0.9, 0.77, 2), Role.COMPETING),
        ]
    )


def all_parts() -> dict[str, NDArray[Any]]:
    return {SUBJECT_MASK: mask_of(), DETECTIONS: boxes(), DEPTH_BANDS: bands_of()}


class GivesParts:
    """A signal pass with no model and no reading that hands on what it is given, per shot.

    ``given`` is called with each preview in the run's order and returns the shot's parts.
    """

    name = "overlay_parts"
    files: tuple[ModelFile, ...] = ()
    readings: tuple[Weighted, ...] = ()
    reads: tuple[str, ...] = ()
    gives: tuple[str, ...] = OVERLAY_PARTS
    reads_preview = True

    def __init__(self, given: Callable[[Image.Image], Mapping[str, NDArray[Any]]]) -> None:
        self.given = given

    def load(
        self, sessions: Sequence[OnnxSession]
    ) -> Callable[[Image.Image, MutableMapping[str, NDArray[Any]]], Mapping[str, Reading]]:
        def measure(
            preview: Image.Image, shared: MutableMapping[str, NDArray[Any]]
        ) -> Mapping[str, Reading]:
            for name, value in self.given(preview).items():
                shared[name] = value
            return {}

        return measure


def analyse(settings: Settings, catalogue: Catalogue, roll: str, *passes: GivesParts) -> None:
    analyse_roll(settings, catalogue, roll, model_signals=passes, look_alikes=None)


def shot_of(catalogue: Catalogue, key: str) -> Shot:
    (roll,) = catalogue.list_rolls()
    return next(shot for shot in catalogue.list_shots(roll.id) if shot.key == key)


def overlay_of(settings: Settings, catalogue: Catalogue, key: str) -> Path | None:
    return overlay_path(settings, catalogue, shot_of(catalogue, key).id)


@pytest.fixture
def roll(make_roll: MakeRoll) -> str:
    """Two photos, a photo no decoder reads and a video with a poster."""
    return make_roll(
        "2026-12-18_overlay_01",
        [
            jpeg_shot("first", scene(1), at(0)),
            jpeg_shot("second", scene(2), at(60)),
            raw_shot("unreadable", b"not a RAW file at all" * 50, at(120)),
            video_shot("clip", at(180), clip_bytes()),
        ],
    ).name


# --- written by a run ------------------------------------------------------------------------


def test_a_run_keeps_each_photos_overlay_beside_its_previews(
    settings: Settings, catalogue: Catalogue, roll: str
) -> None:
    analyse(settings, catalogue, roll, GivesParts(lambda _: all_parts()))

    for key in ("first", "second"):
        path = overlay_of(settings, catalogue, key)
        assert path is not None
        shot = shot_of(catalogue, key)
        preview = proxy_path(settings, catalogue, shot.id, ProxySize.PREVIEW)
        assert preview is not None and path.parent == preview.parent
        assert path.name == preview.name.replace(".preview.jpg", ".overlay.npz")
        parts = read_overlay(path)
        assert parts is not None and set(parts) == set(OVERLAY_PARTS)
        expected = all_parts()
        assert np.array_equal(parts[SUBJECT_MASK], expected[SUBJECT_MASK])
        assert np.array_equal(parts[DEPTH_BANDS], expected[DEPTH_BANDS])
        assert unpack(parts[DETECTIONS]) == unpack(expected[DETECTIONS])
    # The previews' own cache version: the overlay retires no preview.
    assert CACHE_VERSION == "v1"


def test_a_video_and_a_shot_with_no_preview_get_no_overlay(
    settings: Settings, catalogue: Catalogue, roll: str
) -> None:
    analyse(settings, catalogue, roll, GivesParts(lambda _: all_parts()))

    assert overlay_of(settings, catalogue, "unreadable") is None
    assert overlay_of(settings, catalogue, "clip") is None
    clip = shot_of(catalogue, "clip")
    assert clip.shape is ShotShape.VIDEO
    result = catalogue.get_shot_analysis(clip.id)
    assert result is not None and result.source_sha256 is not None
    assert not overlay_cache_path(settings, roll, result.source_sha256).exists()
    written = sorted(path.name for path in settings.previews.rglob("*.overlay.npz"))
    assert len(written) == 2


def test_a_part_the_run_did_not_give_is_absent(
    settings: Settings, catalogue: Catalogue, roll: str
) -> None:
    analyse(settings, catalogue, roll, GivesParts(lambda _: {SUBJECT_MASK: mask_of()}))

    path = overlay_of(settings, catalogue, "first")
    assert path is not None
    parts = read_overlay(path)
    assert parts is not None and set(parts) == {SUBJECT_MASK}


def test_analysing_again_rewrites_the_overlay_and_a_run_with_none_removes_it(
    settings: Settings, catalogue: Catalogue, roll: str
) -> None:
    analyse(settings, catalogue, roll, GivesParts(lambda _: all_parts()))
    analyse(settings, catalogue, roll, GivesParts(lambda _: {SUBJECT_MASK: mask_of(value=200)}))

    path = overlay_of(settings, catalogue, "first")
    assert path is not None
    parts = read_overlay(path)
    assert parts is not None and set(parts) == {SUBJECT_MASK}
    assert int(parts[SUBJECT_MASK].max()) == 200

    # A run whose passes hand nothing on leaves no stale overlay behind.
    analyse(settings, catalogue, roll)
    assert overlay_of(settings, catalogue, "first") is None
    assert not list(settings.previews.rglob("*.overlay.npz"))
    # The previews themselves are untouched.
    shot = shot_of(catalogue, "first")
    assert proxy_path(settings, catalogue, shot.id, ProxySize.PREVIEW) is not None


def test_deleting_the_overlay_is_safe_and_the_next_run_writes_it_again(
    settings: Settings, catalogue: Catalogue, roll: str
) -> None:
    analyse(settings, catalogue, roll, GivesParts(lambda _: all_parts()))
    path = overlay_of(settings, catalogue, "first")
    assert path is not None
    path.unlink()

    assert overlay_of(settings, catalogue, "first") is None
    assert read_overlay(path) is None

    analyse(settings, catalogue, roll, GivesParts(lambda _: all_parts()))
    assert overlay_of(settings, catalogue, "first") == path


# --- the file itself -------------------------------------------------------------------------


def test_the_overlay_sits_under_the_previews_key_with_its_own_suffix(settings: Settings) -> None:
    path = overlay_cache_path(settings, "2026-12-18_x", SHA)
    preview = cache_path(settings, "2026-12-18_x", SHA, ProxySize.PREVIEW)
    assert path == preview.with_name(f"{SHA}.overlay.npz")
    with pytest.raises(ValueError, match="not a sha256"):
        overlay_cache_path(settings, "2026-12-18_x", "../escape")


def test_a_write_leaves_no_temporary_file_and_keeps_only_the_overlays_parts(
    settings: Settings,
) -> None:
    path = write_overlay(
        settings, "r", SHA, {**all_parts(), "face_boxes": np.zeros((2, 4), np.float32)}
    )

    assert path is not None
    assert [each.name for each in path.parent.iterdir()] == [path.name]
    parts = read_overlay(path)
    assert parts is not None and set(parts) == set(OVERLAY_PARTS)
    assert parts[DETECTIONS].dtype == np.float32
    assert path.stat().st_size < 4096


def test_a_write_with_no_part_removes_the_file_and_writes_nothing(settings: Settings) -> None:
    path = write_overlay(settings, "r", SHA, all_parts())
    assert path is not None

    assert write_overlay(settings, "r", SHA, {}) is None
    assert not path.exists()
    assert write_overlay(settings, "r", SHA, {}) is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        (SUBJECT_MASK, np.zeros((48, 64), dtype=np.float32)),
        (SUBJECT_MASK, np.zeros((MASK_EDGE + 1, 4), dtype=np.uint8)),
        (SUBJECT_MASK, np.zeros((0, 4), dtype=np.uint8)),
        (DEPTH_BANDS, np.full((4, 4), 3, dtype=np.uint8)),
        (DETECTIONS, np.zeros((2, 5), dtype=np.float32)),
        (DETECTIONS, np.full((1, 7), np.nan, dtype=np.float32)),
    ],
)
def test_a_part_of_the_wrong_shape_is_refused_on_write(
    settings: Settings, name: str, value: NDArray[Any]
) -> None:
    with pytest.raises(ValueError, match=name):
        write_overlay(settings, "r", SHA, {name: value})


def test_a_cache_that_cannot_be_written_is_a_preview_cache_error(settings: Settings) -> None:
    folder = overlay_cache_path(settings, "r", SHA).parent
    folder.mkdir(parents=True)
    folder.chmod(0o500)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("this user writes to a read-only folder")
        with pytest.raises(PreviewCacheError, match="Couldn't write the overlay") as raised:
            write_overlay(settings, "r", SHA, all_parts())
        assert "previews folder" in (raised.value.hint or "")
        assert [each.name for each in folder.iterdir()] == []
    finally:
        folder.chmod(0o700)


def test_a_stale_overlay_that_cannot_be_removed_is_a_preview_cache_error(
    settings: Settings,
) -> None:
    path = write_overlay(settings, "r", SHA, all_parts())
    assert path is not None
    path.parent.chmod(0o500)
    try:
        if os.access(path.parent, os.W_OK):
            pytest.skip("this user writes to a read-only folder")
        with pytest.raises(PreviewCacheError, match="Couldn't remove the stale overlay"):
            write_overlay(settings, "r", SHA, {})
    finally:
        path.parent.chmod(0o700)


def test_a_damaged_file_reads_as_no_overlay_and_says_so_in_the_log(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    path = overlay_cache_path(settings, "r", SHA)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not an archive")

    with caplog.at_level(logging.WARNING, logger="image_roll.analysis"):
        assert read_overlay(path) is None
    assert "could not be read" in caplog.text


def test_the_parts_are_named_as_the_files_keys() -> None:
    # The two tests below write files by these names.
    assert (SUBJECT_MASK, DEPTH_BANDS) == ("subject_mask", "depth_bands")


def test_a_part_of_the_wrong_shape_in_a_file_is_left_out(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    path = overlay_cache_path(settings, "r", SHA)
    path.parent.mkdir(parents=True)
    with path.open("wb") as file:
        np.savez(file, subject_mask=mask_of(), depth_bands=np.full((4, 4), 9, np.uint8))

    with caplog.at_level(logging.WARNING, logger="image_roll.analysis"):
        parts = read_overlay(path)
    assert parts is not None and set(parts) == {SUBJECT_MASK}
    assert "bad part" in caplog.text


def test_a_pickled_object_in_a_file_is_never_loaded(settings: Settings) -> None:
    path = overlay_cache_path(settings, "r", SHA)
    path.parent.mkdir(parents=True)
    with path.open("wb") as file:
        np.savez(file, subject_mask=np.array([{"a": 1}], dtype=object))

    assert read_overlay(path) is None


def test_an_overlay_that_is_not_whole_is_closed_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # pytest keeps what is logged, with the error, and with the error its open file.
    monkeypatch.setattr(preview_module.logger, "warning", lambda *_: None)
    path = tmp_path / "overlay.npz"
    path.write_bytes(b"PK\x03\x04 and no more of the archive")
    gc.collect()  # What an earlier test left is not this one's.
    seen: list[str] = []
    with warnings.catch_warnings():
        warnings.simplefilter("always")
        warnings.showwarning = lambda message, *_rest, **_more: seen.append(str(message))
        assert read_overlay(path) is None
        gc.collect()
    assert [message for message in seen if str(path) in message] == []
