"""Decisions, edits, undo and redo, kept on the catalogue's public methods.

The review screen needs a batch ("keep these three") and an undo that takes
back a whole action. This module provides them without any SQL of its own:

* An action is one call to ``Catalogue.set_decisions``, which changes the shots
  and records one ``decision_action`` event for the roll in one transaction.
  The event's detail holds an id and each change as ``shot_id``, ``old``,
  ``new``, ``old_rating``, ``new_rating``, ``old_viewed`` and ``new_viewed``.
* An undo finds the newest ``decision_action`` that no ``decision_undone``
  event names and, again in one transaction, sets each shot back to ``old``
  with its ``old_rating`` and ``old_viewed`` and records ``decision_undone``.

A save or a removal of a photo's edit is an action too, recorded as ``edit_action`` with
the shot and the two documents, ``old`` and ``new``, and taken back as ``edit_undone``.
Decisions and edits are one series, so an undo takes back the newest of either.

A redo makes the action it brings back again, as a new action whose event names the undone one
in ``redoes`` (ADR-0055). So an undo of it needs nothing of its own. A new action that is no
redo ends what a redo can bring back.

That a shot was viewed because the reviewer only moved on from it (ADR-0056) is no action:
``Catalogue.set_viewed`` logs it, and nothing here reads that event.

A decision or an edit is therefore never saved without the record that undo reads. The
store logs its own ``decision_changed`` event for every real change, so the
log shows an action and its reversal shot by shot. ``docs/api.md`` §5.

The caller holds the app's review lock around every function here that writes,
so two requests in one server process never interleave.
"""

from __future__ import annotations

import uuid
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from image_roll.catalogue.edit import (
    Edit,
    InvalidEditError,
    UnreadableEditError,
    originals,
    stored,
    version_of,
)
from image_roll.catalogue.models import REVIEWABLE_ROLL_STATES, Decision, Roll, RollState, Shot
from image_roll.catalogue.store import Catalogue, DecisionChange, Event
from image_roll.finished.freeze import changes_the_photo
from image_roll.web.errors import ApiError

#: Who the event log names for every change the review API makes.
ACTOR = "web"
DECISION_ACTION = "decision_action"
DECISION_UNDONE = "decision_undone"
EDIT_ACTION = "edit_action"
EDIT_UNDONE = "edit_undone"


@dataclass(frozen=True, slots=True)
class Change:
    """One shot's decision, stars and whether it was viewed, before and after."""

    shot_id: int
    old: Decision
    new: Decision
    old_rating: int | None
    new_rating: int | None
    old_viewed: bool
    new_viewed: bool

    @classmethod
    def made(cls, change: DecisionChange) -> Change:
        return cls(
            change.shot_id,
            change.old,
            change.new,
            change.old_rating,
            change.new_rating,
            change.old_viewed,
            change.new_viewed,
        )

    def as_json(self) -> dict[str, Any]:
        # A ``reject`` an earlier release stored reads as undecided (ADR-0013).
        return {
            "shot_id": self.shot_id,
            "from": self.old.shown.value,
            "to": self.new.shown.value,
            "from_rating": self.old_rating,
            "to_rating": self.new_rating,
            "from_viewed": self.old_viewed,
            "to_viewed": self.new_viewed,
        }


@dataclass(frozen=True, slots=True)
class ActionResult:
    """What a decision request did."""

    #: The action's id. ``None`` when no decision moved, so there is nothing to undo.
    action: str | None
    changed: tuple[Change, ...]
    #: Shots that already had the decision.
    unchanged: tuple[int, ...]


def set_decisions(
    catalogue: Catalogue,
    roll: Roll,
    shots: Sequence[Shot],
    decision: Decision,
    *,
    ratings: Mapping[int, int | None] | None = None,
) -> ActionResult:
    """Set ``decision`` on these shots of ``roll`` as one action that one undo takes back.

    ``ratings`` gives kept shots their stars, or none, in the same action. A kept shot
    it leaves out keeps its stars, and clearing a keep clears them (ADR-0022). All or
    nothing: the store makes the changes and records the action in one transaction,
    so a failure leaves no decision changed and nothing to undo.
    """
    action = _new_id()
    made = catalogue.set_decisions(
        roll.id,
        [(shot.id, decision) for shot in shots],
        actor=ACTOR,
        action=DECISION_ACTION,
        detail={"id": action, "decision": decision.value},
        ratings=ratings,
    )
    changed = tuple(Change.made(change) for change in made)
    moved = {change.shot_id for change in changed}
    unchanged = tuple(shot.id for shot in shots if shot.id not in moved)
    return ActionResult(action if changed else None, changed, unchanged)


