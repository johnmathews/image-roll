# Sharpness ranks on its roll's scale

> Purpose: why the sharpness score changed meaning on 2026-12-16 (#9, [ADR-0025](../docs/adr/0025-sharpness-ranks-on-its-rolls-scale.md)), and what is still open.

## 1. What the first real roll showed

On `2026-05-04_x100vi_02` (936 shots, 356 groups) the Laplacian variance ran from 41 to 6354, median 600. The curve `v / (v + 100)` put most frames between 0.78 and 0.95, so the frames of a burst ranked a median 0.21 points apart. Nothing fell below the blur floor, and John found no really blurred frame among the skipped ones of groups 118, 344 and 368.

## 2. What changed

1. Ranking counts sharpness on the roll's own scale: a straight line on `ln(1 + v)` between the roll's 5th and 95th percentiles (0.15 to 0.85), with tails beyond that which keep the extreme frames in order, and at least a factor of 4 wide ([analysis.md](../docs/analysis.md) §5.2).
2. "Blurry" and "Soft" stay on the absolute score, so a roll blurred throughout still says so. The floor (variance about 5) and "Soft" (about 18) are far below the real roll's lowest frame, 41.
3. `analyse` builds the scale from the readings it has just taken; `analyse --rerank` and the tuning preview build it from the stored raw values. The catalogue already held them, so no migration.
4. On the demo roll the hills twin, DEMO0029, now outranks DEMO0001: it has about 0.5% more fine detail, which the old curve rounded away into a tie.

## 3. Choices made on the way

A logistic curve centred on the median was tried first. On a generated roll shaped like the real one it spread the middle well but flattened both ends below the old curve, so the sharpest frames of a roll, where bursts of detailed scenes sit, ranked on smaller gaps than before. The straight line with tails gives about 2 points per 10% more detail across the middle 90% of a roll.

## 4. Still open

1. The scale changes the order inside a group only where frames differ in exposure, or where the old score rounded two frames to a tie. On a copy of the real roll's catalogue the scale changed the pick in 6 of 139 groups of two or more, and widened the median gap between first and second place from 0.21 to 0.46 points. The roll's 16 keepers were a demo selection, so they cannot say whether picks got better.
2. Exposure is 0.995 or more for 74% of the real roll's frames (exactly 1.0 for 14%). That signal separates little and is untouched here.
