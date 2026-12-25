# Preset sliders: where they live

**Question:** three sliders set how a preset looks, the same for all of its photos: Shadows, Midtone contrast and Highlights. Where in the app do they stand? These stay as they are: the shell, the photo with its keys and buttons, the PhotoRow, the verdicts, and every colour role.

**Status:** John picked B on 2026-12-25, with a side-by-side view of one photo. Built the same day as DefineScreen and PhotoPairs ([brand design](../../../../docs/brand-design.md) §10, calls 106 to 111).

**Link:** https://claude.ai/artifact/RfDJGT38YWhCFkS3SwTLUe (private, created 2026-12-25; slug `c7b12b79-9777-47df-ba58-e041bfe60bff`).

## Why

John asked for it on 2026-12-25, after looking at a black and white preset whose shadows were a little too dark: "perhaps its worth adding some sliders into the app - on a "define the preset" view - so that i can dial it in?" A local trial page with one photo at a time and the same three sliders came before this mockup.

## What both options share

- **Three WeightSliders,** from −100 to 100, 0 in the middle. Every picture of image-roll's follows while a slider moves. Lightroom's never changes.
- **"Hold to see without":** while the button is held, by a pointer or the space bar, the picture shows the preset without the sliders.
- **"Save sliders"** keeps them with the preset. **"Reset to 0"** sets all three to 0 and saves nothing. The words are the scoring panel's.
- **Leaving without saving** puts the sliders back. A toast says "Left Warm evening’s sliders unsaved." and Undo returns to them. The voice asks for Undo in place of a question. Going to another photo keeps them, going to another preset counts as leaving.
- **The mark** of a preset with saved sliders is the word "adjusted" after its count. Its facts begin with "Soft mono is adjusted" and the three values. The photo's tag reads "image-roll, adjusted".
- **Passes and Fails** compare the preset without the sliders. The panel says so, and so do the facts of an adjusted preset. The sliders are a choice of look, and the check says how well Lightroom's look was copied.
- **"No preset"** has no sliders.

## Options

- **A. A panel beside the photo.** "Adjust preset" opens the sliders on the Presets page, in the place of the facts. Best at judging one photo at a large size, with Split and Zoom. Cost: the other photos are 84px wide, so checking them well means opening each, and the scores are hidden while the panel is open.
- **B. A view of its own, with every photo.** (Recommended.) "Define preset" opens all 15 photos, Lightroom above and image-roll below, with the sliders beside them. A press on a photo opens it large. Best at seeing at once whether one setting suits all photos. Cost: small pictures, little room on a phone, and a new view to build.

**Why B:** the sliders are one setting for every photo. On the trial page, with one photo in sight, John found a setting on one photo and it made another worse. B shows six photos at once, and a press opens one large to judge its shadows. A is closer to the trial page and less to build. It was the first recommendation.

| Measured on the mockup | A | B |
| --- | --- | --- |
| Photos whole in sight with the sliders, 1280 by 900px | 1 at 726px, 10 at 84px | 6 pairs at 227px |
| The same, 390 by 844px | 1 at 364px | 2 pairs at 170px |
| The panel, 1280px | 280 by 484px | 280 by 474px |
| The panel, 390px | 364 by 496px, its last 69px below the fold | 388 by 311px, fixed to the foot, hints for screen readers only |
| The photo moves when the panel opens | 0 | another view |
| Length of the page, 1280px and 390px | 897 and 1382px | 1842 and 2597px |

## What the design system lacks

1. **A slider with its 0 in the middle.** The WeightSlider fills its track from the left end. Here the fill runs from 0 to the thumb, so its length is the size of the change. The default's tick stands at 0. Values have a sign: "+20", "−25".
2. **A mark for an adjusted preset.** Drawn as a word in `caption`, with no new colour or tag.
3. **A button that acts while it is held.** Drawn as a secondary Button with `aria-pressed` while it is held.
4. **The WeightsPanel's look is in no card.** Here it is a `panel` fill with a `line` border and `radius-md`.
5. **A pair of pictures, one above the other** (B).
6. **The toast on the Presets page.** The page has none today, and Z does nothing there.

## To settle when it is built

- The key A for "Adjust preset" is a proposal.
- The toast goes after 8 seconds in the app. In the mockup it stays.
- The curve works on the picture as it is stored, each colour channel by itself, so strong settings also change how strong a colour is.

## The pictures

No photograph is loaded. The scenes, the presets' names, the scores and the slider values are made up. See [261225-preset-verdict](../261225-preset-verdict/README.md).

## Decision

**B, a view of its own, with every photo,** picked by John on 2026-12-25: "B - but can i expand one photo to see a side by side comparison between "lightroom" and "our preset" for one particular image if i want?"

An open photo therefore shows both pictures at once:

- Lightroom at the left, image-roll at the right, 499px wide each at 1280px. The sliders stand in a row under them, so the pictures have the full width.
- Zoom works on both, at the same place.
- "Side by side" (S) switches to one large picture, which F or a press switches between the two.
- Below 640px an open photo is one picture. Two would be 180px wide, no larger than in the view of all photos.

## Rounds

- **1, 2026-12-25:** A and B, live at 1280px and 390px in both themes. A: sliders moved, a preset with saved sliders, left without saving. B: sliders moved, one photo large, left without saving.
- **2, 2026-12-25:** B alone, with an open photo side by side. A is off the page, and `proto.js` still draws it (`opt: 'A'`).

## How this mockup is built

`index.html` is the page, `try.html` one option at the window's size. `proto.js` draws the screens and holds the tone curve. `adjust.css` holds what is new. `proto.css`, `scores.js`, `photos.js` and `pictures.js` are links.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261225-preset-sliders
```
