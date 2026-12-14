"""Fixtures for the search tests: a fake documentation server and the settings that reach it."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.search.fake_docs import FakeDocs, fake_docs_server


@pytest.fixture
def fake_docs() -> Iterator[FakeDocs]:
    with fake_docs_server() as fake:
        yield fake
