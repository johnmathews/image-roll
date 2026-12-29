"""Fixtures shared by every test."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from image_roll.analysis.model_passes import (
    DEFAULT_LOOK_ALIKES,
    DEFAULT_MODEL_SIGNALS,
    required_files,
)
from image_roll.analysis.models import not_ready
from image_roll.config import ENV_DARKTABLE_CLI, ENV_MODELS_DIR, Settings
from tests.sharding import Shard, shard

REQUIRE_TOOLS = os.environ.get("IMAGE_ROLL_REQUIRE_TOOLS") == "1"


def pytest_addoption(parser: pytest.Parser) -> None:
    """``--shard 1/3``: a third of the tests, as each of CI's runners takes one."""
    parser.addoption("--shard", type=shard, metavar="N/TOTAL", help="run one part of the tests")


def models_skip_reason() -> str | None:
    """Why the tests on the real models cannot run here, or ``None`` when they can.

    They run only when ``IMAGE_ROLL_MODELS_DIR`` names a folder holding every file the default
    model passes need, at its pinned size (``image-roll models fetch``): the face models,
    U²-Net, NIMA and CLIP. CI fetches none, so they skip there, whatever
    ``IMAGE_ROLL_REQUIRE_TOOLS`` says.
    """
    folder = os.environ.get(ENV_MODELS_DIR, "").strip()
    if not folder:
        return f"the real models are not fetched: {ENV_MODELS_DIR} is not set"
    missing = not_ready(Path(folder), required_files((*DEFAULT_MODEL_SIGNALS, DEFAULT_LOOK_ALIKES)))
    if missing:
        return f"the real models are not fetched: {', '.join(missing)} not in {folder}"
    return None


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings for an empty photos dataset in a temporary folder, layout created."""
    result = Settings(photos_root=tmp_path / "photos")
    result.ensure_layout()
    return result


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Take the tests of the shard asked for, and skip those whose tools are absent."""
    part: Shard | None = config.getoption("--shard")
    if part is not None:
        items[:], others = part.split(items)
        config.hook.pytest_deselected(items=others)
    skip_without_tools(items)


def skip_without_tools(items: list[pytest.Item]) -> None:
    """Skip the tests that need exiftool, darktable or the real models when those are absent.

    With ``IMAGE_ROLL_REQUIRE_TOOLS=1`` (set in CI) the exiftool tests run anyway and fail,
    so a missing tool can never turn into a silently skipped check. The model tests are
    opt-in: they skip unless the models are fetched (:func:`models_skip_reason`). So is the
    test on the real darktable, a program of 640 MB that CI does not install.
    """
    if shutil.which(os.environ.get(ENV_DARKTABLE_CLI, "").strip() or "darktable-cli") is None:
        for item in items:
            if "requires_darktable" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="darktable is not installed"))
    models = models_skip_reason()
    if models is not None:
        for item in items:
            if "requires_models" in item.keywords:
                item.add_marker(pytest.mark.skip(reason=models))
    if REQUIRE_TOOLS or shutil.which(os.environ.get("IMAGE_ROLL_EXIFTOOL", "exiftool")) is not None:
        return
    skip = pytest.mark.skip(reason="exiftool is not installed")
    for item in items:
        if "requires_exiftool" in item.keywords:
            item.add_marker(skip)
