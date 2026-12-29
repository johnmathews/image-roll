"""Stars on keepers (ADR-0022): what the catalogue stores, which changes it accepts, and what
it logs."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Decision, Roll, RollState, Shot
from image_roll.catalogue.store import (
    RATING_CHANGED,
    STATE_CHANGE_ACTIONS,
    Catalogue,
    DecisionChange,
    RollNotReviewableError,
    ShotMatch,
    UnknownShotError,
)
from image_roll.config import Settings
from tests.catalogue.test_store import draft, execute, raw_plus_jpeg, snapshot, walk_roll_to


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


@pytest.fixture
def roll(catalogue: Catalogue) -> Roll:
    """A roll of two shots: ``a`` (RAW + JPEG) and ``b`` (one JPEG)."""
    return catalogue.create_roll(
        "2026-12-01_test_01", "test", [raw_plus_jpeg("a"), draft("b")], actor="ingest"
    )


def shots(catalogue: Catalogue, roll: Roll) -> tuple[Shot, Shot]:
    a, b = sorted(catalogue.list_shots(roll.id), key=lambda found: found.key)
    return a, b


def rate(catalogue: Catalogue, roll: Roll, shot: Shot, rating: int | None) -> None:
    """Keep ``shot`` with ``rating`` stars, as the review API does."""
    catalogue.set_decisions(
        roll.id,
        [(shot.id, Decision.KEEP)],
        actor="web",
        action="decision_action",
        ratings={shot.id: rating},
    )


def logged(
    catalogue: Catalogue, since: int
) -> list[tuple[str, int | None, str | None, str | None]]:
    """The events after the first ``since``: action, shot, old and new."""
    return [
        (event.action, event.shot_id, event.old, event.new) for event in catalogue.events()[since:]
    ]


# --- what a shot holds ---------------------------------------------------------------------


def test_a_new_shot_has_no_stars(catalogue: Catalogue, roll: Roll) -> None:
    a, b = shots(catalogue, roll)

    assert (a.rating, b.rating) == (None, None)
    assert catalogue.get_shot(a.id).rating is None


def test_keeping_an_undecided_shot_with_stars_is_one_change_logged_with_its_action(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, _ = shots(catalogue, roll)
    earlier = len(catalogue.events())

    changed = catalogue.set_decisions(
        roll.id,
        [(a.id, Decision.KEEP)],
        actor="web",
        action="decision_action",
        detail={"id": "abc"},
        ratings={a.id: 3},
    )

    assert changed == (
        DecisionChange(
            a.id, Decision.UNDECIDED, Decision.KEEP, None, 3, old_viewed=False, new_viewed=True
        ),
    )
    now = catalogue.get_shot(a.id)
    assert (now.decision, now.rating) == (Decision.KEEP, 3)
    assert logged(catalogue, earlier) == [
        ("decision_changed", a.id, "undecided", "keep"),
        (RATING_CHANGED, a.id, None, "3"),
        ("decision_action", None, None, None),
    ]
    assert catalogue.events()[-1].detail == {
        "id": "abc",
        "changes": [
            {
                "shot_id": a.id,
                "old": "undecided",
                "new": "keep",
                "old_rating": None,
                "new_rating": 3,
                "old_viewed": False,
                "new_viewed": True,
            }
        ],
    }


def test_a_change_of_stars_alone_is_a_change_and_logs_no_decision(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 3)
    earlier = len(catalogue.events())

    changed = catalogue.set_decisions(
        roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", ratings={a.id: 5}
    )

    assert changed == (
        DecisionChange(a.id, Decision.KEEP, Decision.KEEP, 3, 5, old_viewed=True, new_viewed=True),
    )
    assert catalogue.get_shot(a.id).rating == 5
    assert logged(catalogue, earlier) == [
        (RATING_CHANGED, a.id, "3", "5"),
        ("batch", None, None, None),
    ]


def test_the_same_decision_and_stars_again_change_and_log_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 4)
    before = snapshot(db_path)

    changed = catalogue.set_decisions(
        roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", ratings={a.id: 4}
    )

    assert changed == ()
    assert snapshot(db_path) == before


def test_keep_without_stars_leaves_the_stars_as_they_are(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = shots(catalogue, roll)
    rate(catalogue, roll, a, 2)
    before = snapshot(db_path)

    # One batch: ``a`` is kept already with 2 stars, ``b`` becomes kept with none.
    changed = catalogue.set_decisions(
        roll.id, [(a.id, Decision.KEEP), (b.id, Decision.KEEP)], actor="web", action="batch"
    )

    assert changed == (
        DecisionChange(
            b.id, Decision.UNDECIDED, Decision.KEEP, None, None, old_viewed=False, new_viewed=True
        ),
    )
    assert catalogue.get_shot(a.id).rating == 2
    assert catalogue.get_shot(b.id).rating is None
    assert len(snapshot(db_path)["events"]) == len(before["events"]) + 2


def test_keep_with_no_stars_clears_the_stars_and_keeps(catalogue: Catalogue, roll: Roll) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 3)
    earlier = len(catalogue.events())

    changed = catalogue.set_decisions(
        roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", ratings={a.id: None}
    )

    assert changed == (
        DecisionChange(
            a.id, Decision.KEEP, Decision.KEEP, 3, None, old_viewed=True, new_viewed=True
        ),
    )
    now = catalogue.get_shot(a.id)
    assert (now.decision, now.rating) == (Decision.KEEP, None)
    assert logged(catalogue, earlier)[0] == (RATING_CHANGED, a.id, "3", None)


def test_clearing_a_keep_clears_its_stars_in_the_same_change(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 3)
    earlier = len(catalogue.events())

    changed = catalogue.set_decisions(
        roll.id, [(a.id, Decision.UNDECIDED)], actor="web", action="batch"
    )

    assert changed == (
        DecisionChange(
            a.id, Decision.KEEP, Decision.UNDECIDED, 3, None, old_viewed=True, new_viewed=True
        ),
    )
    now = catalogue.get_shot(a.id)
    assert (now.decision, now.rating) == (Decision.UNDECIDED, None)
    assert logged(catalogue, earlier) == [
        ("decision_changed", a.id, "keep", "undecided"),
        (RATING_CHANGED, a.id, "3", None),
        ("batch", None, None, None),
    ]


def test_set_decision_clears_the_stars_of_a_keep_it_clears(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 5)
    earlier = len(catalogue.events())

    shot = catalogue.set_decision(a.id, Decision.UNDECIDED, actor="web")

    assert (shot.decision, shot.rating) == (Decision.UNDECIDED, None)
    assert catalogue.get_shot(a.id).rating is None
    assert logged(catalogue, earlier) == [
        ("decision_changed", a.id, "keep", "undecided"),
        (RATING_CHANGED, a.id, "5", None),
    ]


def test_set_decision_keep_on_a_rated_keeper_changes_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 5)
    before = snapshot(db_path)

    shot = catalogue.set_decision(a.id, Decision.KEEP, actor="web")

    assert (shot.decision, shot.rating) == (Decision.KEEP, 5)
    assert snapshot(db_path) == before


def test_an_old_reject_kept_with_stars_is_a_real_change(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, _ = shots(catalogue, roll)
    execute(db_path, f"UPDATE shots SET decision = 'reject' WHERE id = {a.id}")

    changed = catalogue.set_decisions(
        roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", ratings={a.id: 1}
    )

    assert changed == (
        DecisionChange(
            a.id, Decision.REJECT, Decision.KEEP, None, 1, old_viewed=False, new_viewed=True
        ),
    )
    assert catalogue.get_shot(a.id).rating == 1


def test_every_read_of_a_shot_carries_its_stars(catalogue: Catalogue, roll: Roll) -> None:
    a, b = shots(catalogue, roll)
    rate(catalogue, roll, a, 4)

    assert catalogue.get_shot(a.id).rating == 4
    assert {shot.id: shot.rating for shot in catalogue.list_shots(roll.id)} == {a.id: 4, b.id: None}
    found = {each.shot.id: each.shot.rating for each in catalogue.search_shots(ShotMatch())}
    assert found == {a.id: 4, b.id: None}


@pytest.mark.parametrize("state", [RollState.APPROVED, RollState.UPLOADED])
def test_a_keeper_keeps_its_stars_past_review(
    catalogue: Catalogue, roll: Roll, state: RollState
) -> None:
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 3)

    walk_roll_to(catalogue, roll.id, state)

    assert catalogue.get_shot(a.id).rating == 3


# --- what is refused -----------------------------------------------------------------------


@pytest.mark.parametrize("state", sorted(set(RollState) - REVIEWABLE_ROLL_STATES))
def test_stars_on_a_roll_past_review_are_refused(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: RollState
) -> None:
    a, _ = shots(catalogue, roll)
    walk_roll_to(catalogue, roll.id, state)
    before = snapshot(db_path)

    with pytest.raises(RollNotReviewableError) as caught:
        catalogue.set_decisions(
            roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", ratings={a.id: 3}
        )

    assert roll.name in caught.value.message
    assert snapshot(db_path) == before


@pytest.mark.parametrize("rating", [0, 6, -1, True, 3.0, "3"])
def test_stars_outside_one_to_five_or_not_a_whole_number_are_a_fault_in_the_caller(
    catalogue: Catalogue, roll: Roll, db_path: Path, rating: object
) -> None:
    a, _ = shots(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="1 to 5"):
        catalogue.set_decisions(
            roll.id,
            [(a.id, Decision.KEEP)],
            actor="web",
            action="batch",
            ratings={a.id: rating},  # type: ignore[dict-item]
        )

    assert snapshot(db_path) == before


def test_stars_for_a_shot_not_kept_in_the_same_call_are_a_fault_in_the_caller(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = shots(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="only a kept shot"):
        catalogue.set_decisions(
            roll.id, [(a.id, Decision.UNDECIDED)], actor="web", action="batch", ratings={a.id: 2}
        )
    with pytest.raises(ValueError, match="not in this call"):
        catalogue.set_decisions(
            roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", ratings={b.id: 2}
        )

    assert snapshot(db_path) == before


def test_a_failure_part_way_leaves_no_stars_and_no_event(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = shots(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(UnknownShotError):
        catalogue.set_decisions(
            roll.id,
            [(a.id, Decision.KEEP), (a.id + b.id + 1, Decision.KEEP)],
            actor="web",
            action="batch",
            ratings={a.id: 4},
        )

    assert snapshot(db_path) == before


def test_rating_changed_is_written_by_the_store_alone(catalogue: Catalogue, roll: Roll) -> None:
    assert RATING_CHANGED in STATE_CHANGE_ACTIONS
    with pytest.raises(ValueError, match="cannot be recorded"):
        catalogue.record_event(RATING_CHANGED, actor="web", roll_id=roll.id)


@pytest.mark.parametrize(
    ("decision", "rating"),
    [("undecided", 3), ("reject", 3), ("keep", 0), ("keep", 6)],
)
def test_the_schema_refuses_stars_a_shot_may_not_hold(
    catalogue: Catalogue, roll: Roll, db_path: Path, decision: str, rating: int
) -> None:
    a, _ = shots(catalogue, roll)

    with (
        closing(sqlite3.connect(db_path, autocommit=True)) as connection,
        pytest.raises(sqlite3.IntegrityError, match="CHECK"),
    ):
        connection.execute(
            "UPDATE shots SET decision = ?, rating = ? WHERE id = ?", (decision, rating, a.id)
        )


def test_the_schema_refuses_clearing_a_keep_that_has_stars(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    """Nothing can leave stars on a shot that is not kept, whoever writes the row."""
    a, _ = shots(catalogue, roll)
    rate(catalogue, roll, a, 2)

    with (
        closing(sqlite3.connect(db_path, autocommit=True)) as connection,
        pytest.raises(sqlite3.IntegrityError, match="CHECK"),
    ):
        connection.execute("UPDATE shots SET decision = 'undecided' WHERE id = ?", (a.id,))
