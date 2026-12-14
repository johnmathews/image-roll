Every action and every roll, reached from the keyboard with ⌘K.

## Use

- A panel over the sheet: `panel`, a 1px `control-border`, `radius-lg`, `shadow-overlay`, at most 520px wide, in the upper third of the window. No scrim: the sheet stays visible behind it.
- **The field:** the label "Search and commands" in `caption` and `ink-secondary` above it. The input is 32px tall, on `canvas`, with a 1px `control-border` and `radius-sm`, in `body`. The placeholder is an example, "approve roll".
- **The list:** rows 28px tall in `body`, under section headings in `caption` and `ink-secondary`: Shot, Roll, Go to, Theme, Login. A command shows its Keycap on the right. A roll shows its name in `code` and its state in `caption` (the state is dropped below 640px).
- **The highlighted row:** a `tile` fill and a 2px `accent` marker down the left edge.
- **The foot:** three hints in the ShortcutBar's style: "Move", "Run", "Close".
- A command is a verb and its object: "Keep shot", "Approve roll", "Switch to light theme".
- **Under Shot:** "Keep shot" with P, "Clear keep" with U, which puts a kept shot back to undecided, "View full screen" with E, which opens the LargeView (on a phone the one way into it), and "Edit shot" with ⇧E. "Keep shot" and "Clear keep" move focus to the next shot, as P and U do.
- **In the LargeView**, under Shot: "Leave full screen" with Esc in place of "View full screen", and "Next shot" and "Previous shot" as on the shot detail view. "Open shot" and "Back to contact sheet" are absent there.
- **One command acts on many shots at once**, under Roll: "Keep picks" keeps every suggested pick that is not kept yet. It is one action: the Toast says "Kept 3 shots." and one Undo reverses all of it. With nothing left to do it is absent. No command acts on the suggested skips: a shot that is not kept needs no decision.
- **On the shot detail view**, under Shot: "Next shot" with J and "Previous shot" with K, then "Back to contact sheet" with Esc. "Open shot" is absent there. "Previous shot" is absent on the first shot and "Next shot" on the last.
- On a touch screen the field's text is 16px, so the browser does not zoom the page when the field takes focus.

## States

- **Open:** the first row is highlighted and the field has focus.
- **Typing:** the list narrows to rows that match. The first match is highlighted.
- **Nothing matches:** one line in `body`: "No command or roll matches “aprove”."
- **Edit shot** is listed under Shot at 40% opacity with `aria-disabled="true"`. Running it closes the palette and shows "Edit is coming. Nothing changed." in the Toast.
- **On an approved roll:** Keep shot, Clear keep, Edit shot and Approve roll are absent.
- **On a server that asks for a login:** "Log out" is listed under Login. It ends the session and shows the LoginScreen. A server with no login has no Login section.

## You provide

The commands (label, key, action) and the rolls.

## In the app

Reka UI's `DialogRoot` with a `ListboxRoot` (or `ComboboxRoot`) inside. Escape closes it and returns focus to the shot that had it.
