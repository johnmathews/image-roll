# An edit reads the RAW for tones and the JPG for shape

**Status:** accepted (2026-12-25). Supersedes [ADR-0024](0024-the-first-edit-view-edits-jpg-and-heic.md), and settles which file an edit belongs to under [ADR-0031](0031-renders-and-edits-belong-to-the-original.md).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0024 limited the first Edit view to JPG and HEIC, for lack of RAW development. That exists now, and presets are fitted to its renders. A render takes about 30 s, so a photo that is only cropped should not wait for one.

John, 2026-12-25: "the RAW when a preset is used or the file has adjustments like exposure or contrast. crops and perspective are fine for jpegs."

## 2. Decision

"Rendered file" means the shot's JPG or HEIC.

| The shot has | Only its shape changes | A preset, or its tones change |
| --- | --- | --- |
| a RAW and a rendered file | the rendered file | the RAW |
| a RAW alone | the RAW | the RAW |
| a rendered file alone | the rendered file | the rendered file, and no preset |

1. **Shape** is crop, straightening and perspective. **Tones** are exposure, contrast, a curve, and black and white points.
2. A shot has one edit list. It belongs to the checksum of the shot's RAW, or of its rendered file when it has no RAW. It also names the file it reads.
3. **A shot has one shape, and both files share it** (John, 2026-12-25). It marks the same part of the scene in each, also where the camera cropped the JPG and the RAW holds more. The originals stay whole.
4. A preset is offered only for the camera and the recipe its LUT was fitted to.
5. A RAW without a preset starts from the LUT fitted to the exports with no preset, which is Lightroom's default look. Where none fits, it starts from the plain render (John, 2026-12-26).

## 3. Alternatives

1. **Always the RAW.** Each crop would wait for a render.
2. **Always the rendered file.** Presets would be wrong.

## 4. Consequences

1. The first change of a tone also changes the look, from the camera's to the RAW's ([mockup](../../brand/design-system/mockups/261226-edit-raw-and-presets/README.md)).
2. Equal fractions of the two files are not always the same part of the scene. How they lie on one another is to be measured.
3. Something other than a person has to start renders, which [render.md](../render.md) §6 left open. That needs its own decision.
