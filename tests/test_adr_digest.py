"""The ADR digest gate goes red when the digest misses an ADR."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check_adr_digest.py"


def run_gate(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True, check=False
    )


def copy_adrs(tmp_path: Path) -> Path:
    shutil.copytree(REPO / "docs" / "adr", tmp_path / "docs" / "adr")
    return tmp_path


def test_the_repository_digest_accounts_for_every_adr() -> None:
    result = run_gate(REPO)
    assert result.returncode == 0, result.stdout + result.stderr


def test_an_adr_missing_from_the_digest_fails_the_gate(tmp_path: Path) -> None:
    root = copy_adrs(tmp_path)
    digest = root / "docs" / "adr" / "in-force.md"
    text = digest.read_text()
    assert "- **In force:** 0001\n" in text
    digest.write_text(text.replace("- **In force:** 0001\n", ""))
    result = run_gate(root)
    assert result.returncode == 1
    assert "0001" in result.stdout + result.stderr


def test_a_digest_citing_a_missing_adr_fails_the_gate(tmp_path: Path) -> None:
    root = copy_adrs(tmp_path)
    digest = root / "docs" / "adr" / "in-force.md"
    digest.write_text(
        digest.read_text().replace("- **In force:** 0006", "- **In force:** 0006, 0099")
    )
    assert run_gate(root).returncode == 1
