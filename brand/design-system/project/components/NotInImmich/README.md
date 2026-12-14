A note under the SheetHeader of an uploaded or closed roll that names the files immich-go left out of the upload, so Immich does not hold them.

## Use

- It sits between the SheetHeader and the ContactSheet's grid, where a refused decision's InlineError sits, and scrolls with the sheet. `space-3` above it and `space-6` at its sides, `space-3` at both on a phone.
- One panel, drawn like an InlineError without the error: `panel`, a 1px `line` border, `radius-lg` corners, `space-3` of padding above and `space-4` at the sides and below, its lines `space-2` apart.
- **First line:** how many files, in `label` and `ink`: "1 file isn’t in Immich", "14 files aren’t in Immich". No glyph.
- **Then the facts as a list** (Foundations, Lists), in `body` and `ink` with a "•" in `ink-secondary`, and what to do as one line after it: "immich-go left it out of the upload." · "It’s in the library with the other kept files." / "To put it in Immich, upload it from there by hand." The first line, the list and that line sit `space-1` apart, and the files `space-2` below.
- **Then the list, open:** each file's place in the library in IBM Plex Mono (`code`), and what immich-go's log said about it in `caption` and `ink-secondary`, beside the path on a desktop and under it below 640px. A long path breaks anywhere. The paths take the width they need, up to 26rem, and the log's words take the rest and wrap.
- **More than 10 files:** the first 10, then a last line in `caption` and `ink-secondary`, "and 4 more", with a quiet Button, 26px, "Show all 14 files". Its press shows every file and puts focus on the first file it brought into view. The button takes presses 10px above and below itself on a phone, 44px in all.
- It has no Dismiss: the fact does not change. It is a `section` named "Files not in Immich", not a `status` or an `alert`: nothing changed while the reader watched, so nothing is announced.

## The colour

Plain information, in `ink` and `ink-secondary`, with no glyph. Nothing failed: the upload finished cleanly and the file is safe in the library. `error-ink` means something failed, `notice` means work under way, `keep` means a kept shot and `accent` the main action, so none of them fits. The note never says "warning".

| Pair | Needs | Dark | Light |
| --- | --- | --- | --- |
| The lines, `ink` on `panel` | 4.5 | 15.01 | 16.65 |
| The log's words, `ink-secondary` on `panel` | 4.5 | 7.42 | 7.15 |
| "Show all 14 files" hovered, `ink` on `tile` | 4.5 | 13.78 | 13.48 |
| The focus ring on `panel` | 3.0 | 8.83 | 6.05 |

Each is a pair the gate already measures. The note's edge, `line` on `canvas`, is a divider and has no minimum.

## States

| Case | First line | The list, then what to do | Each file |
| --- | --- | --- | --- |
| None left out, or the upload not recorded yet | No note | | |
| 1 file | "1 file isn’t in Immich" | "immich-go left it out of the upload." · "It’s in the library with the other kept files." / "To put it in Immich, upload it from there by hand." | `library/2026/12/11/NOTES.TXT` and "discovered unknown file: useless file" |
| 14 files | "14 files aren’t in Immich" | "immich-go left them out of the upload." · "They’re in the library with the other kept files." / "To put one in Immich, upload it from there by hand." | The first 10, then "and 4 more" and "Show all 14 files" |
| Uploaded, not in the library yet | "1 file isn’t in Immich" | "immich-go left it out of the upload." · "It goes into the library with the other kept files when the roll is closed." · "The list gives its path in the roll." / "Once it’s there, upload it by hand to put it in Immich." | The path in the roll, `DCIM/100_FUJI/NOTES.TXT`, and the log's words |

With several files not in the library yet the list reads "immich-go left them out of the upload." · "They go into the library with the other kept files when the roll is closed." · "The list gives their paths in the roll." / "Once they’re there, upload one by hand to put it in Immich."

## Never

A Dismiss, a glyph, `error-ink`, `notice` or `accent`. A `role="alert"` or a live region. The list closed behind a button: the pick was the list open.

## You provide

The roll's files not in Immich, from the API's `not_in_immich`: each one's path in the roll, its place in the library or none yet, and what the log said.
