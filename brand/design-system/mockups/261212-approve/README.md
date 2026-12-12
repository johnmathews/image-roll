# 1. Approve: what the confirm step says about rejects

**Question:** how the Approve step shows that rejected shots are set aside and deleted 14 days after the upload finishes: the count, the date, a look at the rejected shots, the second confirmation for a roll with every shot rejected, and the approved roll afterwards. Stays as it is: Approve is two presses in the header with no dialog, and the app has no Restore.

**Status:** decided (2026-12-12): 1a. One line in the header, and a filter.

**Link:** not published yet. The page is built and checked locally (`dist/preview.html`).

## Options

The owner answers by number.

- **1a. One line in the header, and a filter.** The line under the buttons states the count and the date, and “Show rejected” filters the sheet to the rejected shots with their marks. Cost: three sentences of small type, and the rejected photos stay dimmed while they are looked over.
- **1b. A summary under the header.** The first press opens a summary with one row per fact, and “Show rejected” adds the rejected shots to it as small undimmed photos. Cost: about 140px of the sheet (190px on a phone), photos too small to judge focus, and one new component.
- **1c. The rejected shots are the confirm step.** The first press swaps the sheet for the rejected shots alone, full size and undimmed, under the line that says when they are deleted. Cost: every approval walks through the rejected shots, and the kept shots leave the screen while the figures are read.

Recommended: **1a.** It keeps the step in the header with the whole sheet in view, adds one button and no new component, and leaves the look at the rejected shots to the reviewer's choice. A mix the page offers: 1a with the rejected shots drawn clean, as in 1c.

## What the picked option adds to the design system

- 1a: a third button in ApproveRoll's second step, a filtered state of the ContactSheet with one line above the grid, and new copy for every ApproveRoll line.
- 1b: a new component (a summary panel with fact rows and small photos), and the copy.
- 1c: a state of the ContactSheet that shows rejected shots without their marks or dimming, and the copy.
- Every option: the ApproveRoll card's lines that say rejected shots stay in the inbox are rewritten, and “Approve and keep nothing” joins it as the second confirmation.

## Decision

**1a. One line in the header, and a filter**, picked by the owner on 2026-12-12 by its number: "1a".
Approve stays two presses in the header. It is built as the ApproveRoll card's second step with
"Show rejected", the ContactSheet's state that shows the rejected shots alone, and
`frontend/src/components/ApproveRoll.vue`. It is rows 34 to 38 of section 10 in
[docs/brand-design.md](../../../../docs/brand-design.md).

The owner asked one thing of the line when he picked: "whats the difference between accepted and
nothing?" An undecided shot is kept at Approve exactly like a kept one, so the line says so
outright. It names the kept shots, the undecided shots that are kept with them (only when there
are any) and the rejected shots that are set aside and deleted.

Two parts of 1a are built differently from the drawing.

1. **Days, never a date, before the approval.** The mockup drew a date on the line. The 14 days
   count from the end of the upload, which has not happened at Approve, so a date there would be
   made up. The line says "deleted 14 days after the upload finishes", with the number of days the
   API gives. A closed roll shows the date, which the API then gives.
2. **The rejected photos keep their marks and their dimming** under "Show rejected", as 1a drew
   them. The mix the page offered (1a with the photos drawn clean) was not picked.

## Rounds

- **1, 2026-12-12:** the first options.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md), which draw the app's screens for all six mockups of this set.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261212-approve
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261212-approve/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser, or serve `brand/design-system/` and open
`mockups/261212-approve/dist/preview.html`. The page is 1440px wide at most: a desktop screen and a
phone screen sit side by side.

After this pick, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockup calls rejected is now every shot not kept.
