# 2. Refused decisions: a message that stays

**Question:** where the message for a keep or reject the server refused sits, now that it stays until dismissed and names the shot. Stays as it is: the message is an error in `error-ink` with the error glyph, and the shot shows the state the server holds.

**Status:** decided (2026-12-12): 2c. Both.

**Link:** not published yet. The page is built and checked locally (`dist/preview.html`).

## Options

The owner answers by number.

- **2a. A message above the sheet.** An InlineError under the header, pinned while the sheet scrolls, with the server's reason and three buttons: “Retry keep”, “Show shot”, “Dismiss message”. Cost: about 140px of the sheet (155px on a phone), and nothing marks the shot itself.
- **2b. A line on the shot.** The shot's caption gains “Keep wasn’t saved” with Retry and Dismiss under it. Cost: nothing shows when the shot is scrolled out of view, and the caption has no room for the server's reason.
- **2c. Both.** The message above carries the reason and the buttons, and the shot carries the line. Cost: the same 140px, and two places to build and keep in step.

Recommended: **2c.** The message cannot be scrolled away or missed, and the line on the shot shows which photo is at risk without a press.

## What the picked option adds to the design system

- 2a and 2c: a state of InlineError with three buttons, pinned under the SheetHeader.
- 2b and 2c: a new ShotTile state, “decision not saved”: a fourth caption line in `caption-strong` and `error-ink` with the error glyph (2b adds two 26px buttons).
- `error-ink` on `tile` is already in `checks.json` at 4.5:1. The page measures it.

## Decision

**2c. Both**, picked by the owner on 2026-12-12 by its number: "2c". The message is pinned above
the sheet with the server's reason and "Retry keep", "Show shot" and "Dismiss message", and the
shot's caption says "Keep wasn’t saved". It is built as a state of the InlineError card, the
"Decision not saved" state of the ShotTile card, `frontend/src/components/RefusedDecisions.vue` and
`ShotTile.vue`. It is rows 39 to 41 of section 10 in
[docs/brand-design.md](../../../../docs/brand-design.md).

The line on the shot has no buttons of its own. 2b drew Retry and Dismiss under it, and 2c puts
them in the message above, one place for the actions.

## Rounds

- **1, 2026-12-12:** the first options.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md), which draw the app's screens for all six mockups of this set.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261212-refused-decisions
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261212-refused-decisions/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser, or serve `brand/design-system/` and open
`mockups/261212-refused-decisions/dist/preview.html`. The page is 1440px wide at most: a desktop screen and a
phone screen sit side by side.

After this pick, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockup calls rejected is now every shot not kept.
