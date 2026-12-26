"""The folder that pytest workers share."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tests.shared import made_once


def test_of_many_who_ask_at_once_one_makes_it(tmp_path: Path) -> None:
    makers: list[Path] = []

    def make(folder: Path) -> list[str]:
        makers.append(folder)
        time.sleep(0.05)
        (folder / "photo").write_text("a photo")
        return ["photo"]

    # Each opens the lock file for itself, as a process does.
    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(lambda _: made_once(tmp_path / "it", make), range(4)))

    assert found == [["photo"]] * 4
    [folder] = makers
    assert (folder / "photo").read_text() == "a photo"


def test_after_one_that_failed_the_next_starts_from_an_empty_folder(tmp_path: Path) -> None:
    def fails(folder: Path) -> int:
        (folder / "half").touch()
        raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):
        made_once(tmp_path / "it", fails)
    assert made_once(tmp_path / "it", lambda folder: len([*folder.iterdir()])) == 0
