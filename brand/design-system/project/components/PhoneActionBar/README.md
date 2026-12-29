Keep, rate, open and edit by thumb, on a screen under 640px wide.

## Use

- A bar fixed to the bottom of the window, on `canvas` under a `line` rule, with `space-2` above and below and `space-3` at the sides.
- Secondary Buttons of equal width, 36px tall, `space-2` apart.
- **Under the contact sheet:** "Keep shot", "Open shot", "Edit shot", and in a second row "Turn photo" and "Auto exposure". They act on the focused shot. A tap on a shot moves focus to it, and a second tap on it opens it, as "Open shot" does.
- **Under the shot detail view:** a row of five stars above "Keep shot" and "Edit shot" (mockup `261216-star-ratings`, P2), then the same second row. The way to the next and the previous shot is the row under the photo (see ShotDetail).
- **The star row** is the ShotDetail's rating control at a thumb's size: five star buttons sharing the bar's width, each a 44px target with a 20px star, lit in `keep` up to the shot's rating and outlined in `ink-secondary` above it. `space-1` above it and `space-3` at its sides, the bar's `line` rule above it, and the buttons' row right under it with no rule between. A tap gives the shot that many stars, keeps it, and loads the next shot, as Keep shot does. A tap on the star the shot already has changes nothing and moves on, as the key does. The contact sheet's bar has no star row: a rating is judged on a large photo.
- **The second row** (mockup `261228-turn-and-auto`): `space-2` under the first, with no rule between. "Turn photo" turns the photo a quarter clockwise and "Auto exposure" sets its exposure. Both are saved at once, and the shot stays.
- **"Keep shot" and "Clear keep" move on, as P and U do.** In the shot detail view they decide and load the next shot in order. On the contact sheet they decide and move focus to the next tile, which scrolls clear of the Toast. On the last shot of the roll focus stays. "Next shot" passes over a shot without a keep, and the shot is Rejected from then on. A phone needs no reject button for that reason.
- A phone has no full screen of its own: "Open shot" already shows the photo the full width of the screen.
- "Edit shot" is the last button of the first row. It opens the EditView, whose own bar in this look holds "Show original" and "Reset edits".
- The touch target is taller than the button. It runs the full 52px of a bar with one row. With two rows it is 48px: to the edge of the bar, and half way to the other row.
- The Toast sits just above the bar.
- It takes the place of the ShortcutBar on the contact sheet, and of the side panel's buttons on the shot detail view.

## States

- **Hover, focus, busy:** as the Button.
- **On a kept shot:** the first button reads "Clear keep" in place of "Keep shot", and a tap makes the shot Rejected. The label always says what the tap does.
- **On a roll past review, and between the two presses of ApproveRoll:** "Keep shot", "Edit shot", the second row and the star row are absent. The contact sheet's bar holds "Open shot" alone. The shot detail view has no bar; a keeper's stars still show after "Kept" in its side panel.
- **On a video:** "Edit shot" and the second row are absent, and the other buttons share the width.

## You provide

The focused shot, its stars, and whether the roll takes decisions.

## Accessibility

The star row is a `radiogroup` named "Stars for DSCF4128", its five buttons `radio`s named "1 star" to "5 stars", the one that matches the rating checked.
