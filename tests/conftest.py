"""Fixtures shared by every test."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from image_roll.config import Settings

REQUIRE_TOOLS = os.environ.get("IMAGE_ROLL_REQUIRE_TOOLS") == "1"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings for an empty photos dataset in a temporary folder, layout created."""
    result = Settings(photos_root=tmp_path / "photos")
    result.ensure_layout()
    return result


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip tests that need exiftool when it is absent.

    With ``IMAGE_ROLL_REQUIRE_TOOLS=1`` (set in CI) the tests run anyway and fail,
    so a missing tool can never turn into a silently skipped check.
    """
    if REQUIRE_TOOLS or shutil.which(os.environ.get("IMAGE_ROLL_EXIFTOOL", "exiftool")) is not None:
        return
    skip = pytest.mark.skip(reason="exiftool is not installed")
    for item in items:
        if "requires_exiftool" in item.keywords:
            item.add_marker(skip)
