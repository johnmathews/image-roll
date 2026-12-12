One sentence about what just changed, with Undo beside it.

## Use

- On `panel` with a 1px `control-border`, `radius-md` corners and `shadow-overlay`. `space-2` of padding, `space-3` before the text, `space-3` between the text and the button.
- The text is one sentence in `body`, a fact in the past tense: "Kept 3 shots.", "Cleared the keep on 1 shot."
- The button is a secondary Button, 26px tall, "Undo" with the Z Keycap.
- It sits at the bottom right of the sheet, above the ShortcutBar. Below 640px it spans the width above the PhoneActionBar.
- One toast at a time. A new decision replaces the last toast.
- It stays for 8 seconds. Z still undoes the last decision after the toast has gone.

## States

- **After a decision:** the fact and Undo.
- **After Undo:** the fact alone, with no button: "Undone. DSCF4129 is undecided again."
- **After a press on Edit:** one sentence and no button, because nothing changed: "Edit is coming. Nothing changed."

## Never

An error in a toast. An error stays on screen in an InlineError until it is dealt with. A toast as the only place a fact appears: the caption under the photo already holds it.

## You provide

The sentence, and the action to undo.

## In the app

Reka UI's `ToastRoot`, with `role="status"`.
