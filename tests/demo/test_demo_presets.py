"""The demo's preset check: one of everything the Presets page draws."""

from __future__ import annotations

from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.demo.presets import (
    FAILS,
    FAILS_BADLY,
    MISSING,
    NOT_JUDGED,
    PHOTOS,
    build_demo_presets,
)
from image_roll.presets.record import State, read_check
from tests.presets.support import photo, tree


def test_it_has_every_state_the_page_draws(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # No program may be needed: neither darktable nor exiftool.
    monkeypatch.setenv("PATH", str(tmp_path))

    done = build_demo_presets(settings)

    assert done is not None
    check = read_check(settings)
    assert check == done.check
    assert check.finished is not None
    assert {each.name: (each.state, each.tally.not_passing) for each in check.presets} == {
        None: (State.PASSES, 0),
        "Clean sky": (State.PASSES, 1),
        "Faded green": (State.FAILS, 1),
        "Soft mono": (State.PASSES, 1),
        "Warm evening": (State.PASSES, 1),
    }
    for each in check.presets:
        assert [found.name for found in each.photos] == list(PHOTOS)
        assert each.tally.may_fail == 1

    # A preset that passes with a photo that does not, and one that fails for a bad photo.
    failing = photo(check, "Warm evening", FAILS)
    assert (failing.state, failing.badly) == (State.FAILS, False)
    bad = photo(check, "Faded green", FAILS_BADLY)
    assert (bad.state, bad.badly) == (State.FAILS, True)
    # Its map shows all three steps.
    assert bad.result is not None
    assert min(bad.result.within, bad.result.seen, bad.result.over) > 0.1
    # One that cannot be judged, and one that is not there.
    assert photo(check, "Soft mono", NOT_JUDGED).state is State.NOT_JUDGED
    assert photo(check, "Soft mono", NOT_JUDGED).reason
    assert photo(check, "Clean sky", MISSING).state is State.PHOTO_MISSING


def test_a_presets_folder_that_is_there_is_left_alone(settings: Settings) -> None:
    settings.preset_exports.mkdir(parents=True)
    (settings.preset_exports / "mine.tif").write_text("the only copy")
    before = tree(settings.presets)

    assert build_demo_presets(settings) is None

    assert tree(settings.presets) == before
    assert not settings.preset_check.exists()
