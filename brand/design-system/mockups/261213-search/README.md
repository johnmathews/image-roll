# Search with /

**Question:** how the search panel that <kbd>/</kbd> opens lays out shots and docs together, and how it
sits beside ⌘K's CommandPalette. The panel finds shots by what image-roll already knows (file name,
capture date and time, camera make and model, the analysis's reasons, the states), in the current
roll or in all rolls, and passages of image-roll's own docs through the documentation server, with
a row that asks the documentation server's chat for a written answer. Stays as it is: the sheet,
the shot view, and the CommandPalette's commands and rolls.

**Status:** open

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

The owner answers by letter.

- **A. One list: Shots, then Docs, with Ask on top for a question.** One list in a fixed order; a
  section with nothing in it is left out. When the query reads like a question (it starts with how,
  what, why, when, does, can and the like, ends with "?", or has four words or more) the Ask row is
  on top and highlighted. A query that is no question can still be asked from the last row of Docs,
  when Docs found passages. Cost: a query that finds both, such as "blurry", puts the docs below
  the shots.
- **B. Two tabs, Shots and Docs, with Tab to switch.** Each tab shows its count ("Shots 15",
  "Docs 4"). The panel opens on Docs for a question and on Shots otherwise; the Ask row is Docs'
  first row. Cost: a tab hides half the results, Tab no longer moves the browser's focus inside the
  panel, and the tabs are a new part for the system.
- **C. A prefix for one kind.** With no prefix the panel is A's list. `docs:` lists Docs alone with
  Ask on top whatever the words; `shots:` lists Shots alone. A hint under the field names both.
  Cost: a syntax to remember, for a narrowing that A's sections mostly give already.

Recommended: **A.** No key and no syntax to learn, the order never changes, and a question gets its
answer in one ⏎ while the passages stay in view under the Ask row.

A is drawn in nine states: nothing typed (recent searches and a "Search by" list), the question "how
is sharpness computed" with passages and Ask, the answer while it is written, the answer done with
its sources, "DSCF41", "blurry", "blurry" in all rolls, the documentation server not answering, and
no documentation server set. B and C are drawn in three states each. Every state is drawn on a
desktop and a 390px phone; the main ones in both themes. `try.html` runs the panel live, with a
switch for the option, the theme and the documentation server's state.

## The same in every option

1. **Two keys, one look.** <kbd>/</kbd> opens Search, <kbd>⌘K</kbd> opens the CommandPalette.
   They are two panels with the palette's one look (panel, field, rows, highlighted row, foot);
   Search adds two-line rows. ⌘K keeps its commands and its Go to rolls, and its label becomes
   "Commands" (question 1).
2. **Where it shows.** The shortcut bar gains "/ Search"; the side column's foot lists "/ Search"
   above "⌘K Commands". On a phone the top bar gains a "Search" button between Rolls and Commands,
   the panel takes the screen's width, and a Close button stands in for the foot's keys. <kbd>/</kbd>
   types a slash while a field has focus.
3. **A shot row:** the photo at 48 by 32 px, the number and file name in `code`, where it is (the
   roll on all rolls, the group, the time) and its reasons in `caption`, and its state. ⏎ opens it
   in the shot view, on its own roll. The reason searched for is in `ink`, the rest in
   `ink-secondary`.
4. **A passage row:** the doc's title in `body`, its section path in `caption`, the snippet in two
   lines. ⏎ opens the doc at that section in a new tab.
5. **The answer** replaces the list: "Answer from the documentation server", the question, the
   answer in `body` with citations as [1], then "Sources" as rows. Esc stops it while it is written
   and goes back to the results once it is done.
6. **Scope.** On a roll's sheet, shots are searched in that roll; a row "Search all rolls" widens
   the search, with the count of matches it adds. On the roll list every roll is searched.

## The colour

No new colour. The panel is the CommandPalette's: `panel`, `control-border`, `shadow-overlay`, the
highlighted row on `tile` with the 2px `accent` marker. Kept takes `keep`. The documentation
server's failure is one line in `error-ink` with the error glyph, as the system draws every failure.
B's open tab takes `tile` and an `accent` marker along its foot ("this is where you are").

Measured on the page (dark, light):

| Pair | Minimum | Ratio |
| --- | --- | --- |
| Rows, `ink` on `panel` | 4.5 | 15.0, 16.6 |
| Headings, places and snippets, `ink-secondary` on `panel` | 4.5 | 7.4, 7.2 |
| The highlighted row, `ink` on `tile` | 4.5 | 13.8, 13.5 |
| A snippet in the highlighted row, `ink-secondary` on `tile` | 4.5 | 6.8, 5.8 |
| The row's marker, `accent` on `tile` | 3 | 8.1, 4.9 |
| Kept, `keep` on `panel` | 4.5 | 10.5, 6.6 |
| The server didn't answer, `error-ink` on `panel` | 4.5 | 9.6, 6.8 |
| The field's border, `control-border` on `panel` | 3 | 3.9, 4.0 |
| The focus ring, `focus` on `panel` | 3 | 8.8, 6.1 |
| B's open tab's marker, `accent` on `panel` | 3 | 8.8, 6.1 |

