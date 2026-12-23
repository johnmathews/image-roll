"""One render by the real darktable, of a synthetic DNG."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import tifffile

from image_roll.config import ENV_DARKTABLE_CLI, Settings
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
