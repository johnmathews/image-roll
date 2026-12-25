"""The file the page is drawn from."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from image_roll.config import Settings
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.record import (
    GONE_AFTER,
    Alive,
    Check,
    PhotoCheck,
    PresetCheck,
    State,
    Step,
    left_unfinished,
    read_check,
    running_step,
    shown,
    write_check,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@pytest.fixture
def settings(settings: Settings) -> Settings:
    settings.preset_check.mkdir()
    return settings


def of(*states: State, still_open: bool = False) -> State:
    photos = tuple(PhotoCheck(f"P{number}", state) for number, state in enumerate(states))
    return PresetCheck("id", "Warm", photos, still_open).state


def test_one_failing_photo_fails_a_preset_and_only_all_passing_ones_pass_it() -> None:
    passes, fails = State.PASSES, State.FAILS
    assert of(passes, passes) is passes
    assert of(passes, fails) is fails
    for other in (State.WAITING, State.PHOTO_MISSING, State.CHART_MISSING, State.NOT_JUDGED):
        assert of(passes, other) is other
        assert of(other, fails) is fails
    assert of() is State.PHOTO_MISSING
    assert of(passes, still_open=True) is State.WAITING


def test_a_check_reads_back_as_it_was_written(settings: Settings) -> None:
    check = Check(NOW, presets=(PresetCheck("id", None, (PhotoCheck("P1", State.WAITING),)),))
    write_check(settings, check)
    assert read_check(settings) == check
    assert [path.name for path in settings.preset_check.iterdir()] == ["check.json"]


def test_no_check_is_no_error(settings: Settings) -> None:
    assert read_check(settings) is None
    settings.preset_check.rmdir()
    assert read_check(settings) is None


@pytest.mark.parametrize(
    "text",
    ["", "{", "[]", '{"format": 2}', '{"format": 1}', '{"format": 1, "started": "yesterday"}'],
)
def test_a_file_that_is_no_good_is_said(settings: Settings, text: str) -> None:
    (settings.preset_check / "check.json").write_text(text)
    with pytest.raises(PresetCheckError, match="cannot be read"):
        read_check(settings)


def test_a_check_runs_while_it_says_so(settings: Settings) -> None:
    alive = Alive(settings)
    assert running_step(settings) is None
    with alive.running():
        assert running_step(settings) is Step.RENDERING
        alive.step(Step.JUDGING)
        assert running_step(settings) is Step.JUDGING
    assert running_step(settings) is None
    alive.step(Step.FITTING)
    assert running_step(settings) is None, "one that ended says nothing any more"


def test_a_check_that_was_killed_stops_counting(settings: Settings) -> None:
    text = json.dumps({"at": NOW.isoformat(), "step": "judging"})
    (settings.preset_check / "running.json").write_text(text)
    assert running_step(settings, NOW + GONE_AFTER) is Step.JUDGING
    assert running_step(settings, NOW + GONE_AFTER + timedelta(seconds=1)) is None
    for bad in ("", "{}", '{"at": "x", "step": "judging"}'):
        (settings.preset_check / "running.json").write_text(bad)
        assert running_step(settings, NOW) is None
    left = left_unfinished(Check(NOW))
    assert left is not None
    assert "stopped before it was done" in left.message
    assert left_unfinished(Check(NOW, finished=NOW)) is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Warm evening", "Warm evening"),
        ("<img src=x>", "<img src=x>"),
        ("a\nb\x00c\x1b[31m", "a\ufffdb\ufffdc\ufffd[31m"),
        ("evil\u202egnp", "evil\ufffdgnp"),
        ("bad\udcff", "bad\ufffd"),
        ("e\u0301", "\u00e9"),
    ],
)
def test_a_name_is_shown_as_one_plain_line(name: str, expected: str) -> None:
    assert shown(name) == expected
    json.dumps(shown(name)).encode()
    shown(name).encode()
