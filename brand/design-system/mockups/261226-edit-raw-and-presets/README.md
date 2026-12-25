# The Edit view: the RAW, presets and perspective

**Question:** how does the Edit view handle the RAW, a preset, straightening and perspective, and the tones of one photo? These stay as they are: the side panel, crop mode and the original in place ([261216-edit-view](../261216-edit-view/README.md) 1A, 2A and 3A), the tabs and the grey clipping picture ([261225-tone-curve](../261225-tone-curve/README.md) 1B and 2A), and every colour role.

**Status:** John picked A for all six on 2026-12-26. Not built yet.

**Link:** https://claude.ai/artifact/Hap9wiPeXsZM3E7AA5sGFq (private, created 2026-12-25; slug `864ad2a1-6708-4565-8c7c-2f262e52a368`).

## Why

John decided on 2026-12-25 which file an edit reads: "the RAW when a preset is used or the file has adjustments like exposure or contrast. crops and perspective are fine for jpegs." ([ADR-0043](../../../../docs/adr/0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md)). A render of the RAW takes about 30 seconds, and its look differs from the camera's. So the view has to show a wait, a change of look and a reason when a preset can't be used. It is part of issue #14.

## The words

| On screen | What it means |
| --- | --- |
| **File** | The file on screen: `DSCF4116.JPG`, or `DSCF4116.RAF` once a tone or a preset is changed |
| **Preparing the RAW file** | The server renders it. "Render" stays off the screen |
| **No preset** | The first choice in the list |
| **Straighten** | Turns the photo, −15° to +15° in steps of 0.1° |
| **Vertical, Horizontal** | Corrects lines that lean together, −100 to +100 |
| **Light** | The tab with the sliders for tones |

## What every option shares

- **One crop for a shot.** John, 2026-12-25: "any edit to one part of the pair must be relevant to the other therefore they should be mirrored - if i crop the jpeg then crop the raw, and vice versa."
  - The JPG and the RAW share one crop, straightening and perspective. No control asks which file a crop is for.
  - When the RAW comes, the crop stays on the same part of the scene and only the look changes.
- **Back to the JPG.** When every tone is at 0 and no preset is chosen, the JPG returns with the same crop. A message says so.
- **Crop never waits.** It works on the JPG during a render, after a failed one and during an analysis.
- **The message at the change of look** says "DSCF4116 now uses its RAW file, without the camera’s look." and offers Undo.
- **A failed render** says that the original is safe, gives the reason, and offers "Retry RAW file".
- **An analysis under way** says how far it is, and that the RAW file comes next by itself.
- **A photo with no RAW** gets tones and crop on its JPG or HEIC, and no preset.
- **The originals stay whole** in every case.

### When the camera cropped the JPG

A JPG in 16:9 or 1:1 holds less of the scene than its RAW. The recommendation:

1. On the RAW, the crop starts at the JPG's edge. "Original" means that edge.
2. Crop mode shows the rest of the scene shaded, and the crop can grow into it.
3. If the edit goes back to the JPG, the crop shrinks to the JPG's edge.
4. The larger crop is remembered, and it returns with the RAW.

The page has one line about this and no drawing.

## 1. The first change of a tone

- **1A. Edit asks for the RAW as it opens.** (Recommended.) The photo is the JPG, and it can be cropped at once. Presets and tones wait until the RAW is ready. The look changes only at the first change of a tone. Cost: about 30 seconds of the server's work and 205 MB for every photo opened, also for one that is only cropped.
- **1B. The first change asks for it.** Every control works, and the first press starts the wait. Cost: the wait comes in the middle of the work, and the change and the new look arrive together.
- **1C. The JPG stands in.** Tones act on the JPG until the RAW comes. Cost: the change is judged on the wrong picture, and the photo jumps. Presets wait all the same.

**Why A:** the wait starts at the earliest moment, and often passes while the photo is looked at or cropped. A person sees what their own change did. B is the choice if most edits are crops.

**It could join A later:** the server prepares the RAW of every photo marked keep, before Edit opens. Then most photos have no wait. 100 photos take about 50 minutes of its work and 20 GB.

## 2. Choosing a preset

