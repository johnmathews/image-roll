# Composition overlay on the shot view

**Question:** the shot view needs an overlay that shows what the composition analysis saw: the object detector's boxes, the subject mask and the depth bands. How should it draw them, how is each layer switched on, and how does a reason ("Cluttered", "Subject cut off", "Flat depth") lead to its layer? These stay as they are: the shot view's layout and side panel, its keys, the sheet and its tiles, and the rule that composition scores never decide for the reviewer.

**Status:** decided (2026-12-18): A, traced lines one layer at a time. Built in W14 as CompositionOverlay.

**Link:** https://claude.ai/artifact/TSauAZb22PCkaU1BZtyta6 (private, created 2026-12-18; slug `d6201735-136f-4f5d-acff-f9f566a8441b`).

## Why

John picked D21 (b) on 2026-12-18 for Phase 2 (issue #81): sliders and reasons, plus an overlay of the detector's boxes, the subject mask or the depth bands on the shot view. The plan's unit W13 starts that overlay as this mockup, and gate G2 is John's pick. W14 builds the picked design; it does not start before G2.

## What every option shares

- **Three layers.** Objects: a box round each thing the detector found, named by its class ("Person", "Dog", "Bicycle", "Car") and marked as the subject, as supporting it, or as competing with it. Subject mask: the subject's outline from U²-Net, and a heavier line where it meets the edge of the photo. Depth: the foreground, middle and background bands, each with its share of the photo, and which one holds the subject.
- **Three keys, all unused today:** O Objects, M Subject mask, D Depth. The digits are taken by the stars, and S and C are G's places. The keys follow the app's rules: no key runs in a field, in a panel or with ⌘, Ctrl or Alt held, and a held key acts once.
- **No hue tells two lines apart.** Solid, dashed, dotted and heavy lines, and the words on every tag. Each option works in greys.
- **No new colour.** A line on the photo is `ink` over a `canvas` halo, the pencil mark's rule (foundations.md, The pencil mark, 2). A label is a solid tag, `canvas` with `ink`, as every tag over a photo is. On a phone each layer's control is a button, 36px tall with presses over 44px.
- **Plain words, and no verdict.** Each legend is a heading and a list. Under it: "The overlay explains the score. It keeps and skips nothing."
- **No overlay** for a video, a shot with no preview, or a shot analysed before the release: the layer controls are absent, and no error shows.
- The two photos are drawn in `proto.js`, a night street and a snowfield. No photograph is loaded.

## Options

- **A. Traced lines, one layer at a time.** (Recommended: the reviewer asks for a layer and sees it at full size on the photo, and the photo stays as the camera made it everywhere a line is not.) A row under the photo, "Overlay", holds three toggles. One layer shows at a time, in lines only. O, M or D shows its layer in place of the one shown, and the same key again hides it. The layer stays on through H and L, so a group can be checked for one thing, and goes off with Esc back to the sheet. Each composition reason in the side panel is a quiet button with its layer's key ("Subject cut off · Show · M"). On a phone the row is three buttons under the photo. The large view takes the same keys. Cost: "Cluttered" and "Flat depth" are never seen together. ShotDetail's rule that the photo "carries the formats tag and nothing else" gains "until the reviewer turns a layer on".
- **B. Shaded layers that stack, on for the shot's reasons.** An "Overlay" section in the side panel holds three checkboxes, and the layers stack. The Subject mask veils everything that is not the subject in `canvas` at 55%. Competing objects are hatched. The depth bands that do not hold the subject are hatched, the foreground densely and the background loosely. A shot with a composition reason opens with that reason's layers on, and says so: "On for this shot's reasons: Subject cut off, Flat depth." On a phone the section moves under the photo. Cost: a photo with a reason opens marked up, which reads as a verdict on it. The veil and the hatching hide part of the photo being judged. ShotDetail's clean photo and the sheet's "No photo dims" both give way.
- **C. A map beside the photo.** The large photo stays clean, as ShotDetail says today. A "Composition" section in the side panel holds a map: a grey copy of the photo under a `canvas` veil at 60%, 248px wide, with one layer on it. O, M or D picks the map's layer, and each composition reason is a button that picks its layer ("Flat depth · Show on the map · D"). On a phone the map is in the panel under the photo, 366px wide. Cost: at 248px a cut-off edge or a thin foreground band is hard to see, and the eye goes back and forth between map and photo. The large view has no overlay. No rule changes.

## The colour

No new token in any option. Measured on the page (light, dark):

| Pair | Minimum | Light | Dark |
| --- | --- | --- | --- |
| A and B: a line on its halo, and a tag's words, `ink` on `canvas` | 4.5 | 15.3 | 15.8 |
| The line alone, `ink` on the night sky (`#0b0e17`) | none | 1.1 | 15.8 |
| The line alone, `ink` on the snow (`#f3f4f2`) | none | 16.1 | 1.1 |
| The halo, `canvas` on the night sky | none | 16.6 | 1.0 |
| The halo, `canvas` on the snow | none | 1.1 | 17.5 |
| A toggle that is on: its words, `ink` on `tile` | 4.5 | 13.5 | 13.8 |
| A toggle that is on: its border, `control-border` on `tile` | 3 | 3.2 | 3.6 |
| C: a line on the map, `ink` on its `canvas` veil | 4.5 | 15.3 | 15.8 |

The rows without a minimum show why each line has two tones: in each theme one of the two photos swallows the `ink` line or the halo, never both.

The proposed sizes are `--candidate-*` properties in `proto.css`: the line 2px, its halo 5px at 70% (the pencil's halo is 55%; a thinner line needs more), the edge line 5px, the dash 7 and 5, the band line's dots 1 and 5, B's veil 55% and C's map veil 60%.

## What the pick adds to the design system (before any code)

- **Every option:** a new component for the overlay (README and preview, and a line in `checks.json`), the ShotDetail README, three rows in the keyboard map (`frontend/src/lib/keymap.ts`, docs/frontend.md §5), a numbered call in `docs/brand-design.md` §10, and this mockup's row in `docs/brand.md` §4.
- **A:** foundations.md gains a line for lines drawn on the large photo: `ink` over a `canvas` halo, shown only when asked. The pencil mark's rule 5 ("Only the sheet is marked") stays: the overlay is no mark of state.
- **B:** as A, plus the veil and the hatching, and an exception to "No photo dims" for the shot view.
- **C:** ShotDetail's side panel gains the Composition section; no foundation changes.

## Asked at G2 beside the pick

These are not decided here; each goes to John with the pick.

1. Where W14 keeps what the overlay draws: the plan offers the preview cache (no migration) or boxes in the catalogue (a migration).
2. For A, whether the layer stays on through H and L, as drawn.
3. For A and B, whether the large view (E) shows the overlay too, as proposed.

## Decision

John picked A on 2026-12-18 (#81, G2), and answered the three questions above:

1. The overlay's data lives in the preview cache (D24, a).
2. The layer stays on through H and L (D25, a).
3. The large view (E) shows the overlay too (D26, a).

## Rounds

- **1, 2026-12-18:** A, B and C, each with all three layers on a night shot and a snow shot, in both themes, at 1000px and 390px, and the path from a reason on a tile to its layer.

## How this mockup is built

`index.html` is the page. Every screen on it is live: `proto.js` draws the ShotDetail screen and a ShotGroup of two ShotTiles in their previews' markup, with `proto.css` for their rules and the overlay's. Click a screen, then O, M and D switch the layers, and H and L move to the other shot. `try.html` is one screen at the window's size, with a switch for the option, the theme, the shot and the width. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261218-composition-overlay
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261218-composition-overlay/dist <out-dir> \
  --playwright <a project's node_modules>/playwright/index.mjs
```
