Every action and every roll, reached from the keyboard with ⌘K.

## Use

- A panel over the sheet: `panel`, a 1px `control-border`, `radius-lg`, `shadow-overlay`, at most 520px wide, in the upper third of the window. No scrim: the sheet stays visible behind it.
- **The field:** the label "Commands" in `caption` and `ink-secondary` above it. The input is 32px tall, on `canvas`, with a 1px `control-border` and `radius-sm`, in `body`. The placeholder is an example, "approve roll".
- **The list:** rows 28px tall in `body`, under section headings in `caption` and `ink-secondary`: Shot, Roll, Go to, Theme, Login, Help. A command shows its keys on the right, from the app's one keyboard map, as the ShortcutSheet shows them: "Approve roll" ⇧A, "Roll list" G then R, "Switch to light theme" ⇧T. A roll shows its name in `code` and its state in `caption` (the state is dropped below 640px).
- **The highlighted row:** a `tile` fill and a 2px `accent` marker down the left edge.
- **The foot:** three hints in the ShortcutBar's style: "Move", "Run", "Close".
- A command is a verb and its object: "Keep shot", "Approve roll", "Switch to light theme".
- **Under Shot:** "Keep shot" with P, "Clear keep" with U, only on a kept shot, which makes it Rejected, "View full screen" with E, which opens the LargeView (on a phone the one way into it), "Edit shot" with ⇧E, "Turn photo" with R, which "rotate" finds too, and "Auto exposure" with A. "Keep shot" and "Clear keep" move focus to the next shot, as P and U do.
- **In the LargeView**, under Shot: "Leave full screen" with Esc in place of "View full screen", and "Next shot" and "Previous shot" as on the shot detail view. "Open shot" and "Back to contact sheet" are absent there.
- **Under Roll**, first: "Undo" with ⌘Z, and "Redo" with ⇧⌘Z while there is something to put back (mockup `261228-undo-and-redo`).
- **One command acts on many shots at once**, under Roll: "Keep suggested photos" keeps every suggested photo that is not kept yet, a photo alone in its group included: it has no Suggested tag, and left out it would be deleted. "pick" finds it too. It is one action: the Toast says "Kept 3 shots." and one Undo reverses all of it. With nothing left to do it is absent. No command acts on the suggested skips: a shot that is not kept needs no decision.
- **How the sheet shows**, under Roll on the contact sheet (mockup `261229-rows-and-picks`): "Show kept only" or "Show all photos" with F, "Give each group its own row" or "Let groups share a row" with V, "Larger photos" with + and "Smaller photos" with −, and "Open suggestions" or "Close suggestions". A command that could do nothing is absent, so the photo size and the rows have none on a phone.
- **Under Go to:** "Roll list" with G then R, "Open profile" with G then P and "Open settings" with G then S (each absent on its own page), then every roll but the one on screen.
- **Under Help**, last: "Keyboard shortcuts" with `?`, which closes the palette and opens the ShortcutSheet. "short", "keys" and "help" find it. On a phone (a window under 640px with a touch screen and no fine pointer) the row and its heading are absent: a phone has no keys.
- **The name:** "Commands". `/` opens the other panel, the SearchPanel; ⌘K opens this one, which runs commands. The ShortcutSheet's foot names it: "⌘K Commands".
- **Two keys, one look** (mockup `261213-search`, decisions 5 and 6): the SearchPanel is this panel, with its field, rows, highlighted row and foot, and adds two-line rows for a shot and a passage. The palette lists commands and rolls only, never a shot or a doc, and Search lists no command. One panel is open at a time: ⌘K over the SearchPanel closes it and opens the palette.
- **On the shot detail view**, under Shot: "Next shot" with L and "Previous shot" with H, then "Back to contact sheet" with Esc. "Open shot" is absent there. "Previous shot" is absent on the first shot and "Next shot" on the last.
- On a touch screen the field's text is 16px, so the browser does not zoom the page when the field takes focus.

## States

- **Open:** the first row is highlighted and the field has focus.
- **Typing:** the list narrows to rows that match. The first match is highlighted.
- **Nothing matches:** one line in `body`: "No command or roll matches “aprove”."
- **Edit shot** closes the palette and opens the EditView. On a video it is absent, and so are Turn photo and Auto exposure.
- **In the EditView**, under a heading of its own, "Edit": "Save edits" with ⏎, "Auto exposure" with A, "Crop photo" with R (in crop mode "Turn photo" with R in place of both), "Show original" with `\`, "Show clipping" with C, "Undo" with ⌘Z and "Redo" with ⇧⌘Z while there is a change to take back or put back, "Reset edits" with ⇧R and "Cancel" with Esc. The commands on a shot are absent there.
- **On an approved roll:** Keep shot, Clear keep, Edit shot, Turn photo, Auto exposure, Undo, Redo and Approve roll are absent.
- **Approve roll** from the palette focuses Cancel, the safe answer; ⇧A focuses "Approve 17 shots", so a second ⏎ approves. The keep-nothing step focuses Cancel either way (brand design call 71).
- **On a server that asks for a login:** "Log out" is listed under Login. It ends the session and shows the LoginScreen. A server with no login has no Login section.

## You provide

The commands (label, key, action) and the rolls.

## In the app

Reka UI's `DialogRoot` with a `ListboxRoot` (or `ComboboxRoot`) inside. Escape closes it and returns focus to the shot that had it.
