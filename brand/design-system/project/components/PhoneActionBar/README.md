Keep, open and edit (shown as coming) by thumb, on a screen under 640px wide.

## Use

- A bar fixed to the bottom of the window, on `canvas` under a `line` rule, with `space-2` above and below and `space-3` at the sides.
- Secondary Buttons of equal width, 36px tall, `space-2` apart.
- **Under the contact sheet:** "Keep shot", "Open shot", "Edit shot". They act on the focused shot. A tap on a shot moves focus to it, and a second tap on it opens it, as "Open shot" does.
- **Under the shot detail view:** "Keep shot", "Edit shot". The way to the next and the previous shot is the row under the photo (see ShotDetail).
- **"Keep shot" and "Clear keep" move on, as P and U do.** In the shot detail view they decide and load the next shot in order. On the contact sheet they decide and move focus to the next tile, which scrolls clear of the Toast. On the last shot of the roll focus stays. "Next shot" passes over a shot and leaves it undecided.
- A phone has no full screen of its own: "Open shot" already shows the photo the full width of the screen.
- "Edit shot" is the bar's last button, shown as coming until the edit view exists.
- The touch target is taller than the button. It runs the full 52px of the bar.
- The Toast sits just above the bar.
- It takes the place of the ShortcutBar on the contact sheet, and of the side panel's buttons on the shot detail view.

## States

- **Hover, focus, busy:** as the Button.
- **On a kept shot:** the first button reads "Clear keep" in place of "Keep shot", and a tap puts the shot back to undecided. The label always says what the tap does.
- **On a roll past review, and between the two presses of ApproveRoll:** "Keep shot" and "Edit shot" are absent. The contact sheet's bar holds "Open shot" alone. The shot detail view has no bar.
- **Edit shot** is faded to 40% and marked `aria-disabled="true"`. It stays focusable, and a tap shows "Edit is coming. Nothing changed." in the Toast and changes nothing.

## You provide

The focused shot, and whether the roll takes decisions.
