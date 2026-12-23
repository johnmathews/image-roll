# The matching LUT tool (W8)

2026-12-23. `image-roll lut fit` learns how to turn image-roll's render into Lightroom's, and `image-roll lut report` measures the result on photos the fit has not seen (#94). [docs/matching.md](../docs/matching.md) describes both, with the figures. John's exports do not exist yet, so the camera's own JPG stood in for Lightroom's. Nothing here says how close image-roll comes to Lightroom.

## 1. The finding that has to be settled before the fit

The recipe leaves darktable's exposure step to its defaults, and those undo the exposure compensation set on the camera. It showed as one photo that bent every LUT it was fitted into.

- That photo was taken at -1 EV. It rendered 0.66 stops brighter than its JPG, and 0.69 stops darker with the setting off.
- One LUT cannot follow both kinds of photo.
- `lut fit` now fits the others without each photo in turn and names one that does not agree.
- The recipe was not changed. That is a decision, and it means new renders.

## 2. What the pass mark does not see

1. Every damage tried on a large part of a photo failed: no matching LUT, another look, 0.3 stops darker, one kind of colour on a tenth of the photo.
2. Damage on less than 5% of a photo can pass, because the mark looks at the 95th percentile. A face can be that small.
3. A second look was added: a photo that passes with one place or one kind of colour off by more than 5 is marked. Skin on 1.3% of a photo at half its colour still gets through without a mark, at 4.8.

## 3. Noise

Noise hardly bends the fit up to ISO 6400. It does raise the figures: from about ISO 6400 a good match can fail on noise alone. The report says when only noise is left, and the verdict stays strict. The advice is to use photos at ISO 1600 or lower.

## 4. What was tried and dropped

1. **One large solve.** The table for 33 steps did not settle in 1,000 steps. Fitting 9, then 17, then 33 does, in about 12 seconds.
2. **Reading a whole TIFF at once.** It peaked near 2 GB. Reading in parts and working in bands brought fifteen 40-megapixel pairs to 597 MB, inside a container limited to 700 MB.
3. **Averaging evidence over 3 by 3 pixels.** No real difference, so it went.

## 5. How the tests were tested

A script broke twenty guards, one at a time. Two were not noticed at first, the rule about edges and the one about clipped colours, and got sharper tests. After that a test failed for every one.

## 6. Open

1. Whether the recipe keeps undoing exposure compensation.
2. Whether a photo that passes with a mark should fail.
3. The first fit to real exports.
