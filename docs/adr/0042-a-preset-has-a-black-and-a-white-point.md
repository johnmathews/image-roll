# A preset has a black and a white point

**Status:** accepted (2026-12-25). Adds to [ADR-0041](0041-a-preset-has-a-tone-curve-after-its-sliders.md).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

[The mockup](../../brand/design-system/mockups/261225-tone-curve/README.md) set how large a share of the pixels is clipped. Its first step moved the darkest tone by 7 to 58 of 255. On 2026-12-25 John agreed to 0 to 100 instead.

## 2. Decision

1. A look gets two more parts, `black_point` b and `white_point` w: whole numbers from 0 (off) to 100, saved with the other six.
2. **They start from each photo's own tones.** Brightness is 0.2126 R + 0.7152 G + 0.0722 B of the values in the finished picture, rounded to a whole tone. The dark end `a` is the lowest tone with 0.1% of the pixels at or under it. The light end `z` is the highest with 0.1% at or over it.
3. **They act first,** before the sliders and the curve, on each channel alike. With tones divided by 255:

```text
from = a b / 100
to = 1 - (1 - z) w / 100
result = (x - from) / (to - from), clipped to 0 to 1
```

   Where `to` is not over `from`, the tones stay.

4. **The curve's darkest tone stays the way to a faded black.** Point 100 with darkest tone 30 puts each photo's darkest tones at 30.
5. The browser reads `a` and `z` from the reduced picture (960px). An unread photo gets no point.
6. **Clipped to black** means that all three channels end at the lowest tone the look can give, to white at the highest. What was clipped before the look counts too. "Show clipping" and the line "Clipped" share this rule.
7. The preset check reads neither point.

## 3. Alternatives

1. **A share of the pixels.** See §1.
2. **One tone for all photos.** Fog needs far more than a dark photo.
3. **The ends from the server.** More to store, for a few tones of precision.

## 4. Consequences

1. At 100 a foggy photo gains much contrast.
2. On 75 exports the reduced picture's dark end was up to 9 tones from the full one's, 1.6 on average. A renderer that reads full pictures differs by that.
3. [ADR-0040](0040-no-local-step-and-no-automatic-black-and-white-points.md) stands: a person sets these.
4. The migration is one-way.
