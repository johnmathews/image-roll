"""Fixtures for the render tests, and the check that no render touches an original.

Every run goes through :func:`guard`, so the before-and-after comparison of the inbox, the
library and the set-aside files holds for every test here.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.render import run as run_module
from image_roll.render.run import RenderSummary
from tests.promote.rolls import BuiltRoll, build_roll, snapshot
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
    return replace(settings, darktable_cli=str(stub.program), exiftool=str(exiftool.program))


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


@pytest.fixture
def built(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    """A roll with one shot of every shape. Two of its files are RAW."""
    return build_roll(settings, catalogue)


def originals(settings: Settings) -> dict[str, Any]:
    """Every path, mode, time and byte of the folders that hold originals."""
    return {
        str(folder): snapshot(folder)
        for folder in (settings.inbox, settings.library, settings.rejected)
    }


@pytest.fixture(autouse=True)
def guard(monkeypatch: pytest.MonkeyPatch) -> None:
    real = run_module._render

    def guarded(settings: Settings, *args: Any) -> RenderSummary:
        before = originals(settings)
        try:
            return real(settings, *args)
        finally:
            assert originals(settings) == before, "a render changed an original"

    monkeypatch.setattr(run_module, "_render", guarded)
