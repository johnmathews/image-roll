How far each photo's darkest tones go to black and its lightest to white, and a button that shows what is clipped.

## Use

- On the DefineScreen, under the ToneCurve on the tab "Curve" (mockup `261225-tone-curve`, option 1B). On a phone it has a tab of its own, "Clipping".
- **The heading** is "Clipping" in `title-3`. "Black and white" would read as a photo without colour.
- **Two WeightSliders**, "Black point" and "White point", from 0 to 100 in steps of 1. The value is a whole number, and "Off" at 0. When it differs from the saved value, "· was off" follows it.
- **The hint under each** says what the slider does now, in `caption` and `ink-secondary`: "Each photo’s darkest tones move towards black, and reach it at 100." It gives no share of the way, for each photo comes a different part of it. It stays on a phone.
- **"Show clipping"**, a secondary Button with the C Keycap, as wide as the panel and pressed while it is on: a `tile` fill and an `ink` border (Button, a toggle on its own).

## For one photo

On the EditView, under the ToneCurve on the tab "Curve", and on a phone on a tab of its own (mockup `261226-edit-raw-and-presets`, option 5A).

- The photo's point takes the place of the preset's. It starts there and does not add to it, so one number says what the photo gets.
- The value names the preset's point after its own, and the tick stands there: "20 · from Warm evening", "45 · Warm evening 20", "Off · Warm evening 20" (WeightSlider).
- The photo keeps a point of its own when the preset's changes later. ⌫ gives it the preset's again.
- The hints say "This photo’s" for "Each photo’s": "This photo’s darkest tones move towards black, and reach it at 100."
- "Show clipping" puts the grey picture in the photo's place, with "Showing what is clipped" above it. It counts the crop alone, and it is off again on leaving the view.
- Without a RAW file the points act on the JPG in the same way.

## What a point does

A point starts from each photo's own tones: its darkest 0.1% of pixels, or its lightest. So one setting suits a clear photo and a foggy one. The points act before the sliders and the curve (ADR-0042).

| Value | The hint |
| --- | --- |
| 0 | "Off. Each photo keeps its own darkest tones." |
| 40 | "Each photo’s darkest tones move towards black, and reach it at 100." |
| 40, with the curve's darkest tone at 30 | "Each photo’s darkest tones move towards tone 30, and reach it at 100." |
| 100 | "Each photo’s darkest tones become black." |
| 100, with the curve's darkest tone at 30 | "Each photo’s darkest tones become tone 30." |

## What "Show clipping" shows

- A grey picture takes the place of image-roll's version (mockup `261225-tone-curve`, option 2A). What is clipped is pure black or pure white. All else lies between two middle greys, 100 and 140 of 255, each at least 3:1 from black and from white.
- **Clipped to white** means that any of red, green and blue ends at the lightest tone the look can give, because that colour has no detail left. **Clipped to black** means that all three end at the darkest: a red jacket has no blue, and it is not black.
- It counts what the changes clip and what was clipped before them. The line "Clipped 0.4% to black" under the curve counts the same.
- C works on both tabs of the DefineScreen, so a screen reader hears "Clipping shown" or "Clipping hidden".
- Its PhotoTag reads "Clipping". Lightroom's version stays a photo.
- "Hold to see without" shows the clipped tones without the changes.
- It stays on while the reader goes from photo to photo, and it is off again after leaving the DefineScreen.

## States

| State | Shows |
| --- | --- |
| A photo's picture can't be read | That photo gets no point, and a line says so: "1 photo can’t be read, and gets no black or white point." The PresetsScreen has the same line in its facts |
| The pictures are still being read | The photos as they are without the points |

## Never

A share of pixels as the value: a small step of it moves a foggy photo by 58 tones of 255 and a clear one by 7. Stripes or a colour over the photo. A point on Lightroom's version.

## You provide

The two values, the saved ones or the preset's, the tones that the curve gives its two ends, how many photos can't be read, and whether the clipped tones show.

## In the app

`ClippingControls.vue`, with `WeightSlider.vue`. `lib/tone.ts` has the maths, `lib/clipping.ts` what counts as clipped, and `ToneFilter.vue` draws the grey picture.
