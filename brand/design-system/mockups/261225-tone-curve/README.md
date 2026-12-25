# A tone curve, with black and white points

**Question:** how does a person set a curve with up to 5 points, and the black and white points, with one control for a preset (the DefineScreen) and for one photo (the Edit view)? These stay as they are: both views' layouts ([261225-preset-sliders](../261225-preset-sliders/README.md) B, [261216-edit-view](../261216-edit-view/README.md) 1A), the three sliders' formula ([ADR-0039](../../../../docs/adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md)), and every colour role.

**Status:** John picked 1B and 2A on 2026-12-25. 1B is built for a preset, on the DefineScreen (W16), and so are the black and white points and 2A (W17), with a slider from 0 to 100 in place of a share of the pixels (round 2). The Edit view is not built.

**Link:** https://claude.ai/artifact/6UvaPYBTzXbGc6XCw2NL3b (private, created 2026-12-25; slug `2c63cad1-fdd8-43d2-89e6-0efdd643db1a`).

## Why

John asked for it on 2026-12-25: "the curves adjustment tool is very powerful", and "we also need to be able to dial in the black point (perhaps relatively) and the clipping of whites (also perhaps relatively)". It is the first part of the Edit view, issue #14.

## The words

| On screen | What it sets | Unit |
| --- | --- | --- |
| **Black point, White point** | How much is clipped. "Each photo’s darkest 0.5% becomes black." | A share of the photo's pixels, off to 5% |
| **Darkest tone, Lightest tone** | The level of the curve's two ends | A tone, 0 to 255 |
| **Point 1 of 3** | One tone between them, and its neighbours with it | In and Out, 0 to 255 |

- The unit keeps the first two apart: a share against a tone.
- The sentence under a slider holds both. With the darkest tone at 30 it says "Each photo’s darkest 0.5% becomes tone 30."
- The heading is "Clipping". "Black and white" would read as a photo without colour.
- An end moves up and down only. Moving it sideways would be a second black point.

## What every option shares

- **The graph:** the curve over a histogram. The area is before, the thin line is after. A bar at either edge marks what is clipped, and a line below says how much.
- **The order:** black and white points, the preset's look, the sliders, the preset's points, then the photo's own points.
- **A point** moves between its neighbours, so tones never change places. The curve is a monotone cubic.
- **Pointer and touch:** a press on the curve adds a point there, and the same press drags it. The nearest point within 14px takes the press, 22px on a phone, so a target is 44px wide.
- **Keyboard:** Tab reaches each point. An arrow moves it by 1, ⇧ and an arrow by 10. ⌫ or "Remove point" removes it, "Add point" adds one in the widest gap. C shows the clipping. Z undoes one move.
- **Screen reader:** each point is a slider with a name and a value: "Point 1 of 2, in 72, out 74".
- **Undo:** a removed point, "Reset curve" and "Reset all" act at once, and Z brings back what was there. On the DefineScreen a message offers Undo too.
- **For one photo:** the dashed line is the preset's curve, the solid line is the photo's, and a legend names both. A line gives the preset's tone at the chosen point: "Warm evening alone gives 89 here."
- **The photo's own black or white point replaces the preset's.** The value says so: "2.0% · Warm evening off". The darkest tones can be clipped only once, before the look.
- **"Save sliders" becomes "Save changes"**, and "Reset to 0" becomes "Reset all".

## 1. The curve and the sliders

- **A. One panel, one curve.** (Recommended.) The sliders bend the curve on screen, and points go on the same line. Cost: the longest panel, and a slider moves a point sideways, because the points come after the sliders.
- **B. Two tabs, Sliders and Curve.** The sliders stay as they are. Cost: the curve shows its points alone, so a straight curve can hide sliders that are moved.
- **C. The curve alone, with three regions.** Shadows, Midtones and Highlights are dragged up and down. Cost: contrast takes two drags, a point can't move sideways, and saved sliders must be turned into points.

**Why A:** the graph answers what a slider does, which the hints could only describe. The sliders stay for a quick start, and a point corrects the one tone they miss. B is the choice if the panel's length matters more.

| Measured on the mockup | A | B | C |
| --- | --- | --- | --- |
| DefineScreen, panel, 1280px | 783px | 677px | 629px |
| Window height that shows that panel whole | 900px | 795px | 750px |
| Edit view, panel, 1280px (816px of room in a 900px window) | 798px | 714px | 786px |
| DefineScreen, panel, 390px | 385px | 385px | 405px |
| Presses to go from a slider to the curve, 1280px | 0 | 1 | no sliders |
| The worst change to saved sliders of 15, 30 and −20 | 0 | 0 | 2.8 of 255 |

- The DefineScreen's panel is 474px today. In a lower window it scrolls by itself, and its buttons stay in sight.
- On a phone the panel is 311px today. It shows one part at a time, and 2 photos stay in sight above it (without their names in C). A and B differ there only in what the curve shows.
- The photos keep their sizes: 227px beside the panel, 934px in the Edit view, 364px on a phone.

## 2. Clipped tones on the photo

The rule is that nothing is drawn over a photo (brand design §9.6). Its exceptions are the crop and the CompositionOverlay.

- **2A. A grey picture.** (Recommended.) It takes the photo's place, as the difference map does. Clipped parts are pure black and pure white, and all else lies between two middle greys. The rule holds, no hue is new, and it is the same in both themes. Cost: the photo's colours are away while it shows.
- **2B. Stripes over the photo,** as a camera's zebra, one way for black and the other for white. The photo keeps its colours. Cost: a new exception, and in a small spot a stripe can't say which end it is.

