# Each photo gets its own change before the LUT

**Status:** accepted (2026-12-25). Amends [ADR-0037](0037-one-lut-per-preset-judged-by-the-other-photos.md), decision item 1.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A LUT does the same to every photo. Lightroom's Highlights and Shadows do not: what they do to a colour depends on the photo. The preset that uses them most failed on 4 of 15 photos, and John saw the difference on three of those.

Most of what was left was a change of the whole photo's exposure and contrast, and the photo's own tones tell how large it is.

## 2. Decision

1. A photo's exposure and contrast change before the LUT, by a rule.
2. The rule reads two figures of the render: the 75th percentile of its brightness, in stops, and the spread. It needs no export, so it works for photos to come.
3. The rule is learned with the LUT, from the same photos. So a photo is judged by a rule that saw nothing of its group.
4. A change stays within 0.6 stops either way and a contrast of 0.7 to 1.4. The best changes for 75 real pairs reached 0.56 and 1.38.
5. A folder gets a rule when every one of its fits has six scenes. Otherwise the photos go to the LUT as they are.
6. The record beside the `.cube` holds the rule, or says that there is none. A record that does neither is refused.
7. Every folder is treated alike, `no-preset` too.

## 3. Alternatives

On three other ways to deal the groups, 225 pairs in all. The mean says how many times the limits a photo is at.

| Method | Fail | Mean |
| --- | --- | --- |
| no change | 16 | 0.67 |
| a rule on the 75th percentile alone | 11 | 0.62 |
| **a rule on both figures** | **4** | 0.63 |

Rebuilding Lightroom's sliders was not tried: Adobe does not publish how they work.

## 4. Consequences

1. The strong black and white preset passes, with 2 of 15 photos failing. One of those two passed before.
2. The `.cube` alone is no longer the whole preset. Another program that loads it leaves out the first step.
3. Results and LUTs of earlier versions are not used again.
4. The rule rests on 9 scenes from one camera ([matching.md](../matching.md) §5.4).
