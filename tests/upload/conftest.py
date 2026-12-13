"""Fixtures for the upload tests: a promoted roll and a fake ``immich-go``.

No test contacts a real Immich server. The fake is ``fake_immich_go.py``, which
the ``fake`` fixture installs as an executable and points ``Settings`` at.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import promote_roll
from tests.promote.rolls import VIDEO, BuiltRoll, build_roll
from tests.support.decisions import keep_all_but
from tests.upload import fake_immich_go

SERVER = "http://immich.test:2283"
API_KEY = "s3cr3t-Api-Key-0123456789abcdef"


@dataclass(frozen=True, slots=True)
class FakeImmichGo:
    """The fake binary and what it recorded."""

    path: Path

    def behave(
        self,
        *,
        roll: str | None = None,
        exit_code: int = 0,
        stderr: str = "",
        log: str = "clean",
        log_error: str = "stack creation failed",
        file_events: Sequence[tuple[str, str, str] | tuple[str, str, str, str]] = (),
    ) -> None:
        """Set how the fake behaves, for every roll or for the one named ``roll``.

        ``log`` is ``clean``, ``error`` (one ERROR entry holding ``log_error``),
        ``severe`` (an entry above ERROR), ``missing`` (no file), ``empty``,
        ``text`` (the text format) or ``truncated`` (a cut-off last line). ``{key}``
        in ``stderr`` or ``log_error`` becomes the API key the fake received.
        A negative ``exit_code`` kills the fake with that signal. ``file_events``
        are extra log entries about files, each a level, a message, a file name and,
        when a fourth item is given, the entry's ``reason``.
        """
        config = json.loads(self._config.read_text())
        behaviour = {
            "exit_code": exit_code,
            "stderr": stderr,
            "log": log,
            "log_error": log_error,
            "file_events": [list(event) for event in file_events],
        }
        if roll is None:
            config["default"] = behaviour
        else:
            config["rolls"][roll] = behaviour
        self._config.write_text(json.dumps(config))

    @property
    def calls(self) -> list[dict[str, Any]]:
        """One record per run of the fake, oldest first."""
        record = self.path.parent / "calls.jsonl"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text().splitlines()]

    @property
    def _config(self) -> Path:
        return self.path.parent / "config.json"


@pytest.fixture
def fake(tmp_path: Path) -> FakeImmichGo:
    """A fake ``immich-go`` that succeeds with a clean log until told otherwise."""
    folder = tmp_path / "fake-immich-go"
    folder.mkdir()
    script = folder / "immich-go"
    script.write_text(f"#!{sys.executable}\n{Path(fake_immich_go.__file__).read_text()}")
    script.chmod(0o755)
    result = FakeImmichGo(path=script)
    (folder / "config.json").write_text(json.dumps({"default": {}, "rolls": {}}))
    result.behave()
    return result


@pytest.fixture
def settings(settings: Settings, fake: FakeImmichGo) -> Settings:
    """The temporary dataset, pointed at the fake immich-go and a server that does not exist."""
    return replace(settings, immich_go=str(fake.path), immich_server=SERVER, immich_api_key=API_KEY)


@pytest.fixture
def catalogue(settings: Settings) -> Iterator[Catalogue]:
    with Catalogue.open(settings.catalogue_db) as opened:
        yield opened


def promoted_roll(settings: Settings, catalogue: Catalogue, name: str) -> BuiltRoll:
    """A roll with one shot of every shape, every shot but its video marked keep, promoted
    and ``READY``."""
    built = build_roll(settings, catalogue, name)
    keep_all_but(catalogue, built.roll.id, (VIDEO,))
    promote_roll(catalogue, settings, name)
    return built


@pytest.fixture
def ready(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    """One promoted roll waiting in the outbox."""
    return promoted_roll(settings, catalogue, "2026-12-01_test_01")
