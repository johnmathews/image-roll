"""Keep or nothing (ADR-0013): only shots marked keep go on.

An undecided shot is not kept. A roll with nothing marked keep needs ``keep_nothing``.
A ``reject`` stored by an earlier release reads as not kept, and a roll approved under the
earlier rule (undecided shots kept) finishes under that rule.
"""

from __future__ import annotations

import pytest

from image_roll.catalogue.models import Decision, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import (
    ACTOR,
    APPROVING,
    READY_MARKER,
    NoShotKeptError,
    PromoteStatus,
    ShotsKeptError,
    kept_shots,
    promote_roll,
)
from tests.promote.rolls import (
    LIVE_PHOTO,
    OTHER,
    RAW_ONLY,
    RAW_RENDERED,
    RENDERED_ONLY,
    VIDEO,
    BuiltRoll,
    snapshot,
    stages,
    tree,
)
from tests.support.decisions import store_old_reject, stored_decisions

ALL_SHOTS = (RAW_RENDERED, RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO, VIDEO, OTHER)
KEPT = (RAW_RENDERED, LIVE_PHOTO, VIDEO)


def keep(catalogue: Catalogue, built: BuiltRoll, *keys: str) -> None:
    for key in keys:
        catalogue.set_decision(built.shots[key].id, Decision.KEEP, actor="test")


def outbox(settings: Settings, built: BuiltRoll) -> dict[str, bytes]:
    found = tree(settings.outbox / built.name)
    return {path: content for path, content in found.items() if path != READY_MARKER}


def expected(built: BuiltRoll, *keys: str) -> dict[str, bytes]:
    return {path: built.contents[path] for path in built.paths_of(*keys)}


# Acceptance criterion 1, as far as promote goes: three keeps, nothing else touched.
def test_three_shots_marked_keep_and_nothing_else_touched_promotes_exactly_those_three(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, *KEPT)
    inbox_before = snapshot(settings.inbox / built.name)

    result = promote_roll(catalogue, settings, built.name)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (3, 3)
    assert outbox(settings, built) == expected(built, *KEPT)  # the same bytes, and no other file
    now = stages(catalogue, built)
    assert {path for path, stage in now.items() if stage is Stage.PROMOTED} == built.paths_of(*KEPT)
    assert {path for path, stage in now.items() if stage is Stage.REJECTED} == (
        set(built.contents) - built.paths_of(*KEPT)
    )
    assert snapshot(settings.inbox / built.name) == inbox_before
    # The command line prints this: the count that will be deleted is never left out.
    assert "3 shots are not kept" in result.message
    assert "deleted 14 days" in result.message


