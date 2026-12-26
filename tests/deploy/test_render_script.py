"""The wrappers of the heavy commands against stubs (``deploy/bin/image-roll-render`` and
``image-roll-check-presets``).

The real script runs with its fixed paths pointed into a temporary folder. ``systemd-run`` and
``systemctl`` are stubs, so no root is needed. Real systemd stays untested.
"""

from __future__ import annotations

import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep

import pytest

import image_roll.cli

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SCRIPT = DEPLOY / "bin" / "image-roll-render"
CHECK_SCRIPT = DEPLOY / "bin" / "image-roll-check-presets"
SHELLS = [shell for shell in ("/bin/sh", "/bin/dash") if Path(shell).exists()]

_SYSTEMD_RUN = """#!/bin/sh
if ( : >&9 ) 2> /dev/null; then echo "the run holds the lock" >> "{folder}/leaked"; fi
printf '%s\\n' "$@" > "{folder}/asked"
if [ -e "{folder}/hold" ]; then
    echo $$ > "{folder}/pid.part"
    mv "{folder}/pid.part" "{folder}/pid"
    exec sleep 600
fi
exit "$(cat "{folder}/status")"
"""
_SYSTEMCTL = """#!/bin/sh
echo "$@" > "{folder}/stopped"
kill "$(cat "{folder}/pid")"
"""
# macOS has no flock. The file "upgrading" plays an upgrade that does not end.
_FLOCK = """#!/bin/sh
echo "$@" > "{folder}/locked"
[ ! -e "{folder}/upgrading" ]
"""


@dataclass(frozen=True, slots=True)
class Wrapper:
    folder: Path
    command: list[str]

    @property
    def asked(self) -> list[str]:
        return (self.folder / "asked").read_text().splitlines()


@dataclass(frozen=True, slots=True)
class Heavy:
    """A wrapper, the command it runs and arguments the command takes."""

    script: Path
    command: list[str]
    arguments: list[str]


RENDER = Heavy(
    SCRIPT, ["render"], ["2026-12-01_test_01", "IMG 0001", "${IMAGE_ROLL_IMMICH_API_KEY}"]
)
CHECK = Heavy(CHECK_SCRIPT, ["presets", "check"], ["--correct"])


@pytest.fixture(params=[RENDER, CHECK], ids=["render", "check-presets"])
def heavy(request: pytest.FixtureRequest) -> Heavy:
    found: Heavy = request.param
    return found


@pytest.fixture(params=SHELLS)
def wrapper(tmp_path: Path, heavy: Heavy, request: pytest.FixtureRequest) -> Wrapper:
    text = heavy.script.read_text(encoding="utf-8")
    fixed = 'PATH="/usr/local/sbin'
    assert text.count(fixed) == 1
    script = tmp_path / "wrapper"
    text = text.replace(fixed, f'PATH="{tmp_path}:/usr/local/sbin')
    lock = 'upgrade_lock="/run/image-roll/'
    assert text.count(lock) == 1
    script.write_text(text.replace(lock, f'upgrade_lock="{tmp_path}/run/'))
    stubs = {"systemd-run": _SYSTEMD_RUN, "systemctl": _SYSTEMCTL, "flock": _FLOCK}
    for name, stub in stubs.items():
        (tmp_path / name).write_text(stub.format(folder=tmp_path))
        (tmp_path / name).chmod(0o755)
    (tmp_path / "status").write_text("0")
    return Wrapper(tmp_path, [request.param, str(script)])


