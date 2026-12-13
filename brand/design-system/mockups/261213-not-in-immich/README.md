# Files that are not in Immich

**Question:** where an uploaded or closed roll says which of its files immich-go left out of the
upload, so that Immich does not hold them ([ADR-0014](../../../../docs/adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md)).
Each such file is in the library with the roll's other kept files. The owner uploads it to Immich
by hand from there, or leaves it. Stays as it is: the roll list's states, the closed roll's result
line, the sheet, the shot view, and the API's `not_in_immich` ([api.md](../../../../docs/api.md) §4.2.2).

**Status:** decided (2026-12-13): B, a note under the header with the list open. The owner chose "B: note under the header".

**Link:** https://claude.ai/artifact/28tw21UuFqsZsbqpsx1HHA (private, published 2026-12-13).

## Options

The owner answers by letter.

- **A. A line under the result, in the header.** The closed roll's result line gains a paragraph
  in `body` and `ink`. One file is named at once in a list of one. Two or more sit behind a
  secondary Button, "Show 14 files" (`aria-expanded`), that opens the list in place. Cost: one press
  to see which files when there are several, and the header grows while the list is open.
- **B. A note of its own, under the header.** A note on `panel` with a `line` border sits between
  the header and the sheet, where a refused decision's message sits. Its first line, in `label`,
  says how many files, and the list is open. No Dismiss: the fact does not change. Cost: the note
  takes the top of the sheet every time the roll opens, about 130px for one file and 330px for ten,
  more on a phone.
- **C. A line in the roll list, and the fact on each shot.** The roll's row gains a third line,
  "1 file not in Immich". Each shot that holds such a file says "Not in Immich" under its state, and
  the shot view's Files list says it beside the file with the log's words and the library path.
  Cost: no one place lists the files. With 14 they are spread over the sheet, and on a phone the
  roll list is behind "Rolls", so the tiles are the only sign.

Recommended: **A.** The roll says it once, where the roll already says what became of its files,
so the result line and this line read as one account. It is calm when there is nothing to do and
one press from the whole list when there is.

Each option is drawn in four states, desktop and phone, dark and light: none (nothing shown), one
file (the real `NOTES.TXT` of 2026-12-13), 14 files, and a long reason. A also draws 14 files
opened and the roll uploaded before its archive (`library_path` null).

## The colour

Plain information: `ink` for the line, `ink-secondary` and `caption` for what the log said, and
no glyph. Nothing failed: the upload finished cleanly and the file is safe in the library. A
meaningful colour means one thing ([brand design](../../../../docs/brand-design.md) §4.1), and none
fits: `error-ink` means something failed, `notice` means work under way (call 56), `keep` means a
kept shot, and `accent` the main action. The paths are in `code`, as the system shows every path.
The line does not say "warning".

Measured on the page (dark, light):

| Pair | Minimum | A | B | C |
| --- | --- | --- | --- | --- |
| The line, `ink` | 4.5 | 15.8, 15.3 on `canvas` | 15.0, 16.6 on `panel` | 13.8, 13.5 on `tile` ("Not in Immich" on a tile) |
| The log's words, `ink-secondary` | 4.5 | 7.8, 6.6 on `canvas` | 7.4, 7.2 on `panel` | 7.4, 7.2 on `panel` (the shot view) |
| The row's line, `ink-secondary` | 4.5 | | | 7.4, 7.2 on `panel`; 6.8, 5.8 on `tile` (the current row) |
| A button's border, `control-border` | 3 | 4.1, 3.6 on `canvas` | | |
| A quiet button's hover, `ink` on `tile` | 4.5 | | 13.8, 13.5 | |
| The focus ring, `focus` | 3 | 9.3, 5.5 on `canvas` | 8.8, 6.1 on `panel` | |

Every pair is one the gate already measures. The question proposes no colour.

## The words

Every option uses the same three sentences: what happened, what is safe, what to do.

