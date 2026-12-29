A key to press, drawn as a key.

## Use

- 20px tall and at least 20px wide, with `space-1` of padding at the sides, a 1px `control-border`, `radius-md` corners, a `tile` fill and `ink` text.
- The type is IBM Plex Mono at weight 500 and 11px, as `code-small`. The font files hold no ⌘ or ⏎, so the keycap's font stack ends with the system's symbol fonts.
- It shows the key as the keyboard prints it: a capital letter, "−" and "+" for the photo size (+ is the = key, with or without ⇧), "Esc", ⏎, ⌫, `\`. Z and ⇧Z alone work for Undo and Redo too, and only the ShortcutSheet shows them: "⌘Z or Z".
- **Not on a Mac a keycap has words in place of signs** (brand design call 196): the system font there can draw ⏎ and ⇧ too pale to read. The same holds for a key named in a sentence: "Press Enter to ask again."

  | On a Mac | Elsewhere |
  | --- | --- |
  | ⌘K, ⌘Z | Ctrl K, Ctrl Z |
  | ⇧⌘Z | Ctrl Shift Z |
  | ⏎ | Enter |
  | ⇧, ⇧E, ⇧← | Shift, Shift E, Shift ← |
  | ⌫ | Backspace |

  Any other sign a Mac prints on a key is its word elsewhere too: "Tab". The arrows stay arrows. The cards draw the Mac's keys, and this card, the ShortcutBar, the ShortcutSheet and the LargeView draw both.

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

A `<kbd>`. A key's name for a screen reader is the same whichever way it is drawn. A symbol key carries it: "Enter", "Command K", "Shift Command Z", "Shift A", "Backspace", "Backslash". `ShortcutKeys.vue` draws a shortcut's ways and steps with "or" and "then" between them.
