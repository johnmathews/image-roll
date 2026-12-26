"""One finished check for the whole run, and copies of it that a test may change."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from image_roll.config import Settings
from tests.presets.support import Shoot, standard
from tests.shared import folder_of_the_run, made_once

HERE = Path(__file__).parent


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """One test on the finished check goes first. So one worker makes the check while the others
    run other tests, and in a run of the whole suite nobody waits for it."""
    for place, item in enumerate(items):
        if "finished" in getattr(item, "fixturenames", ()) and item.path.parent == HERE:
            items.insert(0, items.pop(place))
            return


@pytest.fixture(scope="session")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Shoot:
    """Six photos and two presets, checked. Read it, never change it: it takes 20 seconds, so
    the workers of a run share one."""

    def make(folder: Path) -> Shoot:
        settings = Settings(photos_root=folder / "photos")
        settings.ensure_layout()
        shoot = standard(settings)
        shoot.check()
        return shoot

    return made_once(folder_of_the_run(tmp_path_factory) / "presets", make)


@pytest.fixture
def shoot(finished: Shoot, tmp_path: Path) -> Shoot:
    """A copy of the finished check. Its files keep their times, so nothing in it is new."""
    root = tmp_path / "copy"
    shutil.copytree(finished.settings.photos_root, root)
    copy = Shoot(Settings(photos_root=root))
    copy.renders = dict(finished.renders)
    return copy
