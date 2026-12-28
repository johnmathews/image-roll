# A turn comes before the rest of the shape

**Status:** accepted (2026-12-28). Adds a field to the document of [ADR-0046](0046-an-edit-is-one-document-in-the-catalogue.md) and to the shape of [ADR-0045](0045-one-shape-in-the-raws-frame.md).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A camera that points down can record the wrong orientation, so a portrait lies on its side. The owner wants one key that turns it, crop included.

## 2. Decision

1. **The edit has `turn`,** 0 to 3 quarter turns clockwise. It is part of the shape, so alone it reads the JPG or HEIC.
2. **The file is turned first.** The crop, the ratio, the straightening and the perspective hold for the photo as it is seen after that. "Vertical" stays vertical on the screen.
3. **A press turns the whole picture.** The crop turns with the photo and the two leans change places, so the same part stays. Four presses give the same document.
4. **`frame`, `place` and all sizes are those before the turn,** in the API and in `cut`. So they do not change with the edit.
5. **The picture of a turned shape is worked out unturned, and then turned.** Rounding would else leave out a pixel at another side. A turn alone copies pixels.
6. **The server turns the edit it has stored.** The request names no version, so of two quick presses none is lost.
7. **The version of an edit leaves out a turn of 0.** Edits from before keep their version and their pictures.

## 3. Alternatives

| Alternative | Why not |
| --- | --- |
| Turn last, after the crop | Vertical and Horizontal would work sideways on the screen |
| Write the EXIF orientation | An original is never written |
| Let `straighten` go to 360° | It makes the crop smaller and mixes pixels |
| Send the turned document with its version | The second of two quick presses would be refused |

## 4. Consequences

1. Changing the order changes saved pictures.
2. A mirrored photo can't be put right.
3. The catalogue moves to schema 15, and an older release refuses it.
4. Whoever draws a crop has to turn the frame first.
