#!/usr/bin/env python3
"""Write what the install files say about themselves (docs/self-upgrade.md §2), as JSON.

The number is the count of commits up to this one. `main` only gets squash merges, so a later
version always has a higher number, and a server never goes back to an earlier one because an old
workflow run was started again.

Usage:
    python3 scripts/release_json.py > release.json

Run it in a full clone: a shallow one counts too few commits, and the script refuses it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

#: How many merges a message can look back on.
CHANGES = 40


def _git(repository: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repository), *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


def describe(repository: Path) -> dict[str, object]:
    if _git(repository, "rev-parse", "--is-shallow-repository") != "false":
        raise SystemExit("release_json: this clone is shallow, so the commits cannot be counted.")
    number = int(_git(repository, "rev-list", "--first-parent", "--count", "HEAD"))
    subjects = _git(repository, "log", "--first-parent", f"-{CHANGES}", "--format=%s").split("\n")
    return {
        "number": number,
        "commit": _git(repository, "rev-parse", "HEAD"),
        "changes": [
            {"number": number - back, "subject": subject} for back, subject in enumerate(subjects)
        ],
    }


if __name__ == "__main__":
    json.dump(describe(Path.cwd()), sys.stdout, indent=1, ensure_ascii=False)
    print()
