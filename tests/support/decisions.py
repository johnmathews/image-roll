"""Decisions for tests: mark the keepers, and write the ``reject`` an old release stored.

Only a shot marked keep goes on (ADR-0013), so a test that wants "this roll with two shots
not kept" marks every other shot keep. ``Catalogue`` refuses the decision ``reject``, so a
catalogue from before that rule is made by writing the value behind the store.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection
from contextlib import closing

from image_roll.catalogue.models import Decision
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings


def keep_all_but(
    catalogue: Catalogue, roll_id: int, not_kept: Collection[str] = (), *, actor: str = "test"
) -> None:
    """Mark every shot of the roll keep, except the shots with these keys, which are left
    (or put back) undecided."""
    for shot in catalogue.list_shots(roll_id):
        decision = Decision.UNDECIDED if shot.key in not_kept else Decision.KEEP
        catalogue.set_decision(shot.id, decision, actor=actor)


def store_old_reject(settings: Settings, *shot_ids: int) -> None:
    """Give shots the decision ``reject`` as a release before ADR-0013 stored it."""
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as connection:
        for shot_id in shot_ids:
            connection.execute("UPDATE shots SET decision = 'reject' WHERE id = ?", (shot_id,))


def stored_decisions(settings: Settings, roll_id: int) -> dict[str, str]:
    """Each shot's decision as the row holds it, by key."""
    with closing(sqlite3.connect(settings.catalogue_db)) as connection:
        rows = connection.execute(
            "SELECT key, decision FROM shots WHERE roll_id = ? ORDER BY id", (roll_id,)
        ).fetchall()
    return {str(key): str(decision) for key, decision in rows}
