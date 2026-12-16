# The first Edit view: the design picked

> Purpose: what John picked for the first Edit view (#14) on 2026-12-16, and the two pipeline decisions it settled. Nothing is built yet.

## 1. The look

The mockup is `brand/design-system/mockups/261216-edit-view/`. John picked A for all four questions:

1. The controls sit in a side panel, like the shot detail's.
2. Crop is a mode: R enters it, ⏎ applies, Esc puts it back.
3. `\` shows the original in place at full size.
4. Cancel with unsaved changes leaves at once, with "Discarded N changes" and Undo.

Edit opens with ⇧E, since E opens the large view (call 66). Straighten is left out of the first version.

## 2. The pipeline

1. [ADR-0023](../docs/adr/0023-an-edit-stacks-on-its-original.md): an edited render goes to Immich as its own asset, stacked on the shot's originals with the render as cover. Immich has no way to replace an asset's file, so the render could not take the original's place there.
2. [ADR-0024](../docs/adr/0024-the-first-edit-view-edits-jpg-and-heic.md): the first version edits JPG and HEIC only. RAW development waits for darktable and the matching LUTs.

## 3. Still open, for the build

1. The mockup's smaller rules (edit only in review, saving an edit does not keep the shot, Z per change, no Edit on a video) are confirmed with John before they are coded.
2. The design system gains an EditView, a Slider, a choice group and a pressed Button state before any code.
3. The failure rule for Immich's stack call, and what becomes of an earlier render when a shot is edited again.
