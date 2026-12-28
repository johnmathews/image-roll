# A preset can do without its chart

**Status:** accepted (2026-12-28). Amends item 1 of [ADR-0037](0037-one-lut-per-preset-judged-by-the-other-photos.md) (a LUT starts from the preset's chart); the rest of it stands.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A preset's LUT starts from Lightroom's export of a colour chart. A chart whose pixels moved is refused, and the preset with it. One of the tests looks at the first and last row of the chart's blocks, which lie beside a hard edge.

Highlights, Shadows, Whites and Blacks treat a colour by what lies round it. Set very strong, they pull at those rows as a crop does. Of John's ten presets, two were refused for it, at 0.42 and 0.38 with a limit of 0.2. Their exports have no fault.

## 2. Decision

1. When only that test refuses a chart, and its file names one of the four settings, the fit starts from no change. The exports with no preset are fitted that way already.
2. Nothing of that chart gets into the LUT. So a chart that was damaged after all does no harm.
3. A file that also names a crop, sharpening or another setting that moves or mixes pixels is refused as before. So is a chart that fails another test, or whose file names no settings.
4. No limit changes, for charts or for photos. The photos judge the preset.
5. The preset gets a remark that says so.

## 3. Alternatives

Photos of 15 that do not pass, where 3 may. The two columns are the two presets.

| Alternative | First | Second |
| --- | --- | --- |
| **start from no change** | **1** | **7** |
| use the chart anyway | 1 | 8 |
| refuse the preset, as before | 15 | 15 |

Using the chart needs a higher limit, and damaged charts would pass it too.

## 4. Consequences

1. The first of the two presets passes. The second fails on its photos.
2. **A colour that no photo shows is a guess**, close to the photo without the preset. For very vivid colours, the first preset's LUT changes them by 3.8 (CIEDE2000, median), and by 9.7 with the chart.
