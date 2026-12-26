# An edit is one document in the catalogue, and it outlives its photo

**Status:** accepted (2026-12-26). Adds to [ADR-0031](0031-renders-and-edits-belong-to-the-original.md) and answers its §3 item 6.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0031 ties an edit to the checksum of an original, and [ADR-0043](0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md) says which one. Open were the table, two tabs, and an edit whose original is deleted.

## 2. Decision

1. **One row holds one edit** as a JSON document with every field, by the original's SHA-256. No key ties it to a file, a shot or a roll. One that changes nothing has no row.
2. **An edit whose original is deleted stays.** Only a person removes an edit.
3. **An edit changes as keep and stars do:** only under review, logged in the same transaction, and taken back by the roll's undo. Saving keeps no shot.
4. **An edit's version is a hash of its document.** A save names the version it was made on, and is refused when another is stored. Saving what is stored already succeeds.
5. **A preset that is gone changes no edit.** The API says that the preset is missing, and the edit can still be saved with it. A preset new to the edit has to fit the photo's camera.
6. A document that cannot be read is an error, and no save replaces it.

## 3. Alternatives

1. **A column for each field.** SQLite would check the ranges, but not the order of a curve's points. The event log needs the document as well.
2. **Delete the edit with its original.** It saves less than 1 kB an edit. The file may still be on a card or in a backup, and the edit can't be made again.
3. **A counter as the version.** It starts again when an edit is removed and made anew, so an old tab could overwrite that.

## 4. Consequences

1. An undo puts the edit's version back too, so a tab that shows that edit can save again.
2. A stored document may lack a later field, which then changes nothing. The field still needs a migration, so that older code refuses the catalogue.
3. A shot ingested as a JPG alone, and later again with its RAW, does not find the JPG's edit.
4. The migration is one-way.