| Case | The line says |
| --- | --- |
| Count 0, or `not_in_immich` null (before the upload is recorded) | Nothing |
| 1 file | 1 file isn't in Immich: immich-go left it out of the upload. It's in the library with the other kept files. To put it in Immich, upload it from there by hand. |
| 14 files | 14 files aren't in Immich: immich-go left them out of the upload. They're in the library with the other kept files. To put one in Immich, upload it from there by hand. |
| Uploaded, `library_path` null | 1 file isn't in Immich: immich-go left it out of the upload. It goes into the library with the other kept files when the roll is closed. Once it's there, upload it by hand to put it in Immich. The list gives the path in the roll. |
| More than 10 | The first 10, then "and 4 more" with the quiet Button "Show all 14 files". The API gives every file, so the app can show them all |
| Each file | `library/2026/12/11/NOTES.TXT` in `code`, and beside it on a desktop, under it on a phone, the log's words in `caption` and `ink-secondary`: "discovered unknown file: useless file" |
| B's first line | "1 file isn't in Immich" or "14 files aren't in Immich", in `label` |
| C's row and tile | "1 file not in Immich", "14 files not in Immich" in the row; "Not in Immich" on the tile; "Not in Immich. Upload it by hand from `<library path>`" in the shot view |

## Notes on the drawing

1. **The data.** One file: `DCIM/100_FUJI/NOTES.TXT`, "discovered unknown file: useless file",
   the real example of 2026-12-13. 14 files: a card copied whole because it had no `DCIM` folder
   (W25): the camera's `ACTIVITY/*.LOG`, `FFDB/*.DB` and `FFDB/FFXFER.DAT`, three `.BRAW` clips in a
   container Immich does not take, and the banned names `._DSCF4127.JPG` and `Thumbs.db`. A long
   reason: an `.MXF` proxy with a 150-character reason. The immich-go reasons other than "useless
   file" are plausible wording, not taken from a real log.
2. **How a long list happens.** Under keep or nothing ([ADR-0013](../../../../docs/adr/0013-keep-or-nothing.md))
   a file reaches the upload only when its shot is marked keep, so 14 means the reviewer kept 14
   shots of shape `other`, or the roll was promoted with `keep_all`. One or two is the usual case.
3. **The result line's count.** "Uploaded 17 shots to Immich" is `counts.kept`, which counts the
   shot of a file not in Immich as kept (api.md §4.2.2 item 3). The next sentence corrects it. The
   build can leave the result line as it is.
4. **The uploaded roll.** Between the upload and the archive the not-kept shots still have their
   photos, and `library_path` is null: the line says where the file goes and the list gives its path
   in the roll.
5. **Accessibility for the build.** A: the Button carries `aria-expanded` and `aria-controls`, and
   focus stays on it when the list opens. B: the note is a `section` with an accessible name, not a
   `status` or an `alert`: nothing changed while the reader watched. No option announces anything.

## What the pick adds to the design system (before any code)

- **A:** ApproveRoll's README and preview gain the line and its list as a part of the result, with
  the open and closed states and the copy. No new component.
- **B:** a new part of the ContactSheet (a note drawn like an InlineError without the error), with
  a README and a preview in both themes, and the copy.
- **C:** RollList gains a third line, ShotTile a caption line, and ShotDetail a part of its Files
  list, each in its README and preview, and the copy.
- **Every option:** the copy joins `frontend/src/lib/copy.ts`; `docs/brand-design.md` §10 gains a
  numbered call for where the files are named and why they take no meaningful colour; `docs/brand.md`
  §4 lists this mockup.

## Decision

**B**, a note of its own under the header with the list open. The owner's words, 2026-12-13:
"B: note under the header". It became calls 60 and 61 of
[docs/brand-design.md](../../../../docs/brand-design.md) §10, and the design system's NotInImmich
component (`project/components/NotInImmich/`). Built in the app as `NotInImmich.vue`
([docs/frontend.md](../../../../docs/frontend.md) §12).

## Rounds

- **1, 2026-12-13:** the first options, A, B and C.

## How this mockup is built

`index.html` is the page. `screen.css`, `screen.js` and `photos.js` are links to the files in
[`../shared/`](../shared/README.md). The shared files still draw the withdrawn reject state, so this
page draws its own shell, header and tiles, with every shot not kept set aside. Build and render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261213-not-in-immich
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261213-not-in-immich/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```

Open `dist/preview.html` in a browser.
