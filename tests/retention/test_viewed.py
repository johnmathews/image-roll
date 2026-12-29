"""What is kept, uploaded, set aside and deleted never depends on what was viewed (ADR-0056)."""

from __future__ import annotations

from collections.abc import Collection
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.models import REJECT_RETENTION
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.retention import sweep as sweep_module
from tests.ingest.support import finish_roll
from tests.promote.rolls import SHOTS, build_roll, tree
from tests.retention.conftest import NOT_KEPT, Clock

ROLL = "2026-12-01_test_01"
EVERY_SHOT = tuple(key for key, _, _ in SHOTS)


def outcome(root: Path, viewed: Collection[str], keep_all: bool, clock: Clock) -> dict[str, Any]:
    """What a roll with these shots viewed comes to, from the approval to the sweep's deletion."""
    settings = Settings(photos_root=root)
    settings.ensure_layout()
    found: dict[str, Any] = {}
    with Catalogue.open(settings.catalogue_db) as catalogue:
        built = build_roll(settings, catalogue, ROLL)
        ids = [built.shots[key].id for key in viewed]
        if ids:
            assert catalogue.set_viewed(built.roll.id, ids, True, actor="web") == tuple(ids)
        finish_roll(settings, ROLL, not_kept=NOT_KEPT, keep_all=keep_all)
        files = catalogue.list_files(roll_id=built.roll.id)
        found["stages"] = {str(each.rel_path): each.stage for each in files}
        found["events"] = [
            (event.action, event.old, event.new)
            for event in catalogue.events()
            if event.action != "shots_viewed"
        ]
        found["folders"] = {
            name: tree(folder)
            for name, folder in (
                ("inbox", settings.inbox),
                ("done", settings.done),
                ("library", settings.library),
                ("rejected", settings.rejected),
            )
        }
        due = catalogue.deletable_files(clock() + REJECT_RETENTION + timedelta(days=1))
        found["deletable"] = {str(each.rel_path) for each in due}
        clock.advance(REJECT_RETENTION + timedelta(days=1))
        result = sweep_module.sweep(catalogue, settings)
        assert result.ok
        found["deleted"] = len(result.deleted)
        found["left"] = tree(settings.rejected), tree(settings.library)
    return found


@pytest.mark.parametrize("keep_all", [False, True])
def test_the_whole_way_is_the_same_whatever_was_viewed(
    tmp_path: Path, clock: Clock, keep_all: bool
) -> None:
    start = clock.now
    ways = []
    for number, viewed in enumerate(((), NOT_KEPT, NOT_KEPT[:1], EVERY_SHOT)):
        clock.set(start)
        ways.append(outcome(tmp_path / str(number), viewed, keep_all, clock))

    unseen, *seen = ways

    assert unseen["deleted"] == (0 if keep_all else len(NOT_KEPT))
    assert len(unseen["deletable"]) == unseen["deleted"]
    for way in seen:
        assert way == unseen
