# 6. Blurry and Soft on a tile

**Question:** the wording and treatment of the sharpness reason on a tile, now that a shot gets one word: blurry below the blur floor (sharpness under 5 of 100), soft from the floor to the soft threshold (5 to under 15), never both. Stays as it is: a reason sits in the caption's third line in `ink`, with no colour added.

**Status:** decided, 6a (2026-12-12)

**Link:** not published yet. The page is built and checked locally (`dist/preview.html`).

## Options

The owner answers by number.

- **6a. “Blurry” and “Soft”.** Two plain words, set like every other reason. Cost: the two look alike at a glance.
- **6b. “Blurry” and “Slightly soft”.** The weaker reason says its degree. Cost: with a second reason it wraps to two lines on a tile, and the wording leans towards a verdict.
- **6c. “Blurry” in a heavier weight, and “Soft” as it is.** The words of 6a, with “Blurry” first in the line at weight 500. Cost: the reasons line gains a second weight, and other strong reasons will ask for it too.

Recommended: **6a.** They are the owner's own two words, they fit one line beside a second reason, and the reasons line keeps one weight.

## What the picked option adds to the design system

- 6a and 6b: wording only. The voice file's example “Subject soft” changes to the picked words.
- 6c: a second weight in the ShotTile's reasons line, as `--candidate-blurry-weight: 500`.

## Decision

**6a, picked 2026-12-12.** "Blurry" and "Soft", set like every other reason: one plain word each, no added weight or colour. It became
line 4 of section 12 in [docs/brand-design.md](../../../../docs/brand-design.md) and the rule in [docs/analysis.md](../../../../docs/analysis.md) section 5.1. The voice file's example now reads "Soft".

## Rounds

- **1, 2026-12-12:** the first options.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md), which draw the app's screens for all six mockups of this set.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261212-blurry-and-soft
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261212-blurry-and-soft/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser, or serve `brand/design-system/` and open
`mockups/261212-blurry-and-soft/dist/preview.html`. The page is 1440px wide at most: a desktop screen and a
phone screen sit side by side.

After this pick, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockup calls rejected is now every shot not kept.
