"""The quiet hours: by the clock on the wall, also on the two nights that it changes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from image_roll.config import ENV_PHOTOS_ROOT, ENV_QUIET_HOURS, ENV_TIME_ZONE, Settings
from image_roll.errors import ConfigError
from image_roll.quiet_hours import QuietHours

USUAL = QuietHours.read()


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "end"),
    [
        # Winter: Amsterdam is an hour ahead of UTC.
        ("2026-12-26 22:59:59", None),
        ("2026-12-26 23:00", "2026-12-27 08:00"),
        ("2026-12-27 07:59:59", "2026-12-27 08:00"),
        ("2026-12-27 08:00", None),
        # Summer: two hours.
        ("2026-07-01 21:59:59", None),
        ("2026-07-01 22:00", "2026-07-02 07:00"),
        ("2026-07-02 07:00", None),
        # The night the clock goes forward: 8 hours.
        ("2027-03-27 23:00", "2027-03-28 07:00"),
        ("2027-03-28 06:59:59", "2027-03-28 07:00"),
        ("2027-03-28 07:00", None),
        # The night it goes back: 10 hours, and 02:30 comes twice.
        ("2026-10-24 22:00", "2026-10-25 08:00"),
        ("2026-10-25 00:30", "2026-10-25 08:00"),
        ("2026-10-25 01:30", "2026-10-25 08:00"),
        ("2026-10-25 07:59:59", "2026-10-25 08:00"),
        ("2026-10-25 08:00", None),
    ],
)
def test_the_hours_are_those_of_the_clock_in_amsterdam(now: str, end: str | None) -> None:
    until = USUAL.until(at(now))
    assert until == (None if end is None else at(end))
    if until is not None:
        assert until.isoformat()[11:16] == "09:00"  # as it is said to a person


def test_hours_over_midnight() -> None:
    hours = QuietHours.read("22:30-06:00", "UTC")
    assert hours.until(at("2026-12-26 22:29")) is None
    assert hours.until(at("2026-12-26 22:30")) == at("2026-12-27 06:00")
    assert hours.until(at("2026-12-27 05:59")) == at("2026-12-27 06:00")
    assert hours.until(at("2026-12-27 06:00")) is None


def test_an_end_that_comes_twice_is_never_in_the_past() -> None:
    hours = QuietHours.read("00:00-02:30")
    second = at("2026-10-25 01:10")  # 02:10 for the second time
    until = hours.until(second)
    assert until is not None and until.astimezone(UTC) - second == timedelta(minutes=20)


def test_without_quiet_hours_no_time_is_quiet() -> None:
    hours = QuietHours.read("none")
    assert all(hours.until(at(f"2026-12-26 {hour:02}:00")) is None for hour in range(24))


def test_the_settings_have_the_hours(tmp_path: Path) -> None:
    env = {ENV_PHOTOS_ROOT: str(tmp_path)}
    assert Settings.from_env(env).quiet_hours == USUAL == Settings(tmp_path).quiet_hours
    other = Settings.from_env({**env, ENV_QUIET_HOURS: "01:00-07:30", ENV_TIME_ZONE: "UTC"})
    assert other.quiet_hours == QuietHours.read("01:00-07:30", "UTC")


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        (ENV_QUIET_HOURS, "0-9", "'0-9' is not two times of day"),
        (ENV_QUIET_HOURS, "00:00-24:00", "'00:00-24:00' is not two times of day"),
        (ENV_TIME_ZONE, "Europe/Nowhere", "there is no time zone 'Europe/Nowhere'"),
        (ENV_TIME_ZONE, "../etc", "there is no time zone '../etc'"),
    ],
)
def test_hours_that_make_no_sense_stop_every_command(
    tmp_path: Path, name: str, value: str, said: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        Settings.from_env({ENV_PHOTOS_ROOT: str(tmp_path), name: value})
    assert said in caught.value.message
    assert caught.value.hint is not None and "00:00-09:00" in caught.value.hint
