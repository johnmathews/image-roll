# No local step and no automatic black and white points

**Status:** accepted (2026-12-25). Keeps [ADR-0038](0038-each-photo-gets-its-own-change-before-the-lut.md) as it is.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Lightroom's Highlights and Shadows change a pixel by the brightness of the area around it. image-roll changes the whole photo alike. John asked whether to copy the local effect, and whether black and white points could be set relative to the photo.

Both were tried on John's 15 photos with five presets, each photo judged by the others.

## 2. Decision

1. image-roll does not copy local effects.
2. It does not set a photo's black and white points by itself, nor a tone curve.
3. The change before the LUT stays exposure and contrast.
4. Black and white points and a curve set by a person are another matter. They belong to the Edit view (#14).

## 3. Alternatives

Failures are of 225 pairs. The mean says how many times the limits a photo is at.

| Method | Fail | Mean |
| --- | --- | --- |
| **exposure and contrast (now)** | **3** | 0.632 |
| now, and a local step | 3 | 0.623 |
| black and white points, told from the photo's darkest and lightest 2% | 22 | 0.702 |
| black and white points, told from the two figures of now | 3 | 0.630 |
| a curve of 3 points, told from the same two figures | 0 | 0.627 |

1. **The local step** helps one preset's worst spots, but not its typical difference. Two of five presets gain on average and three lose. It takes 966 MB for one photo in place of 392 MB, and the preset would need more than a table and a rule.
2. **Black and white points** do worse or no better.
3. **The curve's gain** is almost all one photo with one preset, so it is not taken as proven.

## 4. Consequences

1. Two photos with the strong black and white preset stay over the limits.
2. Part of what Lightroom does to one place in a photo stays out of reach.
3. The trial rests on 9 scenes and one form of local step. Exports of more scenes are the reason to try again. [matching.md](../matching.md) §4.4 has the measurements.