## Contrast, measured on the page

| Pair | Minimum | Dark | Light |
| --- | --- | --- | --- |
| The curve and its points on `panel` | 3 | 15.0 | 16.6 |
| The curve over the histogram | 3 | 8.6 | 9.7 |
| The line "after" over the area "before" | 3 | 4.2 | 4.2 |
| The edge of the area "before" on `panel` | 3 | 3.9 | 4.0 |
| The curve over a chosen region (C) | 3 | 13.8 | 13.5 |
| 2A: white against the lightest grey | 3 | 3.4 | 3.4 |
| 2A: the darkest grey against black | 3 | 3.5 | 3.5 |

One colour is proposed, `--candidate-hist`, for the area: `control-border` at 45% on `panel`.

## What the design system lacks

1. **A curve control** with its histogram, points, number fields and legend. No card has a graph.
2. **A small number field.** The TextField has no such size.
3. **A share on a slider.** The WeightSlider card says no slider shows a % sign. That rule is about weights and needs an exception.
4. **Tabs, or a choice group,** on a phone, and on a desktop with B. The Edit view's mockup proposed one, and it is not in the system.
5. **A panel that scrolls with its buttons fixed** at its foot.
6. **Undo step by step on the DefineScreen.** Today Z works there only while a message shows.
7. **A rule for a message near a panel.** Here it stands clear of the panel. The Toast's own place would cover the buttons.
8. **Words for voice.md:** Black point, White point, Darkest tone, Lightest tone, Clipping, Show clipping.

## What the real preview needs

- **The picture from before the LUT, at 16 bits.** The black and white points act there, and the clipped detail is gone after it. The browser has only the finished 8-bit pictures today. So it needs the render before the LUT, and must apply the LUT itself, for example with WebGL. An SVG filter can do the curve and not the points.
- **The tones of every photo from before the LUT,** as a histogram from the server, to find the level that a share gives.
- **A finer table for the curve.** ADR-0039 has 65 steps with straight lines. Over 1,507 random curves, 65 steps were up to 2.5 tones of 255 off, 129 steps 0.8 and 257 steps 0.25.
- **One formula in the front end and the renderer,** with the same tests, and a place in the catalogue for the points.
- **Speed:** here 15 small pictures follow a move in 16ms and one large in 4ms on John's Mac, on drawn pictures of 240 and 480px. A real LUT costs more.

## Not solved

1. **The first step of the black point is large.** From off to 0.1% the darkest tone moved by 7 to 58 of 255, depending on the drawn picture. Fog or snow would turn contrasty. A limit on how far a photo may move is one answer. Measure it on real renders first.
2. **Does a photo need Shadows and Highlights sliders of its own?** The Edit view here has Exposure, Contrast and the curve. The three sliders belong to the preset.
3. **The Edit view edits a JPG** ([ADR-0024](../../../../docs/adr/0024-the-first-edit-view-edits-jpg-and-heic.md)), and a preset is made for a RAW render. A photo with a preset needs that decided first.
4. **The place of the black and white points beside the photo's own exposure change** ([ADR-0038](../../../../docs/adr/0038-each-photo-gets-its-own-change-before-the-lut.md)). The mockup has no such change.
5. **Two points closer than 24px** have targets that overlap for a pointer. The number fields and the keyboard reach both.
6. **No curve per colour.** One curve acts on all three channels alike, so strong settings also change how strong a colour is.

## The pictures

No photograph is loaded. The scenes, the presets and the settings are made up. A little noise is added, because the drawn scenes have large areas of one colour, where a share of the pixels would mean nothing. That noise makes the clipped areas speckled.

## Decision

1. **1B, two tabs, Sliders and Curve,** picked by John on 2026-12-25: "from the mockup, 1B is better than 1A".
   - The text above recommended A, because B's curve shows its points alone. To answer that in the build: the Curve tab says so when the sliders are moved, so a straight curve is never the whole story.
   - Saved sliders stay as they are.
2. **2A, a grey picture in the photo's place,** picked by John on 2026-12-25.

## Rounds

- **1, 2026-12-25:** A, B and C for a preset and for one photo, and 2A and 2B, live at 1280px and 390px in both themes.
- **2, 2026-12-25:** the black and white points change from a share of the pixels, off to 5%, to a slider from 0 to 100. The page above still draws the share.
  - **Why:** "Not solved" item 1. The first step of a share moved the darkest tone by 7 to 58 of 255, so fog would turn contrasty at once.
  - **What a number means now:** how near each photo's own darkest tones come to black. "Each photo’s darkest tones move towards black, and reach it at 100." The darkest tones are the darkest 0.1% of the photo's pixels.
  - **What it changes above:** the table of words and its first three notes, and "What the real preview needs". The points act on the finished picture, so the browser can draw them, and no render from before the LUT is needed.
  - **What is clipped:** to white when any of red, green and blue is at the lightest tone, because that colour has no detail left. To black when all three are at the darkest: a red jacket has no blue, and it is not black.
  - **What stays:** the place, the words Black point, White point, Clipping and Show clipping, the C key, and 2A as drawn.
  - John agreed on 2026-12-25: "yes, thats ok."

## How this mockup is built

`index.html` is the page, `try.html` one option at the window's size. `tone.js` holds the maths, `curve.js` the control, `proto.js` the DefineScreen and `edit.js` the Edit view. `curve.css` holds what is new. `photos.js`, `pictures.js`, `scores.js`, `proto.css` and `adjust.css` are links. The Presets page is drawn without its facts, and Crop is drawn and does nothing.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261225-tone-curve
```
