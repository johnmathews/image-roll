# Motion blur vs missed focus: not separated on the real roll

> Purpose: W8's measurement (#76, #15). Whether two measures tell John's motion-blurred frames from his misfocused ones well enough to name the cause in a reason, and why W9 ships no reason.

## 1. Method

1. **Frames.** The 30 softest frames of the real roll `2026-05-04_x100vi_02`: the softest by subject sharpness and by whole-frame sharpness, taken in turn. They were chosen by how soft they are, not by the measures under test. No frame on the roll is flagged Blurry or Soft today.
2. **Marks.** John marked each on a local page (never published), on the 2048 px previews: motion blur 6, missed focus 4, sharp enough 12, can't tell 8. Many of the softest frames were fine: the subject in focus and the background thrown out of focus by the aperture.
3. **Measures**, on the previews, with U²-Net's mask from W6 for the subject:
   1. coherence of the gradient structure tensor, over the whole frame and over the subject, and as the median over the textured half of 64 px tiles
   2. the subject-vs-background sharpness ratio (Laplacian variance inside the mask over outside)
4. **Bar** (the plan's): a threshold that puts 80% of each kind on its own side, with about 8 to 10 frames of each kind (the minimum agreed before marking).

## 2. Result

| Measure | Motion (6) vs focus (4): best share of the worse kind on its side |
| --- | --- |
| Coherence, whole frame | 0.67 |
| Coherence, subject | 0.50 |
| Tile coherence, whole frame | 0.67 |
| Tile coherence, subject | 0.80 (5 vs 3 frames with a subject) |
| Subject-vs-background ratio | 0.75 |
| Whole-frame sharpness | 0.75 |
| Subject sharpness | 0.75 |

1. Neither kind reached 8 frames. The one measure at 0.80 is the best of seven tried on 5 and 3 frames, which chance gives easily. Every other measure stays at or below 0.75.
2. The ratio did not mark missed focus the way #15 expected: 3 of the 4 misfocused frames have a sharper subject than background (1.3 to 2.2), and every motion-blurred frame has a subject softer than its background (0.16 to 0.49).
3. The sharp-enough frames with background blur have the lowest whole-frame sharpness (41 to 73) and the highest ratio (2.5 to 5.2). Whole-frame sharpness alone reads a shallow-focus keeper as soft, which D3 already answers: Blurry and Soft read the subject when there is one.

## 3. Decision

1. W9 ships no reason. A reason that names the wrong cause misleads more than "Blurry" does, and neither cause is separated here.
2. #15 stays open with this result. A new try needs a roll with more blurred frames: at least 8 to 10 of each kind, marked the same way.
3. The scripts (page, measures, judge) ran from a scratch folder and are not in the repo: nothing ships from them. The method above is enough to repeat them.
