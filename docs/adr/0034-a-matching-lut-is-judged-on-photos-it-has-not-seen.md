# A matching LUT is judged on photos it has not seen

**Status:** accepted (2026-12-23).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A matching LUT turns darktable's render into Lightroom's. Its pass mark is a median CIEDE2000 of 2 or less and a 95th percentile of 5 or less. Judging the LUT on its own photos, leaving out difficult pixels or blurring both pictures would make that mark easy to meet.

Once presets carry a verdict, changing how it is measured makes old and new verdicts incomparable.

## 2. Decision

1. A matching LUT belongs to one camera make and model and one recipe identity, which holds the engine's version. A record beside the LUT names them, and anything else is refused.
2. At least a third of the photos is kept out of the fit: first those exported with a preset, then those with the lowest SHA-256. The record names them, and only they are judged.
3. Pictures are compared at about 1,000 pixels on the long side, after one smooth movement lays them on one another. Only the outer 1% and what the export lacks beside it are left out.
4. The LUTs are applied at full size, before the reduction.
5. One photo over the mark fails the preset. A photo that cannot be judged leaves it undecided.
6. The LUT is a smooth table held to doing nothing where no photo showed a colour.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| choose the held-out photos by hand, or at random | the choice can follow the result |
| judge at full size | measures noise and sharpness: 2.0 and 5.1 against 1.5 and 4.2 for one good pair at half the averaging |
| leave out edges and clipped pixels when judging | hides the places that are wrong |

## 4. Consequences

1. Photos exported with a preset never help the fit, so the other photos have to show the same kinds of colour.
2. High-ISO photos can fail on noise alone. The report says so, and the verdict stays.
3. A fault on less than 5% of a photo can pass. The report marks most of those, not all.
4. Closeness to Lightroom is not measured yet: no export exists.
