# Where focus goes after a decision, and what E opens

**Question:** two of the owner's requests of 2026-12-13, as behaviour. First: "when I pick or don't
pick an image, I want the focus to move to the next image automatically." Second: "it would be
useful to be able to press E to make an image full screen so that I can see it in more detail
before choosing if I pick it or not. If I pick or don't pick a full screen image, I want the next
image that is loaded to also be full screen." Stays as it is: the contact sheet, the tiles and the
pencil loop, the shot detail and its side panel, J and K, ⏎, Esc, Z, the Toast and its 8 seconds,
and the PhoneActionBar's buttons.

**Status:** decided (2026-12-14): 1A, 2A, Edit on ⇧E, and the toast names the shot.

**Link:** https://claude.ai/artifact/CwQBUc89zeCWWQtdLi13Bi (private, published 2026-12-13; slug `60acf972-92d0-416d-92d6-41885b952ca5`).

## What every option shares

"Don't pick" has no key of its own: the app has no reject ([ADR-0013](../../../../docs/adr/0013-keep-or-nothing.md)),
and a shot not marked keep is discarded when the roll is approved. So P and U are the two
decisions that move on, and U is "don't pick":

- **P** keeps the focused shot and moves on. On a shot already kept it changes nothing and moves on.
- **U** clears the keep and moves on. On an undecided shot it changes nothing and moves on, as J does.
- The same on the contact sheet, the shot detail and the large view. The palette's "Keep shot" and
  "Clear keep" and the phone's buttons do what the keys do.
- A held P still acts once ([frontend.md](../../../../docs/frontend.md) §5 item 7). A quick double
  press now keeps two shots; the toast names the second, so Z undoes it.
- The toast names the shot, because focus has left it: "Kept DSCF4135." in place of "Kept 1 shot."

## Options

The owner answers with two letters, one per question.

### 1. Where focus goes after P or U

- **1A. The next shot in order, across groups.** P is "keep and J", U is "clear and J". Cost: on a
  second pass a kept shot gets focus again, and after keeping one shot of a burst the reviewer
  passes over the rest with J or U.
- **1B. The next undecided shot.** Every kept shot is passed over, across groups. Cost: focus can
  jump a long way, a burst's kept shot drops out of the comparison, and a pass that clears keeps
  needs J between them.
- **1C. The next shot in order, stopping at the end of a group.** On a group's last shot the
  decision is made and focus stays; J moves into the next group. Cost: one more press per group,
  and a P that seems to do nothing at a group's end.

Recommended: **1A.** One rule, the one J already follows, so the reviewer always knows where focus
lands.

Also asked, each with a recommendation:

- **On the last shot of the roll** (1A, 1B): focus **stays** (recommended), or goes to the first
  undecided shot from the top. Staying is what J does there.
- **Z** puts focus **back on the shot it undid** (recommended), in the large view too, or leaves
  focus where it is. After a move the undone shot is always behind focus.

### 2. What E opens

In every option E, on the contact sheet or in the shot detail, shows the focused shot large. P or
U decides and loads the next shot, still large, where question 1 says; J and K move without
deciding. E or Esc goes back to where E was pressed, with the shot now on screen focused. The
photo is clean (call 13), so the shot's name and state are in words beside it. By pointer, a click
on the shot detail's photo shows it large and a click on the large photo goes back. The palette
gains "View full screen". A video shows its poster, as the shot detail does.

- **2A. The photo filling the app's window.** The photo is fitted whole on `canvas` over the whole
  window, roll list and header included, with a bar along the bottom drawn like the ShortcutBar:
  the shot's number and file name, its state, its place in its group ("Group 8 · 1 of 4"), and
  J K Next and previous, P Keep, U Clear, E Esc Back. The browser's own full screen (⌃⌘F, F11)
  makes it larger still. Cost: a new view to build, about the size of the ShotDetail's photo part.
