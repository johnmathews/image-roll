# An edit stacks on its original in Immich

**Status:** accepted (2026-12-16). Nothing is built yet: the Edit view is #14.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The first Edit view (#14) changes exposure, contrast and crop. Edits never change an original (the README's "Edits (non-destructive)" and `CLAUDE.md` rule 1): the server renders a new JPEG from the original and the edit list. Something has to decide what Immich holds afterwards.

Immich's API (v3.4.3, `open-api/immich-openapi-specs.json`) has no way to replace an asset's file. Its own editor only crops, rotates and mirrors. immich-go v0.32.0 stacks a RAW with its JPEG and has no notion of an edited render. Three ways were open: the render beside the original as a separate asset, in one stack with the original, or in place of the original, with the original kept only in `library/`.

John chose the stack, with the edit on top (2026-12-16, the Edit view mockup).

## 2. Decision

1. An edited shot's render goes to Immich as an asset of its own, stacked with the shot's original assets, with the render as the stack's cover.
2. The originals go to Immich unchanged, as today, and stay in `library/`. Two copies of every original remain: Immich's and `library/`'s.
3. The render carries the roll's tag, `image-roll/<roll>`, like every asset an upload adds ([ADR-0018](0018-every-upload-is-tagged-with-its-roll.md)).
4. The catalogue keeps each edit list, and the original stays in `library/`, so a render can always be made again. Clearing a roll's tag in Immich (ADR-0018) removes the render with the originals, and no edit is lost.

## 3. Consequences

1. The render is a new kind of file: the catalogue records it, its edit list and the original it was made from. Where the render file is kept on disk is decided when it is built.
2. Making the stack needs Immich's stacks API after the upload, since immich-go does not do it. A failure rule for that call is decided when it is built.
3. What happens to an earlier render when a shot is edited again is decided when it is built.
4. Immich's timeline shows the edit, and the original is one click away in the stack.