- **2A. Small pictures of this photo.** (Recommended.) A Preset tab shows the photo under every preset, two in a row. The large photo follows the choice. Cost: a third tab, it scrolls at fifteen, and there are no pictures until the RAW is ready.
- **2B. Names.** One line for each preset. Fifteen fit in a window of 800px without scrolling. Cost: the names have to be known, or tried one by one.
- **2C. Large pictures in the photo's place.** "Change preset" opens them, three in a row. Cost: one step more, and the photo is away while choosing.

**Why A:** a name says little about a photo, and a picture of this photo says it at once.

**Switched off:** the place for the presets stays, with the reason in it.

| The photo | The line "Preset" (2A, 2B) | The reason |
| --- | --- | --- |
| It has no RAW | Off: no RAW file | "Presets need a RAW file" |
| Its RAW is from a camera that no preset was fitted to | Off: another camera | "No preset fits this camera" |

## 3. Straighten and perspective

- **3A. Three sliders** in crop mode, under the ratios. (Recommended.) They have small steps and work by keyboard and on a phone. Cost: the eye judges, with a grid of 6 by 6 over the photo.
- **3B. Lines on the photo.** One line along a wall or the horizon straightens it, and two correct the perspective. Cost: it needs a pointer and a straight thing in the photo, and a finger covers the line on a phone.

**Why A:** it works for every photo and every input. B is faster for buildings and could join A later.

**Empty corners, in both:** there are none. The crop stays inside the turned photo and gets smaller when it has to. It gets its old size back when the photo is turned back. "Size" shows what is left: in 3:2, 1° costs 5% of the photo and 3° costs 14%.

## 4. Which sliders one photo gets

- **4A. Exposure, Contrast, Shadows and Highlights.** (Recommended.) Shadows and Highlights have the same effect as a preset's, and add to them. Cost: two more rows, and a second way to do what a point on the curve does.
- **4B. Exposure and Contrast.** Cost: lighter shadows take a point on the curve, which is a tab further and at least one drag.

**Why A:** lighter shadows are a common correction, and the panel has the room.

## 5. A photo's own black and white points

- **5A. The photo's point replaces the preset's.** (Recommended.) The slider starts at the preset's 20. At 45 it reads "45 · Warm evening 20", and ⌫ goes back to 20. Cost: the photo keeps its 45 when the preset changes later.
- **5B. The photo's point adds to the preset's.** +25 on 20 reads "+25 · 45 with Warm evening". Cost: two numbers to add up, and a sum that stops at 0 and 100.

**Why A:** one number says what the photo gets.

## 6. The RAW with no preset

The brief did not ask this. ADR-0043 §4 item 1 leaves it to a pick from a mockup, so the page asks it.

- **6A. Lightroom's default look.** (Recommended.) The LUT fitted to the exports with no preset. Cost: it is fitted to the X100VI only, so a RAW from another camera gets 6B.
- **6B. The plain render.** Cost: darker and flatter, so nearly every photo needs work first.
- **6C. A look fitted to the camera's JPG.** The first change would hardly change the look. Cost: not made and not tried, and it needs a fit for each film simulation.

**Why A:** it is the look known from Lightroom, and the LUT for it is made. C would be the calmest in use, and is worth a trial later.

## The keys

