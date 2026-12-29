"""Whether a shot was viewed (ADR-0056): what the catalogue stores, which changes it accepts and
what it logs."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Decision, Roll, RollState, Shot
from image_roll.catalogue.store import (
    STATE_CHANGE_ACTIONS,
    Catalogue,
    RollNotReviewableError,
    ShotMatch,
    UnknownShotError,
)
from image_roll.config import Settings
from tests.catalogue.test_store import draft, execute, raw_plus_jpeg, snapshot, walk_roll_to

SHOTS_VIEWED = "shots_viewed"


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


def viewed(catalogue: Catalogue, roll: Roll) -> tuple[bool, bool]:
    a, b = shots(catalogue, roll)
    return a.viewed, b.viewed


# --- a decision ----------------------------------------------------------------------------


def test_a_new_shot_is_not_viewed(catalogue: Catalogue, roll: Roll) -> None:
    assert viewed(catalogue, roll) == (False, False)


@pytest.mark.parametrize("several", [False, True])
def test_a_decision_marks_its_shot_viewed_and_clearing_a_keep_leaves_it_so(
    catalogue: Catalogue, roll: Roll, several: bool
) -> None:
    a, _ = shots(catalogue, roll)

    for decision in (Decision.KEEP, Decision.UNDECIDED):
        if several:
            catalogue.set_decisions(roll.id, [(a.id, decision)], actor="web", action="batch")
        else:
            assert catalogue.set_decision(a.id, decision, actor="web").viewed is True
        assert viewed(catalogue, roll) == (True, False)


def test_an_action_says_what_each_shot_was_before_it(catalogue: Catalogue, roll: Roll) -> None:
    a, b = shots(catalogue, roll)
    catalogue.set_viewed(roll.id, [b.id], True, actor="web")

    made = catalogue.set_decisions(
        roll.id, [(a.id, Decision.KEEP), (b.id, Decision.KEEP)], actor="web", action="batch"
    )

    assert [(each.old_viewed, each.new_viewed) for each in made] == [(False, True), (True, True)]
    detail = catalogue.events()[-1].detail
    assert [(each["old_viewed"], each["new_viewed"]) for each in detail["changes"]] == [
        (False, True),
        (True, True),
    ]


def test_a_decision_that_changes_nothing_marks_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, _ = shots(catalogue, roll)
    before = snapshot(db_path)

    catalogue.set_decision(a.id, Decision.UNDECIDED, actor="web")
    made = catalogue.set_decisions(
        roll.id, [(a.id, Decision.UNDECIDED)], actor="web", action="batch"
    )

    assert made == ()
    assert snapshot(db_path) == before


def test_a_call_can_say_what_each_shot_is_afterwards(catalogue: Catalogue, roll: Roll) -> None:
    """As an undo does: ``None`` leaves a shot as it is."""
    a, b = shots(catalogue, roll)
    both = [(a.id, Decision.KEEP), (b.id, Decision.KEEP)]
    catalogue.set_decisions(roll.id, both, actor="web", action="batch")

    catalogue.set_decisions(
        roll.id,
        [(shot_id, Decision.UNDECIDED) for shot_id, _ in both],
        actor="web",
        action="batch",
        viewed={a.id: False, b.id: None},
    )

    assert viewed(catalogue, roll) == (False, True)


def test_a_change_of_viewed_alone_is_a_change_where_the_call_names_it(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, _ = shots(catalogue, roll)
    catalogue.set_viewed(roll.id, [a.id], True, actor="web")
    earlier = len(catalogue.events())

    (made,) = catalogue.set_decisions(
        roll.id,
        [(a.id, Decision.UNDECIDED)],
        actor="web",
        action="batch",
        viewed={a.id: False},
    )

    assert (made.old, made.new) == (Decision.UNDECIDED, Decision.UNDECIDED)
    assert (made.old_viewed, made.new_viewed) == (True, False)
    assert viewed(catalogue, roll) == (False, False)
    assert [event.action for event in catalogue.events()[earlier:]] == ["batch"]


def test_a_kept_shot_is_viewed_whatever_the_call_says(catalogue: Catalogue, roll: Roll) -> None:
    a, b = shots(catalogue, roll)

    catalogue.set_decisions(
        roll.id,
        [(a.id, Decision.KEEP), (b.id, Decision.KEEP)],
        actor="web",
        action="batch",
        viewed={a.id: False, b.id: None},
    )

    assert viewed(catalogue, roll) == (True, True)


def test_viewed_for_a_shot_the_call_does_not_name_is_a_fault(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = shots(catalogue, roll)
    before = snapshot(db_path)

    with pytest.raises(ValueError, match="not in this call"):
        catalogue.set_decisions(
            roll.id, [(a.id, Decision.KEEP)], actor="web", action="batch", viewed={b.id: True}
        )

    assert snapshot(db_path) == before


# --- set_viewed ----------------------------------------------------------------------------


def test_set_viewed_marks_the_shots_in_one_event_and_takes_the_mark_away(
    catalogue: Catalogue, roll: Roll
) -> None:
    a, b = shots(catalogue, roll)
    catalogue.set_viewed(roll.id, [b.id], True, actor="web")
    earlier = len(catalogue.events())

    assert catalogue.set_viewed(roll.id, [b.id, a.id, a.id], True, actor="web") == (a.id,)
    assert viewed(catalogue, roll) == (True, True)
    assert catalogue.set_viewed(roll.id, [b.id, a.id], False, actor="web") == (b.id, a.id)
    assert viewed(catalogue, roll) == (False, False)

    marked, taken = catalogue.events()[earlier:]
    assert (marked.action, marked.actor, marked.roll_id) == (SHOTS_VIEWED, "web", roll.id)
    assert (marked.shot_id, marked.old, marked.new) == (None, None, None)
    assert marked.detail == {"viewed": True, "shot_ids": [a.id]}
    assert taken.detail == {"viewed": False, "shot_ids": [b.id, a.id]}
    assert {shot.decision for shot in shots(catalogue, roll)} == {Decision.UNDECIDED}


def test_what_is_so_already_writes_nothing_and_a_kept_shot_stays_viewed(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, b = shots(catalogue, roll)
    catalogue.set_decision(a.id, Decision.KEEP, actor="web")
    before = snapshot(db_path)

    assert catalogue.set_viewed(roll.id, [a.id], True, actor="web") == ()
    assert catalogue.set_viewed(roll.id, [a.id, b.id], False, actor="web") == ()

    assert snapshot(db_path) == before


@pytest.mark.parametrize("state", [s for s in RollState if s not in REVIEWABLE_ROLL_STATES])
def test_a_roll_past_review_takes_no_mark(
    catalogue: Catalogue, roll: Roll, db_path: Path, state: RollState
) -> None:
    a, _ = shots(catalogue, roll)
    walk_roll_to(catalogue, roll.id, state)
    before = snapshot(db_path)

    for wanted in (True, False):
        with pytest.raises(RollNotReviewableError) as caught:
            catalogue.set_viewed(roll.id, [a.id], wanted, actor="web")
        assert state.value in caught.value.message
        assert caught.value.hint

    assert snapshot(db_path) == before


def test_an_unknown_shot_or_one_of_another_roll_marks_nothing(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    a, _ = shots(catalogue, roll)
    other = catalogue.create_roll("2026-12-01_test_02", "test", [draft("c")], actor="ingest")
    (stranger,) = catalogue.list_shots(other.id)
    before = snapshot(db_path)

    with pytest.raises(UnknownShotError):
        catalogue.set_viewed(roll.id, [a.id, 999], True, actor="web")
    with pytest.raises(ValueError, match="another roll"):
        catalogue.set_viewed(roll.id, [a.id, stranger.id], True, actor="web")

    assert snapshot(db_path) == before


def test_the_event_stands_for_a_real_change_only(catalogue: Catalogue) -> None:
    assert SHOTS_VIEWED in STATE_CHANGE_ACTIONS
    with pytest.raises(ValueError, match="reserved"):
        catalogue.record_event(SHOTS_VIEWED, actor="web")


def test_a_search_gives_the_mark_too(catalogue: Catalogue, roll: Roll) -> None:
    a, b = shots(catalogue, roll)
    catalogue.set_viewed(roll.id, [b.id], True, actor="web")

    found = {each.shot.id: each.shot.viewed for each in catalogue.search_shots(ShotMatch())}

    assert found == {a.id: False, b.id: True}


def test_an_old_reject_put_to_undecided_is_viewed(
    catalogue: Catalogue, roll: Roll, db_path: Path
) -> None:
    """The one decision that reads the same before and after (ADR-0013)."""
    a, _ = shots(catalogue, roll)
    execute(db_path, f"UPDATE shots SET decision = 'reject' WHERE id = {a.id}")

    catalogue.set_decision(a.id, Decision.UNDECIDED, actor="web")

    assert viewed(catalogue, roll) == (True, False)
