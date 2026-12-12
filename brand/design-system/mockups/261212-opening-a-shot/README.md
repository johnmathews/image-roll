# 4. Opening a shot, and next and previous on a phone

**Question:** what the screen shows for two changes: a tap or click on the focused shot opens it (the double click goes), and the phone's shot view gains next and previous controls. Stays as it is: the first tap gives focus, Enter opens, and J and K move on a desktop.

**Status:** decided, 4c (2026-12-12)

**Link:** not published yet. The page is built and checked locally (`dist/preview.html`).

## Options

The owner answers by number.

- **4a. Nothing drawn on the sheet, and the controls at the top.** The sheet looks as today, and “Previous shot” and “Next shot” sit in a row under “Back to contact sheet”. Cost: nothing on a phone says a second tap opens the shot, and the controls are a stretch for the thumb.
- **4b. An Open tag on the focused shot, and the controls in the bar.** The focused shot carries an “Open” tag at its top right, and the phone's bar gains a row with “Previous shot” and “Next shot” above Keep and Reject. Cost: the tag covers a corner of the focused photo, and the taller bar takes 44px.
- **4c. “Open shot” in the phone's bar, and the controls under the photo.** The sheet's bar gains a third button, and the two controls sit under the photo with the shot's place between them. Cost: three buttons share the bar before Edit joins as a fourth, and the row moves with the photo's shape.

The two halves can be mixed: one option for opening, another for next and previous.

Recommended: **4b.** The second tap is announced where the eye already is, and a whole roll can be culled with the thumb resting on one bar.

## What the picked option adds to the design system

- 4b: an “Open” PhotoTag (`canvas` fill, `ink` text, `label-small`, top right, on the focused shot only), and a two-row state of the PhoneActionBar on the shot view.
- 4a: a second row in the ShotDetail's head below 640px.
- 4c: a third button in the PhoneActionBar, and a row under the ShotDetail's photo below 640px.
- Every option: “Next shot” and “Previous shot” as secondary Buttons at the PhoneActionBar's 36px, and as commands in the CommandPalette.

## Decision

**4c**, on 2026-12-12. The owner's words: "4c". Both halves are 4c: "Open shot" is a third button in the phone's bar, and "Previous shot" and "Next shot" sit under the photo with the shot's place in its group between them. The recommendation was 4b.

It became the row "Opening a shot" in [docs/brand-design.md](../../../../docs/brand-design.md) §1 and calls 42 to 44 of its §10. Built in work unit W14: the PhoneActionBar, ShotDetail, ShotTile, ContactSheet and CommandPalette guidelines hold the rules.

Two things the build settled that the page left open:

- A roll past review, and the step between the two presses of Approve roll, keep the bar on the contact sheet with "Open shot" alone.
- "Previous shot" is off on the first shot the sheet shows and "Next shot" on the last, and the palette leaves the same command out there.

## Rounds

- **1, 2026-12-12:** the first options.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md), which draw the app's screens for all six mockups of this set.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261212-opening-a-shot
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261212-opening-a-shot/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser, or serve `brand/design-system/` and open
`mockups/261212-opening-a-shot/dist/preview.html`. The page is 1440px wide at most: a desktop screen and a
phone screen sit side by side.

After this pick, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockup calls rejected is now every shot not kept.
