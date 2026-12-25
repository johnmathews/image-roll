"""Setting tags of the scratch copy to 0, with the real exiftool."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from image_roll.config import ENV_EXIFTOOL
from image_roll.render.copy_tags import set_to_zero
from image_roll.render.errors import FileNotRenderedError
from image_roll.render.recipe import RECIPE
from tests.analysis.dng import dng_bytes

pytestmark = pytest.mark.requires_exiftool

PHOTO, MAIN = RECIPE.zeroed_tags


@pytest.fixture
def exiftool() -> str:
    """The real one, in place of the stand-in the other render tests use."""
    return os.environ.get(ENV_EXIFTOOL, "").strip() or "exiftool"


def dng(exiftool: str, path: Path, *tags: str) -> Path:
    mosaic = np.arange(64 * 64, dtype=np.uint16).reshape(64, 64)
    path.write_bytes(dng_bytes(mosaic))
    if tags:
        subprocess.run(
            [exiftool, "-q", "-overwrite_original", *(f"-{tag}" for tag in tags), str(path)],
            check=True,
        )
    return path


def compensation(exiftool: str, path: Path) -> dict[str, float]:
    said = subprocess.run(
        [exiftool, "-json", "-n", "-a", "-G1", "-ExposureCompensation", str(path)],
        capture_output=True,
        check=True,
    )
    [tags] = json.loads(said.stdout)
    del tags["SourceFile"]
    return dict(tags)


@pytest.mark.parametrize("held", [(PHOTO,), (MAIN,), (PHOTO, MAIN)])
def test_the_tag_is_set_to_0_where_it_is_and_nothing_else_changes(
    exiftool: str, tmp_path: Path, held: Sequence[str]
) -> None:
    mosaic = np.arange(64 * 64, dtype="<u2").tobytes()
    other = ("IFD0:BaselineExposure=0.5", "ExifIFD:ISO=200", "IFD0:Orientation#=6")
    path = dng(exiftool, tmp_path / "photo.dng", *other, *(f"{tag}=-1.3" for tag in held))
    without = dng(exiftool, tmp_path / "without.dng", *other, *(f"{tag}=0" for tag in held))
    assert compensation(exiftool, path) == dict.fromkeys(held, -1.3)

    set_to_zero(exiftool, path, RECIPE.zeroed_tags)

    assert compensation(exiftool, path) == dict.fromkeys(held, 0)
    assert mosaic in path.read_bytes()
    assert path.read_bytes() == without.read_bytes()
    assert {each.name for each in tmp_path.iterdir()} == {"photo.dng", "without.dng"}


@pytest.mark.parametrize("tags", [(), (f"{PHOTO}=0",)])
def test_a_copy_with_nothing_to_undo_keeps_its_bytes(
    exiftool: str, tmp_path: Path, tags: Sequence[str]
) -> None:
    path = dng(exiftool, tmp_path / "photo.dng", *tags)
    before = path.read_bytes(), path.stat().st_ino
    set_to_zero(exiftool, path, RECIPE.zeroed_tags)
    assert (path.read_bytes(), path.stat().st_ino) == before


def test_a_file_exiftool_cannot_read_is_refused(exiftool: str, tmp_path: Path) -> None:
    path = tmp_path / "photo.dng"
    path.write_bytes(bytes(range(256)) * 8)
    with pytest.raises(FileNotRenderedError, match="exposure compensation"):
        set_to_zero(exiftool, path, RECIPE.zeroed_tags)
