# Search with /

**Question:** how the search panel that <kbd>/</kbd> opens lays out shots and docs together, and how it
sits beside ⌘K's CommandPalette. The panel finds shots by what image-roll already knows (file name,
capture date and time, camera make and model, the analysis's reasons, the states), in the current
roll or in all rolls, and passages of image-roll's own docs through the documentation server, with
a row that asks the documentation server's chat for a written answer. Stays as it is: the sheet,
the shot view, and the CommandPalette's commands and rolls.

**Status:** decided (2026-12-14): A, with no Recent section and the prefixes `docs:`, `file:` and
`image:`.

**Link:** https://claude.ai/artifact/2kEvachZKtDcHGav1E6vNc (private, published 2026-12-13; slug `0e22b39c-92e5-4f95-833c-102525e51ab1`).

## Decided before the options (John, 2026-12-13)

- No tags and no people for now. The panel leaves room for them as later sections, and draws none.
- Docs search goes through the image-roll server to the documentation server, filtered to
  image-roll's own docs. Passages appear as the query is typed. A row "Ask: <the question>" streams
  a written answer from the documentation server's chat on ⏎, citing the docs it used. Only Ask
  costs tokens.
- A passage opens the doc in the documentation web app, in a new tab.
- With no address for the documentation server set, the Docs section and the Ask row are absent.
  When the server doesn't answer, one line says so.

## Options

- **A. One list: Shots, then Docs, with Ask on top for a question.** (Decided.) One list in a fixed
  order; a section with nothing in it is left out. When the query reads like a question (it starts
  with how, what, why, when, does, can and the like, ends with "?", or has four words or more) the
  Ask row is on top and highlighted. A query that is no question can still be asked from the last
  row of Docs, when Docs found passages.
- **B. Two tabs, Shots and Docs, with Tab to switch.** Ruled out 2026-12-14: a tab hides half the
  results, and Tab no longer moves focus inside the panel.
- **C. A prefix for one kind (`shots:` or `docs:`).** Ruled out as an option 2026-12-14; its idea
  joined A as the prefixes `docs:`, `file:` and `image:`.

## Decision

**A**, with two changes. John's words, 2026-12-14: "6. a. but: we dont need a "recent" section in
the modal, the `docs:` prefix is a nice feature to cut straight to documentation, we can have
`file:` and `image:` to ignore documentation." On `file:` and `image:`: "Same thing, two names".

1. **The layout (decided: A).** Shots, then Docs, with the Ask row on top for a question.
2. **No Recent section.** Nothing typed shows the help alone: "Search by" (what search finds) and
   "Search one kind" (the prefixes), each a list.
3. **The prefixes.** `docs:` lists Docs alone, with the Ask row on top whatever the words; Ask
   leaves the prefix out ("Ask: sharpness"). `file:` and `image:` are two names for the same thing:
   Shots alone, found by everything image-roll knows, with no Docs section and no Ask row. No prefix
   searches both. With no documentation server set, the help lists no prefix (every search is of
   shots), `file:` and `image:` are still read, and `docs:` says "No documentation server is set,
   so there are no docs to search."
4. **The prefix in the field: plain text, no chip.** It is typed and deleted like the rest of the
   query. The field's label says which kind is searched: "Search", "Search docs" or "Search shots",
   and the section headings under it say the same. A chip would be a new part, close to the pill the
   system bans, and would need its own rules for Backspace and for focus.
5. **⌘K's name (decided: a).** "Commands": Search is the other panel.
6. **The two panels' look (decided: a).** One look: the CommandPalette's panel, field, rows,
   highlighted row and foot. Search adds two-line rows.
7. **The highlighted row for a question (decided: a).** The Ask row, so one ⏎ asks.

The page draws A in thirteen states: nothing typed, the question "how is sharpness computed", the
answer while it is written, the answer done, `docs: sharpness`, `image: blurry`, `file: DSCF41`,
"DSCF41", "blurry", "blurry" in all rolls, the documentation server not answering, no
documentation server set, and `docs:` with no documentation server set. Every state is drawn on a
desktop and a 390px phone, the main ones in both themes. `try.html` runs the panel live, prefixes
included, with a switch for the theme and the documentation server's state.

