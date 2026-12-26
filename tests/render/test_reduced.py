"""The reduced picture: its form, and how it compares with the full one."""

from __future__ import annotations

import errno
import io
import json
import math
import os
import signal
import struct
import tracemalloc
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.models import (
    Decision,
    FileKind,
    FileRecord,
    Shot,
    ShotShape,
    Stage,
)
from image_roll.config import Settings
from image_roll.edit.shape import WHOLE, Rect
from image_roll.lut.errors import ExportError
from image_roll.lut.own_change import tones_of
from image_roll.preview_cache import drop_files, drop_roll
from image_roll.render import reduced as reduced_module
from image_roll.render.camera import camera_picture
from image_roll.render.errors import FileNotRenderedError, Why
from image_roll.render.reduced import (
    LONG_SIDE,
    Unplaced,
    _apart,
    measured_file,
    measured_with,
    ready_picture,
    reduced,
    reduced_file,
    size_of,
    write_reduced,
    write_reduced_apart,
)
from tests.edit.test_place import jpg_of, raw_of
from tests.lut.scenes import scene as made_up
from tests.render.stub import picture, write_tiff

ROLL = "2026-12-01_test_01"
ONE, TWO = "1" * 64, "2" * 64


def numbers_in(path: Path) -> NDArray[np.uint16]:
    """The picture as a browser takes it: the header, then two bytes a number, low one first."""
    content = path.read_bytes()
    magic, width, height = struct.unpack("<8sII", content[:16])
    assert magic == b"imgroll1"
    numbers: NDArray[np.uint16] = np.frombuffer(content[16:], dtype="<u2").astype(np.uint16)
    shown: NDArray[np.uint16] = numbers.reshape(height, width, 3)
    return shown


def written(tmp_path: Path, pixels: NDArray[np.uint16], camera: Path | None = None) -> Path:
    write_tiff(tmp_path / "render.tif", pixels)
    target = tmp_path / "made" / f"{ONE}.recipe.rgb16"
    write_reduced(tmp_path / "render.tif", target, camera)
    return target


def scene(height: int, width: int) -> NDArray[np.uint16]:
    """Slow waves of other lengths in each colour, with fine noise over them."""
    down, across = np.mgrid[0:height, 0:width] / max(height, width)
    waves = [np.sin(across * a + down * b) for a, b in ((9, 4), (5, 11), (14, 3))]
    noise = np.random.default_rng(7).normal(0, 0.02, (height, width, 3))
    values = 0.5 + 0.4 * np.stack(waves, axis=-1) + noise
    whole: NDArray[np.uint16] = np.clip(np.rint(values * 65535), 0, 65535).astype(np.uint16)
    return whole


@pytest.mark.parametrize(
    ("full", "small"),
    [
        ((2200, 3300), (1365, 2048)),
        ((3300, 2200), (2048, 1365)),
        ((2048, 1000), (2048, 1000)),
        ((1000, 1500), (1000, 1500)),
        ((2, 5000), (1, 2048)),
    ],
)
def test_the_long_side_is_2048_and_nothing_is_enlarged(
    full: tuple[int, int], small: tuple[int, int]
) -> None:
    assert reduced(np.zeros((*full, 3), dtype=np.uint16)).shape == (*small, 3)


def test_it_shows_the_same_picture_as_the_full_one(tmp_path: Path) -> None:
    """Each number is close to the average of the full picture's pixels in the same place."""
    full = scene(3072, 4096)  # Two by two pixels go into one.
    small = numbers_in(written(tmp_path, full))

    assert small.shape == (1536, 2048, 3)
    averages = full.reshape(1536, 2, 2048, 2, 3).mean(axis=(1, 3))
    apart = np.abs(small - averages) / 65535
    # The noise of one pixel is 0.02, so a picture moved or turned, or with its colours
    # changed about, is many times further off than this.
    assert float(apart.mean()) < 0.006
    assert float(np.abs((small - averages).mean(axis=(0, 1))).max()) < 65535 * 0.0005


def test_it_holds_all_16_bits(tmp_path: Path) -> None:
    """A slow slope over 2,000 of the 65,536 values. In 8 bits it has 9 steps."""
    row = np.linspace(20_000, 22_000, 4096)
    full = np.broadcast_to(np.rint(row)[None, :, None], (1000, 4096, 3)).astype(np.uint16)
    small = numbers_in(written(tmp_path, full))
    assert len(np.unique(small)) > 1000


