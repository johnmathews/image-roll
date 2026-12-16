# Stars on keepers

**Question:** how a rating of 1 to 5 stars shows on a kept shot and how it is set: where the stars
sit on a contact-sheet tile, how a rating is drawn, how a phone sets stars with no number keys, and
whether a star key moves on to the next shot. Stays as it is: keep or nothing
([ADR-0013](../../../../docs/adr/0013-keep-or-nothing.md)), the keep loop, the word Kept and its
tick, the caption's lines, the 4px ring on the current shot (call 89), the grid and every colour role.

**Status:** decided

**Link:** https://claude.ai/artifact/PwwvYz71W4UMv9pXZo1Xq5 (private, made 2026-12-16; slug `b9d50fd1-3f7d-4bf1-82d4-20900d1dccfc`).

## Why

Issue #7. The README promised "XMP ratings", and since ADR-0013 a decision is keep or nothing,
so a rating needs a model of its own. John, 2026-12-16, chose "Stars on keepers":

1. In review the keys 1 to 5 give the focused shot that many stars, and a star keeps the shot.
2. A keeper with no stars goes to Immich unrated.
3. At promote the rating is written beside each file as an XMP sidecar, `xmp:Rating` 1 to 5.
4. There is still no reject: stars sit on top of keep.

Proposed by this mockup, for John to confirm with the pick:

1. **0 clears the stars and leaves the keep.** 0 on a shot with no stars changes nothing.
2. **U or X clears the keep and its stars.** Z undoes either, stars included.
3. **A star key on a shot that already has that rating changes nothing**, with no toast, as P on a
   kept shot does.
4. **On a touch screen a tap on the shot's own rating clears its stars**, as 0 does.
5. **On an approved roll, and between the two presses of Approve roll,** 1 to 5 and 0 do nothing and
   the star controls are absent, as Keep is.

## Options

### 1. Where the stars sit on the tile

- **A. In the state line, after Kept.** The stars follow "Kept" on the caption's second line,
  `space-1-5` after it, 11px each with 1px between (`--candidate-star-size`, `--candidate-star-gap`),
  in `keep`: a glyph takes its word's colour (foundations, Glyphs). Cost: "Kept" and five stars take
  111px, so on a tile under about 150px (a window from 1000px to about 1100px wide) the rank of a
  5-star shot drops to a line of its own, at the right.
- **B. A tag at the photo's top right.** A fourth PhotoTag, `canvas` with the stars in `ink`, `space-2`
  from the corner. No corner holds two tags (Pick and Suggested skip at the top left, the formats and
  a video's length at the bottom). The caption does not change. Cost: one more tag over the photo, and
  the reviewer's rating drawn like the analysis's Pick, which is a hint.
- **C. Stars in grease pencil.** Stars drawn by hand at the photo's top right, one stroke each, in the
  loop's `keep` wax over its `canvas` halo, 18px tall (`--candidate-pencil-star`), seeded by the shot's
  number. The caption says it too, "Kept · 3 stars" (the pencil mark, rule 1). Cost: a second pencil
  shape, a mark whose contrast depends on the photo, and five stars crowding the corner of a 136px
  photo.

Recommended: **A.** The state is said where it is always said, nothing new covers the photo, and
green keeps its one meaning, kept, now with a degree.

### 2. How a rating is drawn

- **1. Filled stars, as many as the rating.** A keeper with no stars looks as a keeper does today.
- **2. Five places, the rating filled and the rest outlined in `keep`.** An unrated keeper shows five
  outlines. Cost: every keeper's line grows by five glyphs (so at a 1000px window every keeper's rank
  drops a line), rated and unrated keepers look alike from a distance, and the outlines are the
  thinnest green on the sheet.
- **3. One star and the figure,** "★ 3" with the 3 in IBM Plex Mono. Shortest and exact. Cost: a 5 and
  a 3 look alike until read.

