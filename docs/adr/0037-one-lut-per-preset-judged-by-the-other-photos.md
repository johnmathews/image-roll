# One LUT per preset, judged by the other photos

**Status:** accepted (2026-12-25). Takes the place of [ADR-0034](0034-a-matching-lut-is-judged-on-photos-it-has-not-seen.md) items 2, 4 and 5.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

One matching LUT for the camera, followed by the preset's chart, did not bring the first five real presets close to Lightroom. All 15 photos are now exported with every preset.

## 2. Decision

1. Each folder of exports gives one LUT, fitted from the render. The preset's chart is applied first, and a correction is fitted on what it gives. `no-preset` starts from no change.
2. Photos taken within five minutes of one another are one scene. The scenes are dealt into five groups by size and checksum. A LUT fitted without a group judges it. The kept LUT is fitted to all photos.
3. Fewer than five scenes are refused, since each group needs one.
4. A preset passes when at most one photo in five does not, rounded down, and none fails badly (over 4 or 10). A photo that cannot be compared counts as not passing.
5. A chart whose colours depend on their place carries a remark, and the photos judge. A turned, blurred or cropped chart is refused where it can be told.
6. LUTs are applied to the reduced pictures. That moved a score by 0.4 at most.

## 3. Alternatives

How many times the pass mark a photo is at, as the mean of 75 pairs. The rule was set beforehand: the lower mean wins.

| Method | Times the mark | Photos that pass |
| --- | --- | --- |
| the chart alone | 2.00 | 10 |
| **the chart, then a correction** | **1.06** | 40 |
| a change in the render's own colours, held to the chart | 1.10 | 38 |

The third keeps colours apart that the chart makes one grey. It was better for one black and white preset (0.64 against 0.90) and worse for three toned ones.

## 4. Consequences

1. Every preset needs all 15 exports, about 3.6 GB.
2. The figures come from renders older than [ADR-0036](0036-the-recipe-keeps-the-cameras-exposure-compensation.md), with their exposure corrected by calculation. No preset passes on them.
3. The kept LUT has seen every photo, so its own closeness is never measured.
