# Which brand direction?

**Question:** round 1 asked which of three brand directions the image-roll web app takes (decided,
below). Round 2 asks which voice goes with it: the darkroom's words, plain words, or darkroom names
with plain verbs. It also shows the chosen mix for the owner to confirm. Stays as it is: the
contact sheet's layout, the data on it, the keyboard shortcuts, and everything the README already
decides.

**Status:** decided (2026-12-12): B. Safelight with C's grease-pencil marks, and the plain voice.

**Link:** https://claude.ai/artifact/6t5xD7KEKuwcf83Mi1SNYz

## Options

The page now shows two numbered questions, the open one first.

### 2. The voice (open)

The owner picked Safelight for its colours and styles, which leaves its wording open. The page
draws the chosen direction at real size in dark and light, with three buttons that redraw both
sheets in each option's words. The strings that change (group header, videos header, the E
shortcut, toast, empty state, error) are listed side by side under the sheets.

- **A. Darkroom words.** Safelight as round 1 wrote it: "Strip 07 · Burst · 5 frames", Darkroom
  for E, "didn't develop", "Develop preview again". Cost: "frames" becomes a second word for
  shots, and "develop" is spent on previews before the darkroom needs it for RAW development.
- **B. Plain words.** "Group 7 · Burst · 5 shots", Edit, "didn't load", "Retry preview". Cost:
  the header says "Group" over something drawn as a strip, and the toast can't name the frames
  it rejected.
- **C. Darkroom names, plain verbs.** "Strip 07 · Burst · 5 shots", Edit, "Rejected 3 shots:
  frames 24, 25 and 30.", "didn't load", "Retry preview". (Recommended: the words match the
  picture, the shot keeps its one name, and "develop" stays free for RAW development.)

### 1. The direction (decided: B. Safelight, with C's grease-pencil marks)

The page draws the mix: Safelight's palette, IBM Plex Sans and IBM Plex Mono, film-strip groups
with sprocket edges and frame numbers, and amber for focus and Approve roll, with the pencil loop
round a kept frame and the pencil cross through a rejected one in place of Safelight's corner
marks. A close-up shows the marks larger, over a dark and a light photo, in both themes.

Four calls were made to join the two, and the page lists them for the owner to correct:

1. The pencils take Safelight's `keep` and `reject` colours, so each colour still means one thing.
2. The Pick tag stays, and the loop is drawn under it.
3. A rejected photo still dims under its cross. Its caption keeps full colour.
4. Frames sit 16px apart, up from 12px, so a loop never touches the frame beside it.

### Round 1's options, now off the page

- **A. Graphite.** Cool graphite surfaces, one blue accent, small state marks, no metaphor.
  Geist and Geist Mono. Ruled out.
- **B. Safelight.** Warm near-black surfaces, safelight amber, groups as strips of film with
  frame numbers. IBM Plex Sans and IBM Plex Mono. Chosen for colour and style.
- **C. Proof sheet.** True neutral surfaces, grease-pencil marks, no hue spent on focus.
  Instrument Sans and DM Mono. Ruled out, except its pencil marks. (Round 1's recommendation.)

Round 1 also asked whether a keep or reject mark sits on the photo or only in its caption. The
pick answers it: on the photo, with the state repeated in the caption's words.

## Guesses the page marks as guesses

1. What is borrowed from Linear is density, calm and shortcuts kept in view, not its colours,
   logo or glow.
2. "One accent colour" means one colour for focus and for where you are. Keep and reject are
   state colours beside the accent, and they never decorate.
3. The analogue side shows in marks, numbers and words, not in paper textures or skeuomorphic
   controls.

## Decision

**2026-12-12, direction:** B. Safelight for colour and style, with the grease-pencil loop (keep) and cross (reject) from C. Proof sheet. The owner's words: "Lets do safelight colors and styles, with the grease-pencil loop and cross from option C." Recorded as row 24 of the README's decision table.

**2026-12-12, the mix and the voice (round 2):** the owner confirmed the drawn mix ("1. yes.") and chose option B for the voice ("2. plain words (b)"): group, shot, Edit, Retry preview. The strips and frame numbers stay drawn and are never named in copy. Recorded as row 25 of the README's decision table. The same reply set the framework: "3. vue 3, vite, tailwind v4." ([ADR-0007](../../../../docs/adr/0007-the-review-front-end-is-vue-3.md)).

Nothing is open on this page.

## Rounds

- **1, 2026-12-12:** the first three directions.
- **2, 2026-12-12:** the chosen mix (Safelight with pencil marks), and the voice question.

## How this mockup is built

image-roll has no design system yet, so there is no `project/tokens.json` for the design-system
skill's `mockup.py` to compile. The page is written by hand from the skill's
`templates/mockup.html`, and `build.py` in this folder does the job of `mockup.py build`.

| File | What it holds |
| --- | --- |
| `index.html` | The page: the open question, the decided direction, what to answer |
| `directions.css` | The fonts, the page frame's tokens, and Safelight's tokens under the standard role names |
| `sheet.css` | The contact sheet's styles, built from the role tokens |
| `sheet.js` | Draws the contact sheet, the photo stand-ins, the pencil marks, the voice switch, the swatches and the contrast measures |
| `fonts/` | The two typefaces, as three `woff2` files |
| `build.py` | Writes `dist/` and checks that every file the page names is in it |

Every value is a proposal, so the page has no `--candidate-*` properties beside existing tokens.
The direction declares the standard colour roles (`canvas`, `panel`, `tile`, `line`,
`control-border`, `ink`, `on-ink`, `ink-secondary`, `error-ink`, `focus`) and its accents
(`accent`, `on-accent`, `keep`, `reject`) on its themed subtrees, under `.safelight`.

The photos are SVG scenes drawn in `sheet.js`. The page loads no photograph, no stock image and
no file from another host.

Build and render:

```
python3 build.py
node ~/.claude/skills/design-system/scripts/render_mockup.mjs dist <out-dir> \
  --playwright <a project>/node_modules/playwright/index.mjs
```

Publish from `dist/`: `index.html`, `directions.css`, `sheet.css`, `sheet.js` and the three files
in `fonts/`. `dist/preview.html` is a copy of `index.html` for the render script and is not
published. Round 2 dropped five font files that round 1 published: remove
`fonts/geist-latin-wght-normal.woff2`, `fonts/geist-mono-latin-wght-normal.woff2`,
`fonts/instrument-sans-latin-wght-normal.woff2`, `fonts/dm-mono-latin-400-normal.woff2` and
`fonts/dm-mono-latin-500-normal.woff2` from the published artifact.

## Typefaces and licences

Both families are under the SIL Open Font License 1.1. The files are the latin subsets from
Fontsource (`cdn.jsdelivr.net/fontsource/fonts/<id>@latest/…`), fetched on 2026-12-12.

| Family | Files | Licence |
| --- | --- | --- |
| IBM Plex Sans | `ibm-plex-sans-latin-wght-normal.woff2` | OFL-1.1 |
| IBM Plex Mono | `ibm-plex-mono-latin-400-normal.woff2`, `ibm-plex-mono-latin-500-normal.woff2` | OFL-1.1 |

Round 1 also shipped Geist, Geist Mono, Instrument Sans and DM Mono (all OFL-1.1) for the options
that were ruled out. Those files are gone from this folder.

The page frame uses the viewer's system font, so the frame is not mistaken for an option.

After this pick, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockup calls rejected is now every shot not kept.
