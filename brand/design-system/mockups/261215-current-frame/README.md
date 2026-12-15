# Seeing the current frame

**Question:** how the contact sheet marks the shot that has focus (the current frame), so it is easy
to find while moving with H J K L. Stays as it is: the keep loop, the tile and its caption, the grid
and its gaps, and the 2px focus ring on every control.

**Status:** open

**Link:** https://claude.ai/artifact/3u7rBzk4Px2RN8qNv1hEDH (private, published 2026-12-15; slug `17792c74-45fc-49cf-a9cb-0425edad5a3c`).

## Why

John, 2026-12-15, with a screenshot of the review grid: the current frame's marker is a thin amber
line, much thinner than the other strokes. The kept shot has a thick hand-drawn green ring, and
the current frame a hairline round it, so it is hard to see which frame is current while moving
with H J K L.

Today the ring is a 2px `focus` outline at a 2px offset round the whole tile, `radius-md`
(`frontend/src/components/ShotTile.vue` line 108, `outline-focus outline-2` with
`outline-offset-2` on line 107; the same rule in the ShotTile README's Focused row and in
`foundations.md`). The keep loop is a 4.4px `keep` stroke over a 9.5px halo
(`frontend/src/styles/main.css`, `.pencil`). The ShotTile is the only place a current frame is
drawn: a group (burst or similar) is a ShotGroup of ShotTiles, and the shot detail view and the
LargeView show one shot with no strip of frames.

## Options

- **A. The heavy ring.** (Recommended: one value changes, and the frame becomes the heaviest line on
  the sheet all the way round, while its straight, even edge never reads as the loop.) The same
  ring at 4px (`--candidate-ring-width`), 2px offset, `radius-md`, reaching the band's edge 6px out.
  Controls keep the 2px ring.
- **B. The lit caption.** Today's 2px ring, and the caption on a solid `accent` plate that meets the
  ring at its sides and foot; the caption's words turn `on-accent`, "Kept" and its tick included.
  Cost: amber gains a fourth job (foundations, Colour), "Kept" loses its green while the shot has
  focus, and the plate is the fill of Approve roll, the one primary button.
- **C. Viewfinder corners.** Today's 2px ring, and an L of `focus` at each corner, 4px thick with
  20px arms (`--candidate-corner-weight`, `--candidate-corner-arm`), 2px past the ring. The loop
  cuts in well inside a photo's corners, so the two marks never touch. The sides keep 2px.

Every option is drawn outside the layout (an outline, a pseudo-element), so nothing on the sheet
moves when focus moves. None tells the frame from the loop by hue alone: shape (straight frame or
corners, or a solid plate, against a rough oval) and extent (round photo and caption, against round
the photo) do. The page's "See every sheet as" switch shows each under deuteranopia, protanopia and
in greys. Ruled out before the mockup: dimming the shots without focus ("No photo dims", ShotTile
README) and changing the keep loop.

## The colour

No new token in any option. Measured on the page (light, dark):

| Pair | Minimum | Light | Dark |
| --- | --- | --- | --- |
| The ring or corners, `focus` on `tile` (the band) | 3 | 4.9 | 8.1 |
| The ring or corners, `focus` on `canvas` (past a band's end) | 3 | 5.5 | 9.3 |
| B: the caption's words, `on-accent` on `accent` | 4.5 | 6.1 | 9.1 |
| B: the plate, `accent` on `tile` | 3 | 4.9 | 8.1 |
| `focus` against `keep` (no minimum: shape tells them apart) | none | 1.1 | 1.2 |

## What the pick adds to the design system (before any code)

- **A:** the ShotTile README's Focused row, `foundations.md` (the focus ring line) and the `focus`
  token's usage say 4px round a shot; `ShotTile.vue` takes `outline-4`.
- **B:** as A's docs for the plate, plus a fourth job for `accent` in `foundations.md`, the
  project README and the token's usage.
- **C:** the ShotTile README's Focused row and preview gain the corners.
- **Every option:** `docs/brand-design.md` §10 gains a numbered call, and `docs/brand.md` §4 lists
  this mockup.

## Decision

A, the heavy ring. John, 2026-12-15: "A". It became call 89 in `docs/brand-design.md` §10:
`ShotTile.vue` draws `outline-4`, and the ShotTile README, `foundations.md` and the `focus` token's
usage say 4px round the current shot.

## Rounds

- **1, 2026-12-15:** today, A, B and C, on two moments (focus on an undecided shot beside a kept
  one, focus on a kept shot), desktop light and dark, and a phone at 390px in light.

## How this mockup is built

`index.html` is the page. Every sheet on it is live: `proto.js` draws the contact sheet in the
ShotTile and ShotGroup previews' markup, with `proto.css` for their rules and the options'.
`photos.js` links to [`../shared/`](../shared/README.md). A click gives a shot focus; then L H, J K,
P and U work as on the contact sheet. `try.html` is a whole roll filling the window, with a switch
for the option and the theme. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261215-current-frame
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261215-current-frame/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```
