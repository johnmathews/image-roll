"""What the install files say about themselves (``scripts/release_json.py``)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from scripts.release_json import CHANGES, describe


def git(folder: Path, *arguments: str) -> str:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    return subprocess.run(
        ["git", "-C", str(folder), *identity, *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    folder = tmp_path / "repository"
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    for number in range(1, 4):
        git(folder, "commit", "--quiet", "--allow-empty", "-m", f'Merge "{number}"')
    return folder


def test_a_later_merge_has_a_higher_number(repository: Path) -> None:
    first = describe(repository)
    git(repository, "commit", "--quiet", "--allow-empty", "-m", "Merge 4")
    second = describe(repository)

    assert (first["number"], second["number"]) == (3, 4)
    assert second["commit"] == git(repository, "rev-parse", "HEAD")
    assert second["changes"] == [
        {"number": 4, "subject": "Merge 4"},
        {"number": 3, "subject": 'Merge "3"'},
        {"number": 2, "subject": 'Merge "2"'},
        {"number": 1, "subject": 'Merge "1"'},
    ]


def test_the_list_of_changes_has_an_end(repository: Path) -> None:
    for number in range(CHANGES):
        git(repository, "commit", "--quiet", "--allow-empty", "-m", str(number))
    changes = describe(repository)["changes"]
    assert isinstance(changes, list) and len(changes) == CHANGES


def test_a_shallow_clone_is_refused(repository: Path, tmp_path: Path) -> None:
    """It would count one commit, and no server would ever install that version."""
    shallow = tmp_path / "shallow"
    git(repository, "clone", "--quiet", "--depth=1", f"file://{repository}", str(shallow))
    with pytest.raises(SystemExit, match="shallow"):
        describe(shallow)
