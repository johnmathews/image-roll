What the composition analysis saw, over the shot's large photo, one layer at a time: the objects round the subject and the subject's outline traced in lines, or the depth bands as shaded areas.

## Use

- **Where:** over the photo of the ShotDetail and of the LargeView, laid on the photo's own box, not the letterbox round it. It shows only when the reviewer asks for a layer. The photo opens clean (mockup `261218-composition-overlay`, option A). Only the depth layer shades it (mockup `261218-overlay-depth-fill`, D36).
- **One layer at a time.** O shows Objects, S the Subject mask and D Depth, each at once in place of the layer shown, whichever that is. The same key again hides it. S alone is the mask's; after G it is still Settings (brand-design.md §10, call 93). The layer stays on through L and H, so a group can be checked for one thing, and through E into the LargeView and back. Esc back to the contact sheet turns it off, and so do R and A: the layer lies on the photo as it was taken, which would hide what they changed.
- **Lines.** Every line is two strokes on one path: a halo in `canvas`, 5px wide at 70% opacity, then the line in `ink`, 2px wide, with round caps and joins. The widths stay in screen pixels whatever the photo's size. The pencil mark's halo rule (Foundations, The pencil mark, 2) holds the line on a dark photo and a bright one in either theme. No hue tells two lines apart: each works in greys.
- **Areas, for depth alone.** Each depth band's area, as the depth map found it, is filled in its band hue with the photo showing through, the subject in its band's hue also where it rises into the next band. The hues are the reviewer's choice in Settings, kept for the account (Foundations, Colour): three hues by default, or pale to deep. The areas are opaque inside one group and the group alone carries the opacity, so an overlap never doubles the hue; each area is also stroked 1.5px in its own hue, drawn far to near, so two neighbours overlap across the hairline between them and no thread of the photo shows where they meet.

| Layer | What it draws | Line or fill |
| --- | --- | --- |
| Objects | A box round the subject and round each object that supports or competes with it, every box as the detector found it (D37, 2b) | Each role its own line: solid for the subject; dotted, 1 on and 5 off, 3px wide, for what supports it; dashed, 7 on and 5 off, for what competes |
| Subject mask | The subject's outline, as the analysis sees it | Solid. Where the subject meets the edge of the photo, a heavier line: 5px in `ink` on a 9px halo |
| Depth, three hues (the default) | Each band's area: background `band-hues-far` (cyan), middle `band-hues-middle` (violet), foreground `band-hues-near` (magenta) | Filled at 40%. No line: the change of hue is the edge |
| Depth, pale to deep | Each band's area: background `band-ramp-far` (pale cyan), middle `band-ramp-middle` (blue), foreground `band-ramp-near` (deep violet) | Filled at 35%. Where two bands meet, 1px in `ink` on a 3px halo at 70% |

