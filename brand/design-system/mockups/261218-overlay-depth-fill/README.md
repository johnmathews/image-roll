# Depth bands as shaded areas, and role-only object tags

**Question:** two changes to the CompositionOverlay after John tried it on a real roll. 1. How should the depth bands be shaded, one hue per band: which hues, how strong, and with or without an edge line? 2. How do object boxes whose tags name only their role read well, with several "Subject" boxes that overlap, a box at the photo's corner and an object the detector missed? These stay as they are: one layer at a time, the row under the photo, the legend, the reason buttons, the shot view and its side panel, and the subject mask's lines.

**Status:** open

**Link:** https://claude.ai/artifact/EHuJYrPR4FvQzpcdYU8J9e (private, created 2026-12-18; slug `6ba2ef7d-40e3-41cc-83b8-bba0e2c1a501`).

## Why

John tested the overlay (mockup `261218-composition-overlay`, A, built in W14) on a real roll on 2026-12-18 (#81) and decided:

- **D34 (b):** the dotted band lines were hard to read on a real photo. The bands become shaded areas in three different hues, not one hue in three strengths. The band tags stay ("Foreground 26%", "Middle 36% · subject", "Background 38%"). Unit W16.
- **D33 (a):** the detector (COCO, 80 classes) misnames everyday things: a towel became "Chair", a food processor "Toaster", a tray "Sink". A box's tag names only its role: "Subject", "Supports", "Competes". His words: "lets focus on doing that well". Unit W17.

W17's key change (another unit) is drawn here: S shows the subject mask in place of M, and O, S and D each switch straight to their layer from any other.

## This overturns a written rule

foundations.md, Lines on the large photo, says the overlay "never tint[s], veil[s] or hatch[es] the photo" and "No hue tells two lines apart". D34 (b) changes both, for the depth layer only. Objects and the subject mask stay `ink` lines over a `canvas` halo, with no hue.

## What every option shares

- **The fill takes each band's own shape,** as the depth map found it. The subject takes its band's hue, also where it rises into the next band. The fill is the same in both themes, because the photo under it is.
- **The hues keep out of every colour that means something:** amber (`accent`, `focus`), pale amber (`notice`), red (`error-ink`) and green (`keep`). Only cool hues remain: cyan, blue, violet, magenta. Each option's nearest hue is 28 or more (CIEDE2000) from any of those tokens.
- **Hue is never alone.** A band's tag is a solid PhotoTag, `canvas` with `ink`, with its words and a 10px chip of the band's hue in a 1px `ink` ring. The ring holds on the tag whatever the hue. The legend lists the bands with the same chips, far to near.
- **Two photos,** drawn in `proto.js` with no photograph loaded: a night street (dark) and a daylight kitchen (bright, John's real case). Each is shown in both themes, at 1000px and 390px, and under simulated deuteranopia and protanopia (Machado 2009, full strength, an SVG colour matrix on the photo).

## Options: 1. The depth fill

- **A. A distance ramp, with a thin edge line.** (Recommended: its hues step in lightness as well as hue, so the bands stay apart for the common colour-vision deficiencies, and pale-to-deep reads as far-to-near.) Background pale cyan `#86cbe6`, middle blue `#3f7be0`, foreground deep violet `#5a2a9c`. Fill 35%: 65% of the photo shows through. Where two bands meet, a 1px `ink` line on a 3px `canvas` halo at 70%. Cost: the pale cyan is faint on a bright photo and the violet on a dark one; their tags still name them.
- **B. Three equal hues, no edge line.** Background cyan `#2aa6c0`, middle violet `#7a5cf2`, foreground magenta `#c4459a`, all near one lightness. Fill 40%. No line: the change of hue is the edge. Clearest for normal vision, but under deuteranopia cyan and magenta read alike, and only the tags tell background from foreground. Magenta sits nearest the error red (30.7). The hues say nothing about near and far.
- **C. A light wash, with today's edge line.** A's hues at 22%: 78% of the photo shows through. The edge is the overlay's line, 2px `ink` on a 5px halo, solid where it was dotted. Cost: on a bright photo the wash is faint, so the bands are told apart mostly by the line again, which John found hard to read.

## Options: 2. The object tags

Shared by both: the tag says "Subject", "Supports" or "Competes" and nothing else. Each role gets its own line, so the line alone tells the role in greys: solid for the subject, dotted for what supports it (1 on, 5 off, 3px: the dot the depth layer gives up; supporting boxes were solid), dashed for what competes (7 on, 5 off, as today). Every tag sits above its box (a supporting object's tag sat below), from the box's left edge or ending at its right edge where it would run off. With no room it tries, in turn: inside the box at its top, below it, inside at its bottom. It stays 4px inside the photo and never covers another tag or the formats tag. The legend adds "Only what the detector knows has a box." The kitchen shows the case: three "Subject" boxes overlap, a towel at the bottom-right corner is "Supports", and a big bread board has no box. The page also shows today's placement with the class names removed, for comparison.

- **2a. Overlapping boxes of one role as one outline, one tag.** (Recommended: with the class name gone, three boxes on one subject say nothing one outline cannot, and no line crosses the subject.) Boxes that overlap and share a role are drawn as the outline of their union, with one tag. Boxes of different roles stay apart. The legend says "3 boxes overlap on the subject, drawn as one outline." Cost: the outline no longer shows which part the detector found where.
- **2b. Every box as found, a tag each, kept apart.** Each box keeps its outline and its own tag, placed by the shared rules. Cost: "Subject" three times, and three outlines crossing on the subject.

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
- **tokens.json:** three roles, `band-far`, `band-middle`, `band-near`, one value in both themes, each used only for the depth layer's fill and its chip.
- **checks.json:** no `extra_contrast_pairs` for the chips, as the `ink` ring carries them; the `ink`-on-`canvas` pair is measured already. Without the ring, each chip would need 3:1 on `canvas` in both themes, which A's pale cyan and deep violet miss.
- **The data:** the depth overlay sends the lines between bands; a fill needs each band's area. W16 sends one closed outline per band (or a small band map) from `web/overlay.py`.
- **Also:** a numbered call in `docs/brand-design.md` §10 and this mockup's row in `docs/brand.md` §4.

## Decision

Pending. When John picks: the options for 1 and 2, his words, the date, and the decision IDs.

## Rounds

- **1, 2026-12-18:** depth A, B and C on a night street and a kitchen, in both themes, at 1000px and 390px, and under simulated deuteranopia and protanopia; object tags 2a and 2b on the kitchen case, beside today's placement with the class names removed.

## How this mockup is built

`index.html` is the page. Every screen is live: `proto.js` draws the ShotDetail screen in its preview's markup, adapted from `261218-composition-overlay`, with `proto.css` for its rules. Click a screen, then O, S and D switch the layers, and H and L move to the other shot. `try.html` is one screen at the window's size, with a switch for the depth option, the tags, the theme, the shot, the width and the colour vision. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261218-overlay-depth-fill
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261218-overlay-depth-fill/dist <out-dir> \
  --playwright <a project's node_modules>/playwright/index.mjs
```