def test_an_untouched_roll_is_refused_and_stays_under_review(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    inbox_before = snapshot(settings.inbox / built.name)

    with pytest.raises(NoShotKeptError) as caught:
        promote_roll(catalogue, settings, built.name)

    assert "no shot of its 6 shots is marked keep" in caught.value.message
    assert "--keep-nothing" in (caught.value.hint or "")
    assert catalogue.get_roll(built.name).state is RollState.INGESTED
    assert set(stages(catalogue, built).values()) == {Stage.INBOX}
    assert not (settings.outbox / built.name).exists()
    assert snapshot(settings.inbox / built.name) == inbox_before


def test_keep_nothing_confirms_an_untouched_roll_and_nothing_is_uploaded(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    result = promote_roll(catalogue, settings, built.name, keep_nothing=True)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert (result.shots_promoted, result.shots_not_kept) == (0, 6)
    assert result.roll.state is RollState.NOTHING_KEPT
    assert set(stages(catalogue, built).values()) == {Stage.REJECTED}
    assert not (settings.outbox / built.name).exists()
    assert "no shot is marked keep" in result.message


def test_keep_nothing_is_refused_while_a_shot_is_marked_keep(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, VIDEO)

    with pytest.raises(ShotsKeptError) as caught:
        promote_roll(catalogue, settings, built.name, keep_nothing=True)

    assert "1 of its 6 shots is marked keep" in caught.value.message
    assert catalogue.get_roll(built.name).state is RollState.INGESTED


def test_keep_all_keeps_every_shot_marked_or_not(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, RAW_ONLY)

    result = promote_roll(catalogue, settings, built.name, keep_all=True)

    assert (result.shots_promoted, result.shots_not_kept) == (6, 0)
    assert outbox(settings, built) == expected(built, *ALL_SHOTS)
    assert set(stages(catalogue, built).values()) == {Stage.PROMOTED}


def test_keep_all_with_keep_nothing_is_a_fault_in_the_caller(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    with pytest.raises(ValueError, match="keep_all and keep_nothing"):
        promote_roll(catalogue, settings, built.name, keep_all=True, keep_nothing=True)


# --- a catalogue from before the rule -------------------------------------------------------


def test_a_reject_stored_by_an_earlier_release_is_not_kept_and_its_row_is_not_rewritten(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, RAW_RENDERED)
    store_old_reject(settings, built.shots[VIDEO].id)
    events_before = len(catalogue.events())

    assert catalogue.get_shot(built.shots[VIDEO].id).decision is Decision.REJECT
    result = promote_roll(catalogue, settings, built.name)

    assert (result.shots_promoted, result.shots_not_kept) == (1, 5)
    assert outbox(settings, built) == expected(built, RAW_RENDERED)
    assert stored_decisions(settings, built.roll.id)[VIDEO] == "reject"
    assert [
        e.action for e in catalogue.events()[events_before:] if e.action == "decision_changed"
    ] == []


def test_the_approval_records_which_rule_it_was_made_under(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, RAW_RENDERED)
    promote_roll(catalogue, settings, built.name)

    [approving] = [e for e in catalogue.events(roll_id=built.roll.id) if e.action == APPROVING]
    assert approving.detail == {"keep_all": False, "keep_nothing": False, "undecided": "not_kept"}


def approve_as_an_earlier_release_did(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, **detail: bool
) -> None:
    """Leave the roll as a promote of the earlier release left it when it died just after the
    approval: the approving event without the rule, the roll approved, nothing in the outbox."""
    catalogue.record_event(
        APPROVING,
        actor=ACTOR,
        roll_id=built.roll.id,
        detail={"keep_all": False, "reject_all": False, **detail},
    )
    catalogue.set_roll_state(built.roll.id, RollState.APPROVED, actor=ACTOR)


# Acceptance criterion 4, the crash window: approved under the earlier rule, finished by this one.
def test_a_roll_approved_under_the_earlier_rule_finishes_with_its_undecided_shots_kept(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, RAW_RENDERED)
    store_old_reject(settings, built.shots[VIDEO].id, built.shots[OTHER].id)
    approve_as_an_earlier_release_did(settings, catalogue, built)
    kept = (RAW_RENDERED, RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO)  # one keep and three undecided

    result = promote_roll(catalogue, settings, built.name)

    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (4, 2)
    assert outbox(settings, built) == expected(built, *kept)
    now = stages(catalogue, built)
    assert {path for path, stage in now.items() if stage is Stage.PROMOTED} == built.paths_of(*kept)


def test_a_roll_confirmed_as_all_rejected_by_an_earlier_release_finishes_without_a_new_flag(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    store_old_reject(settings, *(shot.id for shot in built.shots.values()))
    approve_as_an_earlier_release_did(settings, catalogue, built, reject_all=True)

    result = promote_roll(catalogue, settings, built.name)

    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert result.roll.state is RollState.NOTHING_KEPT


def test_an_approved_roll_with_no_approving_event_finishes_under_the_earlier_rule(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    # Every approval this release makes records its rule first, so a roll without the
    # record was approved before it. Keeping more is the safe reading.
    catalogue.set_roll_state(built.roll.id, RollState.APPROVED, actor=ACTOR)

    result = promote_roll(catalogue, settings, built.name)

    assert (result.shots_promoted, result.shots_not_kept) == (6, 0)


# ADR-0056: what the pages show as kept, before and just after the approval, is the keeps alone.
def test_a_shot_that_was_viewed_and_not_kept_never_counts_as_kept(
    catalogue: Catalogue, built: BuiltRoll
) -> None:
    keep(catalogue, built, RAW_RENDERED)
    catalogue.set_viewed(built.roll.id, [built.shots[VIDEO].id], True, actor="test")
    expected_ids = {built.shots[RAW_RENDERED].id}
    shots = catalogue.list_shots(built.roll.id)

    assert kept_shots(catalogue, catalogue.get_roll(built.name), shots) == expected_ids

    detail = {"keep_all": False, "keep_nothing": False, "undecided": "not_kept"}
    catalogue.record_event(APPROVING, actor=ACTOR, roll_id=built.roll.id, detail=detail)
    catalogue.set_roll_state(built.roll.id, RollState.APPROVED, actor=ACTOR)

    assert kept_shots(catalogue, catalogue.get_roll(built.name), shots) == expected_ids


# --- the store ------------------------------------------------------------------------------


def test_the_store_refuses_the_decision_reject(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    shot = built.shots[VIDEO]
    with pytest.raises(ValueError, match="'reject' is no longer a decision"):
        catalogue.set_decision(shot.id, Decision.REJECT, actor="test")
    with pytest.raises(ValueError, match="'reject' is no longer a decision"):
        catalogue.set_decisions(
            built.roll.id, [(shot.id, Decision.REJECT)], actor="test", action="decision_action"
        )
    assert stored_decisions(settings, built.roll.id)[VIDEO] == "undecided"
    assert [e.action for e in catalogue.events() if e.action == "decision_changed"] == []


def test_a_stored_reject_can_be_marked_keep_and_cleared(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    shot = built.shots[VIDEO]
    store_old_reject(settings, shot.id)

    assert catalogue.set_decision(shot.id, Decision.KEEP, actor="test").decision is Decision.KEEP
    store_old_reject(settings, shot.id)
    cleared = catalogue.set_decision(shot.id, Decision.UNDECIDED, actor="test")
    assert cleared.decision is Decision.UNDECIDED
    assert stored_decisions(settings, built.roll.id)[VIDEO] == "undecided"
