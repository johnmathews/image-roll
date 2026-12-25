# A preset's sliders are a choice on top of the match

**Status:** accepted (2026-12-25). Adds to [ADR-0035](0035-the-preset-check-keeps-files-not-rows.md): the catalogue now holds one thing about a preset.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A preset that passes can still look off to John: the shadows of a black and white one were a little too dark. He asked for sliders to dial it in, and picked option B of [the mockup](../../brand/design-system/mockups/261225-preset-sliders/README.md).

## 2. Decision

1. A preset has three sliders: Shadows (s), Midtone contrast (c) and Highlights (h). Each is a whole number from -100 to 100, the same for all photos of the preset.
2. The sliders are a choice of look on top of the match. The preset check never reads them. Scores and verdicts stay, and saving makes no result old.
3. The catalogue holds them, by the name of the preset's folder. All three at 0 is no adjustment. They outlive a new check, and a check without the preset.
4. One tone curve does the work. It acts on the finished picture's sRGB values from 0 to 1, on each channel alone. With s, c and h divided by 100:

```text
bump(m) = exp(-(((x - m) / 0.12)^2) / 2)
y = x + 0.09 s bump(0.24) + 0.09 h bump(0.78)
y = y - 0.035 c sin(2 pi (x - 0.2) / 0.56)     only where 0.2 < x < 0.76
```

5. The curve is a table of 65 even steps with straight lines between them. Each value is clipped to 0 to 1 and is at least the one before it.
6. The browser draws it as an SVG filter. Rendered photos get the same curve with the Edit view (#14).

## 3. Alternatives

1. **Sliders on the match itself.** A verdict would no longer say how well image-roll copies Lightroom.
2. **A file beside the LUT.** A new check replaces those files.
3. **The server renders each move.** Too slow to follow a slider.

## 4. Consequences

1. The release has a one-way migration.
2. A renamed folder is another preset, with no sliders.
3. Each channel has the curve alone, so strong settings also change how strong a colour is.
4. Only the front end has the formula until the renderer needs it. Both must then agree.
