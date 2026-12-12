# 3. Login screen

**Question:** what the login screen looks like at desktop and phone width, where the failed-login message sits, and how the wait after repeated failures shows. Stays as it is: two fields and one button, a message that never says which of the two was wrong, and a wait that counts down.

**Status:** open

**Link:** not published yet. The page is built and checked locally (`dist/preview.html`).

## Options

The owner answers by number.

- **3a. A panel in the middle.** The form sits on a panel in the middle of the screen, a message appears above it as an InlineError with two sentences, and during a wait the button is switched off while the message counts down. Cost: the form moves down by the height of the message.
- **3b. In the app's shell.** The side column and the main column of the app, with the form at the top left, a one-line message under the button, and a button that counts down during a wait. Cost: empty chrome before login, less room for the message, and a countdown on a faded button.
- **3c. Bare, on the canvas.** The app's name, the fields and the button in one narrow column, with a one-line message between the fields and the button, and the fields switched off during a wait. Cost: room for one sentence only.

Recommended: **3a.** It is the only option with room for both sentences (what happened, what to do), and it reuses InlineError as it is.

## What the picked option adds to the design system

- Every option: a new TextField component (a `caption` label over a 32px input with a `control-border` on `canvas`, taken from the CommandPalette's search field), and a login screen card.
- Proposed sizes on a phone, as `--candidate-touch-height: 44px` and `--candidate-field-text: 16px`: the fields and the Log in button are 44px tall and a field's text is 16px. Both are new sizes for the system.
- The Log in button is the screen's one primary Button.

## Decision

Pending. When the owner picks: the option, the owner's words, the date, and the line it became in
[docs/brand-design.md](../../../../docs/brand-design.md).

## Rounds

- **1, 2026-12-12:** the first options.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md), which draw the app's screens for all six mockups of this set.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261212-login
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261212-login/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser, or serve `brand/design-system/` and open
`mockups/261212-login/dist/preview.html`. The page is 1440px wide at most: a desktop screen and a
phone screen sit side by side.