Recommended: **1.** An unrated keeper goes to Immich unrated and looks exactly as it does today; the
row's length is the rating, so a sheet's best shots show at a glance.

### 3. Setting stars on a phone

In every option a star is a 44px target, lit in `keep` up to the rating and outlined in
`ink-secondary` above it.

- **P1. Stars in both bars.** A row of five stars above the PhoneActionBar's buttons, under the
  contact sheet and under the shot detail. Cost: the bar grows from 53px to 101px on both screens.
- **P2. Stars under the shot detail.** The same row, under the shot detail only. The contact sheet's
  bar does not change. A tap on a star rates and loads the next shot, as Keep shot does.
- **P3. A Stars button.** A fourth button in the bar; a tap swaps the buttons for the five stars and
  "Back". Cost: two taps per rating, four buttons in 390px, and a bar that changes under the thumb.

Recommended: **P2.** A rating is judged on a large photo, not a 165px tile; a whole roll can already
be reviewed from the shot detail with Next shot; the sheet keeps its room, and the phone's shot detail
matches the desktop's side panel.

### 4. Does a star key move on?

- **Yes, as P does.** 3 keeps with 3 stars and focuses the next shot; 0 moves on too, as U does. The
  toast names the shot just rated.
- **No, focus stays.** The stars show on the shot just rated; L moves on.

Recommended: **Yes.** One key per shot, and one rule for every decision (call 64). The page's switch
shows both on every screen.

## With the recommended answers

- **The shot detail.** The state line says "Kept" and the stars. A new side-panel section "Stars"
  under the title: five star buttons, 28px each, lit in `keep` and outlined in `ink-secondary`, with
  "1 to 5" in Keycaps. The actions gain "Clear stars" with 0, off when the shot has none. The large
  photo stays clean (call 13).
- **The large view.** The bar's shot words gain the stars after Kept. Its keys gain "1 to 5" with the
  five stars as buttons, 22px, and "0 Clear stars". The bar takes two rows at a 1000px window.
- **The shortcut bar.** Under the contact sheet "1 to 5 Rate" joins after "U Clear". Today's bar
  holds one row at a 1000px window (776px of hints in 791px). With "1 to 5 Rate" it takes two rows
  below a window of about 1090px; with "0 Clear stars" as well, below about 1190px. Recommended: list
  1 to 5 and leave 0 to the shortcut sheet, the side panel's "Clear stars" button and the large view,
  as Z and ⇧A are left out of the bar today. Under the shot detail the bar adds "1 to 5 Rate" alone.
  On an approved roll neither shows. The page draws both bars, so John can overrule this.
