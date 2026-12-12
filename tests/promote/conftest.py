"""Fixtures for the promote tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.promote.rolls import BuiltRoll, build_roll
from tests.support.decisions import keep_all_but


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    """The catalogue of the temporary dataset, open for the length of the test."""
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


@pytest.fixture
def built(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    """A read-only, catalogued roll with one shot of every shape, all undecided."""
    return build_roll(settings, catalogue)


@pytest.fixture
def kept_roll(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    """A read-only, catalogued roll with one shot of every shape, every shot marked keep.

    Only a shot marked keep is promoted (ADR-0013), so a test about anything but the
    decisions starts here and clears the keep of the shots it wants left out.
    """
    built = build_roll(settings, catalogue)
    keep_all_but(catalogue, built.roll.id)
    return BuiltRoll(
        roll=built.roll,
        shots={shot.key: shot for shot in catalogue.list_shots(built.roll.id)},
        contents=built.contents,
    )
