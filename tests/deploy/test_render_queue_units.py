"""The systemd units that work off the render queue (``docs/render.md`` §10). Real systemd stays
untested."""

from __future__ import annotations

from pathlib import PurePosixPath

import image_roll.cli
from image_roll.config import Settings
from image_roll.render.queue import WAKE, WAKE_AHEAD, Queue
from tests.deploy.test_render_script import SCRIPT
from tests.deploy.test_sweep_units import UNITS, unit

SERVICE = UNITS / "image-roll-render-queue.service"
PATH = UNITS / "image-roll-render-queue.path"


def test_the_path_unit_sees_what_the_app_writes(settings: Settings) -> None:
    queue = Queue(settings)
    queue.ask("2026-12-01_test_01", "1" * 64)
    queue.wake()
    written = [*queue.folder.glob("*.request"), queue.folder / WAKE]

    lines = [line.partition("=") for line in PATH.read_text(encoding="utf-8").splitlines()]
    globs = [PurePosixPath(value) for name, _, value in lines if name == "PathExistsGlob"]
    for path, glob in zip(written, globs, strict=True):
        assert path.exists() and glob.parent.name == queue.folder.name
        assert PurePosixPath(path.name).match(glob.name)
    # The kept photos need no line of their own, so an installed unit sees them too.
    queue.wake(WAKE_AHEAD)
    assert (queue.folder / WAKE_AHEAD).exists() and PurePosixPath(WAKE_AHEAD).match(globs[1].name)
    assert ["Unit", "=", SERVICE.name] in [list(line) for line in lines]
    assert ["WantedBy", "=", "multi-user.target"] in [list(line) for line in lines]


def test_the_service_works_off_the_queue_and_nothing_else() -> None:
    service = unit(SERVICE)["Service"]
    assert service["Type"] == "oneshot"
    assert service["User"] == service["Group"] == "image-roll"
    program, *arguments = service["ExecStart"].split()
    assert program == "/opt/image-roll/bin/image-roll"
    assert arguments == ["render-queue"]
    image_roll.cli.build_parser().parse_args(arguments)


def test_the_service_has_the_limits_of_a_render_started_by_hand() -> None:
    service = unit(SERVICE)["Service"]
    by_hand: dict[str, list[str]] = {}
    for line in SCRIPT.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("--property="):
            key, _, value = line.strip().removesuffix("\\").strip()[11:].partition("=")
            by_hand.setdefault(key, []).append(value)
    by_hand["EnvironmentFile"] = ["/etc/image-roll/image-roll.env"]
    assert "MemoryMax" in by_hand and "PrivateNetwork" in by_hand
    assert {key: service[key] for key in by_hand} == {
        key: " ".join(values) for key, values in by_hand.items()
    }


def test_a_run_that_dies_starts_again_after_a_pause() -> None:
    service = unit(SERVICE)
    assert service["Service"]["Restart"] == "on-failure"
    assert int(service["Service"]["RestartSec"]) >= 10
    assert service["Unit"]["StartLimitIntervalSec"] == "0"
    assert service["Service"]["TimeoutStartSec"] == "infinity"


def test_the_service_asks_for_the_dataset_and_runs_without_it_too() -> None:
    """With RequiresMountsFor a mount that fails ends each start before the command runs. The
    path unit starts it again at once, and systemd gives the path unit up after 200 times."""
    section = unit(SERVICE)["Unit"]
    assert "RequiresMountsFor" not in section
    mounts = section["WantsMountsFor"]
    assert mounts == unit(UNITS / "image-roll-sweep.service")["Unit"]["RequiresMountsFor"]


def test_no_unit_of_the_queue_names_a_real_host_or_address() -> None:
    for path in (SERVICE, PATH):
        text = path.read_text(encoding="utf-8")
        assert "192.168." not in text and "10.0." not in text and "@" not in text