- **2B. The browser's real full screen, with the same bar.** As 2A, and E also asks the browser for
  full screen (the Fullscreen API). Cost: the browser shows "Press Esc to exit full screen" on every
  entry, Esc belongs to the browser while it is full screen (the app hears of it afterwards), and
  Safari on an iPhone has no full screen for a page.
- **2C. The shot detail, its side panel folded away.** The photo takes the whole main column; the
  roll list, the head with "Back to contact sheet" and the ShortcutBar stay, and the head gains the
  shot's name and state. Cost: the smallest photo of the three. The least to build: a state of
  the ShotDetail.

Recommended: **2A.** The largest photo that behaves the same in every browser, with no message of
the browser's on each entry, and Esc stays the app's.

Sizes on a 1440 by 900 window: 2A 1246 by 831px; 2B as 2A plus the height of
the browser's own tabs and bars, about 80px more on a laptop; 2C 1131 by 754px.

Also asked: **Edit's key**, now that E is taken from Edit (issue #14, call 48).

- **⇧E for Edit** (recommended). The ShortcutBar's faded hint reads ⇧E Edit, the side panel's
  button carries ⇧E, and ⇧E says "Edit is coming. Nothing changed." Call 48 stands with one key
  changed. The shortcut handler drops ⌘, Ctrl and Alt, not Shift, so ⇧E is free.
- **No key until Edit is built.** The hint leaves the ShortcutBar; Edit stays faded in the side
  panel, the palette and the phone's bar. Cost: a keyboard reader no longer meets Edit in the bar.

### On a phone

No keys, and nothing new is drawn. **Full screen is "Open shot"**: at 390px the shot detail already
shows the photo the full width of the screen, so E's view adds nothing there in any option. **Auto-advance
is "Keep shot" and "Clear keep"**: in the shot detail they decide and load the next shot where
question 1 says, and "Next shot" passes over a shot and leaves it undecided. On the contact sheet
they decide and move focus to the next tile, scrolling it clear of the toast. "Edit shot (coming)"
stays as it is.

## The colour

No new colour. The large view is `canvas`; its bar takes the ShortcutBar's pairs, and the state
takes `keep` and `ink-secondary` as the tile's caption does. Measured on the page (dark, light):

| Pair | Minimum | Dark | Light |
| --- | --- | --- | --- |
| The shot's number, `ink` on `canvas` | 4.5 | 15.8 | 15.3 |
| File name, place and key labels, `ink-secondary` on `canvas` | 4.5 | 7.8 | 6.6 |
| Kept, `keep` on `canvas` | 4.5 | 11.0 | 6.0 |
| A keycap, `ink` on `tile` | 4.5 | 13.8 | 13.5 |
| A keycap's edge, `control-border` on `canvas` | 3 | 4.1 | 3.6 |
| The toast and 2B's drawn message, `ink` on `panel` | 4.5 | 15.0 | 16.6 |
| The focus ring on a group's band, `focus` on `tile` | 3 | 8.1 | 4.9 |
| The faded ⇧E Edit hint at 40% | none (switched off, call 48) | 2.2 | 1.9 |

## The words

| Where | Today | Proposed |
| --- | --- | --- |
| The toast after P | Kept 1 shot. | Kept DSCF4135. |
| The toast after U on a kept shot | Cleared the keep on 1 shot. | Cleared the keep on DSCF4135. |
| P on a kept shot, U on an undecided one | Nothing | No toast: nothing changed. Focus moves on |
| ShortcutBar, the contact sheet | J K Move · P Keep · U Clear · E Edit · ⏎ Open · ⌘K Commands | J K Move · P Keep · U Clear · E Full screen · ⏎ Open · ⇧E Edit (faded) · ⌘K Commands |
| ShortcutBar, the shot detail | J K Next and previous · P Keep · U Clear · E Edit · Esc Back · ⌘K Commands | J K Next and previous · P Keep · U Clear · E Full screen · Esc Back · ⇧E Edit (faded) · ⌘K Commands |
| The large view's bar (2A, 2B) | | `28` DSCF4133 · Undecided · Group 8 · 1 of 4, then J K Next and previous · P Keep · U Clear · E Esc Back |
| The palette | | "View full screen" (E), and on the large view "Leave full screen" (Esc) |
| The side panel's Edit button | Edit shot E | Edit shot ⇧E (faded) |

