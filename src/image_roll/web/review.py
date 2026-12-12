"""Decisions and undo, kept on the catalogue's public methods.

``Catalogue`` changes one shot's decision at a time and has no undo. The review
screen needs both a batch ("reject these three") and an undo that takes back a
whole action. This module provides them without any SQL of its own:

* An action calls ``set_decision`` once per shot, then records one
  ``decision_action`` event for the roll. Its detail holds an id and each
  change as ``shot_id``, ``old`` and ``new``.
* An undo finds the newest ``decision_action`` that no ``decision_undone``
  event names, sets each shot back to ``old``, and records ``decision_undone``.

The store logs its own ``decision_changed`` event for every real change, so the
log shows an action and its reversal shot by shot. ``docs/api.md`` §5.

The caller holds the app's review lock around every function here that writes,
so two requests in one server process never interleave.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Decision, Roll, RollState, Shot
from image_roll.catalogue.store import Catalogue, Event
from image_roll.web.errors import ApiError

#: Who the event log names for every change the review API makes.
ACTOR = "web"
DECISION_ACTION = "decision_action"
DECISION_UNDONE = "decision_undone"


@dataclass(frozen=True, slots=True)
class Change:
    """One shot's decision before and after."""

    shot_id: int
    old: Decision
    new: Decision

    def as_detail(self) -> dict[str, Any]:
        return {"shot_id": self.shot_id, "old": self.old.value, "new": self.new.value}

    def as_json(self) -> dict[str, Any]:
        return {"shot_id": self.shot_id, "from": self.old.value, "to": self.new.value}


@dataclass(frozen=True, slots=True)
class ActionResult:
    """What a decision request did."""

    #: The action's id. ``None`` when no decision moved, so there is nothing to undo.
    action: str | None
    changed: tuple[Change, ...]
    #: Shots that already had the decision.
    unchanged: tuple[int, ...]


def set_decisions(
    catalogue: Catalogue, roll: Roll, shots: Sequence[Shot], decision: Decision
) -> ActionResult:
    """Set ``decision`` on these shots of ``roll`` as one action that one undo takes back.

    A change that was made is always recorded: when a shot part-way through
    cannot be changed, the shots before it are logged as the action before the
    error goes on to the caller.
    """
    changed: list[Change] = []
    unchanged: list[int] = []
    action = uuid.uuid4().hex[:12]
    try:
        for shot in shots:
            after = catalogue.set_decision(shot.id, decision, actor=ACTOR)
            if shot.decision is after.decision:
                unchanged.append(shot.id)
            else:
                changed.append(Change(shot.id, shot.decision, after.decision))
    finally:
        if changed:
            catalogue.record_event(
                DECISION_ACTION,
                actor=ACTOR,
                roll_id=roll.id,
                detail={
                    "id": action,
                    "decision": decision.value,
                    "changes": [change.as_detail() for change in changed],
                },
            )
    return ActionResult(action if changed else None, tuple(changed), tuple(unchanged))


def undo(catalogue: Catalogue, roll: Roll) -> tuple[str, tuple[Change, ...]]:
    """Take back the roll's newest decision action that has not been undone.

    Returns the action's id and the changes made, each from the shot's decision
    now to the one it had before the action. Raises :class:`ApiError` when the
    roll is past review or has nothing left to undo.
    """
    if roll.state not in REVIEWABLE_ROLL_STATES:
        open_states = " or ".join(s for s in RollState if s in REVIEWABLE_ROLL_STATES)
        raise ApiError(
            409,
            "roll_not_reviewable",
            f"Couldn't undo in roll {roll.name!r}: the roll is {roll.state}, and decisions "
            f"change only while a roll is {open_states}.",
            hint="Decisions are fixed once a roll is approved. To drop a photo after upload, "
            "remove it in Immich.",
        )
    pending = _pending(catalogue.events(roll_id=roll.id))
    if not pending:
        raise ApiError(
            409,
            "nothing_to_undo",
            f"Nothing to undo in roll {roll.name!r}: every decision made in the review app has "
            "been undone already, or none was made.",
            hint="Undo takes back decisions set in the review app, newest first. Set a "
            "shot's decision directly to change it.",
        )
    event = pending[-1]
    restored: list[Change] = []
    for change in reversed(event.detail["changes"]):
        before = catalogue.get_shot(change["shot_id"])
        after = catalogue.set_decision(before.id, Decision(change["old"]), actor=ACTOR)
        if before.decision is not after.decision:
            restored.append(Change(before.id, before.decision, after.decision))
    action = str(event.detail["id"])
    catalogue.record_event(
        DECISION_UNDONE,
        actor=ACTOR,
        roll_id=roll.id,
        detail={"undoes": action, "changes": [change.as_detail() for change in restored]},
    )
    return action, tuple(restored)


def undoable(catalogue: Catalogue, roll: Roll) -> int:
    """How many decision actions of the roll an undo can still take back."""
    if roll.state not in REVIEWABLE_ROLL_STATES:
        return 0
    return len(_pending(catalogue.events(roll_id=roll.id)))


def _pending(events: Sequence[Event]) -> list[Event]:
    """The decision actions no undo has named, oldest first."""
    undone = {event.detail.get("undoes") for event in events if event.action == DECISION_UNDONE}
    return [
        event
        for event in events
        if event.action == DECISION_ACTION and event.detail.get("id") not in undone
    ]
