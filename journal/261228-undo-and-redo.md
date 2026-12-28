# Undo and redo for everything

2026-12-28

## 1. What was asked

One ⌘Z that takes back the last action, whatever it was: the exposure that A set, a keep or a clear that moved on, a turn, a straightened crop. And a redo beside it.

## 2. What was wrong

- ⌘Z did nothing at all. Undo was Z alone, because every key with ⌘ was left to the browser.
- X on an undecided photo changes nothing and moves on. Z then took back the action before it. Kept photo 3, pressed X on photo 4, pressed Z: the keep on photo 3 was gone.
- Nothing brought an undone action back, on any screen.
- In crop mode Z did nothing, except right after Reset edits.

## 3. What was built

- `POST /api/rolls/{name}/redo`. A redo is a new action in the event log that names the undone one, so an undo of it needed nothing new ([ADR-0055](../docs/adr/0055-an-undone-action-can-come-back.md)).
- A press that only moved on is kept in the browser, in its place among the server's actions.
- Redo in Edit, in crop mode and in the preset's sliders. In crop mode the steps are the crop's own moves. Apply crop makes them one.
- The toast offers Redo after an undo. Its keycaps are ⌘Z and ⇧⌘Z, or Ctrl Z and Ctrl ⇧Z. The owner chose those over Z and ⇧Z from the mockup in `brand/design-system/mockups/261228-undo-and-redo/`. Z and ⇧Z work too.

## 4. Worth knowing

- A redo of one shot's decision moves on to the next shot, as its key did. A redo of many leaves the focus alone.
- The server counts what can be redone, and does not know of a press that only moved on. Such a press ends redo all the same, so the store notes how many of the server's redos it put out of reach.
- The review found that a keep which another window had made already left ⌘Z pointing at an older decision. It is now a step of its own. The first ⌘Z after an A that changed nothing says so and stops.
- A held ⌘Z in Safari would reopen a closed tab. The repeats are kept from the browser and do nothing.
