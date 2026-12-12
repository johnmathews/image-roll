# 5. Edit, shown as coming

**Question:** how Edit looks while it is switched off in its three places (the shortcut bar, the shot view's side panel and the phone's bar), and what the screen says when E is pressed. Stays as it is: the word is Edit, a press changes nothing, and the sentence shows where a toast shows.

**Status:** decided, 2026-12-12

**Link:** not published yet. The page is built and checked locally (`dist/preview.html`).

## Options

The owner answers by number.

- **5a. Faded, and the sentence only on a press.** Edit keeps its label at 40% opacity, and a press says “Edit is coming. Nothing changed.” Cost: the faded words fall below 4.5:1 (the page measures them), and the reason is hidden until a press.
- **5b. Full colour, and the label says “coming”.** “Edit · coming” and “Edit shot · coming” in `ink-secondary`, and a press says “Edit isn’t built yet. It is coming in a later version.” Cost: the longest labels.
- **5c. A “Soon” tag after the label.** Edit in `ink-secondary` with a small “Soon” tag, and a press says “Edit isn’t ready yet. Keep and Reject work as before.” Cost: “Soon” promises a time, and a tag off a photo is a new use of the tag.

Recommended: **5b.** The reason is readable before any press, nothing falls below the contrast floor, and the wording promises no date.

## What the picked option adds to the design system

- Every option: Edit's rows in the ShortcutBar, ShotDetail and PhoneActionBar cards change from “listed only when the edit view exists” to the picked look, and the Toast card gains a sentence that is not about a change.
- 5a: no new piece. It uses the Button's disabled state, and extends the 40% fade to a shortcut hint.
- 5b: a “coming” state of the Button and of a shortcut hint: `ink-secondary` label, no fade.
- 5c: a tag with a `tile` fill, used off a photo.

## Decision

**5a**, picked by the owner on 2026-12-12: Edit is faded to 40%, and a press says "Edit is coming. Nothing changed." The owner's requirement with the pick: the control is `aria-disabled="true"`, never the `disabled` attribute, so it stays focusable and a keyboard or screen reader user can find out that Edit is coming. The faded label is below 4.5:1, which the contrast rule allows for a control that is switched off.

Built as unit W15. It became call 48 of [docs/brand-design.md](../../../../docs/brand-design.md) section 10.

## Rounds

- **1, 2026-12-12:** the first options.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md), which draw the app's screens for all six mockups of this set.
Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261212-edit-coming
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261212-edit-coming/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser, or serve `brand/design-system/` and open
`mockups/261212-edit-coming/dist/preview.html`. The page is 1440px wide at most: a desktop screen and a
phone screen sit side by side.

After this pick, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockup calls rejected is now every shot not kept.
