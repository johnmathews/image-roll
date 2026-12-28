# One LUT per preset, judged by the other photos

**Status:** accepted (2026-12-25). Takes the place of [ADR-0034](0034-a-matching-lut-is-judged-on-photos-it-has-not-seen.md) items 2, 4 and 5. Amended by [ADR-0038](0038-each-photo-gets-its-own-change-before-the-lut.md) (2026-12-25): each photo's own change comes first. Item 1 amended by [ADR-0052](0052-a-preset-can-do-without-its-chart.md) (2026-12-28): a preset can do without its chart.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

One matching LUT for the camera, followed by the preset's chart, did not bring the first five real presets close to Lightroom.

## 2. Decision

1. Each folder of exports gives one LUT, fitted from the render. The preset's chart is applied first, and a correction is fitted on what it gives. `no-preset` starts from no change.
2. Photos taken within five minutes of one another are one scene. The scenes are dealt into five groups by size and checksum. A LUT fitted without a group judges it. The kept LUT is fitted to all photos.
3. Fewer than five scenes are refused.
4. A photo passes at a median CIEDE2000 of 3 and a 95th percentile of 8, and fails badly over 6 or 16. John set these by eye. [ADR-0034](0034-a-matching-lut-is-judged-on-photos-it-has-not-seen.md) had 2 and 5.
5. A preset passes when at most one photo in five does not, rounded down, and none fails badly. A photo that cannot be compared counts as not passing.
6. A chart whose colours depend on their place carries a remark, and the photos judge. A turned, blurred or cropped chart is refused where detected.
7. LUTs are applied to the reduced pictures, which moved scores by 0.4 at most.

## 3. Alternatives

How many times the mark of 2 and 5 a photo is at, as the mean of 75 pairs.

| Method | Times the mark | Photos that pass |
| --- | --- | --- |
| the chart alone | 2.00 | 10 |
| **the chart, then a correction** | **1.06** | 40 |
| a change in the render's own colours, held to the chart | 1.10 | 38 |

The third keeps colours apart that the chart makes one grey. It was better for one preset (0.64 against 0.90) and worse for three.

## 4. Consequences

1. Every preset needs all photos exported, about 3.6 GB for 15.
2. The table comes from renders older than [ADR-0036](0036-the-recipe-keeps-the-cameras-exposure-compensation.md). On the present recipe four of the five presets pass.
3. The kept LUT has seen every photo, so its own closeness is never measured.
