One sentence about what just changed, with Undo beside it.

## Use

- On `panel` with a 1px `control-border`, `radius-md` corners and `shadow-overlay`. `space-2` of padding, `space-3` before the text, `space-3` between the text and the button.
- The text is one sentence in `body`, a fact in the past tense. A decision on one shot names it, because focus has already moved on to the next shot: "Kept DSCF4135.", "Cleared the keep on DSCF4135." A decision on many shots at once counts them: "Kept 3 shots."
- The button is a secondary Button, 26px tall, "Undo" with the Z Keycap.
- It sits at the bottom right of the sheet, above the ShortcutBar, and in the LargeView above its bar. Below 640px it spans the width above the PhoneActionBar. On the contact sheet the focused shot scrolls clear of it.
- One toast at a time. A new decision replaces the last toast: after two quick presses of P it names the second shot, the one Z undoes. Opening or leaving the LargeView moves the toast with it, and its 8 seconds go on.
- A press that changes nothing has no toast: P on a kept shot, U on an undecided one. Focus still moves on.
- It stays for 8 seconds. Z still undoes the last decision after the toast has gone.

## States

- **After a decision:** the fact, naming the shot, and Undo.
- **After Undo:** the fact alone, with no button: "Undone. DSCF4129 is undecided again."
- **After a press on Edit:** one sentence and no button, because nothing changed: "Edit is coming. Nothing changed."

## Never

An error in a toast. An error stays on screen in an InlineError until it is dealt with. A toast as the only place a fact appears: the caption under the photo already holds it.

## You provide

The sentence, and the action to undo.

## In the app

Reka UI's `ToastRoot`, with `role="status"`.
