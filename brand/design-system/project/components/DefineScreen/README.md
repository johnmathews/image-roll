How a preset looks, set with three sliders for all of its photos at once.

## Use

- Opened by "Define preset" on the PresetsScreen, or by A there. Its address is `/presets/<id>/define`, and it holds the preset's id, never its name. The side column stays, with the Presets row marked (mockup `261225-preset-sliders`, option B).
- **The head**, as a SheetHeader: "Presets" in `caption`, then "Define Warm evening" in `title-1` with its VerdictTag and its count, and "· adjusted" once sliders are saved. At the right "Back to presets", a quiet Button with the Esc Keycap.
- **The photos:** a line that says which picture is which, then PhotoPairs.
- **The panel**, at the right, 280px wide, `space-6` from the photos. `panel` fill, 1px `line` border, `radius-md`, `space-4` of padding. It stays in sight while the photos scroll. From the top:
  - "Sliders" in `title-3`, then in `caption`: "For all of its 15 photos, and every photo that gets it later."
  - Three WeightSliders with 0 in the middle: Shadows, Midtone contrast, Highlights.
  - "Hold to see without", a Button that acts while held, as wide as the panel. Every picture shows the preset without the sliders until it is let go.
  - "Reset to 0", secondary, sets all three to 0 and saves nothing. "Save sliders", primary, keeps them with the preset.
  - One line in `caption-strong`, a live region: "No change yet.", "Not saved yet.", "Saving…", "Saved for every photo with Warm evening." or "Saved."
  - In `caption` and `ink-secondary`: "The check compares Warm evening without the sliders. They don’t change its scores, Passes or Fails."

## One photo open

- A press on a pair opens the photo. A row above it has "Show all photos", the file's name and its VerdictTag in the middle, and "Previous photo", "4 of 15" and "Next photo" at the right.
- **Side by side:** two pictures of one size, `space-2` apart: Lightroom's at the left, image-roll's at the right. Each has its PhotoTag: "Lightroom", and "image-roll, adjusted" while a slider is off 0.
- **The buttons** under them: "Side by side" (S), secondary and pressed as it opens. "Show Lightroom" (F), secondary, off while both show. "Zoom in", "Zoom out" and "Fit", quiet. Zoom works on both pictures, at the same place, and so does a drag.
- With "Side by side" off there is one picture, 900px wide at most. F, its button or a press on the picture switches it to Lightroom's, by the ComparisonView's rule: a short press switches, a long one looks and lets go.
- **The panel** stands under the photo at full width, its three sliders beside each other. The pictures keep the room.

## Leaving

- Going to another photo keeps the sliders as they stand. So does "Show all photos".
- Leaving the screen with sliders that are not saved puts them back, whatever way the person leaves. A Toast says so, and its Undo goes back to them. No dialog asks.
- A session that ends while the sliders are not saved keeps them for the login that follows.

## States

| State | Shows |
| --- | --- |
| Nothing moved | "Save sliders" is off. At 0 "Reset to 0" and "Hold to see without" are off too, for they would do nothing |
| Moved | "· was 0" after each value that moved, "Not saved yet." |
| Saved | The line says so, "adjusted" stands in the head, and focus goes to the title |
| Saving failed | An InlineError in the panel: what failed, that the sliders are still here, and "Save sliders" stays on |
| No preset at the address | "There is no preset to define here", why, and "Back to presets" |
| Loading, and the check can't load | As on the PresetsScreen |

## Keys

Esc goes back to the PresetsScreen, also from an open photo. With a photo open: S, F, L and H for the photo, +, − and 0 for the zoom, ⇧ and an arrow to move a zoomed photo. An arrow on a slider moves the slider. The ShortcutBar shows the photo's keys only while one is open.

## On a phone

The pairs stand in two columns. The panel is fixed to the foot, as wide as the screen, with a `line` border at its top alone. It has the sliders, the buttons and the line. The heading, the hints and the note are for screen readers only. An open photo is one picture, with no "Side by side": two would be no larger than the pairs. Below 560px of height the panel stands under the photos in place of staying at the foot.

## Never

A slider that changes a score or a verdict. A curve on Lightroom's version. A slider for one photo alone. A dialog on leaving.

## You provide

The preset: its name, verdict and photos, with their pictures, and its saved sliders.

## In the app

`DefineView.vue`, with `PhotoPairs.vue`, `OpenPhoto.vue`, `SlidersPanel.vue`, `HoldButton.vue` and `ToneFilter.vue`. `stores/sliders.ts` holds the sliders while they move. `lib/tone.ts` has the curve (ADR-0039).