def test_it_runs_with_the_limits_and_without_a_network(wrapper: Wrapper, heavy: Heavy) -> None:
    done = subprocess.run([*wrapper.command, *heavy.arguments], check=False, timeout=60)

    assert done.returncode == 0
    cut = wrapper.asked.index("--")
    options, command = set(wrapper.asked[:cut]), wrapper.asked[cut + 1 :]
    assert command == ["/opt/image-roll/bin/image-roll", *heavy.command, *heavy.arguments]
    parsed = image_roll.cli.build_parser().parse_args(command[1:])
    if heavy is RENDER:
        assert parsed.names == heavy.arguments
    else:
        assert parsed.chart_change == "correct"
    assert {
        "--uid=image-roll",
        "--gid=image-roll",
        "--wait",
        # systemd would put the settings' values where an argument says $NAME.
        "--expand-environment=no",
        "--property=EnvironmentFile=/etc/image-roll/image-roll.env",
        "--property=MemoryMax=2200M",
        "--property=MemorySwapMax=0",
        "--property=OOMPolicy=continue",
        "--property=CPUWeight=20",
        "--property=IOWeight=20",
        "--property=PrivateNetwork=yes",
        "--property=IPAddressDeny=any",
        "--property=InaccessiblePaths=-/run/systemd/resolve",
        "--property=InaccessiblePaths=-/run/dbus/system_bus_socket",
    } <= options


def test_it_waits_for_an_upgrade_and_starts_nothing_during_one(wrapper: Wrapper) -> None:
    subprocess.run([*wrapper.command, "roll"], check=True, timeout=60)
    assert (wrapper.folder / "locked").read_text() == "--shared --timeout 900 9\n"
    lock = wrapper.folder / "run" / "upgrade.lock"
    assert lock.stat().st_mode & 0o777 == 0o600

    (wrapper.folder / "asked").unlink()
    (wrapper.folder / "upgrading").touch()
    done = subprocess.run(
        [*wrapper.command, "roll"], check=False, timeout=60, capture_output=True, text=True
    )
    assert done.returncode == 75
    assert "an upgrade has been running" in done.stderr
    assert not (wrapper.folder / "leaked").exists()
    assert not (wrapper.folder / "asked").exists()


def test_the_commands_exit_code_is_the_wrappers(wrapper: Wrapper) -> None:
    (wrapper.folder / "status").write_text("1")
    assert subprocess.run([*wrapper.command, "roll"], check=False, timeout=60).returncode == 1


@pytest.mark.parametrize(
    ("sent", "code"), [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)]
)
def test_stopping_the_wrapper_stops_the_unit(
    wrapper: Wrapper, sent: signal.Signals, code: int
) -> None:
    (wrapper.folder / "hold").touch()
    process = subprocess.Popen([*wrapper.command, "roll"])
    try:
        # A file, and no named pipe: under load macOS can leave whoever opens one asleep.
        deadline = monotonic() + 60
        while not (wrapper.folder / "pid").exists():
            assert monotonic() < deadline, "the stand-in for systemd-run did not start"
            sleep(0.01)
        process.send_signal(sent)
        assert process.wait(timeout=60) == code
    finally:
        process.kill()
        process.wait()
    [unit] = [option.partition("=")[2] for option in wrapper.asked if option.startswith("--unit=")]
    assert (wrapper.folder / "stopped").read_text() == f"stop {unit}.service\n"


def test_only_the_queues_path_unit_starts_a_render_by_itself() -> None:
    """The commands a person runs stay theirs. The queue holds only what a person asked for in
    the app, and no timer starts it: it may run at night, so nothing else may fill it."""
    queue = "image-roll-render-queue"
    for path in DEPLOY.rglob("*"):
        if path.is_file() and not path.name.endswith(".example"):
            text = path.read_text(encoding="utf-8")
            if path.name == "image-roll-upgrade":
                # It stops the queue's two units, and starts the path unit if that ran before.
                text = text.replace(f"{queue}.service", "").replace(f"{queue}.path", "")
            if not path.name.startswith(queue):
                assert queue not in text and "image-roll render-queue" not in text, path
                if path != SCRIPT:
                    assert "image-roll-render" not in text and "image-roll render" not in text, path
            else:
                assert path.suffix in (".path", ".service")
                runs = [line for line in text.splitlines() if line.startswith("Exec")]
                expected = ["ExecStart=/opt/image-roll/bin/image-roll render-queue"]
                assert runs == (expected if path.suffix == ".service" else []), path
            if path != CHECK_SCRIPT:
                assert "check-presets" not in text and "presets check" not in text, path
