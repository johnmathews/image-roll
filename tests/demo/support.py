"""One demo roll for the whole test session, and cheap copies of it.

Building the roll draws and analyses about fifty pictures, so the suite does
it once. A test that changes the dataset works on its own copy.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from image_roll.catalogue.models import Roll
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.build import DemoResult, build_demo_roll

#: No exiftool exists at this path, so a demo that reached for exiftool would fail.
NO_EXIFTOOL = "/nonexistent/exiftool-is-not-needed"

_template: tuple[Settings, DemoResult] | None = None


def new_settings(root: Path) -> Settings:
    return Settings(photos_root=root, exiftool=NO_EXIFTOOL)


def built(factory: pytest.TempPathFactory) -> tuple[Settings, DemoResult]:
    """The dataset every copy starts from, and what building it reported."""
    global _template
    if _template is None:
        settings = new_settings(factory.mktemp("demo-template") / "photos")
        result = build_demo_roll(settings)
        assert result.created
        _template = (settings, result)
    return _template


def template(factory: pytest.TempPathFactory) -> Settings:
    """The dataset every copy starts from. Tests never write to it."""
    return built(factory)[0]


def copy_of(source: Settings, root: Path) -> Settings:
    """A dataset of its own with the same roll. The catalogue holds no absolute path."""
    shutil.copytree(source.photos_root, root)
    return new_settings(root)


def demo_roll(settings: Settings) -> Roll:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        (roll,) = catalogue.list_rolls()
        return roll


def tree(folder: Path) -> dict[str, tuple[str, int]]:
    """Every file under ``folder`` with its checksum and mode: what "untouched" means."""
    return {
        path.relative_to(folder).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_mode,
        )
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
