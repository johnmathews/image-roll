"""The demo's preset check: one of everything the Presets page draws."""

from __future__ import annotations

from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.demo.presets import JUDGED, build_demo_presets
from image_roll.presets.record import State, read_check
from tests.presets.support import photo, preset, tree


def test_it_has_a_pass_a_fail_a_missing_export_and_a_photo_not_judged(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # No program may be needed.
    monkeypatch.setenv("PATH", str(tmp_path))

    done = build_demo_presets(settings)

    assert done is not None
    check = read_check(settings)
    assert check == done.check
    assert check.finished is not None
    first, second = JUDGED
    assert {each.name: each.state for each in check.presets} == {
        None: State.PASSES,
        "Clean sky": State.PHOTO_MISSING,
        "Faded green": State.FAILS,
        "Soft mono": State.NOT_JUDGED,
        "Warm evening": State.PASSES,
    }
    assert photo(check, "Faded green", first).state is State.FAILS
    assert photo(check, "Faded green", second).state is State.PASSES
    failing = photo(check, "Faded green", first).result
    assert failing is not None
    assert failing.seen > 0.1
    assert failing.over > 0.1
    assert photo(check, "Soft mono", second).reason
    assert len(preset(check, None).photos) == len(JUDGED)


def test_a_presets_folder_that_is_there_is_left_alone(settings: Settings) -> None:
    settings.preset_exports.mkdir(parents=True)
    (settings.preset_exports / "mine.tif").write_text("the only copy")
    before = tree(settings.presets)

    assert build_demo_presets(settings) is None

    assert tree(settings.presets) == before
    assert not settings.preset_check.exists()
