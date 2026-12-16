"""Fixtures for the upload tests: a promoted roll, a fake ``immich-go`` and a fake Immich.

No test contacts a real Immich server. The fake immich-go is ``fake_immich_go.py``,
which the ``fake`` fixture installs as an executable and points ``Settings`` at.
The fake Immich is ``fake_immich.py``: it answers the checksum check on a local
port (:data:`SERVER`) from what the fake immich-go uploaded.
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
from tests.upload import fake_immich, fake_immich_go

#: The fake Immich, on a local port.
SERVER = fake_immich.url()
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
        not_uploaded: Sequence[str] = (),
        trashed: Sequence[str] = (),
    ) -> None:
        """Set how the fake behaves, for every roll or for the one named ``roll``.

        ``log`` is ``clean``, ``error`` (one ERROR entry holding ``log_error``),
        ``severe`` (an entry above ERROR), ``missing`` (no file), ``empty``,
        ``text`` (the text format) or ``truncated`` (a cut-off last line). ``{key}``
        in ``stderr`` or ``log_error`` becomes the API key the fake received.
        A negative ``exit_code`` kills the fake with that signal. ``file_events``
        are extra log entries about files, each a level, a message, a file name and,
        when a fourth item is given, the entry's ``reason``. ``not_uploaded`` names files of
        the roll folder, by their path in it, that the fake does not put in the fake Immich,
        and ``trashed`` the ones it puts in Immich's trash.
        """
        config = json.loads(self._config.read_text())
        behaviour = {
            "exit_code": exit_code,
            "stderr": stderr,
            "log": log,
            "log_error": log_error,
            "file_events": [list(event) for event in file_events],
            "not_uploaded": list(not_uploaded),
            "trashed": list(trashed),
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

    def immich_answers(self, answer: str) -> None:
        """Set how the fake Immich answers the check: one of ``fake_immich.ANSWERS``."""
        assert answer in fake_immich.ANSWERS
        (self.path.parent / fake_immich.BEHAVIOUR).write_text(json.dumps({"answer": answer}))

    @property
    def immich_calls(self) -> list[dict[str, Any]]:
        """Each request the fake Immich received, oldest first."""
        return fake_immich.calls(self.path.parent)

    @property
    def immich_holds(self) -> dict[str, dict[str, bool]]:
        """What the fake Immich holds: each SHA-1, and whether it is in the trash."""
        return fake_immich.holdings(self.path.parent)

    @property
    def _config(self) -> Path:
        return self.path.parent / "config.json"


@pytest.fixture
def fake(tmp_path: Path) -> Iterator[FakeImmichGo]:
    """A fake ``immich-go`` that succeeds with a clean log until told otherwise, and the fake
    Immich it uploads to, which answers the check from what it holds."""
    folder = tmp_path / "fake-immich-go"
    folder.mkdir()
    script = folder / "immich-go"
    script.write_text(f"#!{sys.executable}\n{Path(fake_immich_go.__file__).read_text()}")
    script.chmod(0o755)
    result = FakeImmichGo(path=script)
    (folder / "config.json").write_text(json.dumps({"default": {}, "rolls": {}}))
    result.behave()
    fake_immich.serve_from(folder)
    yield result
    fake_immich.serve_from(None)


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
