A key to press, drawn as a key.

## Use

- 20px tall and at least 20px wide, with `space-1` of padding at the sides, a 1px `control-border`, `radius-md` corners, a `tile` fill and `ink` text.
- The type is IBM Plex Mono at weight 500 and 11px, as `code-small`. The font files hold no ⌘ or ⏎, so the keycap's font stack ends with the system's symbol fonts.
- It shows the key as the keyboard prints it: a capital letter, "Esc", ⏎. The palette key is "⌘K" on a Mac and "Ctrl K" elsewhere.
- Two keys that do one job sit side by side, overlapping by `space-0-5`: J and K.
- It appears in three places: before a label in the ShortcutBar, after the label inside a Button, and at the right of a CommandPalette row.

## States

None. A keycap is a picture of a key. It is never a button.

## You provide

The key.

## In the app

A `<kbd>`. A symbol key carries its name for screen readers: "Enter", "Command K".
