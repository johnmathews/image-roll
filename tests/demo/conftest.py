"""Fixtures for the demo roll tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from image_roll.config import Settings
from image_roll.demo.build import DemoResult
from tests.demo import support


@pytest.fixture(scope="session")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """The session's demo dataset. Read it, never change it."""
    return support.template(tmp_path_factory)


@pytest.fixture
def empty(tmp_path: Path) -> Settings:
    """Settings for a dataset root that does not exist yet."""
    return support.new_settings(tmp_path / "photos")


@pytest.fixture(scope="session")
def demo_result(tmp_path_factory: pytest.TempPathFactory) -> DemoResult:
    """What ``build_demo_roll`` returned for the session's dataset."""
    return support.built(tmp_path_factory)[1]
