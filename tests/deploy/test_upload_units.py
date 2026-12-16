"""The systemd units that start the upload (``docs/promote-upload.md`` §3.1, #43)."""

from __future__ import annotations

import image_roll.cli
from tests.deploy.test_sweep_units import UNITS, unit

SERVICE = UNITS / "image-roll-upload.service"
PATH = UNITS / "image-roll-upload.path"
TIMER = UNITS / "image-roll-upload.timer"


def test_the_service_uploads_every_ready_roll_and_nothing_else() -> None:
    service = unit(SERVICE)["Service"]

    assert service["Type"] == "oneshot"
    command, *flags = service["ExecStart"].split()[1:]
    args = image_roll.cli.build_parser().parse_args([command, *flags])
    assert (command, args.all_ready, args.retry, args.dry_run) == ("upload", True, False, False)


def test_the_service_waits_for_the_dataset_like_the_sweep() -> None:
    """The timer starts the upload at boot: it must not run before the dataset is mounted."""
    mounts = unit(SERVICE)["Unit"]["RequiresMountsFor"]

    assert mounts.startswith("/")
    assert mounts == unit(UNITS / "image-roll-sweep.service")["Unit"]["RequiresMountsFor"]


def test_the_path_unit_watches_ready_in_each_outbox_roll_folder() -> None:
    path = unit(PATH)

    assert path["Path"]["PathExistsGlob"].endswith("/20_outbox/*/READY")
    assert path["Path"]["Unit"] == "image-roll-upload.service"


def test_the_timer_starts_the_upload_every_15_minutes_outside_the_quiet_hours() -> None:
    """The fallback for a READY the path unit did not see, from 09:00 to 23:45 only."""
    timer = unit(TIMER)

    assert timer["Timer"]["Unit"] == "image-roll-upload.service"
    assert timer["Timer"]["OnCalendar"] == "*-*-* 09..23:00/15:00"
    assert timer["Install"]["WantedBy"] == "timers.target"
    assert timer["Unit"]["Documentation"] == unit(SERVICE)["Unit"]["Documentation"]


def test_the_timer_starts_no_run_in_the_quiet_hours_even_after_a_boot() -> None:
    """A boot or a missed run must not wake the dataset's disks between 00:00 and 09:00."""
    timer = unit(TIMER)["Timer"]

    for key in ("OnBootSec", "OnStartupSec", "OnActiveSec", "OnUnitActiveSec", "OnUnitInactiveSec"):
        assert key not in timer, key
    assert timer.get("Persistent", "false") == "false"


def test_no_upload_unit_names_a_real_host_or_address() -> None:
    for path in (SERVICE, PATH, TIMER):
        text = path.read_text(encoding="utf-8")
        assert "192.168." not in text and "10.0." not in text and "@" not in text
