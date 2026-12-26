"""The reduced picture: its form, and how it compares with the full one."""

from __future__ import annotations

import os
import signal
import struct
import tracemalloc
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.config import Settings
from image_roll.lut.errors import ExportError
from image_roll.preview_cache import drop_files, drop_roll
from image_roll.render.errors import FileNotRenderedError, Why
from image_roll.render.reduced import (
    LONG_SIDE,
    _apart,
    reduced,
    reduced_file,
    size_of,
    write_reduced,
    write_reduced_apart,
)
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


def written(tmp_path: Path, pixels: NDArray[np.uint16]) -> Path:
    write_tiff(tmp_path / "render.tif", pixels)
    target = tmp_path / "made" / f"{ONE}.recipe.rgb16"
    write_reduced(tmp_path / "render.tif", target)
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
    real = os.fsync

    def fsync(descriptor: int) -> None:
        seen.append(sorted(path.name for path in (tmp_path / "made").iterdir()))
        real(descriptor)

    monkeypatch.setattr(os, "fsync", fsync)
    written(tmp_path, picture(40, 60))
    assert seen == [[f".{ONE}.recipe.rgb16.part"]]
    assert [path.name for path in (tmp_path / "made").iterdir()] == [f"{ONE}.recipe.rgb16"]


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
        write_reduced(tmp_path / "render.tif", tmp_path / "out.rgb16")
    assert not (tmp_path / "out.rgb16").exists()


def test_a_disk_that_fails_is_no_damaged_render(tmp_path: Path) -> None:
    """A damaged render is made again, and a disk that fails would only cost another one."""
    with pytest.raises(FileNotFoundError):
        write_reduced(tmp_path / "nothing.tif", tmp_path / "out.rgb16")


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
    write_reduced_apart(tmp_path / "render.tif", tmp_path / "out.rgb16")
    assert np.array_equal(numbers_in(tmp_path / "out.rgb16"), picture(40, 60))

    (tmp_path / "render.tif").write_bytes(b"no picture")
    with pytest.raises(ExportError, match="not a TIFF"):
        write_reduced_apart(tmp_path / "render.tif", tmp_path / "out.rgb16")
    with pytest.raises(FileNotFoundError):
        write_reduced_apart(tmp_path / "nothing.tif", tmp_path / "out.rgb16")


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