def test_a_picture_that_is_small_enough_is_kept_to_the_last_bit(tmp_path: Path) -> None:
    full = scene(600, 801)  # An odd width: no row is filled up.
    assert np.array_equal(numbers_in(written(tmp_path, full)), full)


def test_white_and_black_stay_what_they_are(tmp_path: Path) -> None:
    """Reducing sharpens an edge a little, which may not wrap round past white."""
    full = np.zeros((1000, 4096, 3), dtype=np.uint16)
    full[:, 2000:] = 65535
    small = numbers_in(written(tmp_path, full))
    assert (small[:, :1000] < 6000).all() and (small[:, 1000:] > 59000).all()


def test_only_a_whole_file_has_a_size(tmp_path: Path) -> None:
    path = written(tmp_path, picture(40, 60))
    assert size_of(path) == (60, 40)
    content = path.read_bytes()
    for damaged in (b"", content[:10], content[:-1], content + b"0", b"x" + content[1:]):
        path.write_bytes(damaged)
        assert size_of(path) is None
    assert size_of(tmp_path / "nothing") is None


def test_a_picture_is_on_the_disk_before_it_gets_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[list[str]] = []
    measured, whole = f"{ONE}.recipe.json", f"{ONE}.recipe.rgb16"
    real = os.fsync

    def fsync(descriptor: int) -> None:
        seen.append(sorted(path.name for path in (tmp_path / "made").iterdir()))
        real(descriptor)

    monkeypatch.setattr(os, "fsync", fsync)
    written(tmp_path, picture(40, 60))
    # What was measured comes first, so a picture that is there has it.
    assert seen == [[f".{measured}.part"], [f".{whole}.part", measured]]
    assert sorted(path.name for path in (tmp_path / "made").iterdir()) == [measured, whole]


def test_the_tones_are_those_of_the_full_render(tmp_path: Path) -> None:
    full = scene(3072, 4096)
    path = written(tmp_path, full)

    measured = measured_with(path, None)

    assert measured is not None
    assert measured.tones == tones_of(full)
    assert measured.tones != tones_of(numbers_in(path))


def _whole(**changes: object) -> str:
    """The file of a RAW alone, but for these."""
    place = {"left": 0, "top": 0, "width": 1, "height": 1}
    tones = {"light": -1.5, "spread": 2.0}
    told = {
        "format": 1,
        "tones": tones,
        "place": place,
        "unplaced": None,
        "detail": "",
        "preview": None,
    }
    return json.dumps({**told, **changes})


@pytest.mark.parametrize(
    "content",
    [
        "",
        "[]",
        '{"format": 1}',
        '{"format": 0, "tones": {"light": -1.5, "spread": 2.0}}',
        '{"format": 1, "tones": {"light": -1.5}}',
        '{"format": 1, "tones": {"light": "dark", "spread": 2.0}}',
        '{"format": 1, "tones": {"light": NaN, "spread": 2.0}}',
        '{"format": 1, "tones": {"light": -1.5, "spread": 2.0}',
        '{"format": 1, "tones": {"light": -1.5, "spread": 2.0}}',
        _whole(place=None),
        _whole(place={"left": 0, "top": 0, "width": 1}),
        _whole(place={"left": 0, "top": 0, "width": 1, "height": math.inf}),
        _whole(place={"left": 10**400, "top": 0, "width": 1, "height": 1}),
        _whole(preview=[10]),
        _whole(unplaced="no_match"),
        _whole(place=None, unplaced="another reason"),
    ],
)
def test_a_damaged_file_of_what_was_measured_counts_as_none(tmp_path: Path, content: str) -> None:
    path = written(tmp_path, picture(40, 60))
    assert measured_with(path, None) is not None
    measured_file(path).write_text(content)
    assert measured_with(path, None) is None
    measured_file(path).unlink()
    assert measured_with(path, None) is None


def test_a_write_that_fails_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="No space left"):
        written(tmp_path, picture(40, 60))
    assert list((tmp_path / "made").iterdir()) == []