| Key | In the view | In crop mode |
| --- | --- | --- |
| ← → | Move the chosen slider, with ⇧ five times as far | Move the crop, or the slider in focus |
| ↑ ↓ | Next or previous slider or preset | Move the crop |
| P, T | Preset tab, next tab | |
| S, V, H | | Straighten, Vertical, Horizontal |
| A, O | | Next ratio, swap portrait and landscape |
| ⌫ | The chosen slider back to 0, or to the preset's point | Reset crop |
| C, R, `\` | Show clipping, crop, original | |
| Z, ⇧R | Undo, reset edits | |
| ⏎, Esc | Save, cancel | Apply, back |

## Measured on the mockup

| Window | Photo | Panel |
| --- | --- | --- |
| 1280 × 800 | 936 × 624px | Preset with five and Light fit whole |
| 1000 × 720 | 656 × 437px | The Curve tab is 589px tall in 407px of room, so Clipping scrolls |
| 390 × 844 | 366 × 244px | One tab at a time. The presets scroll sideways |

The photo keeps its width in every tab. On a phone it moves up or down as the panel's height changes.

| Contrast | Minimum | Dark | Light |
| --- | --- | --- | --- |
| "Preparing the RAW file" on `notice` | 4.5 | 7.8 | 12.5 |
| "The RAW file couldn’t be prepared." | 4.5 | 9.6 | 6.8 |
| The chosen preset's name | 4.5 | 13.8 | 13.5 |
| The chosen preset's border | 3 | 15.0 | 16.6 |
| 2B: the chosen name's marker | 3 | 8.1 | 4.9 |
| The crop's edge and 3B's lines on their halo | 3 | 15.8 | 15.3 |
| Hints under a slider | 4.5 | 7.4 | 7.2 |

## What the design system lacks

1. **A wait inside a panel.** `notice` and its text exist for the card's progress only.
2. **A choice with pictures:** a radio group with a small photo, its name and an empty state.
3. **The crop overlay:** its edge, handles, grid and shade, and the group of ratios. Brand design §9.6 allows the crop over a photo. 3B's lines would be a new exception.
4. **A slider with decimals and a degree sign,** and one that starts at the preset's value.
5. **Tabs.** The two earlier mockups lack them too.
6. **Words for voice.md:** RAW file, Preparing the RAW file, No preset, Light, Straighten, Vertical, Horizontal, Retry RAW file.
7. **Keycaps** for `\`, T, P, S, V, H and O.

No colour is new. Two roles are reused: `histogram` under the curve, and `canvas` at 72% as the shade outside the crop.

## Not solved

1. **Something other than a person starts a render.** That needs its own decision (ADR-0043 §4 item 3). 1A starts the most of them.
2. **A card that goes in during a render** has its analysis refused today ([render.md](../../../../docs/render.md) §6). With 1A that happens more often, so the two need a queue. "The RAW file comes next, by itself" depends on that queue too.
3. **A series takes long.** One render runs at a time, so 20 photos opened in a row take about 10 minutes. What leaving Edit does to a waiting render is open.
4. **The RAW's look can't be kept with every tone at 0.** The JPG returns then. A person who prefers 6A's look has to move something.
5. **The two files may not lie exactly on one another,** because of lens correction. ADR-0043 §4 item 2 leaves that to be measured. Until then "the crop does not move" is drawn and not proven.
6. **The small pictures need every preset's LUT** in the browser, or a picture of each from the server.
7. **A preset that changes after a photo is saved with it.** Whether the photo follows is open.
8. **No turn by 90°.** The crop swaps between portrait and landscape, and the photo does not turn.
9. **The edge of a turned photo** falls between pixels. The renderer has to round the crop inwards.

## The pictures

No photograph is loaded. The scenes, the presets, their names and their settings are made up. The looks in question 6 are drawn to show the direction of the difference, and are not measured from a render. The street is drawn turned and leaning, so that 3A and 3B have something to correct.

## Decision

John, 2026-12-26: "A for all."

1. **1A:** Edit asks for the RAW as it opens.
2. **2A:** small pictures of this photo under every preset, in a tab.
3. **3A:** Straighten, Vertical and Horizontal as sliders in crop mode.
4. **4A:** Exposure, Contrast, Shadows and Highlights for one photo.
5. **5A:** a photo's black or white point replaces the preset's.
6. **6A:** a RAW without a preset starts from Lightroom's default look, and from the plain render where no LUT fits its camera.
7. **The server also prepares the RAW of kept photos ahead of time.** John said yes to it as a second step, once the Edit view works.

## Rounds

- **1, 2026-12-26:** six questions, live at 1280px, 1000px and 390px, in both themes.

## How this mockup is built

`index.html` is the page, and `try.html` is the view at the window's size with a switch for every option, where the RAW takes 8 seconds. `photo.js` holds the photos, the presets and the maths of the shape, `edit.js` the Edit view, and `edit.css` what is new. `photos.js`, `pictures.js`, `tone.js`, `curve.js`, `curve.css`, `proto.css` and `adjust.css` are links to earlier mockups. The room for a RAW that holds more than its JPG is not drawn.

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261226-edit-raw-and-presets
```