- **Tags.** Each thing drawn is named by a solid PhotoTag, `canvas` with `ink` in `code-small`, so its words never depend on the photo. A box's tag names its role alone: "Subject", "Supports", "Competes", never the detector's class, which misnames everyday things (D33). Several boxes of one role each keep their own tag. The mask has "Subject", and "Cut off at the right edge" by the heavier line when the shot carries "Subject cut off". A band's tag is its chip, a 10px square of its hue in a 1px `ink` ring, then "Background 46%", "Middle 37% · subject", "Foreground 17%".
- **Where a tag goes.** A box's tag sits above it, from the box's left edge, or ending at its right edge where it would run off. With no room there it tries, in turn: inside the box at its top, below it, inside at its bottom. A band's tag sits at the right, at the band's top. A tag by the edge sits at the end of the heavier line, placed first, so when the subject runs off the top its "Subject" tag goes under the top edge's tag. Every tag stays 4px inside the photo and never covers another tag or the formats tag: it moves down past one in its way, or, with no room left below, up from where it started. Only when the photo has no free place at all does a tag cover another, and it still never leaves the photo. A tag is never wider than the photo less 4px each side: on a narrow photo, an upright one on a phone, its words wrap onto a second line (PhotoTag, `wrap`). Minor objects, far from the subject and small, are not drawn.
- **The row under the photo.** "Overlay" in `caption` and `ink-secondary`, then three quiet Buttons: "Objects" O, "Subject mask" S, "Depth" D, each with its Keycap. The layer shown is pressed (`aria-pressed="true"`): a `tile` fill and a `control-border` border, the pressed look of Settings' theme switch. The row sits `space-3` under the photo, in line with its sides; on a phone, under next and previous.
- **The legend**, under the row behind a `line` rule, `space-3` from it: what the lines mean, as a heading and a list (Foundations, Lists). The layer's name in `caption-strong`, then the list, then its facts in `ink-secondary`, one line each. Objects: a 28px sample of each role's line that has a box, "Subject", "Supports the subject", "Competes with the subject"; then "3 boxes mark the subject." when there are several, "2 objects compete with the subject.", and "Only what the detector knows has a box." Subject mask: "The subject, as the analysis sees it", the heavier line's sample when there is one, then "The subject is cut off." or its like. Depth: each band far to near, its chip (16 by 12px, in its `ink` ring) beside "Background 38%", "Middle 36%, with the subject", the share in `code`; then "The subject is in the middle band." and the colours in use: "Colours: three hues. Change them in Settings." or "Colours: pale to deep. Change them in Settings." Under the legend: "The overlay explains the score. It keeps and skips nothing."
- **From a reason to its layer.** In the ShotDetail's Reasons, each reason that a layer explains is a quiet Button the panel's width: the reason, then "Show" or "Hide" in `caption` and `ink-secondary`, then its layer's Keycap. "Cluttered" leads to Objects, "Subject cut off" to the Subject mask, "Flat depth" and "Subject in a softer layer" to Depth. A press does what the key does. Every other reason stays a line of text. The tile on the sheet is unchanged.
- **The LargeView** takes the same keys and draws the same lines and tags. Its bar does not change: the shortcut sheet lists the keys.

## States

- **No layer shown:** the photo is clean, the row's three buttons are not pressed, and no legend shows.
- **A layer shown:** its lines and tags on the photo, its button pressed, its legend under the row.
- **A layer with nothing to draw:** the legend says why in its fact: "Nothing competes with the subject.", "No subject was found in this shot.", "No depth was read for this shot."
- **The depth colours not read:** when the reviewer's preferences did not load, the depth layer draws three hues and says nothing, as for a reviewer who never chose.
- **No overlay:** a video, a shot with no preview, and a shot analysed before the overlay was built have no row, no reason buttons and no keys. Nothing says an error.

## On a phone

Below 640px next and previous come straight after the photo, and the row and its legend come under them, so that "Next shot" never moves when the row comes or a layer is turned on. The order on screen is the order by Tab. The row is a grid of three Buttons, 36px tall, each taking presses over 52px, with "Overlay" above them across the row. The Keycaps are absent. The legend follows under the row, `space-3` from the photo's sides. A reason's button is 36px tall.

## Never

A tint, a veil or hatching on the photo outside the depth layer. A band hue on a line, a box, a tag's words or anything but a band's area and its chip. A line in `accent`, `keep` or `error-ink`. The detector's class name on a tag. A layer on when the shot opens. Two layers at once. A tag that says what to keep or skip: the overlay explains a score, it is no verdict.

## You provide

The shot's overlay: its boxes with their role, the subject's outline with where it meets the edge, each band's area as closed outlines, the lines between bands, and each band's share and the subject's band. Also the layer shown, the shot's reasons, and the depth colours chosen for the account.

## Accessibility

The lines, the areas and the tags are hidden from screen readers. A list beside them, read by screen readers only, says the same facts: "Subject: 3 boxes.", "Supports: 1 box.", "The subject mask. Cut off at the right edge.", "Middle: 37% of the photo, with the subject." No band hue carries a fact alone: a chip sits beside its band's words, in an `ink` ring that holds 15:1 on the tag's `canvas` in both themes, so the chips need no contrast of their own (`checks.json` measures `ink` on `canvas` already). The row is a group named "Overlay"; each button says its layer and its pressed state. Each reason's button is named by the reason with its action: "Subject cut off, show the subject mask".

## In the app

`CompositionOverlay.vue` draws the areas, the lines, the tags and the screen readers' list over a photo, and places the tags once they are laid out (`placeTags` in `lib/overlay.ts`); `OverlayBar.vue` the row and the legend. `stores/overlay.ts` holds the layer shown and each shot's overlay from `GET /api/shots/{id}/overlay`; `stores/preferences.ts` the depth colours from `GET /api/preferences`.
