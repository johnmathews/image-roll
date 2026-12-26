# A shot has one shape, measured in the RAW's frame

**Status:** accepted (2026-12-26). Carries out [ADR-0043](0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md) §2 item 3 and answers its §4 item 2.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The browser and the server must cut the same picture, from JPG and RAW. The camera can crop or zoom its JPG and corrects the lens itself.

## 2. Decision

1. **The frame is the RAW's picture,** or that of the shot's only file. By definition the JPG or HEIC lies in its middle, as large as it fits, so a shape on it never moves.
2. **What is measured is how the RAW lies beside it.** Cameras crop and zoom about the middle, so only the size is unknown. It can refuse. A wrong place is never used. What the app does then is open (#14).
3. **The document keeps the crop as a hand drew it.** Its ratio and the nearest crop with no empty corner are worked out.
4. **No crop means the camera's edge,** on both files. A crop of the whole frame can be larger.
5. **The JPG and the RAW mirror one another.** A crop stays inside the turned JPG on both. `beyond_camera` marks one that a hand drew further, on the RAW. It has the RAW's room, and the JPG cuts it.
6. **Perspective is what aiming the camera elsewhere would have done,** for a lens of 35 mm. At 100 it is 33°.

## 3. Alternatives

1. **The JPG's frame.** A larger crop would need shares outside 0 to 1.
2. **Measure the JPG in the RAW.** A crop made on the JPG would move when the RAW comes.
3. **Save the crop on screen.** Its old size would be lost.
4. **Always the largest crop.** A square in the middle would jump aside.
5. **No `beyond_camera`.** On a turned photo a hand could not place a crop past the JPG.
6. **The mockup's perspective.** At 50, walls come out at 84.5°.

## 4. Consequences

1. Changing one of these formulas changes saved pictures.
2. Another focal length gives slightly wrong shapes.
3. A zoom made in the camera is not in the sizes. The RAW then has no room outside the JPG.
4. Beside a turned, cropped JPG the RAW shows less than it can.
