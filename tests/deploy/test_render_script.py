"""The render wrapper against stub commands (deploy/bin/image-roll-render).

The real script runs with its fixed paths pointed into a temporary folder. ``systemd-run`` and
``systemctl`` are stubs, so no root is needed. Real systemd stays untested.
"""

from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

import image_roll.cli

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SCRIPT = DEPLOY / "bin" / "image-roll-render"
SHELLS = [shell for shell in ("/bin/sh", "/bin/dash") if Path(shell).exists()]

_SYSTEMD_RUN = """#!/bin/sh
printf '%s\\n' "$@" > "{folder}/asked"
if [ -e "{folder}/hold" ]; then
    echo $$ > "{folder}/pid"
    echo held > "{folder}/pipe"
    exec sleep 600
fi
exit "$(cat "{folder}/status")"
"""
_SYSTEMCTL = """#!/bin/sh
echo "$@" > "{folder}/stopped"
kill "$(cat "{folder}/pid")"
"""


@dataclass(frozen=True, slots=True)
class Wrapper:
    folder: Path
    command: list[str]

    @property
    def asked(self) -> list[str]:
        return (self.folder / "asked").read_text().splitlines()


@pytest.fixture(params=SHELLS)
def wrapper(tmp_path: Path, request: pytest.FixtureRequest) -> Wrapper:
    text = SCRIPT.read_text(encoding="utf-8")
    fixed = 'PATH="/usr/local/sbin'
    assert text.count(fixed) == 1
    script = tmp_path / "wrapper"
    script.write_text(text.replace(fixed, f'PATH="{tmp_path}:/usr/local/sbin'))
    for name, stub in (("systemd-run", _SYSTEMD_RUN), ("systemctl", _SYSTEMCTL)):
        (tmp_path / name).write_text(stub.format(folder=tmp_path))
        (tmp_path / name).chmod(0o755)
    (tmp_path / "status").write_text("0")
    return Wrapper(tmp_path, [request.param, str(script)])


def test_the_render_runs_with_the_limits_and_without_a_network(wrapper: Wrapper) -> None:
    arguments = ["2026-12-01_test_01", "IMG 0001", "${IMAGE_ROLL_IMMICH_API_KEY}"]

    done = subprocess.run([*wrapper.command, *arguments], check=False, timeout=60)

    assert done.returncode == 0
    cut = wrapper.asked.index("--")
    options, command = set(wrapper.asked[:cut]), wrapper.asked[cut + 1 :]
    assert command == ["/opt/image-roll/bin/image-roll", "render", *arguments]
    assert image_roll.cli.build_parser().parse_args(command[1:]).names == arguments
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


def test_the_renders_exit_code_is_the_wrappers(wrapper: Wrapper) -> None:
    (wrapper.folder / "status").write_text("1")
    assert subprocess.run([*wrapper.command, "roll"], check=False, timeout=60).returncode == 1


@pytest.mark.parametrize(
    ("sent", "code"), [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)]
)
def test_stopping_the_wrapper_stops_the_unit(
    wrapper: Wrapper, sent: signal.Signals, code: int
) -> None:
    os.mkfifo(wrapper.folder / "pipe")
    (wrapper.folder / "hold").touch()
    process = subprocess.Popen([*wrapper.command, "roll"])
    try:
        with (wrapper.folder / "pipe").open() as pipe:
            assert pipe.readline() == "held\n"
        process.send_signal(sent)
        assert process.wait(timeout=60) == code
    finally:
        process.kill()
        process.wait()
    [unit] = [option.partition("=")[2] for option in wrapper.asked if option.startswith("--unit=")]
    assert (wrapper.folder / "stopped").read_text() == f"stop {unit}.service\n"


def test_nothing_starts_a_render_by_itself() -> None:
    for path in DEPLOY.rglob("*"):
        if path.is_file() and path != SCRIPT and not path.name.endswith(".example"):
            text = path.read_text(encoding="utf-8")
            assert "image-roll-render" not in text and "image-roll render" not in text, path