def test_a_render_that_is_none_is_refused(tmp_path: Path) -> None:
    (tmp_path / "render.tif").write_bytes(b"no picture")
    with pytest.raises(ExportError):
        write_reduced(tmp_path / "render.tif", tmp_path / "out.rgb16", None)
    assert not (tmp_path / "out.rgb16").exists()


# --- where the RAW lies in the frame ---------------------------------------------------------


def preview(tmp_path: Path, pixels: NDArray[np.uint8]) -> Path:
    path = tmp_path / "preview.jpg"
    Image.fromarray(pixels).save(path, quality=85)
    return path


def test_a_raw_alone_is_the_whole_frame(tmp_path: Path) -> None:
    measured = measured_with(written(tmp_path, picture(40, 60)), None)
    assert measured is not None
    assert (measured.place, measured.unplaced) == (WHOLE, None)


def test_the_place_is_measured_against_the_cameras_picture(tmp_path: Path) -> None:
    """The camera zoomed by 2, so the RAW shows twice as much on each side."""
    photo = made_up(1)
    camera = preview(tmp_path, jpg_of(photo, Rect(0.25, 0.25, 0.5, 0.5), (1200, 800)))

    measured = measured_with(written(tmp_path, raw_of(photo), camera), camera)

    assert measured is not None and measured.place is not None
    assert measured.unplaced is None
    assert np.allclose(list(asdict(measured.place).values()), [-0.5, -0.5, 2, 2], atol=0.002)


def test_a_crop_in_the_camera_leaves_the_raw_the_whole_frame(tmp_path: Path) -> None:
    photo = made_up(1)
    camera = preview(tmp_path, jpg_of(photo, Rect(0, 0.078125, 1, 0.84375), (1200, 675)))
    measured = measured_with(written(tmp_path, raw_of(photo), camera), camera)
    assert measured is not None and measured.place is not None
    assert np.allclose(list(asdict(measured.place).values()), [0, 0, 1, 1], atol=0.002)


@pytest.mark.parametrize(
    ("camera", "why"),
    [
        ("another photo", Unplaced.NO_MATCH),
        ("one grey", Unplaced.NO_MATCH),
        ("two pixels", Unplaced.NO_MATCH),
        ("missing", Unplaced.NO_PREVIEW),
        ("damaged", Unplaced.PREVIEW_DAMAGED),
        ("empty", Unplaced.PREVIEW_DAMAGED),
        ("huge by its header", Unplaced.PREVIEW_DAMAGED),
    ],
)
def test_what_cannot_be_told_is_kept_with_its_reason_and_the_picture_is_made(
    tmp_path: Path, camera: str, why: Unplaced
) -> None:
    match camera:
        case "another photo":
            path = preview(tmp_path, jpg_of(made_up(2), WHOLE, (1200, 800)))
        case "one grey":
            path = preview(tmp_path, np.full((800, 1200, 3), 118, dtype=np.uint8))
        case "two pixels":
            path = preview(tmp_path, np.zeros((1, 2, 3), dtype=np.uint8))
        case "missing":
            path = tmp_path / "preview.jpg"
        case "empty":
            path = tmp_path / "preview.jpg"
            path.touch()
        case "huge by its header":
            path = preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))
            content = path.read_bytes()
            at = content.index(b"\xff\xc0") + 5
            path.write_bytes(content[:at] + b"\xff\xff" * 2 + content[at + 4 :])
        case _:
            path = preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))
            path.write_bytes(path.read_bytes()[:5000])

    made = written(tmp_path, raw_of(made_up(1)), path)

    assert size_of(made) == (1200, 800)
    measured = measured_with(made, path)
    assert measured is not None
    assert (measured.place, measured.unplaced) == (None, why)
    assert measured.detail


def test_a_raw_alone_is_never_left_without_its_place(tmp_path: Path) -> None:
    camera = tmp_path / "preview.jpg"
    made = written(tmp_path, picture(40, 60), camera)
    assert measured_with(made, camera) is not None
    assert measured_with(made, None) is None


def test_a_place_that_is_no_number_is_no_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Nowhere:
        def raw_in(self, frame: object) -> Rect:
            return Rect(math.nan, 0, 1, 1)

    monkeypatch.setattr(reduced_module, "find_place", lambda *_: Nowhere())
    camera = preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))
    measured = measured_with(written(tmp_path, picture(40, 60), camera), camera)
    assert measured is not None
    assert (measured.place, measured.unplaced) == (None, Unplaced.NO_MATCH)


