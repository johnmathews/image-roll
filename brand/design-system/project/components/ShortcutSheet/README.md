Every key of the app in one list, in columns, with a filter: what `?` opens.

## Use

- **The panel:** the CommandPalette's panel, wider. `panel`, a 1px `control-border`, `radius-lg`, `shadow-overlay`, no scrim. Up to 1240px wide, 56px from the top of the window and `space-6` from its sides; from 640px to 999px 48px from the top and `space-4` from the sides. When the window is short the list scrolls inside the panel.
- **The head:** the title "Keyboard shortcuts" in `label`, and on the right a quiet small Button "Close" with the Esc Keycap.
- **The filter:** the label "Find a shortcut" in `caption` and `ink-secondary` above a field 32px tall, on `canvas`, with a 1px `control-border` and `radius-sm`, in `body`. The placeholder is an example, "full screen". A `line` rule under it.
- **The list:** nine groups, in this order: Moving, Deciding, Viewing, Going to, Editing, Cropping, Presets, Define preset, App. The groups flow into columns at least 200px wide, `space-8` apart: five at 1440px, four at 1000px. A group never breaks across columns. Each group has its heading in `caption` and `ink-secondary`.
- **A row:** the command's name in `body`, and under it a note in `caption` and `ink-secondary` where the key works on one screen only or does more ("Contact sheet", "Then moves to the next shot"). The keys sit on the right, as Keycaps: alternatives joined by "or" ("L or →"), a sequence by "then" ("G then R"), a range by "to" ("1 to 5"), each word in `caption` and `ink-secondary`. Rows are 28px tall at least.
- **Deciding** lists, in this order: Keep shot (P), Rate shot (1 to 5, "1 to 5 stars. Keeps the shot too. Then moves to the next shot"), Clear stars (0, "The shot stays kept. Then moves to the next shot"), Reject shot (X or U, "Clears a keep and its stars too. Then moves to the next shot"), Undo (⌘Z or Z, "Your last action, whatever it was"), Redo (⇧⌘Z or ⇧Z), Approve roll (⇧A), Edit shot (⇧E) (mockup `261216-star-ratings`), Turn photo (R, "A quarter clockwise"), Auto exposure (A) (mockup `261228-turn-and-auto`).
- **Viewing** lists: Open shot (⏎), Full screen (E), Larger photos (+), Smaller photos (−), Kept only (F) and One group per row (V, "Contact sheet. Off, groups share a row"), all four "Contact sheet" (mockup `261229-rows-and-picks`), and Back to contact sheet (Esc or G).
- **Editing** lists the keys of the EditView: Move the slider (← or →, H or L, "With ⇧ by 5 steps"), Choose a slider or preset (↑ or ↓, K or J), Preset tab (P), Next tab (T), Put the slider back (⌫, "To 0, or to the preset’s point"), Auto exposure (A), Show or hide the clipped tones (C), Crop photo (R), Show the original (`\`), Undo (⌘Z or Z, "One change at a time, in crop mode too"), Redo (⇧⌘Z or ⇧Z), Reset edits (⇧R), Save edits (⏎), Cancel (Esc, "Undo brings the changes back").
- **Cropping** lists: Move the crop (the arrows, "With ⇧ further. Or the slider in focus"), Straighten (S), Vertical (V), Horizontal (H), Turn photo (R, "A quarter clockwise"), Next ratio (A), Swap portrait and landscape (O), Reset crop (⌫), Apply crop (⏎), Back to the edits (Esc, "Puts the crop back").
- **Define preset** lists Undo and Redo with the same keys. This sheet is the one place that shows both ways to press them (mockup `261228-undo-and-redo`): everything else shows ⌘Z or ⇧⌘Z alone.
- **The foot:** one hint in the ShortcutBar's style, "⌘K Commands", under a `line` rule, so the sheet leads to the palette as the palette's Help row leads here.
- A list, not a menu: rows are not buttons and ⏎ runs nothing. It lists every key of the app, the same on every screen. A key is listed only once its screen exists. "Log out" ("⌘K then Log out") only on a server that asks for a login.

## States

- **Open:** every group, the filter has focus.
- **Typed words:** the rows narrow to those that hold every word typed, in the name, the note, the group's heading or a key's name ("escape", "shift", "slash", "enter"). The words are set in weight 600 and underlined where they appear in a name or a note: no colour. Groups with no row left go, and the columns close up.
- **One character:** finds its key, not words. `g` lists every G sequence and Back to contact sheet, `j` both J and ⇧J, `?` this list. The keycap found takes an `ink` border.
- **Nothing found:** "No shortcut matches “resize”." in `body`, and under it in `caption` and `ink-secondary` where the rest is: "Every command, with a key or without, is in Commands:" and the ⌘K Keycap.
- **A narrow window with a keyboard (under 640px):** one column over the whole screen, `space-2` from its edges, the field 44px tall with 16px text (the TextField's phone size), and no foot: the Close button is the way out.
- **On a phone it is absent.** A phone has no keys, so no button, bar or palette row offers it.

## You provide

The groups and their rows, read from the app's one keyboard map, and the keycaps for this machine (⌘K, ⌘Z, ⇧⌘Z, ⏎, ⇧ and ⌫, or Ctrl K, Ctrl Z, Ctrl Shift Z, Enter, Shift and Backspace: Keycap). The notes name keys the same way: "Enter approves, Esc cancels", "With Shift by 5 steps".

## In the app

`ShortcutSheet.vue`: Reka UI's `DialogRoot`, as the CommandPalette, named by its title. Each group is a `section` named by its heading, its rows a list, a keycap a `<kbd>` with its name for a screen reader ("Shift A"). The count of rows found is announced politely as the filter narrows. Esc or Close closes it and gives focus back to what had it: the focused shot on the contact sheet, or a control of the LargeView when the sheet opened over it. The matched words are drawn by splitting the text, never as HTML.