def set_edit(
    catalogue: Catalogue,
    shot: Shot,
    edit: Edit | None,
    *,
    made_on: str | None,
    presets: Container[str] | None = None,
) -> str | None:
    """Save or remove the shot's edit as one action that one undo takes back.

    Returns the action's id, or ``None`` when nothing changed. ``made_on`` is the version
    of the edit it was made on, and ``presets`` names those the photo can have
    (``Catalogue.set_edit``).
    """
    action = _new_id()
    changed = catalogue.set_edit(
        shot.id,
        edit,
        made_on=made_on,
        actor=ACTOR,
        action=EDIT_ACTION,
        detail={"id": action},
        presets=presets,
    )
    return action if changed else None


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass(frozen=True, slots=True)
class Stepped:
    """What an undo took back or a redo brought back: the changes of a decision action, or one
    shot's edit."""

    #: The action that was undone, or the new one that a redo made.
    action: str
    restored: tuple[Change, ...] = ()
    #: The shot whose edit was changed. ``None`` for a decision action.
    edit_of: int | None = None
    #: Whether that shot has an edit now that changes its photo.
    edited: bool = False

    def as_json(self) -> dict[str, Any]:
        edit = None if self.edit_of is None else {"shot_id": self.edit_of, "edited": self.edited}
        return {
            "action": self.action,
            "restored": [change.as_json() for change in self.restored],
            "edit": edit,
        }


def undo(catalogue: Catalogue, roll: Roll) -> Stepped:
    """Take back the roll's newest action that has not been undone, a decision or an edit.

    A decision action goes back from each shot's decision, stars and mark as viewed
    now to the ones it had before the action. An action recorded by a
    release before ADR-0013 can name ``reject`` as the decision to go back to: the
    shot goes back to undecided, which is what that value now reads as. An action
    recorded before stars (ADR-0022) has no ``old_rating``: a shot it sets back to
    keep gets none, which is what every shot had then. One recorded before ADR-0056 has no
    ``old_viewed``, and the undo leaves the mark as it is. Raises :class:`ApiError`
    when the roll is past review or has nothing left to undo.
    """
    _require_review(roll, "undo")
    undoable, _ = _history(catalogue.events(roll_id=roll.id))
    if not undoable:
        raise ApiError(
            409,
            "nothing_to_undo",
            f"Nothing to undo in roll {roll.name!r}: every decision and edit made in the "
            "review app has been undone already, or none was made.",
            hint="Undo takes back what was done in the review app, newest first. Set a "
            "shot's decision or edit directly to change it.",
        )
    event = undoable[-1]
    action = str(event.detail["id"])
    if event.action == EDIT_ACTION:
        return _step_edit(catalogue, roll, event, "undo")
    changes = _put_decisions(
        catalogue,
        roll,
        list(reversed(event.detail["changes"])),
        "old",
        action=DECISION_UNDONE,
        detail={"undoes": action},
    )
    return Stepped(action, changes)


def redo(catalogue: Catalogue, roll: Roll) -> Stepped:
    """Bring back the action that was undone last, as a new action.

    Each shot gets the decision and stars, or the edit, that the undone action had given it. A
    decision marks it viewed again, and the new action records what it was just before.
    Raises :class:`ApiError` when the roll is past review, or has nothing to bring back: nothing
    was undone, or something else was done since.
    """
    _require_review(roll, "redo")
    _, redoable = _history(catalogue.events(roll_id=roll.id))
    if not redoable:
        raise ApiError(
            409,
            "nothing_to_redo",
            f"Nothing to redo in roll {roll.name!r}: nothing was undone, or a decision or an "
            "edit was made since.",
            hint="Redo brings back what an undo has just taken back. Set a shot's decision or "
            "edit directly to change it.",
        )
    event = redoable[-1]
    if event.action == EDIT_ACTION:
        return _step_edit(catalogue, roll, event, "redo")
    action = _new_id()
    detail = {"id": action, "redoes": str(event.detail["id"])}
    if "decision" in event.detail:
        detail["decision"] = event.detail["decision"]
    changes = _put_decisions(
        catalogue, roll, event.detail["changes"], "new", action=DECISION_ACTION, detail=detail
    )
    return Stepped(action, changes)


