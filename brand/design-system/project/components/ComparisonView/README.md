One photo in one place, large: image-roll's version, Lightroom's on top of it when asked, a split line between the two, or a map of where they differ.

## Use

- **Where:** the PresetsScreen (mockup `261223-preset-comparison`, option C, "Same place"). The two versions share one box pixel for pixel, because the eye finds a small shift in colour best when the picture changes in place.
- **The box** is 900px wide at most, and 800px tall at most for an upright photo, `radius-xs`, in the photo's own proportions. A PhotoTag at the bottom left names what shows: "image-roll", "Lightroom" or "Difference map".
- **Switch.** It opens on image-roll's version. F, "Show Lightroom" or a press on the photo switches to Lightroom's. A short press stays switched. Held for more than 300 ms, it looks and lets go: the version before it comes back. Leaving the window or a cancelled touch also lets go.
- **Split.** S or "Split" draws a line, 2px in `ink` with a 1px `canvas` halo: Lightroom at its left, image-roll at its right, each with its tag. A WeightSlider's track under the photo moves it, by the arrows too, and so does a drag on the photo that is not zoomed. "Show Lightroom" is off while the split shows both.
- **Difference map.** D or "Difference map" shows image-roll's version as a grey copy at 40%, with what differs drawn over it in two steps: `control-border` for a score over the limit for Typical and up to the one for Worst spots, `ink` for over that. With limits of 3 and 8 the legend reads "3 or less", "3 to 8" and "Over 8". Where the two are within the first limit it stays as it is. The outer 1% of the photo is never judged and has no mark. Under the photo the legend names the three steps, each with its chip (16 by 12px, a 1px `ink` border) and its share of the photo. The split and the map are never on at once.
- **Changes.** For a preset that is adjusted, image-roll's version has the preset's sliders, curve and points, alone and in the split, and its tag reads "image-roll, adjusted". The difference map has none, because the check compared the photo without them, and its tag reads "Difference map, without the changes".
- **Zoom.** "Worst spot" goes to the part of the photo that differs most, at 4×. "Zoom in" and "Zoom out" go by doubling from 1× to 8×, "Fit" back to 1×, with the zoom in `caption` at the end. A drag moves a zoomed photo, and so do ⇧ and an arrow. The zoom stays through a switch, the split and the map, and ends with the photo.
- **The buttons:** "Show Lightroom" is secondary, the others quiet, each with its Keycap. A pressed one has a `tile` fill and a `control-border` border.

## On a phone

Below 640px "Previous photo", "2 of 3" and "Next photo" stand straight under the photo. Whatever comes and goes stands under them: the slider, the legend, "Load the pictures again". So "Next photo" stays under the thumb. A photo with no picture keeps the proportions it has elsewhere for the same reason. Then come the buttons in three columns, 36px tall, each taking presses over 44px. The Keycaps are absent and the slider is 44px tall. A finger that moves up or down on a photo that is not zoomed scrolls the page.

## States

- **No picture to show:** the box has a 1px `line` border and says why in `ink-secondary`: "No export", "Rendering…", "Not compared". A preset without photos looks the same, with "No photos". Every button that needs a picture is off.
- **A picture that didn't load:** the box says "The pictures didn’t load.", with "Load the pictures again" under it.
- **A button that turns off while it has focus** gives it to its neighbour, so a key press never loses its place. A slider that goes away while it has focus gives it to "Split", or to "Difference map" when that took its place.

## Never

A red and green map: the steps are greys, and the legend says the figures. The two versions side by side, shrunk to half, on the PresetsScreen: there the question is a small shift in colour. The DefineScreen has them side by side, because there the question is how the whole photo looks. A fade between the two: a fade hides a small shift.

## You provide

The two pictures at the same size, the two masks of the map and the limits they were made with, the shares, the worst spot, the preset's look, where the photo's own tones end, and the photo's name for its description.

## In the app

`ComparisonView.vue`. The masks are pictures with an alpha channel, used as CSS masks over a fill of the theme's own role, so the map follows the theme. The pictures carry an sRGB profile (docs/presets.md §7.4).
