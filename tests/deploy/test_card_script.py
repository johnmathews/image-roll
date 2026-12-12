"""The card script against stub commands (deploy/bin/image-roll-ingest-card).

The harness beside this file runs the real script, with its fixed paths pointed
into a temporary folder, under ``/bin/sh`` and ``/bin/dash``. ``mount``,
``umount``, ``mountpoint`` and ``runuser`` are stubs, so nothing is mounted and
no root is needed. Real udev, systemd and ``runuser`` stay untested.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "bin" / "image-roll-ingest-card"
HARNESS = Path(__file__).with_name("card_script_harness.py")


@pytest.mark.skipif(not Path("/bin/dash").exists(), reason="the harness needs /bin/dash")
def test_the_card_script_passes_every_stub_scenario(tmp_path: Path) -> None:
    """Mount, ingest, unmount, analyse: unmounted on every exit, with a fixed user and PATH."""
    done = subprocess.run(
        [sys.executable, str(HARNESS), str(SCRIPT), str(tmp_path / "work")],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    failed = [line for line in done.stdout.splitlines() if "FAIL" in line]
    assert done.returncode == 0, "\n".join(failed) or done.stderr
    assert "ALL PASSED" in done.stdout
