# An undone action can come back

**Status:** accepted (2026-12-28).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The owner asked for one undo and one redo for everything. Undo existed, for decisions and saved edits, but nothing brought an undone action back. And X on an undecided photo changes nothing but moves on, so the undo after it took back the decision before.

## 2. Decision

1. **A redo is a new action.** It gives each shot what the undone action had given it, and its event names that action in `redoes`. The event log stays append-only. An undo of a redo needs no rule of its own.
2. **What can be redone follows from the log.** It outlives a reload. A new action that is no redo ends it.
3. **A press that only moved on is an action on screen.** The app keeps it in its place among the server's actions. The server is not told, because nothing changed there.
4. **Each screen with unsaved work has steps of its own:** Edit, crop mode and a preset's sliders. A saved edit or an applied crop is one step outside it.
5. **⌘Z and ⇧⌘Z,** and Z and ⇧Z as before. In a text field they are the browser's.
6. **An approval is never undone.** It copies files and sends them to Immich.

## 3. Alternatives

| Alternative | Why not |
| --- | --- |
| Mark the undone action as done again | the log would say two things about one event, and the times would be wrong |
| Keep the redo list in the browser alone | lost on a reload, and wrong once another window changes the roll |
| Log a press that only moved on | a write and an event for a change that never was |
| X on an undecided photo stays out of undo | ⌘Z then takes back something the reviewer did not mean |

## 4. Consequences

1. A redo writes the same events again, so the log of a roll grows with each.
2. A reload or another roll forgets the presses that only moved on.
3. A redo after another window's change gives the shot what the action had set, whatever it holds now.
