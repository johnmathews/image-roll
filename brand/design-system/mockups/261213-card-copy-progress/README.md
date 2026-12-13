# A card copy in progress

**Question:** where and how the review app shows a card copy: its step, its progress, the time left
as a countdown, the moment the card can be removed, a copy that stalls or fails, and the hand-over
to the new roll in the roll list. Stays as it is: every screen's own content, the roll list's
existing states, and the server's phases and fields (W27, and W30's single pass).

**Status:** 1. Where and how: decided (2026-12-13): A, a band at the top of every screen.
2. The band's form: decided (2026-12-13): round 2's choice 1, a plain band with no edge.
3. The band's colour: decided (2026-12-13): shade 2, `notice` `#fae3a5` light and `#65430e` dark, `on-notice` `#2e2006` light and `#fcefd6` dark. The owner chose "2: amber-yellow (Recommended)".

**Link:** https://claude.ai/artifact/3xjevweQASyaWutvZhQSFv (private, published 2026-12-13).

## 1. The band's colour (open)

Round 3, the owner's words on round 2's backgrounds: "1 is best, but the color is awful, let it be a
pale yellow or amber to show its something to be considered and aware of. why choose brown?" The
brown is the system's Safelight neutrals (`tile`). A pale yellow or amber needs a colour role of its
own, because docs/brand-design.md §5 rule 1 says "One accent. Amber marks the main action and where
the reviewer is, and nothing else". The owner's request overrides that rule for this one role, and
it is recorded as a brand call.

**Proposed roles**, named for the job:

- `notice`: the band's fill. It means one thing: work under way that the reader should be aware of.
  It never fills a button and never marks a state of a shot.
- `on-notice`: everything on a `notice` fill: text, figures, the bar's fill, and the band's buttons'
  text and border.

The bar's track is an existing token that holds 3:1 under the fill: `control-border` in light,
`canvas` in dark (`ink` on shade 3's pale dark band). A failure is no work under way, so it is not a
notice: the band turns to the usual InlineError, `error-ink` on `panel`. `accent` stays the solid
amber of Approve roll, the current-roll marker and the focus ring. Every drawn screen shows the
band above Approve roll.

The owner answers by number.

| Shade | `notice` light | `on-notice` light | `notice` dark | `on-notice` dark |
| --- | --- | --- | --- | --- |
| 1. Pale yellow, deep amber in dark | `#fcf1c4` | `#2e2006` | `#4a330b` | `#f8e8c8` |
| 2. Pale amber-yellow, warmer deep amber in dark (recommended) | `#fae3a5` | `#2e2006` | `#65430e` | `#fcefd6` |
| 3. Pale amber in both themes | `#f7d595` | `#2e2006` | `#edc777` | `#2e2006` |

Recommended: **2.** In light it reads as amber, not cream, and stays far from the burnt amber of the
Approve button. In dark it is a deep amber that is plainly amber and darker than the photos, so the
solid Approve button stays the strongest thing on the screen. Shade 3's pale dark band is brighter
than most photos and sits within 1.3:1 of the Approve button's amber. Shade 1 in light sits within
1.0:1 of `canvas` and shows by hue alone.

Measured on the page (dark, light):

| Pair | Minimum | Shade 1 | Shade 2 | Shade 3 |
| --- | --- | --- | --- | --- |
| Text and figures, `on-notice` on `notice` | 4.5 | 9.8, 14.0 | 7.8, 12.5 | 9.8, 11.2 |
| Bar fill on its track | 3 | 16.0, 3.8 | 17.0, 3.8 | 13.0, 3.8 |
| Bar fill on the band | 3 | 9.8, 14.0 | 7.8, 12.5 | 9.8, 11.2 |
| Bar track on the band | none | 1.6, 3.7 | 2.2, 3.3 | 1.3, 3.0 |
| "Open roll": text and border on the band | 4.5 | 9.8, 14.0 | 7.8, 12.5 | 9.8, 11.2 |
| Approve roll's `accent` against the band | none: how far apart they read | 5.7, 5.7 | 4.3, 5.1 | 1.3, 4.6 |
| The band against `canvas` | none | 1.6, 1.0 | 2.2, 1.1 | 12.0, 1.2 |
| A failure, `error-ink` on `panel` | 4.5 | 9.6, 6.8 | 9.6, 6.8 | 9.6, 6.8 |
| `error-ink` on `notice`, for comparison (not used) | none | 6.2, 6.4 | 4.6, 5.8 | 1.2, 5.2 |

The page shows the three shades side by side, in both themes, on a phone and a desktop, in four
states: copying with the time left, the card removable while the analysis runs, the roll ready, and
a failure. Below that it draws every state of the band with shade 2.

Round 2's choices, for the record: 1. `tile` (picked, as the band's form), 2. `tile` with a
`control-border` edge, 3. inverted `ink` with `on-ink` text.

## 2. Where and how (decided: A)

**A, a band at the top of every screen**, picked by the owner on 2026-12-13: "A is good, but lets
give the band a different background color so that it stands out a bit". Its colour is
question 1.

