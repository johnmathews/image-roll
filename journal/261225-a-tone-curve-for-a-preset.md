# A tone curve for a preset (W16)

2026-12-25. A preset now has a tone curve beside its three sliders, with up to 5 points, in the view "Define preset" (#14). The picture that was picked is [261225-tone-curve](../brand/design-system/mockups/261225-tone-curve/README.md), option 1B: two tabs, Sliders and Curve.

## 1. What was decided

1. **The sliders act first, then the points.** The curve is a monotone cubic, so tones never change places ([ADR-0041](../docs/adr/0041-a-preset-has-a-tone-curve-after-its-sliders.md)). The ADR has the whole formula, for the renderer.
2. **One save holds both.** `PUT /api/presets/{id}/look` takes the place of `PUT /api/presets/{id}/sliders`, and `GET /api/presets` has `look` in place of `sliders`.
3. **The curve has a table of its own** (migration 0010). `preset_sliders` refuses a row with all three sliders at 0, and a preset with a curve alone has exactly that. An upgrade needs `image-roll init` ([runbook.md](../docs/runbook.md) §3.1 item 19).
4. **The check still reads none of it.** Scores, Passes and Fails stay.

## 2. What came up in the build

1. **An end can lie past a point.** "Shadows" at its end lifts black a little, and a point beside it may lie lower. The mockup's formula then fell between the two. The end now gives way to the point.
2. **257 values must not change a picture from before.** The filter's 65 values had four places. The finer table starts from those rounded values, so each of the 256 tones is painted as it was. A test in Chromium compares the paint.
3. **After an Undo that brings a point back,** the darkest tone was the chosen one. The point that comes back is chosen now. An end-to-end test found it.
4. **Z and the number fields.** A number field keeps every key for itself in the app's shortcuts. It now leaves the letters to the screen, so Z works there too.
5. **The toast covered "Save changes".** It stands clear of the panel now.
6. **What the review found.**
   1. Z in the middle of a drag made the drag move another point. The drag now ends there.
   2. A second tab's curve was lost when this tab had moved a slider only. A draft now merges part by part: each slider, and the curve as one.
   3. One damaged curve in the catalogue stopped the page for all presets. It now counts as none, with a warning in the log.
   4. A point at tone 1 or 254 was saved and did nothing. The range is now 2 to 253.
   5. A new point beside others bends the curve a little, by up to 23 of 255 in a search over 2-point curves. The words said it changed nothing.
7. **What CI found.** On Linux the tap on "Remove point" did nothing after a finger's drag.
   1. The button got the touch, and Chromium made no click of it. A finger that lifts while it moves is a fling to the browser, also where `touch-action` is none, and the next tap only ends it.
   2. A finger that rested 50 ms before it lifted had no such trouble, and Chromium on a Mac never had it.
   3. The graph now prevents `touchstart`, so the browser makes no gesture of a touch there.

## 3. Open

1. The view has not run on the server, nor on a real phone. It was tested in Chromium only.
2. The renders of kept photos use neither the sliders nor the curve. That needs the same formula in Python, with the Edit view.
3. The black and white points and the grey picture for clipped tones are picked and not built. They need the picture from before the LUT.
