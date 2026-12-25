# Local adjustments and automatic black and white points: tried, not built

2026-12-25. John asked two things after setting a preset's sliders by eye. Lightroom's Highlights and Shadows act by the area around a pixel: should image-roll do that too? And can the black point and the white clipping be set relative to the photo? A trial on the Mac answered both, and John agreed to build neither (#94).

## 1. What was decided

1. **No local step, and no black and white points or curve that the app sets by itself** ([ADR-0040](../docs/adr/0040-no-local-step-and-no-automatic-black-and-white-points.md)). The change before the LUT stays exposure and contrast.
2. **The controls for a person stay planned.** A tone curve with black and white points is the next thing for the Edit view (#14), for a preset and for one photo.

## 2. What was learned

1. **The gap to Lightroom looked more local than it is.** A first measurement on the same day left up to half of the strong preset's worst spots for local effects: that half no table can reach. Of it, only 0.25 to 0.55 of 3.2 follows the brightness of the area.
2. **A photo's darkest and lightest parts do not tell where its black and white points belong.** Points told from them failed 22 of 225 pairs, against 3 for the present rule.
3. **More knowledge of a photo made the app worse on new photos.** It fitted the known ones better. Nine scenes carry two figures and no more.
4. **The best row of a table can be one photo.** A 3-point curve failed none of 225 pairs, where the present rule failed three. Those three were one photo, just over the limit, in three groupings.
5. **A control helps to read a small gain.** A mirrored picture of the areas, which should tell nothing, gave more than a third of the gain that the real areas did.

The measurements are in [matching.md](../docs/matching.md) §4.4.

## 3. Also in this batch

Three rare faults in the sliders' draft that the last review of W15 had left: a notice that stayed after a save, sliders lost when the login ended during a save, and an old draft that came back when the browser's storage was full.

## 4. Open

1. Whether exports of more scenes change the answer for the strong black and white preset.
2. The code of the trial is not in the repository. The methods are described in matching.md in enough detail to write them again.