## How it works

1. **Where it shows.** The shortcut bar gains "/ Search"; the side column's foot lists "/ Search"
   above "⌘K Commands". On a phone the top bar gains a "Search" button between Rolls and Commands,
   the panel takes the screen's width, and a Close button stands in for the foot's keys. <kbd>/</kbd>
   types a slash while a field has focus.
2. **A shot row:** the photo at 48 by 32 px, the number and file name in `code`, where it is (the
   roll on all rolls, the group, the time) and its reasons in `caption`, and its state. ⏎ opens it
   in the shot view, on its own roll. The reason searched for is in `ink`, the rest in
   `ink-secondary`.
3. **A passage row:** the doc's title in `body`, its section path in `caption`, the snippet in two
   lines. ⏎ opens the doc at that section in a new tab.
4. **The answer** replaces the list: "Answer from the documentation server", the question, the
   answer in `body` with citations as [1], then "Sources" as rows. Esc stops it while it is written
   and goes back to the results once it is done.
5. **Scope.** On a roll's sheet, shots are searched in that roll; a row "Search all rolls" widens
   the search, with the count of matches it adds. On the roll list every roll is searched.

## The colour

No new colour. The panel is the CommandPalette's: `panel`, `control-border`, `shadow-overlay`, the
highlighted row on `tile` with the 2px `accent` marker. Kept takes `keep`. The documentation
server's failure is one line in `error-ink` with the error glyph, as the system draws every failure.
The prefix takes the field's `ink`, and the label its `ink-secondary`.

Measured on the page (dark, light):

| Pair | Minimum | Ratio |
| --- | --- | --- |
| Rows, `ink` on `panel` | 4.5 | 15.0, 16.6 |
| Headings, places, snippets and the label, `ink-secondary` on `panel` | 4.5 | 7.4, 7.2 |
| The highlighted row, `ink` on `tile` | 4.5 | 13.8, 13.5 |
| A snippet in the highlighted row, `ink-secondary` on `tile` | 4.5 | 6.8, 5.8 |
| The row's marker, `accent` on `tile` | 3 | 8.1, 4.9 |
| Kept, `keep` on `panel` | 4.5 | 10.5, 6.6 |
| The server didn't answer, `error-ink` on `panel` | 4.5 | 9.6, 6.8 |
| The field's border, `control-border` on `panel` | 3 | 3.9, 4.0 |
| The focus ring, `focus` on `panel` | 3 | 8.8, 6.1 |

Every pair is one the gate already measures.

## The words

| Case | The panel says |
| --- | --- |
| The field's label | "Search"; "Search docs" after `docs:`; "Search shots" after `file:` or `image:` |
| The placeholder | The example "how is a shot scored"; "DSCF4127" with no documentation server set |
| Nothing typed | "Search by" and a list: File name: `DSCF4127`. Date: `2026-12-11`. Camera: `X100VI`. Reason or state: Blurry, Soft, Exact duplicate, Kept. A question about image-roll: how is a shot scored. Then "Search one kind" and a list: `docs:` documentation only. `file:` or `image:` shots only, two names for the same. No prefix: shots and documentation. With no documentation server set, the first list alone, without the question |
| A prefix and nothing after it | Type a question or a few words about image-roll. (`docs:`) Type a file name, a date, a camera or a reason. (`file:`, `image:`) |
| `docs:` with no documentation server set | No documentation server is set, so there are no docs to search. |
| Section headings | "Shots in this roll", "Shots in all rolls", "Docs" |
| The Ask row | "Ask: how is sharpness computed", with "Written answer" at its end. After `docs:`, "Ask: sharpness" |
| More than 6 shots | "Show all 15 shots" |
| Matches in other rolls | "Search all rolls", with "3 more matches" at its end |
| The answer | "Answer from the documentation server", the question, the answer; "Writing the answer…" and "Stop" while it is written; "Sources" once it is done |
| The answer didn't arrive | The documentation server stopped answering, so the answer isn't complete. Press ⏎ to ask again. |
| The server doesn't answer | The documentation server didn't answer, so no docs are listed. |
| Nothing found | No shot or doc matches "aprove". After `docs:`: No doc matches "aprove". After `file:` or `image:`, or with no documentation server set: No shot matches "aprove". |
| The foot | ↑↓ Move, ⏎ and the highlighted row's verb (Open shot, Open in a new tab, Ask, Show all, Search all rolls), Esc Close |