def test_a_preview_that_comes_later_is_measured_after_all(tmp_path: Path) -> None:
    camera = tmp_path / "preview.jpg"
    made = written(tmp_path, raw_of(made_up(1)), camera)
    assert measured_with(made, camera) is not None

    preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))

    assert measured_with(made, camera) is None


@pytest.mark.parametrize("before", ["damaged", "of another photo"])
def test_a_preview_that_is_written_again_is_measured_again(tmp_path: Path, before: str) -> None:
    camera = preview(tmp_path, jpg_of(made_up(2), WHOLE, (1200, 800)))
    if before == "damaged":
        camera.write_bytes(b"no picture")
    made = written(tmp_path, raw_of(made_up(1)), camera)
    first = measured_with(made, camera)
    assert first is not None and first.place is None
    assert measured_with(made, camera) == first

    preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))

    assert measured_with(made, camera) is None
    again = measured_with(written(tmp_path, raw_of(made_up(1)), camera), camera)
    assert again is not None and again.place is not None


def test_a_place_that_was_found_stays_when_the_preview_is_written_again(tmp_path: Path) -> None:
    """So an analysis run again sets no RAW back."""
    camera = preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))
    made = written(tmp_path, raw_of(made_up(1)), camera)
    os.utime(camera, ns=(1, 1))
    assert measured_with(made, camera) is not None
    camera.unlink()
    assert measured_with(made, camera) is not None


def test_a_disk_that_fails_under_the_preview_is_not_kept_as_damage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = preview(tmp_path, jpg_of(made_up(1), WHOLE, (1200, 800)))
    real = Path.open

    def fails(path: Path, *given: Any, **named: Any) -> Any:
        if path == camera:
            raise OSError(errno.EIO, "Input/output error", str(path))
        return real(path, *given, **named)

    with monkeypatch.context() as broken:
        broken.setattr(Path, "open", fails)
        with pytest.raises(OSError, match="Input/output"):
            written(tmp_path, raw_of(made_up(1)), camera)
    assert list(tmp_path.glob("**/*.json")) == []

    measured = measured_with(written(tmp_path, raw_of(made_up(1)), camera), camera)
    assert measured is not None and measured.place is not None


def test_a_disk_that_does_not_answer_leaves_what_was_measured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    camera = tmp_path / "preview.jpg"
    made = written(tmp_path, raw_of(made_up(1)), camera)
    real = Path.stat

    def fails(path: Path, **named: Any) -> os.stat_result:
        if path == camera:
            raise OSError(errno.ESTALE, "Stale file handle", str(path))
        return real(path, **named)

    monkeypatch.setattr(Path, "stat", fails)
    assert measured_with(made, camera) is not None


def test_the_preview_is_the_one_that_the_analysis_makes(settings: Settings) -> None:
    raw, jpg, sidecar = (
        FileRecord(
            id=number,
            roll_id=1,
            shot_id=1,
            rel_path=PurePosixPath(name),
            size=1,
            sha256=sha,
            kind=kind,
            format=form,
            stage=Stage.INBOX,
        )
        for number, (name, sha, kind, form) in enumerate(
            (
                ("A.RAF", ONE, FileKind.RAW, "raf"),
                ("A.HIF", TWO, FileKind.RENDERED, "heic"),
                ("A.XMP", "3" * 64, FileKind.SIDECAR, "xmp"),
            )
        )
    )
    shot = Shot(1, 1, "DCIM/A", ShotShape.RAW_RENDERED, Decision.UNDECIDED)
    found = camera_picture(settings, ROLL, shot, [raw, jpg, sidecar])
    assert found is not None
    assert found.file == jpg
    assert found.preview == cache_path(settings, ROLL, TWO, ProxySize.PREVIEW)
    assert camera_picture(settings, ROLL, shot, [raw]) is None


def test_a_disk_that_fails_is_no_damaged_render(tmp_path: Path) -> None:
    """A damaged render is made again, and a disk that fails would only cost another one."""
    with pytest.raises(FileNotFoundError):
        write_reduced(tmp_path / "nothing.tif", tmp_path / "out.rgb16", None)


