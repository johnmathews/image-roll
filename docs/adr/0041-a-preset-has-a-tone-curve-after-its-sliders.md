# A preset has a tone curve after its sliders

**Status:** accepted (2026-12-25). Adds to [ADR-0039](0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

John asked for a tone curve, and picked option 1B of [the mockup](../../brand/design-system/mockups/261225-tone-curve/README.md).

## 2. Decision

1. A preset's look has six parts: the three sliders, the levels of the darkest and the lightest tone (0 to 255, or none), and up to 5 points (tone in, tone out).
2. Tones are whole numbers from 0 to 255, and a point's tone in is from 2 to 253. Tones in rise. Tones out never fall, the darkest level first and the lightest last. The server refuses anything else.
3. One request saves all six, in one transaction. A look that changes nothing has no row.
4. **The sliders act first,** as in ADR-0039. Their 65 values are rounded to 4 places and read at 257 even steps: table `u`, from `a` to `b`.
5. **Then the curve,** if there is a level or a point. With tones divided by 255:

```text
lo = the darkest level, or min(a, every tone out, the lightest level)
hi = the lightest level, or max(b, every tone out, lo)
knots = (a, lo), points with a + 0.004 < tone in < b - 0.004, (b, hi)
result = f(u), clipped to 0 to 1
```

6. `f` is a cubic Hermite spline through the knots, with pieces of width w and slope d. Its tangents:

```text
inner knot: 3 (w0 + w1) / ((2 w1 + w0) / d0 + (w1 + 2 w0) / d1)
end knot:   max(0, ((2 w0 + w1) d0 - w0 d1) / (w0 + w1))
```

   An inner tangent is 0 where d0 or d1 is 0. At an end, piece 0 is the outer one. Two knots give a straight line.

7. The Curve tab draws the points alone, and says in words when a slider is moved.

## 3. Alternatives

1. **One panel, with the sliders in the drawn curve.** John picked the tabs.
2. **65 steps.** Up to 2.5 tones off over 1,507 random curves, and 0.25 with 257.
3. **An ordinary cubic.** Tones can change places.

## 4. Consequences

1. The migration is one-way.
2. The renderer needs the same formula with the Edit view (#14).
