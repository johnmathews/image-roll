"""Renders by the real darktable, of synthetic DNGs."""

from __future__ import annotations

import os
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from numpy.typing import NDArray

from image_roll.config import ENV_DARKTABLE_CLI, ENV_EXIFTOOL, Settings
from image_roll.render.recipe import RECIPE, Recipe
from image_roll.render.run import Rendered, render_folder
from tests.analysis.dng import dng_bytes
from tests.promote.rolls import snapshot


@pytest.mark.requires_darktable
def test_darktable_renders_a_dng_the_same_way_twice(tmp_path: Path) -> None:
    folder = tmp_path / "exported"
    folder.mkdir()
    # A grey ramp under a daylight balance, with enough pixels for a lens step and tiling.
    ramp = np.linspace(1000, 30_000, 1536, dtype=np.uint16)
    (folder / "ramp.dng").write_bytes(dng_bytes(np.tile(ramp, (1024, 1))))
    before = snapshot(folder)
    pictures = []
    for name in ("first", "second"):
        settings = Settings(
            photos_root=tmp_path / name,
            darktable_cli=os.environ.get(ENV_DARKTABLE_CLI, "").strip() or "darktable-cli",
        )
        settings.ensure_layout()

        summary = render_folder(settings, folder)

        [result] = summary.files
        assert isinstance(result, Rendered), result
        pictures.append(tifffile.imread(result.path))
        assert [path.name for path in result.path.parent.iterdir()] == [result.path.name]

    first, second = pictures
    assert first.dtype == np.uint16
    assert (first.ndim, first.shape[2]) == (3, 3)
    # Upright and whole: wide as the DNG is, dark on the left and bright on the right.
    assert first.shape[0] > 1000 and first.shape[1] > 1500
    columns = first[100:-100].mean(axis=(0, 2))
    assert columns[-100] > 2 * columns[100]
    # The files differ in the date of their colour profile. The pixels do not.
    assert np.array_equal(first, second)
    assert snapshot(folder) == before


@pytest.mark.requires_darktable
@pytest.mark.requires_exiftool
def test_a_render_keeps_the_compensation_and_adds_the_files_own_base_exposure(
    tmp_path: Path,
) -> None:
    """The second is why the exposure step has no fixed settings (ADR-0036)."""
    folder = tmp_path / "exported"
    folder.mkdir()
    exiftool = os.environ.get(ENV_EXIFTOOL, "").strip() or "exiftool"
    ramp = np.linspace(1000, 15_000, 1536, dtype=np.uint16)
    for name, tag in (
        ("plain", None),
        ("compensated", "ExifIFD:ExposureCompensation"),
        ("base", "IFD0:BaselineExposure"),
    ):
        path = folder / f"{name}.dng"
        path.write_bytes(dng_bytes(np.tile(ramp, (1024, 1))))
        if tag is not None:
            subprocess.run([exiftool, "-q", "-overwrite_original", f"-{tag}=1", path], check=True)
    settings = Settings(
        photos_root=tmp_path / "photos",
        darktable_cli=os.environ.get(ENV_DARKTABLE_CLI, "").strip() or "darktable-cli",
        exiftool=exiftool,
    )
    settings.ensure_layout()

    def rendered(recipe: Recipe) -> dict[str, NDArray[np.uint16]]:
        files = render_folder(settings, folder, recipe=recipe).files
        assert all(isinstance(each, Rendered) for each in files), files
        return {
            each.name: tifffile.imread(each.path) for each in files if isinstance(each, Rendered)
        }

    ours = rendered(RECIPE)
    undone = rendered(replace(RECIPE, zeroed_tags=()))

    assert np.array_equal(ours["compensated.dng"], ours["plain.dng"])
    assert undone["compensated.dng"].mean() < 0.8 * ours["plain.dng"].mean()
    assert ours["base.dng"].mean() > 1.2 * ours["plain.dng"].mean()
