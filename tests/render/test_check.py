"""What counts as a render: darktable's exit code does not say, so the file is read back."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import ImageCms

from image_roll.render.check import raw_pixels, tiff_fault
from tests.analysis.dng import dng_bytes
from tests.render.stub import picture, write_tiff

GOOD = picture()


def test_a_whole_16_bit_srgb_picture_has_no_fault(tmp_path: Path) -> None:
    path = tmp_path / "good.tif"
    write_tiff(path, GOOD)

    assert tiff_fault(path, expected_pixels=None) is None
    assert tiff_fault(path, expected_pixels=GOOD.shape[0] * GOOD.shape[1]) is None


@pytest.mark.parametrize(
    ("pixels", "options", "expected", "fault"),
    [
        ((GOOD >> 8).astype(np.uint8), {}, None, "8 bits"),
        ((GOOD / 65535).astype(np.float32), {"predictor": False}, None, "not 16"),
        (GOOD[:, :, 0], {"photometric": "minisblack"}, None, "RGB"),
        (np.dstack([GOOD, GOOD[:, :, 0]]), {"extrasamples": ["unassalpha"]}, None, "4 channels"),
        (GOOD, {"compression": None, "predictor": False}, None, "not compressed"),
        (GOOD, {"iccprofile": None}, None, "sRGB"),
        (GOOD, {"iccprofile": b"nonsense"}, None, "sRGB"),
        (
            GOOD,
            {"iccprofile": ImageCms.ImageCmsProfile(ImageCms.createProfile("XYZ")).tobytes()},
            None,
            "sRGB",
        ),
        (GOOD[:120, :160], {}, None, "only 160 by 120"),
        (GOOD, {}, 40_000_000, "the RAW has 40,000,000 pixels"),
    ],
)
def test_each_fault_is_named(
    tmp_path: Path, pixels: Any, options: dict[str, Any], expected: int | None, fault: str
) -> None:
    path = tmp_path / "bad.tif"
    write_tiff(path, pixels, **options)

    found = tiff_fault(path, expected_pixels=expected)

    assert found is not None and fault in found


@pytest.mark.parametrize("content", [b"", b"II*\0", b"\xff\xd8\xff\xe0 a jpeg"])
def test_a_file_that_is_no_tiff_is_a_fault(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "bad.tif"
    path.write_bytes(content)

    assert "not a TIFF" in (tiff_fault(path, expected_pixels=None) or "")
    assert "not a TIFF" in (tiff_fault(tmp_path / "absent.tif", expected_pixels=None) or "")


def test_a_picture_that_ends_early_is_a_fault(tmp_path: Path) -> None:
    path = tmp_path / "bad.tif"
    write_tiff(path, GOOD)
    path.write_bytes(path.read_bytes()[:-2000])

    for read_all in (True, False):
        assert tiff_fault(path, expected_pixels=None, read_all=read_all) is not None


def test_damage_inside_the_picture_is_found_by_reading_all_of_it(tmp_path: Path) -> None:
    path = tmp_path / "bad.tif"
    write_tiff(path, GOOD)
    content = bytearray(path.read_bytes())
    middle = len(content) // 2
    content[middle : middle + 200] = bytes(200)
    path.write_bytes(content)

    assert tiff_fault(path, expected_pixels=None, read_all=False) is None
    assert tiff_fault(path, expected_pixels=None) is not None


def test_the_raws_own_size_is_read_and_unknown_when_nothing_can_tell(tmp_path: Path) -> None:
    raw = tmp_path / "photo.dng"
    raw.write_bytes(dng_bytes(np.full((64, 96), 4000, dtype=np.uint16)))
    assert raw_pixels(raw) == 64 * 96

    raw.write_bytes(b"not a RAW")
    assert raw_pixels(raw) is None
