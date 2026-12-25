"""One finished check for the whole session, and copies of it that a test may change."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from image_roll.config import Settings
from tests.presets.support import Shoot, standard


@pytest.fixture(scope="session")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Shoot:
    """Five photos and two presets, checked. Read it, never change it."""
    settings = Settings(photos_root=tmp_path_factory.mktemp("presets") / "photos")
    settings.ensure_layout()
    shoot = standard(settings)
    shoot.check()
    return shoot


@pytest.fixture
def shoot(finished: Shoot, tmp_path: Path) -> Shoot:
    """A copy of the finished check. Its files keep their times, so nothing in it is new."""
    root = tmp_path / "copy"
    shutil.copytree(finished.settings.photos_root, root)
    copy = Shoot(Settings(photos_root=root))
    copy.renders = dict(finished.renders)
    return copy
