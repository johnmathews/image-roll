Keep, reject and edit by thumb, on a screen under 640px wide.

## Use

- A bar fixed to the bottom of the window, on `canvas` under a `line` rule, with `space-2` above and below and `space-3` at the sides.
- Three secondary Buttons of equal width, 36px tall, `space-2` apart: "Keep shot", "Reject shot", "Edit shot".
- The buttons act on the focused shot. A tap on a shot moves focus to it.
- The touch target is taller than the button. It runs the full 52px of the bar.
- The Toast sits just above the bar.
- It takes the place of the ShortcutBar on the contact sheet, and of the side panel's three buttons on the shot detail view.

## States

- **Hover, focus, busy:** as the Button.
- **On an approved roll:** the bar is absent.
- **Edit shot** is faded to 40% and marked `aria-disabled="true"`. It stays focusable, and a tap shows "Edit is coming. Nothing changed." in the Toast and changes nothing.

## You provide

The focused shot.
