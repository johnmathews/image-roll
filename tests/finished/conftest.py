"""Fixtures for the tests of the finished photos: stand-ins for darktable and exiftool, no quiet
hours, and the check that no original is touched."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.quiet_hours import QuietHours
from tests.render.stub import StubEngine, StubExiftool, make_stub, make_stub_exiftool


@pytest.fixture
def stub(tmp_path: Path) -> Iterator[StubEngine]:
    made = make_stub(tmp_path / "stub")
    yield made
    made.end()


@pytest.fixture
def exiftool(tmp_path: Path) -> StubExiftool:
    return make_stub_exiftool(tmp_path / "stub-exiftool")


@pytest.fixture
def settings(settings: Settings, stub: StubEngine, exiftool: StubExiftool) -> Settings:
    return replace(
        settings,
        darktable_cli=str(stub.program),
        exiftool=str(exiftool.program),
        quiet_hours=QuietHours.read("none"),
    )


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened
