# Renders and edits belong to the original's checksum

**Status:** accepted (2026-12-23). Nothing is built yet: the render stage is #94 and the Edit view is #14.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

[ADR-0023](0023-an-edit-stacks-on-its-original.md) says the catalogue keeps each edit list, so a render can always be made again. Retirement breaks that for an edit list tied to a shot. When a finished roll is swept, or a roll under review is removed, `Catalogue._retire` deletes the roll's analysis results, events, files, shots and the roll itself.

Two tables survive:

- `retired_rolls`: the roll's name, source, times, outcome and counts. It counts the shots and names none.
- `retired_files`: each file's path, size, SHA-256, kind, format, fate and times, and its `library/` path if it was archived.

A row that refers to a shot would block the retirement or be deleted with the shot. The SHA-256 is still there afterwards, for the kept original in `library/` too. No edits exist yet, so nothing has been lost.

## 2. Decision

1. An edit list is identified by the SHA-256 of the original it was made on. [ADR-0024](0024-the-first-edit-view-edits-jpg-and-heic.md) already records that checksum.
2. A render is identified by the original's SHA-256 and the recipe that made it.
3. Neither is identified by a shot, a file row or a roll, and retiring a roll deletes no edit list.

## 3. Consequences

1. Two originals with the same bytes share an edit. The live catalogue holds content once, sidecars aside, so this mostly means the same photo ingested again after its roll was removed. It gets its edit back.
2. The RAW and the JPG of one shot have different checksums, so an edit belongs to one of them.
3. A changed recipe makes another render. The recipe's identity has to tell engine versions apart, because their output differs ([ADR-0032](0032-darktable-renders-raw-files.md)).
4. Cached render files are rebuildable from the original and the recipe. They are never the only copy of anything, so clearing the cache loses time and no work.
5. An edit list can't be rebuilt. It lives in the catalogue, and the catalogue's backup covers it.
6. The Edit view (#14) designs the table, and decides what happens to an edit list whose original is deleted.
