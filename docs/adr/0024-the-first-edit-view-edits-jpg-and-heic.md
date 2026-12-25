# The first Edit view edits JPG and HEIC only

**Status:** superseded by [ADR-0043](0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md) (2026-12-25). It was accepted on 2026-12-16, and nothing was built on it.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The README's render pipeline starts from the RAW where there is one, developed with darktable-cli, then a matching LUT per camera ("Editing uses the RAW if there is one"). Decision 9, darktable as the RAW engine, is still Proposed, and no matching LUT exists. A preview in the browser that matched a darktable render would need that pipeline first.

Every real roll so far is RAW+JPG pairs, so every shot has a rendered file. John chose JPG and HEIC for the first version (2026-12-16, the Edit view mockup).

## 2. Decision

1. The first Edit view edits a shot's rendered file: its JPG, or its HEIC. The preview and the final render read the same file.
2. A shot with no rendered file, a RAW alone, shows Edit switched off, with the reason.
3. An edit list records the checksum of the file it was made on.
4. RAW development comes later, with its own decision. It replaces this rule for the shots it covers.

## 3. Consequences

1. The camera's own rendering is the starting point, so an edit has about one stop of headroom in the highlights and shadows, not a RAW's.
2. The README's line "Editing uses the RAW if there is one" holds for a later version, and says so.
3. A video has no Edit, as before (README decision 12).
