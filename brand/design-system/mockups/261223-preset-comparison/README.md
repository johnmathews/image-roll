# Preset check: Lightroom beside image-roll

**Question:** what is the page of the README's [Validation set](../../../../README.md#validation-set) built round: the presets, two pictures side by side, or one photo switched in place? It answers two things for John: is this preset good enough to use, and where does it go wrong? These stay as they are: the shell, every colour role, the 15px type ceiling, and what gets exported from Lightroom ([docs/presets.md](../../../../docs/presets.md) §2).

**Status:** picked 2026-12-23: C, "Same place". The recommendation had been A.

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

- **A. Presets first.** (Recommended before the pick.) Each preset is a row: its verdict, why, and its photos, each half Lightroom and half image-roll. A photo opens large in C's view and Esc comes back. Answers best: is this preset good enough to use? Cost: the most to build, a list and a photo view, and the pictures in the list are too small to judge by eye.
- **B. Side by side, linked zoom.** One photo at a time, Lightroom at the left, image-roll at the right. Zoom and drag move both. Answers best: what does each version look like? Cost: each picture has half the width. On a phone they stack, and a small shift in colour is easy to miss when the eye travels.
- **C. Same place.** One photo, large. F switches it to Lightroom's version, holding F or the photo looks and lets go, S draws a split line. Answers best: can I see the difference, and where? Cost: the two are never whole on screen together, and a verdict is one word in a row of presets.

**Why A was recommended:** the choice John makes is per preset, and A alone shows all the verdicts with their reasons on one page. The eye finds a small difference best when the picture changes in place, so the large view is C's, not B's.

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

Written before the pick. Items 1 to 4 have joined the system since, as VerdictTag, ScoreMeter, ComparisonView and the AppShell's Presets row, with the screen itself as PresetsScreen:

1. **A verdict tag.** Drawn as a PhotoTag: Passes in `ink` with `on-ink`, Fails in `canvas` with a `control-border` border. Not green, because `keep` means a kept shot. Not red, because `error-ink` means that something broke.
2. **A score meter.** A figure on a track with a tick at its limit. ProgressBar lives on `notice` only, and WeightSlider is a control.
3. **A comparison view** (the pair, the switch, the split) and **a difference map** in three steps: a grey copy, `control-border`, `ink`. No new colour.
4. **A place in the shell for a page that is no roll.** Drawn as a "Presets" row above Profile. Below 1000px it would sit at the foot of the Rolls screen, as the account's rows do.
5. **A button in the EmptyState.** The system says it has none. "Check for new exports" sits in the header instead.

## To confirm with the pick

Answered under Decision.

1. The pass mark, and that one failing photo fails the preset.
2. Where "Presets" sits in the shell.
3. Whether the page names the settings this preset uses that a LUT can't hold. It needs the preset's own `.xmp` file beside the exports. As drawn, the list is the same for every preset.
4. How the exports reach the server. The empty state says only "on the server".

## The pictures

No photograph is loaded. Six scenes are the drawn stand-ins of `../shared/photos.js`, and nine are drawn in `pictures.js`. The code changes each one twice, as Lightroom and as image-roll, and measures the CIEDE2000 scores between the two. The formula matches six of the published test pairs of Sharma, Wu and Dalal (2005) to four decimals. The presets' names and results are made up: no chart has been through Lightroom yet.

## Decision

**C, "Same place"** (John, 2026-12-23). The recommendation had been A, "Presets first". John picked C against it: one photo, large, and the presets as a row with a verdict word each. A's list and B's side by side are not built.

- **The pass mark stands:** a photo passes at Typical 2 or less and Worst spots 5 or less, on the one decimal shown. One failing photo fails the preset.
- **"Presets" sits where it was drawn:** a row above Profile, and at the foot of the Rolls screen below 1000px.
- **The list of settings a LUT can't hold** is the same for every preset, as drawn. No `.xmp` file is read.
- **The exports** are copied to a folder of the photos dataset, and one command on the server does the work ([docs/presets.md](../../../../docs/presets.md) §7). The page reads its results and starts nothing.

Built with four differences:

- The button reads "Check for new results", not "Check for new exports": the app never looks at the exports. The empty state says to run the preset check on the server.
- "No preset" lists the photos the match was not fitted to, and any that could not be used, so its count is not of all 15. A photo the match was fitted to says little about how well it does.
- A photo with no export shows no picture of image-roll's: a picture is made when a photo is judged.
- A check that stopped has a state of its own, "Not finished", and a photo that could not be judged another, "Not judged", each with its reason.

**Where the page differs from the mockup**, by the lead on 2026-12-24 after the review:

- **On a phone, the split's slider and the map's legend stand under "Previous photo" and "Next photo".** The mockup draws them between the photo and those buttons, so "Next photo" went down when the map came on. The user had the same jump taken out for "Next shot" (mockup `261223-overlay-row-phone`, option A). "Next photo" now stays where it is with the map, with the split, and on a photo that was not judged.
- **The head says when the check was done:** "Checked on 2026-12-24 at 14:02". The mockup has no time.

## Rounds

- **1, 2026-12-23:** A, B and C, live at 1280px and 390px in both themes, with the five states. John picked C.

## How this mockup is built

`index.html` is the page, `try.html` one option at the window's size. `proto.js` and `proto.css` draw the screens, `pictures.js` the photos and the scores.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261223-preset-comparison
```
