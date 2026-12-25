# One LUT per preset, judged by the other photos (W8)

2026-12-25. The second attempt at fitting the presets (#94). The first, one matching LUT for the camera followed by each preset's chart, is told in [the first real presets](261225-first-real-presets.md).

## 1. What changed

1. **Each folder of exports gives its own LUT** ([ADR-0037](../docs/adr/0037-one-lut-per-preset-judged-by-the-other-photos.md)). The fit starts from the preset's chart and corrects it on the photos.
2. **A photo is judged by a LUT that has not seen it or its scene.** The photos are dealt into five groups by scene, and each group is judged by a fit without it.
3. **A preset passes when at most one photo in five does not, and none fails badly.** One that cannot be compared counts as not passing. The rule is John's.
4. `lut report` is part of `lut fit` now, and `lut convert` is gone.

## 2. What it gave

Over 75 pairs, 15 photos with five presets, at limits of 2 and 5. The renders were of the older recipe, with their exposure corrected by calculation.

| Method | Photos that pass |
| --- | --- |
| the chart alone | 10 |
| the chart, then a correction | 40 |

No preset passes yet. Two miss by one photo. Nothing has been measured on renders of the new recipe: the limits are settled first, so that the figures cannot steer them.

## 3. What the review found

1. A second chart in a folder was refused, and the page went on showing the earlier "passes". A refusal now takes every earlier result of that preset away.
2. A refused photo stayed in memory, because a kept exception keeps its traceback, and that keeps the pictures: 876 MB for six photos, on a guest that allows 2200. Only the message and the hint are kept now.
3. A score was rounded twice, so 5.0549 passed as 5.0.
4. The pixels of a chart do not always tell a slight crop from a preset with Highlights and Shadows. Lightroom writes its settings into the export, so the tools read those too. Two limits remain, in [presets.md](../docs/presets.md) §3 item 6.

## 4. Open

1. The Presets page still states the old rule. Its mockup waits for a pick, and both go to `main` together.
2. The limits, then the figures on the new renders.
3. The guest: how long a check takes there, and that it stays within its memory.
