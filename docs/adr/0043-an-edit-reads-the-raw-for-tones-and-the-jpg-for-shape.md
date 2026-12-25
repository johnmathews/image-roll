# An edit reads the RAW for tones and the JPG for shape

**Status:** accepted (2026-12-25). Supersedes [ADR-0024](0024-the-first-edit-view-edits-jpg-and-heic.md), and settles which file an edit belongs to under [ADR-0031](0031-renders-and-edits-belong-to-the-original.md).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0024 limited the first Edit view to JPG and HEIC, for lack of RAW development. That exists now, and a preset's LUT is fitted to RAW renders. On a JPG it would act on top of the camera's look.

A RAW render takes about 30 s on the server, so a photo that is only cropped should not wait for one.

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
3. Shape is kept as fractions of the picture, so it holds for either file.
4. A preset is offered only for the camera and the recipe its LUT was fitted to.

## 3. Alternatives

1. **Always the RAW.** Each crop would wait for a render, and lose the camera's look.
2. **Always the rendered file.** Presets would be wrong.

## 4. Consequences

1. The first change of a tone also changes the look, from the camera's to the RAW's, which is darker and flatter without a LUT ([render.md](../render.md) §3). What a RAW without a preset starts from waits for John's pick from a mockup.
2. The two files may not lie exactly on one another. That is to be measured.
3. Something other than a person has to start renders, which [render.md](../render.md) §6 left open. That needs its own decision.
