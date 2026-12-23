"""A render and an analysis never run together, in either order. Two analyses still may."""

from __future__ import annotations

from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.errors import ImageRollError
from image_roll.heavy_work import BusyError, analysis_turn, render_turn


def test_a_render_waits_for_the_analysis_to_end(settings: Settings) -> None:
    with analysis_turn(settings), pytest.raises(BusyError) as caught, render_turn(settings):
        pass
    assert "an analysis is running" in caught.value.message
    assert "Wait for an analysis to end" in (caught.value.hint or "")
    with render_turn(settings):
        pass


def test_a_second_render_is_told_that_it_is_a_render_that_runs(settings: Settings) -> None:
    with render_turn(settings), pytest.raises(BusyError) as caught, render_turn(settings):
        pass
    assert "another render is running" in caught.value.message


def test_an_analysis_waits_for_the_render_to_end(settings: Settings) -> None:
    with render_turn(settings), pytest.raises(BusyError) as caught, analysis_turn(settings):
        pass
    assert "a render is running" in caught.value.message
    assert "pgrep -l darktable-cli" in (caught.value.hint or "")
    with analysis_turn(settings):
        pass


def test_a_refused_render_does_not_keep_the_next_one_out(settings: Settings) -> None:
    with analysis_turn(settings), pytest.raises(BusyError), render_turn(settings):
        pass
    with render_turn(settings):
        pass


def test_two_analyses_may_run_together(settings: Settings) -> None:
    with analysis_turn(settings), analysis_turn(settings):
        pass


def test_the_lock_is_beside_the_catalogue_and_stays(settings: Settings, tmp_path: Path) -> None:
    moved = Settings(
        photos_root=settings.photos_root, catalogue_db_override=tmp_path / "catalogue.db"
    )
    with render_turn(moved):
        pass
    assert (tmp_path / ".heavy-work.lock").is_file()


def test_a_lock_that_cannot_be_opened_says_which_file(settings: Settings) -> None:
    settings.heavy_work_lock.mkdir()
    for turn in (analysis_turn, render_turn):
        with pytest.raises(ImageRollError, match="heavy-work"), turn(settings):
            pass
