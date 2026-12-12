"""Fixtures for the review API tests: the demo roll behind FastAPI's test client."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from image_roll.config import Settings
from image_roll.web.app import create_app
from tests.demo import support
from tests.web.support import BASE_URL


@pytest.fixture(scope="session")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """The session's demo dataset. Read it, never change it."""
    return support.template(tmp_path_factory)


@pytest.fixture(scope="module")
def shared(demo: Settings, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """One copy of the demo dataset for a module's read-only tests."""
    return support.copy_of(demo, tmp_path_factory.mktemp("shared") / "photos")


@pytest.fixture(scope="module")
def reader(shared: Settings) -> Iterator[TestClient]:
    """A client for requests that change nothing."""
    with TestClient(create_app(shared, static_dir=None), base_url=BASE_URL) as client:
        yield client


@pytest.fixture
def dataset(demo: Settings, tmp_path: Path) -> Settings:
    """A copy of the demo dataset that one test may change."""
    return support.copy_of(demo, tmp_path / "photos")


@pytest.fixture
def client(dataset: Settings) -> Iterator[TestClient]:
    """A client on a dataset of the test's own."""
    with TestClient(create_app(dataset, static_dir=None), base_url=BASE_URL) as opened:
        yield opened
