A label over one line of typed text: the user name and the password on the LoginScreen.

## Use

- **The label** sits above the field in `caption` and `ink-secondary`, `space-1` away. It names what to type, in sentence case with no colon: "User name", "Password".
- **The field** is 32px tall, on `canvas`, with a 1px `control-border`, `radius-sm` corners and `space-2` of padding at the sides. Its text is `body` in `ink`.
- It is as wide as the column it sits in.
- **Under 640px** the field is 44px tall and its text is 16px. A phone zooms the page when a field with smaller text takes focus.
- No placeholder. The label says what the field is for, and a placeholder goes away at the first letter.
- A message about what was typed goes in an InlineError beside the form. The field's border stays `control-border`.
- The field is the CommandPalette's search field, on its own.

## States

- **Focus:** a solid 2px `focus` ring at a 2px offset.
- **A password:** the browser draws each letter as a dot.
- **Filled in by the browser:** the browser may tint a field it filled in. The text stays `ink`.

## Never

A field with no label. `error-ink` on the border or the label. A field switched off while a request runs: what was typed stays readable.

## You provide

The label, the kind of text (plain or a password), what the browser may fill in (`autocomplete`), and the value.

## In the app

A `<label>` that wraps the words and an `<input>`, so a press on the words moves focus to the field. No Reka UI primitive is needed.
