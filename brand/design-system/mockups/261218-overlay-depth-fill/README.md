# Depth bands as shaded areas, and role-only object tags

**Question (round 2, decided):** 3. How does the reviewer choose the depth colours on the Settings screen: a row like the theme's with one button, or a two-choice radio group? Settled in round 1: 1 and 2 below.

**Question (round 1, decided):** two changes to the CompositionOverlay after John tried it on a real roll. 1. How should the depth bands be shaded, one hue per band: which hues, how strong, and with or without an edge line? 2. How do object boxes whose tags name only their role read well, with several "Subject" boxes that overlap, a box at the photo's corner and an object the detector missed? These stay as they are: one layer at a time, the row under the photo, the legend, the reason buttons, the shot view and its side panel, and the subject mask's lines.

**Status:** decided 2026-12-19: D36 (B as the default, A as a setting), D37 (2b), D38 (the colours belong to the account) and D39 (3a), #81. Built in W16 and W17.

**Link:** https://claude.ai/artifact/EHuJYrPR4FvQzpcdYU8J9e (private, created 2026-12-18; slug `6ba2ef7d-40e3-41cc-83b8-bba0e2c1a501`).

## Why

John tested the overlay (mockup `261218-composition-overlay`, A, built in W14) on a real roll on 2026-12-18 (#81) and decided:

- **D34 (b):** the dotted band lines were hard to read on a real photo. The bands become shaded areas in three different hues, not one hue in three strengths. The band tags stay ("Foreground 26%", "Middle 36% · subject", "Background 38%"). Unit W16.
- **D33 (a):** the detector (COCO, 80 classes) misnames everyday things: a towel became "Chair", a food processor "Toaster", a tray "Sink". A box's tag names only its role: "Subject", "Supports", "Competes". His words: "lets focus on doing that well". Unit W17.

W17's key change (another unit) is drawn here: S shows the subject mask in place of M, and O, S and D each switch straight to their layer from any other.

## 3. The depth colours in Settings (decided: 3a, kept for the account)

John's D36 makes the depth colours the reviewer's choice. Settings already shows "the theme of this browser first, with 'Switch to light theme', the one thing changed here" (docs/frontend.md §13 item 4, `SettingsView.vue`), kept in localStorage by `composables/theme.ts`. The colours join it under "This browser", kept the same way.

Shared by both options:

- The row is named "Depth colours". The choices are named by what they do: "Three hues" (B, the default) and "Pale to deep: far to near" (A), each shown as its three band chips, background to foreground, in their `ink` rings.
- One line says why A exists: "Pale to deep is easier to tell apart with red-green colour blindness." And, as the theme's: "Kept in this browser only."
- The depth legend on the shot view and the large view gains a line naming the colours in use: "Colours: three hues. Change them in Settings." The shot view has no switch of its own, and the palette no command: the colours are set once, where the theme is switched often.

Options:

- **3a. A row like the theme's, with one button.** (Recommended: it reads as the theme row above it, says the one thing that changes, and needs no new component.) The colours in use as chips and a name, then a secondary Button, "Use pale-to-deep colours" or "Use three hues", then the two lines. Cost: the other set's chips show only once switched.
- **3b. Two choices side by side, a radio group.** Both choices listed with a radio, their chips and their name, the one in use checked; the colour-blindness line under "Pale to deep". Cost: the system has no radio group, so the pick adds one: a 14px ring in `control-border` (3.6:1 light, 4.1:1 dark on `canvas`), an `ink` dot when checked, each choice 28px tall and 44px on a phone, the arrow keys moving between them. The section then holds two kinds of control.

Both are drawn at 1000px and 390px in both themes, live (`settings.js`, `settings.css`, from the SettingsScreen preview), with the overlay under each setting. No new colour: the chips are the band hues of question 1, the rest the screen's own tokens. Measured on the page: a chip's ring and the checked dot, `ink` on `canvas`, 15.3:1 and 15.8:1; the two lines, `ink-secondary` on `canvas`, 6.6:1 and 7.8:1.

### What the setting adds (as proposed: D38 moved it to the account, see Decision)

- **A localStorage key,** `image-roll-depth-colours`, holding `hues` or `ramp`, read and written as `composables/theme.ts` does the theme (a composable beside it, `depthColours.ts`), with `hues` when it is missing, unreadable or storage is off. It is set on `<html>` as `data-depth-colours`, so the overlay's CSS picks the hues with no prop.
- **A Settings row** in `SettingsView.vue` under the theme, its words in `copy.settings`; the SettingsScreen card gains the row (and, with 3b, a RadioGroup component and its line in `checks.json`).
- **The overlay reads it:** CompositionOverlay fills the bands with the set chosen (and draws A's edge line only with `ramp`), its legend gains the line naming the colours, and the card's depth rows describe both sets.

## This overturns a written rule

foundations.md, Lines on the large photo, says the overlay "never tint[s], veil[s] or hatch[es] the photo" and "No hue tells two lines apart". D34 (b) changes both, for the depth layer only. Objects and the subject mask stay `ink` lines over a `canvas` halo, with no hue.

## What every option shares

- **The fill takes each band's own shape,** as the depth map found it. The subject takes its band's hue, also where it rises into the next band. The fill is the same in both themes, because the photo under it is.
- **The hues keep out of every colour that means something:** amber (`accent`, `focus`), pale amber (`notice`), red (`error-ink`) and green (`keep`). Only cool hues remain: cyan, blue, violet, magenta. Each option's nearest hue is 28 or more (CIEDE2000) from any of those tokens.
- **Hue is never alone.** A band's tag is a solid PhotoTag, `canvas` with `ink`, with its words and a 10px chip of the band's hue in a 1px `ink` ring. The ring holds on the tag whatever the hue. The legend lists the bands with the same chips, far to near.
- **Two photos,** drawn in `proto.js` with no photograph loaded: a night street (dark) and a daylight kitchen (bright, John's real case). Each is shown in both themes, at 1000px and 390px, and under simulated deuteranopia and protanopia (Machado 2009, full strength, an SVG colour matrix on the photo).

## Options: 1. The depth fill (decided: B, with A in Settings)

- **A. A distance ramp, with a thin edge line.** (Recommended in round 1. Now the choice in Settings.) Its hues step in lightness as well as hue, so the bands stay apart for the common colour-vision deficiencies, and pale-to-deep reads as far-to-near. Background pale cyan `#86cbe6`, middle blue `#3f7be0`, foreground deep violet `#5a2a9c`. Fill 35%: 65% of the photo shows through. Where two bands meet, a 1px `ink` line on a 3px `canvas` halo at 70%. Cost: the pale cyan is faint on a bright photo and the violet on a dark one; their tags still name them.
- **B. Three equal hues, no edge line.** (Picked as the default.) Background cyan `#2aa6c0`, middle violet `#7a5cf2`, foreground magenta `#c4459a`, all near one lightness. Fill 40%. No line: the change of hue is the edge. Clearest for normal vision, but under deuteranopia cyan and magenta read alike, and only the tags tell background from foreground. Magenta sits nearest the error red (30.7). The hues say nothing about near and far.
- **C. A light wash, with today's edge line.** (Dropped in round 2.) A's hues at 22%: 78% of the photo shows through. The edge is the overlay's line, 2px `ink` on a 5px halo, solid where it was dotted. Cost: on a bright photo the wash is faint, so the bands are told apart mostly by the line again, which John found hard to read.

## Options: 2. The object tags (decided: 2b)

Shared by both: the tag says "Subject", "Supports" or "Competes" and nothing else. Each role gets its own line, so the line alone tells the role in greys: solid for the subject, dotted for what supports it (1 on, 5 off, 3px: the dot the depth layer gives up; supporting boxes were solid), dashed for what competes (7 on, 5 off, as today). Every tag sits above its box (a supporting object's tag sat below), from the box's left edge or ending at its right edge where it would run off. With no room it tries, in turn: inside the box at its top, below it, inside at its bottom. It stays 4px inside the photo and never covers another tag or the formats tag. The legend adds "Only what the detector knows has a box." The kitchen shows the case: three "Subject" boxes overlap, a towel at the bottom-right corner is "Supports", and a big bread board has no box. The page also shows today's placement with the class names removed, for comparison.

- **2a. Overlapping boxes of one role as one outline, one tag.** (Recommended in round 1, dropped in round 2. With the class name gone, three boxes on one subject say nothing one outline cannot, and no line crosses the subject.) Boxes that overlap and share a role are drawn as the outline of their union, with one tag. Boxes of different roles stay apart. The legend says "3 boxes overlap on the subject, drawn as one outline." Cost: the outline no longer shows which part the detector found where.
- **2b. Every box as found, a tag each, kept apart.** (Picked.) Each box keeps its outline and its own tag, placed by the shared rules. Cost: "Subject" three times, and three outlines crossing on the subject.

## The colour

Contrast (WCAG), measured on the page (light theme, dark theme):

| Pair | Minimum | Light | Dark |
| --- | --- | --- | --- |
| A band or role tag's words, the chip's ring, every line on its halo: `ink` on `canvas` | 4.5 | 15.3 | 15.8 |
| A and C: background chip `#86cbe6` on `canvas` | none (ring and words) | 1.5 | 10.8 |
| A and C: middle chip `#3f7be0` | none | 3.5 | 4.7 |
| A and C: foreground chip `#5a2a9c` | none | 8.0 | 2.1 |
| B: background chip `#2aa6c0` | none | 2.5 | 6.7 |
| B: middle chip `#7a5cf2` | none | 3.9 | 4.3 |
| B: foreground chip `#c4459a` | none | 3.9 | 4.3 |

How far apart the fills are (CIEDE2000, the closest pair of bands; dark photo `#0b0e17`, `#1d1b20`, `#2e2824`; bright photo `#eceeeb`, `#dcd9d2`, `#f3f4f2`). About 2 is the smallest difference seen side by side; 5 and up reads at a glance.

| | A (35%) | B (40%) | C (22%) |
| --- | --- | --- | --- |
| Normal vision, dark / bright | 12.3 / 12.4 | 14.0 / 13.5 | 9.6 / 8.4 |
| Deuteranopia | 5.8 / 5.0 | 4.1 / 3.7 | 3.7 / 3.0 |
| Protanopia | 7.3 / 6.1 | 8.1 / 7.4 | 4.6 / 3.5 |
| Tritanopia | 7.9 / 6.2 | 14.4 / 19.0 | 5.1 / 3.8 |
| The faintest fill from the photo | 16.9 / 9.8 | 21.1 / 16.9 | 12.0 / 6.6 |

Under deuteranopia and protanopia, A's weakest pair is middle and foreground (5.0); B's is background and foreground (3.7), which look alike on the page's simulation; C leans on its line. In every option the tags' words name each band, so no band depends on hue.

The proposed values are `--candidate-*` properties in `proto.css`: `--candidate-band-far`, `-middle`, `-near`, `--candidate-band-fill`, `--candidate-band-edge`, `--candidate-band-edge-halo` per option (`.fill-A` to `.fill-C`), and `--candidate-supports-dot`.

## What the pick changes in the design system (before any code)

- **foundations.md, Lines on the large photo:** the depth layer shades each band in its own hue at the picked opacity; "never tint, veil or hatch" and "No hue tells two lines apart" hold for objects and the subject mask only. A new line in Colour: the three band hues mean a depth band and nothing else, on the photo and on its tag's chip.
- **The CompositionOverlay card:** the Depth row of its table (a fill, and A's or C's edge line, or none), the tags (a chip; role-only object tags, above the box, the placement order and no overlap), the Objects row (dotted for supports; with 2a, one outline per cluster), the legend (chips, the cluster count, "Only what the detector knows has a box."), the keys (S for the subject mask), and its Never line ("A tint, a veil or hatching" becomes "outside the depth layer"). Its preview gains the fill. The ShotDetail and LargeView cards name S.
- **tokens.json:** two sets of three roles, one per setting: `band-hues-far`, `-middle`, `-near` (B) and `band-ramp-far`, `-middle`, `-near` (A), one value in both themes, each used only for the depth layer's fill and its chip.
- **checks.json:** no `extra_contrast_pairs` for the chips, as the `ink` ring carries them; the `ink`-on-`canvas` pair is measured already. Without the ring, each chip would need 3:1 on `canvas` in both themes, which A's pale cyan and deep violet miss.
- **The data:** the depth overlay sends the lines between bands; a fill needs each band's area. W16 sends one closed outline per band (or a small band map) from `web/overlay.py`.
- **Also:** a numbered call in `docs/brand-design.md` §10 and this mockup's row in `docs/brand.md` §4.

## Decision

Round 1, John on 2026-12-18 (#81), as relayed by the lead:

- **D36:** "depth fill B (three hues at one lightness, 40%, no edge line) is the default, AND the reviewer can choose between A (the pale-to-deep ramp) and B in Settings." C is dropped.
- **D37:** "2b, every box drawn on its own with its own tag (not merged outlines)." 2a is dropped.

Round 2, John on 2026-12-19 (#81), as relayed by the lead:

- **D39:** 3a, a row like the theme's, with one button. 3b, the radio group, is dropped, and the system gains no RadioGroup.
- **D38:** the choice belongs to the reviewer's account, not the browser. John overrode the page's "this browser": the server keeps it (`GET` and `PUT /api/preferences`), so no localStorage key, no `composables/depthColours.ts` and no `data-depth-colours` on `<html>`; the app reads it once after the login, and the overlay sets the attribute on itself. The row sits under a new heading, "Your account", above "This browser", and "Kept in this browser only." becomes **"Kept for your account, on every browser."** The colour-blindness line follows it in the same caption.

In short: D36, B (three hues, 40%, no line) is the default and A (pale to deep, 35%, the 1px edge line) the setting; D37, 2b; D38, the account; D39, 3a. Recorded in `docs/brand-design.md` §10, calls 94 to 97.

## Rounds

- **Decided, 2026-12-19:** John picked 3a and moved the choice from the browser to the account (D38, D39). Nothing on the page changed: its "Kept in this browser only." is the one sentence the build words otherwise.

- **2, 2026-12-19:** John picked (on 2026-12-18) B with A as a setting (D36) and 2b (D37). C and 2a left the page. New open question 3, the Settings row: 3a (one button, recommended) and 3b (a radio group), at 1000px and 390px in both themes, with the depth legend naming the colours in use. The comparison of today's placement left the page too.
- **1, 2026-12-18:** depth A, B and C on a night street and a kitchen, in both themes, at 1000px and 390px, and under simulated deuteranopia and protanopia; object tags 2a and 2b on the kitchen case, beside today's placement with the class names removed.

## How this mockup is built

`index.html` is the page. Every screen is live: `proto.js` draws the ShotDetail screen in its preview's markup, adapted from `261218-composition-overlay`, with `proto.css` for its rules. Click a screen, then O, S and D switch the layers, and H and L move to the other shot. `settings.js` and `settings.css` draw the Settings screen for question 3, from the SettingsScreen preview; its button or choices switch the colours. `try.html` is one shot view at the window's size, with a switch for the depth colours, the theme, the shot, the width and the colour vision. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261218-overlay-depth-fill
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261218-overlay-depth-fill/dist <out-dir> \
  --playwright <a project's node_modules>/playwright/index.mjs
```