def _require_review(roll: Roll, verb: Literal["undo", "redo"]) -> None:
    if roll.state in REVIEWABLE_ROLL_STATES:
        return
    open_states = " or ".join(s for s in RollState if s in REVIEWABLE_ROLL_STATES)
    raise ApiError(
        409,
        "roll_not_reviewable",
        f"Couldn't {verb} in roll {roll.name!r}: the roll is {roll.state}, and decisions and "
        f"edits change only while a roll is {open_states}.",
        hint="Both are fixed once a roll is approved. To drop a photo after upload, "
        "remove it in Immich.",
    )


def _put_decisions(
    catalogue: Catalogue,
    roll: Roll,
    changes: Sequence[Mapping[str, Any]],
    side: Literal["old", "new"],
    *,
    action: str,
    detail: Mapping[str, Any],
) -> tuple[Change, ...]:
    """Give each shot what it had on one side of an action. The event is recorded even when every
    shot has it already, so that the action is dealt with."""
    made = catalogue.set_decisions(
        roll.id,
        [(change["shot_id"], Decision(change[side]).shown) for change in changes],
        actor=ACTOR,
        action=action,
        detail=detail,
        always_record=True,
        ratings={
            change["shot_id"]: change.get(f"{side}_rating")
            for change in changes
            if Decision(change[side]).shown is Decision.KEEP
        },
        viewed={
            change["shot_id"]: change.get("old_viewed") if side == "old" else True
            for change in changes
        },
    )
    return tuple(Change.made(change) for change in made)


def _step_edit(
    catalogue: Catalogue, roll: Roll, event: Event, verb: Literal["undo", "redo"]
) -> Stepped:
    """Put a shot's edit as it was before the action, or for a redo as it was after it. Without one
    then, take it away.

    Its preset may be gone since: the edit comes back all the same (ADR-0046). When the edit
    now or the one to put there can't be read, nothing is replaced. The action is then passed over,
    so that the ones before it are still reached.
    """
    shot_id, was = event.detail["shot_id"], str(event.detail["id"])
    wanted = event.detail["old" if verb == "undo" else "new"]
    action = was if verb == "undo" else _new_id()
    try:
        edit = None if wanted is None else stored(wanted)
        catalogue.set_edit(
            shot_id,
            edit,
            made_on=version_of(catalogue.edit_of(shot_id)),
            actor=ACTOR,
            action=EDIT_UNDONE if verb == "undo" else EDIT_ACTION,
            detail={"undoes": was} if verb == "undo" else {"id": action, "redoes": was},
            always_record=True,
        )
    except (InvalidEditError, UnreadableEditError) as error:
        # For a redo too: it says that this action is undone for good.
        passed = {"undoes": was, "shot_id": shot_id, "unreadable": True}
        catalogue.record_event(EDIT_UNDONE, actor=ACTOR, roll_id=roll.id, detail=passed)
        side = "before" if verb == "undo" else "after"
        raise ApiError(
            409,
            "edit_unreadable",
            f"Couldn't {verb} the last change to the edit of shot {shot_id} "
            f"({catalogue.get_shot(shot_id).key}): the edit now, or the one {side} it, can't be "
            "read. It was left as it is.",
            hint=f"{verb.capitalize()} again to reach the next action.",
        ) from error
    found = originals(catalogue.get_shot(shot_id).shape, catalogue.list_files(shot_id=shot_id))
    edited = found is not None and edit is not None and changes_the_photo(edit, found)
    return Stepped(action, edit_of=shot_id, edited=edited)


def steps(catalogue: Catalogue, roll: Roll) -> dict[str, int]:
    """How many actions of the roll, decisions and edits, an undo can still take back, and how
    many a redo can bring back."""
    if roll.state not in REVIEWABLE_ROLL_STATES:
        return {"undoable": 0, "redoable": 0}
    undoable, redoable = _history(catalogue.events(roll_id=roll.id))
    return {"undoable": len(undoable), "redoable": len(redoable)}


def _history(events: Sequence[Event]) -> tuple[list[Event], list[Event]]:
    """The actions to undo and the ones to redo. The next of either is the last in its list."""
    undoable: dict[str | None, Event] = {}
    redoable: dict[str | None, Event] = {}
    for event in events:
        if event.action in (DECISION_ACTION, EDIT_ACTION):
            if "redoes" in event.detail:
                redoable.pop(event.detail["redoes"], None)
            else:
                redoable.clear()
            undoable[event.detail.get("id")] = event
        elif event.action in (DECISION_UNDONE, EDIT_UNDONE):
            undone = event.detail.get("undoes")
            action = undoable.pop(undone, None)
            if event.detail.get("unreadable"):
                redoable.pop(undone, None)
            elif action is not None:
                redoable[undone] = action
    return list(undoable.values()), list(redoable.values())