@pytest.mark.parametrize("shape", [(2300, 3451), (3451, 2300)])
def test_reducing_in_strips_gives_the_numbers_of_one_go(shape: tuple[int, int]) -> None:
    """In one go it takes 2 GB for 102 megapixels, and the queue has 2.2."""
    full = np.random.default_rng(5).integers(0, 65536, (*shape, 3), dtype=np.uint16)
    small = reduced(full)
    for channel in range(3):
        whole = Image.fromarray(full[..., channel].astype(np.float32))
        size = (small.shape[1], small.shape[0])
        values = np.asarray(whole.resize(size, Image.Resampling.LANCZOS))
        assert np.array_equal(small[..., channel], np.clip(np.rint(values), 0, 65535))


def test_reducing_holds_little_beside_the_picture() -> None:
    full = np.zeros((4000, 6000, 3), dtype=np.uint16)
    tracemalloc.start()  # It counts numpy's arrays, and not Pillow's copy of one strip.
    try:
        reduced(full)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 0.6 * full.nbytes


def test_it_is_made_in_a_process_of_its_own_with_the_same_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def here(path: Path) -> None:
        raise AssertionError("read in the process that asked")

    monkeypatch.setattr("image_roll.render.reduced.read_rgb16", here)
    write_tiff(tmp_path / "render.tif", picture(40, 60))
    write_reduced_apart(tmp_path / "render.tif", tmp_path / "out.rgb16", None)
    assert np.array_equal(numbers_in(tmp_path / "out.rgb16"), picture(40, 60))

    (tmp_path / "render.tif").write_bytes(b"no picture")
    with pytest.raises(ExportError, match="not a TIFF"):
        write_reduced_apart(tmp_path / "render.tif", tmp_path / "out.rgb16", None)
    with pytest.raises(FileNotFoundError):
        write_reduced_apart(tmp_path / "nothing.tif", tmp_path / "out.rgb16", None)


@pytest.mark.parametrize("at_once", [16, 5], ids=["whole", "in short reads"])
def test_a_look_at_a_picture_reads_its_header_and_no_more(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at_once: int
) -> None:
    """The dataset is a network share, and a count looks at 900 of them. Python reads as much as a
    block of the file system in one go, which is up to 1 MiB there."""
    path = reduced_file(settings, ROLL, ONE)
    write_tiff(tmp_path / "render.tif", picture(40, 60))
    write_reduced(tmp_path / "render.tif", path, None)
    real, taken = Path.open, []

    class Watched(io.FileIO):
        def read(self, size: int | None = -1, /) -> bytes:
            return super().read(min(size or 0, at_once)) or b""

        def close(self) -> None:
            if not self.closed:
                taken.append(os.lseek(self.fileno(), 0, os.SEEK_CUR))
            super().close()

    def opened(file: Path, mode: str = "r", buffering: int = -1, **more: Any) -> Any:
        if file != path:
            return real(file, mode, buffering, **more)
        raw = Watched(file)
        return raw if buffering == 0 else io.BufferedReader(raw)

    monkeypatch.setattr(Path, "open", opened)
    assert size_of(path) == (60, 40)
    ready = ready_picture(settings, ROLL, ONE, None)
    assert ready is not None and (ready.width, ready.height) == (60, 40)
    assert taken == [16, 16]


def test_a_process_the_kernel_ends_is_told_as_a_lack_of_memory() -> None:
    with pytest.raises(FileNotRenderedError) as caught:
        _apart(signal.raise_signal, signal.SIGKILL)
    assert caught.value.why is Why.MEMORY


def test_the_close_takes_every_reduced_picture_of_the_roll(settings: Settings) -> None:
    """Its review is over, so nobody edits a photo of it, kept or not."""
    other = "2026-12-02_test_01"
    paths = [reduced_file(settings, roll, sha) for roll in (ROLL, other) for sha in (ONE, TWO)]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    unfinished = paths[0].with_name(f".{paths[0].name}.part")
    unfinished.touch()

    assert drop_files(settings, ROLL, {ONE}).left == ()

    assert [path.exists() for path in paths] == [False, False, True, True]
    assert not unfinished.exists()
    assert LONG_SIDE == 2048
    drop_roll(settings, other)
    assert not any(path.exists() for path in paths)
