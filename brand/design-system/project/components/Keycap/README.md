A key to press, drawn as a key.

## Use

- 20px tall and at least 20px wide, with `space-1` of padding at the sides, a 1px `control-border`, `radius-md` corners, a `tile` fill and `ink` text.
- The type is IBM Plex Mono at weight 500 and 11px, as `code-small`. The font files hold no ⌘ or ⏎, so the keycap's font stack ends with the system's symbol fonts.
- It shows the key as the keyboard prints it: a capital letter, "−" and "+" for the photo size (+ is the = key, with or without ⇧), "Esc", ⏎, ⌫, `\`. The palette key is "⌘K" on a Mac and "Ctrl K" elsewhere, Undo "⌘Z" and "Ctrl Z", and Redo "⇧⌘Z" and "Ctrl ⇧Z". Z and ⇧Z alone work too, and only the ShortcutSheet shows them: "⌘Z or Z".
- Two keys that do one job sit side by side, overlapping by `space-0-5`: L and H.
- **Alternatives** read "or" between them, a **sequence** reads "then" between its steps, and a **range** reads "to" between its first and last key: "L or →", "G then R", "1 to 5". The word is `caption` in `ink-secondary`, `space-1` from each Keycap. A step that is words, not a key, is set the same way: "⌘K then Log out". A range stands for every key in it: "1 to 5" is five keys, each a star.
- A letter pressed with Shift is a key of its own and reads "⇧A", named "Shift A".
- **Found:** in the ShortcutSheet, a keycap that one typed character found takes an `ink` border in place of `control-border`.
- It appears in four places: before a label in the ShortcutBar, after the label inside a Button, at the right of a CommandPalette row, and at the right of a ShortcutSheet row.

## States

Default, and found (an `ink` border, in the ShortcutSheet only). A keycap is a picture of a key. It is never a button.

## You provide

The key.

## In the app

A `<kbd>`. A symbol key carries its name for screen readers: "Enter", "Command K", "Shift Command Z", "Shift A", "Backspace", "Backslash". `ShortcutKeys.vue` draws a shortcut's ways and steps with "or" and "then" between them.
