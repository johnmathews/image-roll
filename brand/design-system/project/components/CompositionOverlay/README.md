What the composition analysis saw, traced in lines over the shot's large photo, one layer at a time: the objects round the subject, the subject's outline, or the depth bands.

## Use

- **Where:** over the photo of the ShotDetail and of the LargeView, laid on the photo's own box, not the letterbox round it. It shows only when the reviewer asks for a layer. The photo opens clean, and is never tinted, veiled or hatched (mockup `261218-composition-overlay`, option A).
- **One layer at a time.** O shows Objects, S the Subject mask and D Depth, each at once in place of the layer shown, whichever that is. The same key again hides it. S alone is the mask's; after G it is still Settings (brand-design.md §10, call 93). The layer stays on through L and H, so a group can be checked for one thing, and through E into the LargeView and back. Esc back to the contact sheet turns it off.
- **Lines only.** Every line is two strokes on one path: a halo in `canvas`, 5px wide at 70% opacity, then the line in `ink`, 2px wide, with round caps and joins. The widths stay in screen pixels whatever the photo's size. The pencil mark's halo rule (Foundations, The pencil mark, 2) holds the line on a dark photo and a bright one in either theme. No hue tells two lines apart: each works in greys.

| Layer | What it draws | Line |
| --- | --- | --- |
| Objects | A box round the subject and round each object that supports or competes with it | Solid for the subject and what supports it. Dashed, 7 on and 5 off, for what competes |
| Subject mask | The subject's outline, as the analysis sees it | Solid. Where the subject meets the edge of the photo, a heavier line: 5px in `ink` on a 9px halo |
| Depth | Where one band meets the next: foreground, middle and background | Dotted, 1 on and 5 off, 3px wide |

- **Tags.** Each thing drawn is named by a solid PhotoTag, `canvas` with `ink` in `code-small`, so its words never depend on the photo: "Person · subject", "Dog · supports", "Bicycle · competes"; "Subject", and "Cut off at the right edge" by the heavier line when the shot carries "Subject cut off"; "Background 46%", "Middle 37% · subject", "Foreground 17%". An object's tag sits above its box, a supporting object's below it, and a tag that starts past the middle is set from the right. A tag by the edge sits at the end of the heavier line; when the subject runs off the top, its "Subject" tag sits under the top edge's tag. Minor objects, far from the subject and small, are not drawn.
- **The row under the photo.** "Overlay" in `caption` and `ink-secondary`, then three quiet Buttons: "Objects" O, "Subject mask" S, "Depth" D, each with its Keycap. The layer shown is pressed (`aria-pressed="true"`): a `tile` fill and a `control-border` border, the pressed look of Settings' theme switch. The row sits `space-3` under the photo, in line with its sides.
- **The legend**, under the row behind a `line` rule, `space-3` from it: what the lines mean, as a heading and a list (Foundations, Lists). The layer's name in `caption-strong`, a 28px sample of each line beside its words, then one fact in `ink-secondary`: "2 objects compete with the subject.", "The subject is cut off.", "The subject is in the middle band." The depth layer lists the bands' shares in `code`: "Background 46% · Middle 37% · Foreground 17%". Under the legend: "The overlay explains the score. It keeps and skips nothing."
- **From a reason to its layer.** In the ShotDetail's Reasons, each reason that a layer explains is a quiet Button the panel's width: the reason, then "Show" or "Hide" in `caption` and `ink-secondary`, then its layer's Keycap. "Cluttered" leads to Objects, "Subject cut off" to the Subject mask, "Flat depth" and "Subject in a softer layer" to Depth. A press does what the key does. Every other reason stays a line of text. The tile on the sheet is unchanged.
- **The LargeView** takes the same keys and draws the same lines and tags. Its bar does not change: the shortcut sheet lists the keys.

## States

- **No layer shown:** the photo is clean, the row's three buttons are not pressed, and no legend shows.
- **A layer shown:** its lines and tags on the photo, its button pressed, its legend under the row.
- **A layer with nothing to draw:** the legend says why in its fact: "Nothing competes with the subject.", "No subject was found in this shot.", "No depth was read for this shot."
- **No overlay:** a video, a shot with no preview, and a shot analysed before the overlay was built have no row, no reason buttons and no keys. Nothing says an error.

## On a phone

Below 640px the row is a grid of three Buttons, 36px tall, each taking presses over 52px, with "Overlay" above them across the row. The Keycaps are absent. The legend follows under the row, `space-3` from the photo's sides. A reason's button is 36px tall.

## Never

A tint, a veil or hatching on the photo. A line in `accent`, `keep` or `error-ink`. A layer on when the shot opens. Two layers at once. A tag that says what to keep or skip: the overlay explains a score, it is no verdict.

## You provide

The shot's overlay: its boxes with their class and role, the subject's outline with where it meets the edge, the depth lines with each band's share and the subject's band. Also the layer shown, and the shot's reasons.

## Accessibility

The lines and the tags are hidden from screen readers. A list beside them, read by screen readers only, says the same facts: "Person: subject.", "The subject mask. Cut off at the right edge.", "Middle: 37% of the photo, with the subject." The row is a group named "Overlay"; each button says its layer and its pressed state. Each reason's button is named by the reason with its action: "Subject cut off, show the subject mask".

## In the app

`CompositionOverlay.vue` draws the lines, the tags and the screen readers' list over a photo; `OverlayBar.vue` the row and the legend. `stores/overlay.ts` holds the layer shown and each shot's overlay from `GET /api/shots/{id}/overlay`.