The band sits at the top of the main column on every screen, a phone included. It shows the step,
one bar, the figures and "The card can be removed in about 22 minutes". When the card is unmounted
it says "The card can be removed. Don't format it until the roll is in Immich." and follows the
analysis. When the roll is ready it offers "Open roll" and "Dismiss message". A failure is an
InlineError in its place.

Not chosen:

- **B. A row at the top of the roll list**, in words and figures only. On a phone it was out of
  sight unless "Rolls" was open, and nothing announced the roll was ready.
- **C. A card page with the steps.** A fourth screen, a step away from the contact sheet, and out
  of sight while reviewing another roll.

## Notes on the drawing

1. **The card is read once** (W30). One bar, no step count, no sentence about two reads.
2. **The phases and their words:**

   | Phase | The band says | On this card |
   | --- | --- | --- |
   | `scanning` | Listing the card's files | Seconds |
   | `checking` | Checking for files already in a roll · 46 of 120 files | Only when the card may hold files an earlier roll has: a quick read of those files, no copy |
   | `copying` | Copying the card · 81 of 1,844 files · 4.8 of 109 GB · 85 MB/s | About 21 minutes |
   | `reading_metadata` | Grouping the files into shots | 1 to 2 minutes |
   | `saving` | Saving the roll | Seconds, then the card is unmounted |
   | `analysing` | The card can be removed. · Analysing 412 of 936 shots | About 10 minutes |
   | `finished` | `<roll>` is ready for review., with "Open roll" | Shown for 10 minutes |

   `scanning` and `saving` are not drawn: they take the layout of the step beside them.
   "Checking for files already in a roll" is a suggestion for W30's new phase.
3. **One bar: the bytes copied.** Empty while the card is checked, full while the files are
   grouped. Then it follows the analysis. It never runs back.
4. **The time left is words, not a clock.** "about 22 minutes", down to "about 2 minutes",
   "about 1 minute", "under a minute"; over an hour, "about 1 hour 5 minutes". It counts down each
   second between the server's updates, and each update replaces the count. Until there is a rate
   it reads "Measuring the speed". For the copy it is the time until the card can be removed: the
   bytes left to copy at the rate, plus about 90 seconds to group the files and save the roll
   (W27's `eta_seconds`). The analysis has its own time left.
5. **The figures are the real card of 2026-12-13:** 109 GB, 1,844 files (908 RAF, 908 JPG,
   28 MOV), 936 shots, 85 MB/s, about 22 minutes until the card can be removed and 10 minutes of
   analysis.
6. **Colour.** The band is `notice` with `on-notice` text in every state of work under way, the
   roll ready and a stall included. Nothing on it is `keep`: green means kept. A stall is no
   error: "No progress for 3 minutes", what is safe, and the command that shows why. A failure is
   an InlineError on `panel` in `error-ink` with the server's message (in `caption`,
   `ink-secondary`) and hint.
7. **A failure says the card can be removed** only when the server says so (`card_removable`).
   Otherwise that sentence is left out.
8. **The band's buttons** take `on-notice` text, and "Open roll" an `on-notice` border. Their hover
   fill on `notice` is for W29 to choose and measure. W29 chose an `on-notice` fill with `notice` text (7.81:1 dark, 12.52:1 light), because `tile` sits within 1.04:1 of `notice` in light ([brand design](../../../../docs/brand-design.md) §10, call 57).
9. **Accessibility for W29:** the bar is a `role="progressbar"` with a value; the step and the
   removal line are announced once as a status; the time left is not announced as it changes.

## What the pick adds to the design system (W29, before any code)

- **The roles `notice` and `on-notice`** in `tokens.json`, with the picked shade's light and dark
  values, and their pairs in `checks.json`'s `extra_contrast_pairs`: `on-notice` on `notice` at
  4.5, and the bar's fill on its track at 3.
- **docs/brand-design.md:** a numbered call in §10 for the notice colour, with the owner's words,
  and §5 rule 1 ("One accent") amended to name `notice` as its one exception: a pale band for work
  under way, never a button, a state or decoration. Non-goal 3 of §7 ("An ingest or card-progress
  screen") is withdrawn. foundations.md and the system's README gain the colour.
- **A ProgressBar component:** 4px tall (`--candidate-bar-height`), `radius-xs`, one part, an
  `on-notice` fill on the track above.
- **A CardProgress band component** in the Shell group, with its states and its copy. AppShell's
  README gains it. The copy joins `frontend/src/lib/copy.ts`.

## Rounds

- **1, 2026-12-13:** the first options, A, B and C. The owner picked A and asked for a background
  that stands out a bit.
- **2, 2026-12-13:** A alone, three backgrounds, and the single-pass copy (W30). The owner picked 1
  and asked for a pale yellow or amber in place of the brown.
- **3, 2026-12-13:** a plain band in a new pair of roles, `notice` and `on-notice`, in three
  shades. The owner picked shade 2.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md). The shared files still draw the withdrawn reject state, so
this page draws its own shell and header, and draws every shot not kept as undecided. Build and
render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-card-copy-progress
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-card-copy-progress/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser. The time left counts down live on the page.
