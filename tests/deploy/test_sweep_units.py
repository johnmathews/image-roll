"""The systemd units that run the retention sweep every day (``docs/runbook.md`` §5)."""

from __future__ import annotations

import configparser
from pathlib import Path

import pytest

import image_roll.cli

UNITS = Path(__file__).resolve().parents[2] / "deploy" / "systemd"
SERVICE = UNITS / "image-roll-sweep.service"
TIMER = UNITS / "image-roll-sweep.timer"


def unit(path: Path) -> configparser.ConfigParser:
    """A unit file's sections and keys, case kept."""
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    parser.optionxform = str  # type: ignore[assignment, method-assign]
    parser.read_string(path.read_text(encoding="utf-8"))
    return parser


def test_the_service_runs_the_sweep_once_as_the_service_user() -> None:
    service = unit(SERVICE)["Service"]

    assert service["Type"] == "oneshot"
    assert service["ExecStart"] == "/opt/image-roll/bin/image-roll sweep"
    command, *flags = service["ExecStart"].split()[1:]
    parser = image_roll.cli.build_parser()
    assert parser.parse_args([command, *flags]).dry_run is False


@pytest.mark.parametrize("other", ["image-roll-upload.service", "image-roll-web.service"])
def test_the_service_has_the_user_and_the_settings_file_of_the_other_units(other: str) -> None:
    service, existing = unit(SERVICE)["Service"], unit(UNITS / other)["Service"]

    for key in ("User", "Group", "EnvironmentFile"):
        assert service[key] == existing[key], key
    assert unit(SERVICE)["Unit"]["Documentation"] == unit(UNITS / other)["Unit"]["Documentation"]


def test_the_service_waits_for_the_clock_and_the_dataset() -> None:
    """A deletion is decided by the clock: the run waits for time sync after a boot."""
    section = unit(SERVICE)["Unit"]

    assert "time-sync.target" in section["After"].split()
    assert "time-sync.target" in section["Wants"].split()
    assert section["RequiresMountsFor"].startswith("/")
    assert "Install" not in unit(SERVICE)  # only the timer starts it


def test_the_timer_runs_daily_and_catches_up_after_downtime() -> None:
    timer = unit(TIMER)

    assert timer["Timer"]["OnCalendar"].startswith("*-*-* ")
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Timer"].get("Unit", "image-roll-sweep.service") == "image-roll-sweep.service"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_the_timer_runs_after_the_quiet_hours() -> None:
    """No image-roll timer runs from midnight to 09:00, so the dataset's disks can sleep."""
    hour = int(unit(TIMER)["Timer"]["OnCalendar"].split()[1].split(":")[0])

    assert 9 <= hour <= 23


def test_no_unit_names_a_real_host_or_address() -> None:
    for path in (SERVICE, TIMER):
        text = path.read_text(encoding="utf-8")
        assert "192.168." not in text and "10.0." not in text and "@" not in text