## Notes on the drawing

1. **What a shot is found by.** Its file name, its capture date or time, its camera's make and
   model, the reasons the analysis gives today ([analysis.md](../../../../docs/analysis.md) §4 and §5:
   Blurry, Soft, Exact duplicate, Highlights clipped, Shadows crushed), the states Kept and Undecided
   (Rejected on an approved roll), Pick and Video. Eyes closed and other model signals are a later
   plan, so the panel does not offer them.
2. **A prefix** is read only at the start of the query, in any case, with or without a space after
   the colon. Anything else is part of the query.
3. **The passages** are the real words of `docs/analysis.md`, as the documentation server's
   `search_docs` returned them for "how is sharpness computed" on 2026-12-13, filtered to the
   image-roll source. A result is a title, a section path and a snippet. The app flattens a markdown
   table row to "·". The docs' words are not the app's: `analysis.md` says "frame", a word the app
   never writes, so the copy test must leave server-supplied text out.
4. **The answer** is plausible chat output built from the same three sections, not a recorded
   answer. Its wording is the documentation server's, which the label says.
5. **A file name finds no passage.** Semantic search always ranks something, so the server must
   keep only passages above a score, or "DSCF41" would list docs that have nothing to do with it.
6. **A closed roll's shot** that was not kept says Rejected, and its photo is drawn as set aside.
7. **Accessibility for the build:** the field is a `combobox` controlling a `listbox`, as the
   palette; the label changes with the prefix, so a screen reader hears which kind is searched; the
   answer region is `aria-live="polite"` and "Writing the answer…" a `status`.

## What the pick adds to the design system (before any code)

- A new component, **SearchPanel**, built on the CommandPalette's panel, with a README and a preview
  in both themes: the help (two lists), the shot row, the passage row, the Ask row, the answer with
  its sources, the failure line, and the field with each label. Its README holds the prefix rule
  (`docs:`, `file:`, `image:`, plain text, the label that follows) and the question rule for Ask.
- **CommandPalette:** its label becomes "Commands"; its README says how it relates to SearchPanel
  (two keys, one look).
- **ShortcutBar** and **AppShell:** "/ Search", the side column's foot, and the phone's Search
  button.
- The copy joins `frontend/src/lib/copy.ts`; `docs/brand-design.md` §10 gains a numbered call;
  `docs/brand.md` §4 lists this mockup; `docs/frontend.md` §5 gains <kbd>/</kbd>. The server side (a
  search endpoint for shots, a proxy to the documentation server, its address setting) needs an ADR.

## Rounds

- **1, 2026-12-13:** the first options, A, B and C.
- **2, 2026-12-14:** John picked A, without the Recent section and with the prefixes `docs:`,
  `file:` and `image:`, and answered the three side questions (a, a, a). B and C are off the page;
  the page draws the prefixed states, and `try.html` reads the prefixes live.

## How this mockup is built

`index.html` is the page. `proto.js` and `proto.css` hold the panel, written once: the page draws
its stills with `SR.panel(state)` and `try.html` runs it live with `SR.live(host)`. `screen.css`,
`screen.js` and `photos.js` are links to the files in [`../shared/`](../shared/README.md); the shared
files still draw the withdrawn reject state, so this page draws its own shell, header and tiles. In
`try.html` every value read from the address (`theme`, `docs`) is checked against its known values,
and a typed query is escaped before it is shown. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-search
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-search/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` or `dist/try.html` in a browser.