## Notes

1. **The drawn roll.** 12 shots in 3 groups of 5, 4 and 3 (Groups 7 to 9 of `2026-12-11_x100vi_01`),
   shots 22 and 32 kept at the start. The question-1 screens start on shot 30, the last of Group 8,
   and press P once, which shows the three options apart: 1A lands on 32 (kept), 1B on 33, 1C stays
   on 30. The question-2 screens start on shot 28, press E, then P.
2. **2B in the page.** The page cannot make a scaled screen full screen, so it draws the browser's
   message in the app's colours for 3 seconds. try.html asks the real browser, and falls back to the
   drawing where the browser refuses.
3. **Accessibility for the build.** The large view is a modal dialog named by the shot's file name;
   focus moves into it and back to the focused shot on leaving. A move inside it puts the shot's name
   in the dialog's live description, as the phone's shot detail moves focus to the title (call 44).
4. **Before the build.** The toast copy changes in `frontend/src/lib/copy.ts` (`toast.decided`).
   `docs/frontend.md` §5 and §5.1 change for P, U, E and ⇧E, and §5 item 6 for Edit's key.

## What the pick adds to the design system (before any code)

- **1A, 1B or 1C:** the ShortcutBar, PhoneActionBar, ShotDetail and Toast READMEs gain the move
  after a decision; the Toast's README the named-shot sentence. No new component.
- **2A or 2B:** a new component for the large view (a README and a preview in both themes) built
  from the ShotDetail's photo and the ShortcutBar; 2B adds the Fullscreen API's rules to it.
- **2C:** a folded state in the ShotDetail's README and preview.
- **Edit's key:** the ShortcutBar, ShotDetail and CommandPalette READMEs and previews change E to ⇧E,
  or drop the bar's hint; `docs/brand-design.md` §10 gains a call that amends call 48.
- **Every option:** `docs/brand-design.md` §10 gains a numbered call for each pick, and
  `docs/brand.md` §4 lists this mockup.

## Decision

**1A, 2A, Edit on ⇧E, and the toast names the shot.** After P or U focus moves to the next shot in order, across groups. On the last shot focus stays, and Z puts focus back on the shot it undid. E opens the photo in the app's window with a thin bar. P or U there loads the next shot, still large. E or Esc goes back with that shot focused. Edit moves to ⇧E, shown faded until it is built. The toast names the shot ("Kept DSCF4135.").

The owner's words, 2026-12-14: "1. a." and "2. a." (Edit's key: ⇧E). Asked about the rest: "Both as recommended" (E opens the app's window, the toast names the shot), and "Yes, all recommended" for the last shot and Z. The owner added: "the app is able to be completely keyboard driven, but mouse/pointer is also possible".

## Rounds

- **1, 2026-12-13:** the first options, 1A to 1C and 2A to 2C, with the last shot, Z and Edit's key.
- **Decided, 2026-12-14:** see Decision.

## How this mockup is built

`index.html` is the page. Every screen on it is live: `proto.js` draws the contact sheet, the shot
detail and the large view in the markup of the components' previews, through `screen.js` and
`screen.css` (links to [`../shared/`](../shared/README.md)), with `proto.css` for the new pieces.
Each screen is drawn at real size (1002 by 640px, 390 by 720px) and scaled to its column.
`try.html` is the same prototype filling the window, with a switch for each option, the last shot,
Z, Edit's key and the theme; its address keeps the choices. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-keyboard-review-flow
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-keyboard-review-flow/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` or `dist/try.html` in a browser.
