"""``review.set_decisions``, ``undo`` and ``redo``: a change and its record are saved together."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from image_roll.catalogue.models import Decision
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web import review
from tests.web.support import decisions, events, roll_of, stills


def fail_event(settings: Settings, action: str) -> None:
    """Make the database refuse the event ``action``, as a crash at that write would."""
    with closing(sqlite3.connect(settings.catalogue_db, autocommit=True)) as connection:
        connection.execute(
            f"CREATE TRIGGER forced_failure BEFORE INSERT ON events WHEN NEW.action = '{action}' "
            "BEGIN SELECT RAISE(ABORT, 'forced failure'); END"
        )


def test_a_batch_whose_action_record_fails_changes_no_decision(dataset: Settings) -> None:
    """Issue #5: a decision is never saved without the record that undo reads."""
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    fail_event(dataset, review.DECISION_ACTION)
    before = events(dataset)

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        shots = [catalogue.get_shot(first), catalogue.get_shot(second)]
        with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
            review.set_decisions(catalogue, roll, shots, Decision.KEEP)
        steps = review.steps(catalogue, roll)

    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}
    assert events(dataset) == before
    assert steps == {"undoable": 0, "redoable": 0}


def test_an_undo_whose_record_fails_restores_no_decision(dataset: Settings) -> None:
    """An undo is all or nothing too: the action stays pending and its decisions stay set."""
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        shots = [catalogue.get_shot(first), catalogue.get_shot(second)]
        review.set_decisions(catalogue, roll, shots, Decision.KEEP)
    fail_event(dataset, review.DECISION_UNDONE)
    before = events(dataset)

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
            review.undo(catalogue, roll)
        steps = review.steps(catalogue, roll)

    assert decisions(dataset)[first] is Decision.KEEP
    assert decisions(dataset)[second] is Decision.KEEP
    assert events(dataset) == before
    assert steps == {"undoable": 1, "redoable": 0}


def test_a_redo_whose_record_fails_changes_no_decision(dataset: Settings) -> None:
    roll = roll_of(dataset)
    first, second = stills(dataset, 2)
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        shots = [catalogue.get_shot(first), catalogue.get_shot(second)]
        review.set_decisions(catalogue, roll, shots, Decision.KEEP)
        review.undo(catalogue, roll)
    fail_event(dataset, review.DECISION_ACTION)
    before = events(dataset)

    with Catalogue.open(dataset.catalogue_db) as catalogue:
        with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
            review.redo(catalogue, roll)
        steps = review.steps(catalogue, roll)

    assert set(decisions(dataset).values()) == {Decision.UNDECIDED}
    assert events(dataset) == before
    assert steps == {"undoable": 0, "redoable": 1}