Every pair is one the gate already measures.

## The words

| Case | The panel says |
| --- | --- |
| Label and placeholder | "Search", and the example "how is a shot scored"; "DSCF4127" with no documentation server set |
| Nothing typed | "Recent" and the last three searches of this browser, then "Search by" and a list: File name: `DSCF4127`. Date: `2026-12-11`. Camera: `X100VI`. Reason or state: Blurry, Soft, Exact duplicate, Kept. A question about image-roll: how is a shot scored |
| Section headings | "Shots in this roll", "Shots in all rolls", "Docs" |
| The Ask row | "Ask: how is sharpness computed", with "Written answer" at its end |
| More than 6 shots | "Show all 15 shots" |
| Matches in other rolls | "Search all rolls", with "3 more matches" at its end |
| The answer | "Answer from the documentation server", the question, the answer; "Writing the answer…" and "Stop" while it is written; "Sources" once it is done |
| The answer didn't arrive | The documentation server stopped answering, so the answer isn't complete. Press ⏎ to ask again. |
| The server doesn't answer | The documentation server didn't answer, so no docs are listed. |
| Nothing found | No shot or doc matches "aprove". With no documentation server set: No shot matches "aprove". |
| The foot | ↑↓ Move, ⏎ and the highlighted row's verb (Open shot, Open in a new tab, Ask, Show all, Search all rolls, Search), Esc Close; B adds Tab and the other tab's name |

## Notes on the drawing

1. **What a shot is found by.** Its file name, its capture date or time, its camera's make and
   model, the reasons the analysis gives today ([analysis.md](../../../../docs/analysis.md) §4 and §5:
   Blurry, Soft, Exact duplicate, Highlights clipped, Shadows crushed), the states Kept and Undecided
   (Rejected on an approved roll), Pick and Video. Eyes closed and other model signals are a later
   plan, so the panel does not offer them.
2. **The passages** are the real words of `docs/analysis.md`, as the documentation server's
   `search_docs` returned them for "how is sharpness computed" on 2026-12-13, filtered to the
   image-roll source. A result is a title, a section path and a snippet. The app flattens a markdown
   table row to "·". The docs' words are not the app's: `analysis.md` says "frame", a word the app
   never writes, so the copy test must leave server-supplied text out.
3. **The answer** is plausible chat output built from the same three sections, not a recorded
   answer. Its wording is the documentation server's, which the label says.
4. **A file name finds no passage.** Semantic search always ranks something, so the server must
   keep only passages above a score, or "DSCF41" would list docs that have nothing to do with it.
5. **A closed roll's shot** that was not kept says Rejected, and its photo is drawn as set aside.
6. **Accessibility for the build:** the field is a `combobox` controlling a `listbox`, as the
   palette; the answer region is `aria-live="polite"` and "Writing the answer…" a `status`. B's tabs
   are a `tablist`.

## Questions beside the option

1. **⌘K's name.** (a) "Commands", recommended: Search is the other panel. (b) Keep "Search and
   commands".
2. **The two panels' look.** (a) One look, recommended: one kind of overlay in the app. (b) A look of
   its own for Search, wider, to give snippets more room.
3. **The highlighted row for a question.** (a) The Ask row, recommended: a question asks for an
   answer. (b) The first passage, with Ask one ↑ away, so no ⏎ costs tokens by habit.

## What the pick adds to the design system (before any code)

- **Every option:** a new component, SearchPanel, built on the CommandPalette's panel, with a README
  and a preview in both themes (shot row, passage row, Ask row, answer, the failure line); the
  CommandPalette's README gains the relation and its new label; ShortcutBar and AppShell gain
  "/ Search" and the phone's Search button; the copy joins `frontend/src/lib/copy.ts`;
  `docs/brand-design.md` §10 gains a numbered call; `docs/brand.md` §4 lists this mockup. The
  server side (a search endpoint for shots, a proxy to the documentation server, its address
  setting) needs an ADR.
- **B:** a tab part in the system, with its states.
- **C:** the hint line and the prefix rule in SearchPanel's README.

## Decision

Pending.

## Rounds

- **1, 2026-12-13:** the first options, A, B and C.

## How this mockup is built

`index.html` is the page. `proto.js` and `proto.css` hold the panel, written once: the page draws
its stills with `SR.panel(state)` and `try.html` runs it live with `SR.live(host)`. `screen.css`,
`screen.js` and `photos.js` are links to the files in [`../shared/`](../shared/README.md); the shared
files still draw the withdrawn reject state, so this page draws its own shell, header and tiles. In
`try.html` every value read from the address is checked against its known values, and a typed query
is escaped before it is shown. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-search
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-search/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` or `dist/try.html` in a browser.
