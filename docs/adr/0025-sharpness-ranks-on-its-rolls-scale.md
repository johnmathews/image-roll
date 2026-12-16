# Sharpness ranks on its roll's scale

**Status:** accepted (2026-12-16).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Sharpness is the Laplacian variance `v` of a 1024 px frame, scored `v / (v + 100)`. On the first real roll, `2026-05-04_x100vi_02`, `v` ran from 41 to 6354, median 600, so most scores sat between 0.78 and 0.95. In the 77 groups of three or more, first and second place were a median 0.21 points apart out of 100, and John's keeper was the pick in 4 of 11 multi-shot groups. The blur floor never fired, and John found no blurred frame among the skipped ones of groups 118, 344 and 368 (#9). John chose to rescale sharpness from each roll's own spread (2026-12-16).

## 2. Decision

1. Ranking counts sharpness on its roll's scale: on `ln(1 + v)`, a straight line from the roll's 5th percentile (0.15) to its 95th (0.85), bending beyond them toward 0 and 1 without a kink. The spread is at least a factor of 4, widened about its middle, so one shot or identical frames score 0.5.
2. The scale comes from the stored raw values of every photo shot of the roll, so a re-rank opens no image. It changes no decision.
3. "Blurry" and "Soft" stay absolute. The blur floor (0.05, `v` about 5) and "Soft" (below 0.15, `v` about 18) read the stored score `v / (v + 100)`. A roll blurred throughout still says so. The real roll's lowest frame, at 41, is neither.
4. The tuning file keeps its keys and meanings. The sharpness weight weighs the relative score.

Percentiles, not minimum and maximum, so one odd frame does not squash the rest. Log variance, because detail scales by ratio: 10% more counts the same anywhere on the line. A rank-based score would count frames, not detail.

## 3. Consequences

1. A shot's score depends on its roll.
2. Inside a group of equal exposure the order changes only where the old score rounded to a tie. The scale changes how sharpness weighs against exposure and how far apart scores sit. Whether picks match John's keepers more often is unmeasured.
3. Older rolls keep their scores until `analyse --rerank`. No migration is needed.
4. The roll's softest and sharpest 5% are squeezed into the tails.
