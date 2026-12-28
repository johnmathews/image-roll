How a preset looks, set with sliders, a curve and a black and a white point for all of its photos at once.

## Use

- Opened by "Define preset" on the PresetsScreen, or by A there. Its address is `/presets/<id>/define`, and it holds the preset's id, never its name. The side column stays, with the Presets row marked (mockups `261225-preset-sliders`, option B, and `261225-tone-curve`, option 1B).
- **The head**, as a SheetHeader: "Presets" in `caption`, then "Define Warm evening" in `title-1` with its VerdictTag and its count, and "· adjusted" once a change is saved. At the right "Back to presets", a quiet Button with the Esc Keycap.
- **The photos:** a line that says which picture is which, then PhotoPairs.
- **The panel**, at the right, 280px wide, `space-6` from the photos. `panel` fill, 1px `line` border, `radius-md`, `space-3` of padding above and under, `space-4` at the sides. From the top:
  - PanelTabs, "Sliders" and "Curve", and on a phone "Clipping" too.
  - **Sliders:** the heading in `title-3`, and three WeightSliders with 0 in the middle: Shadows, Midtone contrast, Highlights.
  - **Curve:** a ToneCurve over the tones of all photos together. It acts after the sliders. Under it, after a `line` rule, the ClippingControls: the black and the white point, which act before the sliders, and "Show clipping".
  - A `line` rule. All under it is the same on both tabs.
  - "Hold to see without", a Button that acts while held, as wide as the panel. Every picture shows the preset without the changes until it is let go.
  - "Reset all", secondary, takes the sliders, the curve and the points back to nothing and saves nothing. A Toast says "Reset Warm evening.", with Undo. "Save changes", primary, keeps all of them with the preset, in one go.
  - One line in `caption-strong`, a live region: "No change yet.", "Not saved yet.", "Saving…", "Saved for every photo with Warm evening." or "Saved."
  - In `caption` and `ink-secondary`: "For every photo with Warm evening. Its scores, Passes and Fails stay as they are."
- **The panel stays in sight** while the photos scroll. Where the window is lower than the panel, the panel scrolls by itself and its buttons stay at its foot.
- **A Toast** stands clear of the panel: at its left, or above it where the panel is at the foot. The Toast's own place would cover the buttons.

## One photo open

- A press on a pair opens the photo. A row above it has "Show all photos", the file's name and its VerdictTag in the middle, and "Previous photo", "4 of 15" and "Next photo" at the right.
- **Side by side:** two pictures of one size, `space-2` apart: Lightroom's at the left, image-roll's at the right. Each has its PhotoTag: "Lightroom", and "image-roll, adjusted" while there is a change.
- **The buttons** under them: "Side by side" (S), secondary and pressed as it opens. "Show Lightroom" (F), secondary, off while both show. "Zoom in", "Zoom out" and "Fit", quiet. Zoom works on both pictures, at the same place, and so does a drag.
- With "Side by side" off there is one picture, 900px wide at most. F, its button or a press on the picture switches it to Lightroom's, by the ComparisonView's rule: a short press switches, a long one looks and lets go.
- **The panel** stands under the photo at full width, the tabs and their part at the left and the buttons at the right. The three sliders stand beside each other, and so do the graph and its numbers, with the ClippingControls under the numbers. The ToneCurve has the tones of this photo alone. The pictures keep the room.

## Leaving

- Going to another photo keeps the changes as they stand. So does "Show all photos".
- Leaving the screen with changes that are not saved puts them back, whatever way the person leaves. A Toast says so, and its Undo goes back to them. No dialog asks.
- A session that ends while changes are not saved keeps them for the login that follows.

## States

| State | Shows |
| --- | --- |
| Nothing moved | "Save changes" is off. With no slider moved, no curve and no point on, "Reset all" and "Hold to see without" are off too, for they would do nothing |
| Moved | "· was 0" after each value that moved, "Not saved yet." |
| Saved | The line says so, "adjusted" stands in the head, and focus goes to the title |
| The clipped tones show | A grey picture in the place of image-roll's version, on the pairs and on the open photo, with the tag "Clipping" (the ClippingControls card). The line above the pairs says so: "Lightroom above, what image-roll clips below: black, white, and grey for the rest." |
| Saving failed | An InlineError in the panel: what failed, that the changes are still here, and "Save changes" stays on |
| No preset at the address | "There is no preset to define here", why, and "Back to presets" |
| Loading, and the check can't load | As on the PresetsScreen |

## Keys

Esc goes back to the PresetsScreen, also from an open photo. With a photo open: S, F, L and H for the photo, +, − and 0 for the zoom, ⇧ and an arrow to move a zoomed photo. An arrow on a slider or a point moves it.

- **C shows the clipped tones** or puts the photos back.

- **⌘Z or Z takes back one change at a time**, and ⇧⌘Z or ⇧Z puts it back, on both tabs. While a Toast shows, ⌘Z does what the Toast offers. A whole drag is one change, and so is a run of the same key. The photos show the change, so nothing is said until no step is left: "Nothing to undo." or "Nothing to redo."
- Leaving ends that. After a save, a step back is a change that is not saved yet.
- The ShortcutBar shows C and ⌘Z, and the photo's keys only while one is open.

## On a phone

The pairs stand in two columns. The panel is fixed to the foot, as wide as the screen, with a `line` border at its top alone. It has the tabs with one part, the buttons in one row and the line. The headings, the hints and the note are for screen readers only, but for the hints of the ClippingControls: they say what the numbers mean. The Clipping tab leaves two photos in sight above it. An open photo is one picture, with no "Side by side": two would be no larger than the pairs. Below 560px of height the panel stands under the photos in place of staying at the foot.

## Never

A change to a score or a verdict. A curve on Lightroom's version. A slider, a curve or a point for one photo alone. A dialog on leaving.

## You provide

The preset: its name, verdict and photos, with their pictures, and its saved sliders, curve and points.

## In the app

`DefineView.vue`, with `PhotoPairs.vue`, `OpenPhoto.vue`, `SlidersPanel.vue`, `PanelTabs.vue`, `ToneCurve.vue`, `ClippingControls.vue`, `HoldButton.vue` and `ToneFilter.vue`. `stores/sliders.ts` holds the look while it moves, and the steps back. `stores/pictureTones.ts` holds where each photo's own tones end. `lib/tone.ts` has the maths (ADR-0039, ADR-0041, ADR-0042).