- **The shortcut sheet.** Deciding gains "Rate shot" (1 to 5, "1 to 5 stars. Keeps the shot too. Then
  moves to the next shot") and "Clear stars" (0, "The shot stays kept. Then moves to the next shot")
  after Keep shot; "Clear keep" says "Its stars go too."

## The words

| Press | On | The toast says |
| --- | --- | --- |
| 3 | An undecided shot | Kept DSCF4128 with 3 stars. |
| 3 | A keeper with no stars or another rating | Rated DSCF4128 3 stars. |
| 3 | A keeper with 3 stars | Nothing (focus still moves on) |
| 0 | A keeper with stars | Cleared the stars on DSCF4128. ("the star" for one) |
| 0 | A shot with no stars | Nothing |
| U or X | A keeper with 3 stars | Cleared the keep and the 3 stars on DSCF4128. |
| Z | After any of these | Undone. DSCF4128 is kept with 3 stars again. / Undone. DSCF4128 is undecided again. |

A tile's accessible name gains the rating after its state: "Shot 23, DSCF4128, kept, 3 stars, score
88, 2 of 5 in its group". The stars are `role="img"` named "3 stars"; a rating control is a
`radiogroup` of five `radio` buttons named "1 star" to "5 stars". The shortcut label is "Rate", the
verb alone, as "Keep" and "Clear".

## The colour

No new token in any option. Measured on the page (dark, light):

| Pair | Minimum | Dark | Light |
| --- | --- | --- | --- |
| A, C: the stars or "· 3 stars", `keep` on `tile` | 3 (4.5 for the words) | 9.6 | 5.3 |
| B: the stars on the tag, `ink` on `canvas` | 4.5 | 15.8 | 15.3 |
| C: the drawn stars against their halo, `keep` on `canvas` | 3 | 11.0 | 6.0 |
| A lit star on the phone's bar, `keep` on `canvas` | 3 | 11.0 | 6.0 |
| An empty star on the phone's bar, `ink-secondary` on `canvas` | 3 | 7.8 | 6.6 |
| A lit star in the side panel, `keep` on `panel` | 3 | 10.5 | 6.6 |
| An empty star in the side panel, `ink-secondary` on `panel` | 3 | 7.4 | 7.2 |
| The ring against the stars, `focus` on `keep` (shape tells them apart) | none | 1.2 | 1.1 |

Every pair is one the gate already measures, as text or as a control.

## What the pick adds to the design system (before any code)

To be added to the system on pick; this mockup changes nothing in it.

- **Every option:** the star glyph, filled (and outlined for question 2's option 2 and the rating
  control) at the 12px box, in `assets/Icons` and in foundations, Glyphs ("six small glyphs"). The
  Keycap's "to" for a range, beside "or" and "then". A rating control (five star buttons) as a part of
  ShotDetail and LargeView, with its README rows and previews. The ShortcutBar, ShortcutSheet,
  PhoneActionBar and Toast READMEs gain the rows and words above. `voice.md` gains "Rate", "Rated",
  "stars" and "Clear stars" in its tables. Foundations, Colour, gains "the stars of a kept shot" to
  `keep`'s list, and the `keep` token's usage says it.
- **A:** the ShotTile README's Kept row and caption line 2 gain the stars, and the rank's drop to its
  own line.
- **B:** PhotoTag gains a fifth tag, "Stars", at the top right.
- **C:** PencilMark gains the drawn star and its seed; ShotTile's caption gains "· 3 stars".
- **Every option:** `docs/brand-design.md` §10 gains a numbered call, and `docs/brand.md` §4 lists this
  mockup.

## Decision

John, 2026-12-16:

1. Where the stars sit: **A**, in the state line after Kept ("A").
2. How a rating is drawn: **1**, filled stars only, as many as the rating ("A", read as the
   recommended option).
3. Setting stars on a phone: **P2**, the star row under the shot detail only ("P2").
4. A star key moves on to the next shot, as P does ("Moves on, like P").
5. Rules: 0 clears the stars and keeps the shot; U or X clears the keep and the stars; pressing the
   rating a shot already has does nothing. The proposal that an approved roll shows no stars was
   not taken: an approved or closed roll shows its keepers' stars, and takes no new rating, as it
   takes no new keep.

The picks become call 90 in `docs/brand-design.md` §10 when the design system gains the star
glyph and the rating control (W9).

## Rounds

- **1, 2026-12-16:** questions 1 to 4 with their options, and the shot detail, the large view, the
  shortcut bar and the shortcut sheet drawn with the recommended answers; desktop at a 1000px window
  and phones at 390px, dark and light.

## How this mockup is built

`index.html` is the page. Every screen on it is live: `proto.js` draws the contact sheet, the phones,
the shot detail, the large view, the shortcut bar and the shortcut sheet in their previews' markup,
with `proto.css` for their rules and the candidates. `photos.js` links to
[`../shared/`](../shared/README.md). A click gives a screen focus; then 1 to 5, 0, P, U, X, Z, L H
(and J K on a sheet) work as proposed, and a phone takes taps. `try.html` is a whole roll filling the
window, with a switch for each answer and the theme. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261216-star-ratings
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261216-star-ratings/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```
