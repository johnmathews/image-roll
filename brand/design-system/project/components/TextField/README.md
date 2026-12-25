A label over one line of typed text: the user name and the password on the LoginScreen, and the three passwords on the ProfileScreen.

## Use

- **The label** sits above the field in `caption` and `ink-secondary`, `space-1` away. It names what to type, in sentence case with no colon: "User name", "Password".
- **The field** is 32px tall, on `canvas`, with a 1px `control-border`, `radius-sm` corners and `space-2` of padding at the sides. Its text is `body` in `ink`.
- It is as wide as the column it sits in.
- **A hint** may sit under the field, `space-1` below it, in `caption` and `ink-secondary`: one short sentence on what the field takes, "At least 15 characters." The field names it as its description (`aria-describedby`), so a screen reader reads it with the label. The hint stays while the reader types: it is no placeholder.
- **Under 640px** the field is 44px tall and its text is 16px. A phone zooms the page when a field with smaller text takes focus.
- No placeholder. The label says what the field is for, and a placeholder goes away at the first letter.
- A message about what was typed goes in an InlineError beside the form. The field's border stays `control-border`.
- The field is the CommandPalette's search field, on its own. A whole number beside a control that sets it takes a NumberField.

## States

- **Focus:** a solid 2px `focus` ring at a 2px offset.
- **A password:** the browser draws each letter as a dot.
- **Filled in by the browser:** the browser may tint a field it filled in. The text stays `ink`.
- **With a hint:** the hint sits under the field in every state. A message about what was typed still goes in the InlineError, never in the hint's place.

## Never

A field with no label. `error-ink` on the border, the label or the hint. A hint that says what went wrong, or one longer than a sentence. A field switched off while a request runs: what was typed stays readable.

## You provide

The label, the kind of text (plain or a password), what the browser may fill in (`autocomplete`), the value, and a hint when the field takes something the label cannot say.

## In the app

A `<label>` that wraps the words and an `<input>`, so a press on the words moves focus to the field. A hint is a `<p>` after the label, outside it, so the field's name stays the label alone; the input names the hint with `aria-describedby`. No Reka UI primitive is needed.
