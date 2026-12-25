# A preset's look in Python (W19)

2026-12-25. The server can now make a finished picture from a render: the photo's own change, a person's exposure and contrast, the LUT and the preset's look (#14). Nothing calls it yet. [presets.md](../docs/presets.md) §7.6 says how it works.

## 1. Choices

1. **A package of its own, `image_roll.edit`.** It needs the look's model from `catalogue.look` and the LUT tools, and `lut` stays free of the catalogue's look.
2. **One file of cases holds the two formulas together.** Vitest writes `tests/fixtures/look-cases.json` from the TypeScript and fails when it differs. pytest reads the same file.
3. **A person's exposure and the rule's are one change.** Of the 65,536 values, a rule's +0.6 stops and then a person's -0.6 left 54,536 apart. In one step all of them stay.
4. **The points are no table here.** The browser has one entry for each of its 256 tones. At those tones the server gives the same, and between them it follows the formula of ADR-0042, so a black point cuts at its own place.

## 2. What was measured

1. **The gap** is 1e-16 at most over 5,000 looks drawn by chance, at 256 tones each. The file has six places, so its tests allow half of the sixth.
2. **A picture of 7728 x 5152** takes 4 s on an M2 Max, with a peak of 623 MB beyond the interpreter, the input included.
3. **The first cases had gaps.** The first version of this entry said that all but one of 56 single changes failed a test. The independent review then found four that passed: the upper edge for a point, the darkest tone as a floor for the lightest and the lightest as a ceiling for the darkest, and the rounding of a brightness. The cases had none that reached them.
4. **After the review** 7 looks and 3 pictures were added, two looks were moved nearer to the edge, and every minimum, maximum, edge and rounding of both formulas was changed in turn: 92 changes. 70 fail on the shared cases alone. The other 22 move no value over the 5,000 looks, such as a clip of what is never out of range.
5. **Memory with a rule.** The first test had no rule, so it missed the two figures that a rule goes by. They take 28 bytes for each pixel of the reduced picture. A picture of 2000 x 3837 is not reduced and takes 203 MiB for them, and one of 40 megapixels 66.

## 3. On the way

JavaScript's `toFixed(4)` takes 1/32 up and Python's `round` takes it down. The sliders' table has 16 such values, so with `round` the two formulas would have been up to 0.025 tones apart.

## 4. Open

The browser reads where a photo's tones end from its reduced picture. The server reads the full one unless it is given the browser's ends, and on Lightroom's exports the two were up to 9 tones apart. Whatever renders an edit has to pass on the ends that the screen had.
