# Which brand direction?

**Question:** which of three brand directions the image-roll web app takes: its colour, type,
shape, marks and voice. Stays as it is: the contact sheet's layout, the data on it, the keyboard
shortcuts, and everything the README already decides (keyboard-first, dense but calm, photos as
the main thing on screen, dark mode first, undo in place of confirmation).

**Status:** direction decided (2026-12-12): B. Safelight, with C's grease-pencil marks. Round 2 shows the mix and asks about the voice.

**Link:** https://claude.ai/artifact/6t5xD7KEKuwcf83Mi1SNYz

## Options

The three differ in how far they lean on Linear's quiet neutrality, and how far on the product's
own analogue words (roll, contact sheet, darkroom). Each is drawn on the same contact sheet, in
dark and light, with its palette, typefaces and measured contrast under it.

- **A. Graphite.** Cool graphite surfaces, one blue accent for focus and the current roll, small
  state marks, no metaphor beyond the product's nouns. Geist and Geist Mono. Voice: plain and
  brief, figures for every number.
- **B. Safelight.** Warm near-black surfaces, a safelight amber for focus and the main action,
  each group drawn as a strip of film with frame numbers. IBM Plex Sans and IBM Plex Mono. Voice:
  the darkroom's words where they are exact (strip, frame, develop).
- **C. Proof sheet.** True neutral surfaces, grease-pencil marks for keep and reject, a frame
  number under every shot, and no hue spent on focus. Instrument Sans and DM Mono. Voice: an
  editor's notes, small numbers as words. (Recommended: a neutral surround keeps photo colour
  honest, and the pencil marks make the app its own instead of a Linear lookalike.)

Mixing is allowed. The page asks three things: which direction, which voice, and whether a keep
or reject mark sits on the photo or only in its caption.

## Guesses the page marks as guesses

1. What is borrowed from Linear is density, calm and shortcuts kept in view, not its colours,
   logo or glow.
2. "One accent colour" means one colour for focus and for where you are. Keep and reject are
   state colours beside the accent, and they never decorate.
3. The analogue side shows in marks, numbers and words, not in paper textures or skeuomorphic
   controls.

## Decision

**2026-12-12, direction:** B. Safelight for colour and style, with the grease-pencil loop (keep) and cross (reject) from C. Proof sheet. The owner's words: "Lets do safelight colors and styles, with the grease-pencil loop and cross from option C." Recorded as row 24 of the README's decision table.

Still open: the voice (Safelight's darkroom words, or plain), and a look at the mix itself, which round 2 draws.

## Rounds

- **1, 2026-12-12:** the first three directions.

## How this mockup is built

image-roll has no design system yet, so there is no `project/tokens.json` for the design-system
skill's `mockup.py` to compile. The page is written by hand from the skill's
`templates/mockup.html`, and `build.py` in this folder does the job of `mockup.py build`.

| File | What it holds |
| --- | --- |
| `index.html` | The page: the question, the three options, what to answer |
| `directions.css` | The fonts, the page frame's tokens, and each direction's tokens under the standard role names |
| `sheet.css` | The contact sheet's styles, built from the role tokens |
| `sheet.js` | Draws the contact sheet, the photo stand-ins, the swatches and the contrast measures |
| `fonts/` | The six typefaces, as `woff2` |
| `build.py` | Writes `dist/` and checks that every file the page names is in it |

Every value is a proposal, so the page has no `--candidate-*` properties beside existing tokens.
Each direction declares the standard colour roles (`canvas`, `panel`, `tile`, `line`,
`control-border`, `ink`, `on-ink`, `ink-secondary`, `error-ink`, `focus`) and its accents
(`accent`, `on-accent`, `keep`, `reject`) on its own themed subtrees.

The photos are SVG scenes drawn in `sheet.js`. The page loads no photograph, no stock image and
no file from another host.

Build and render:

```
python3 build.py
node ~/.claude/skills/design-system/scripts/render_mockup.mjs dist <out-dir> \
  --playwright <a project>/node_modules/playwright/index.mjs
```

Publish from `dist/`: `index.html`, `directions.css`, `sheet.css`, `sheet.js` and the eight files
in `fonts/`. `dist/preview.html` is a copy of `index.html` for the render script and is not
published.

## Typefaces and licences

All six families are under the SIL Open Font License 1.1. The files are the latin subsets from
Fontsource (`cdn.jsdelivr.net/fontsource/fonts/<id>@latest/…`), fetched on 2026-12-12.

| Direction | Family | Files | Licence |
| --- | --- | --- | --- |
| A | Geist | `geist-latin-wght-normal.woff2` | OFL-1.1 |
| A | Geist Mono | `geist-mono-latin-wght-normal.woff2` | OFL-1.1 |
| B | IBM Plex Sans | `ibm-plex-sans-latin-wght-normal.woff2` | OFL-1.1 |
| B | IBM Plex Mono | `ibm-plex-mono-latin-400-normal.woff2`, `ibm-plex-mono-latin-500-normal.woff2` | OFL-1.1 |
| C | Instrument Sans | `instrument-sans-latin-wght-normal.woff2` | OFL-1.1 |
| C | DM Mono | `dm-mono-latin-400-normal.woff2`, `dm-mono-latin-500-normal.woff2` | OFL-1.1 |

The page frame uses the viewer's system font, so the frame is not mistaken for an option.
