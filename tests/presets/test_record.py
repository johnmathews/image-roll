"""The file the page is drawn from."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from image_roll.config import Settings
from image_roll.lut.own_change import Change
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.record import (
    GONE_AFTER,
    Alive,
    Check,
    PhotoCheck,
    PresetCheck,
    Result,
    SpotOff,
    State,
    Step,
    left_unfinished,
    read_check,
    running_step,
    shown,
    write_check,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
OWN = Change(0.21, 0.9)


@pytest.fixture
def settings(settings: Settings) -> Settings:
    settings.preset_check.mkdir()
    return settings


def of(*states: State) -> PresetCheck:
    photos = tuple(PhotoCheck(f"P{number}", state) for number, state in enumerate(states))
    return PresetCheck("id", "Warm", photos)


def test_a_presets_state_is_its_verdict_or_why_it_has_none() -> None:
    passes, fails, waiting = State.PASSES, State.FAILS, State.WAITING
    assert of(*[passes] * 4, fails).state is passes
    assert of(*[passes] * 3, fails, fails).state is fails
    missing = State.PHOTO_MISSING
    assert of(missing, missing).state is State.NOT_JUDGED, "only a photo can be missing"
    for other in (State.CHART_MISSING, State.NOT_JUDGED):
        assert of(*[passes] * 4, other).state is passes
        assert of(*[passes] * 3, other, other).state is fails
        assert of(*[passes] * 3, other, fails).state is fails
        assert of(other, other).state is other
        assert of(other, other).verdict is None
    assert of(*[passes] * 5, waiting).state is waiting
    assert of(passes, fails, fails, waiting, waiting).state is fails, "nothing can change that"
    assert of().state is State.NOT_JUDGED


def result(typical: float, worst: float) -> Result:
    return Result("a" * 64, 6, 4, typical, worst, 1, 1, 0, 0, (), SpotOff(0, 0, 0, 0), OWN)


def test_one_bad_photo_fails_a_preset_whatever_the_others_do() -> None:
    def preset_with(worst: Result) -> PresetCheck:
        photos = [PhotoCheck(f"P{n}", State.PASSES, result=result(1, 2)) for n in range(14)]
        return PresetCheck("id", "Warm", (*photos, PhotoCheck("X", worst.state, result=worst)))

    assert preset_with(result(6.0, 16.0)).state is State.PASSES
    assert preset_with(result(6.1, 8)).state is State.FAILS
    assert preset_with(result(1, 16.1)).state is State.FAILS


def test_a_check_reads_back_as_it_was_written(settings: Settings) -> None:
    photos = (
        PhotoCheck("P1", State.WAITING),
        PhotoCheck("P2", State.FAILS, inputs="x", result=result(4, 9)),
    )
    check = Check(NOW, presets=(PresetCheck("id", None, photos, ("A remark.",)),))
    write_check(settings, check)
    assert read_check(settings) == check
    assert [path.name for path in settings.preset_check.iterdir()] == ["check.json"]


def test_a_check_judged_by_other_limits_is_not_read(settings: Settings) -> None:
    write_check(settings, Check(NOW))
    path = settings.preset_check / "check.json"
    record = json.loads(path.read_text())
    assert record["limits"]["badly"] == {"typical": 6.0, "worst": 16.0}
    record["limits"]["badly"]["typical"] = 4.0
    path.write_text(json.dumps(record))

    with pytest.raises(PresetCheckError, match="by other limits than those of now"):
        read_check(settings)


def test_no_check_is_no_error(settings: Settings) -> None:
    assert read_check(settings) is None
    settings.preset_check.rmdir()
    assert read_check(settings) is None


@pytest.mark.parametrize(
    "text",
    ["", "{", "[]", '{"format": 1}', '{"format": 3}', '{"format": 3, "started": "yesterday"}'],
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
