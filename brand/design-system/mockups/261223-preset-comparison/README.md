# Preset check: Lightroom beside image-roll

**Question:** what is the page of the README's [Validation set](../../../../README.md#validation-set) built round: the presets, two pictures side by side, or one photo switched in place? It answers two things for John: is this preset good enough to use, and where does it go wrong? These stay as they are: the shell, every colour role, the 15px type ceiling, and what gets exported from Lightroom ([docs/presets.md](../../../../docs/presets.md) §2).

**Status:** open (2026-12-23). A is recommended.

**Link:** https://claude.ai/artifact/CpLtYsyb9nY9PgCGLaRbbu (private, created 2026-12-23; slug `5fb0bd46-0ede-46c2-88ea-a808ebb360a0`).

## Why

Phase 3 (issue #94) ends in a comparison. John exports about 15 RAW photos with no preset and 2 or 3 photos with each of 3 to 5 presets. image-roll renders the same photos, and this page shows how close it came.

## What every option shares

- **Two figures per photo, in plain words.** "Typical" is the median CIEDE2000: half of the photo differs by no more than it. "Worst spots" is the 95th percentile. Beside a figure stands what it means: under 1 no difference to the eye, 1 to 2 just visible, 2 to 5 visible at a glance, over 5 another colour.
- **The proposed pass mark:** a photo passes at Typical 2 or less and Worst spots 5 or less, both on the one decimal shown. A preset passes when every photo of it passes.
- **Where it goes wrong:** the typical score of each kind of colour, the furthest off first, with a direction ("image-roll is redder"), and a map of the photo in three steps.
- **Why it goes wrong:** the same photo's score with no preset. A photo that passes there and fails with a preset points at the preset. One that fails there points at the RAW rendering.
- **What the scores leave out** is on every page. The exports have Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction at 0 (docs/presets.md §2, part B), so a pass says nothing about them.
- **The states:** nothing exported, a render still running, a preset that passes, one that fails, a photo with no matching export. A preset with a photo missing or still rendering has no verdict, unless a photo already failed.

## Options

- **A. Presets first.** (Recommended.) Each preset is a row: its verdict, why, and its photos, each half Lightroom and half image-roll. A photo opens large in C's view and Esc comes back. Answers best: is this preset good enough to use? Cost: the most to build, a list and a photo view, and the pictures in the list are too small to judge by eye.
- **B. Side by side, linked zoom.** One photo at a time, Lightroom at the left, image-roll at the right. Zoom and drag move both. Answers best: what does each version look like? Cost: each picture has half the width. On a phone they stack, and a small shift in colour is easy to miss when the eye travels.
- **C. Same place.** One photo, large. F switches it to Lightroom's version, holding F or the photo looks and lets go, S draws a split line. Answers best: can I see the difference, and where? Cost: the two are never whole on screen together, and a verdict is one word in a row of presets.

**Why A:** the choice John makes is per preset, and A alone shows all the verdicts with their reasons on one page. The eye finds a small difference best when the picture changes in place, so the large view is C's, not B's.

## Keys

| Key | Does |
| --- | --- |
| L H, or → ← | The next and the previous photo |
| J K, or ↓ ↑ | The next and the previous preset |
| ⏎, Esc | A: open the photo, back to the presets |
| F | A and C: switch between the two versions. Held, it switches until it is let go |
| S | A and C: the split line, then its slider with the arrows |
| D | The difference map |
| W | Zoom to the worst spot |
| + − 0 | Zoom in, zoom out, fit |
| ⇧ and an arrow | Move the picture when it is zoomed |

S, D and 0 do other things on the shot view (Subject mask, Depth, Clear stars). J and K move by preset here and do nothing there.

## What the design system lacks

Nothing here is added to the system. Each is proposed, and joins it after the pick:

1. **A verdict tag.** Drawn as a PhotoTag: Passes in `ink` with `on-ink`, Fails in `canvas` with a `control-border` border. Not green, because `keep` means a kept shot. Not red, because `error-ink` means that something broke.
2. **A score meter.** A figure on a track with a tick at its limit. ProgressBar lives on `notice` only, and WeightSlider is a control.
3. **A comparison view** (the pair, the switch, the split) and **a difference map** in three steps: a grey copy, `control-border`, `ink`. No new colour.
4. **A place in the shell for a page that is no roll.** Drawn as a "Presets" row above Profile. Below 1000px it would sit at the foot of the Rolls screen, as the account's rows do.
5. **A button in the EmptyState.** The system says it has none. "Check for new exports" sits in the header instead.

## To confirm with the pick

1. The pass mark, and that one failing photo fails the preset.
2. Where "Presets" sits in the shell.
3. Whether the page names the settings this preset uses that a LUT can't hold. It needs the preset's own `.xmp` file beside the exports. As drawn, the list is the same for every preset.
4. How the exports reach the server. The empty state says only "on the server".

## The pictures

No photograph is loaded. Six scenes are the drawn stand-ins of `../shared/photos.js`, and nine are drawn in `pictures.js`. The code changes each one twice, as Lightroom and as image-roll, and measures the CIEDE2000 scores between the two. The formula matches six of the published test pairs of Sharma, Wu and Dalal (2005) to four decimals. The presets' names and results are made up: no chart has been through Lightroom yet.

## Decision

Open.

## Rounds

- **1, 2026-12-23:** A, B and C, live at 1280px and 390px in both themes, with the five states.

## How this mockup is built

`index.html` is the page, `try.html` one option at the window's size. `proto.js` and `proto.css` draw the screens, `pictures.js` the photos and the scores.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261223-preset-comparison
```
