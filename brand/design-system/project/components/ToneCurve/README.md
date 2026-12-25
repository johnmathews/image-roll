A curve over the tones of the photos, for the one tone that no slider reaches.

## Use

- On the DefineScreen, on the tab "Curve" (mockup `261225-tone-curve`, option 1B). It acts after the black and white points and the sliders, on red, green and blue alike.
- **The graph** is 144px tall and as wide as the panel, on `panel` with a 1px `control-border`. Dark is at the left and at the foot. Three lines each way and the diagonal are `line`.
- **The curve** is 2px in `ink`. It goes through every point, and between two points it never rises above the one or falls below the other. So tones never change places.
- **The points** are 12px squares, `radius-sm`, with a 2px `ink` border and a 1px `panel` halo. The chosen one is filled `ink`, the others `panel`. Five at most.
- **The two ends** are the darkest and the lightest tone. They look like points, and they go up and down only.
- **The histogram** stands behind the curve. The area is before, in `histogram` with a `control-border` edge. The thin line is after, in `ink-secondary`. A legend names both, and at its right it says whose tones they are: "all 15 photos", or the name of the open one.
- **What is clipped:** one line gives the share of the pixels that end at the darkest tone the look can give, and at the lightest, by the rule of the ClippingControls: "Clipped 0.4% to black, 1.2% to white". A 4px `ink` bar at either edge of the graph grows with it.
- **The numbers** of the chosen point stand under that: its name, and two NumberFields: "In", from 2 to 253, and "Out", from 0 to 255.
- **The ClippingControls** stand under the buttons, after a `line` rule. On a phone they have a tab of their own.
- **The buttons:** "Add point" and "Remove point", secondary. "Reset curve", quiet, at the right end of the heading, and beside the other two on a phone.

## What the line leaves out

The line is the points alone. While a slider or a black or white point is off 0, a sentence under the graph says so: "The line leaves out the sliders: Shadows +20, Black point 40." A straight line then never passes for an unchanged look.

## Where a point can stand

- At least 10 tones from its neighbours at the left and the right, and never above the next one or below the last.
- A move past that stops there. Nothing jumps and nothing is refused.

## With a pointer or a finger

- A press takes the nearest point within 14px, or 22px with a finger or on a phone, so a target is 44px wide.
- A press anywhere else adds a point on the curve at that tone, and the same press drags it. Its own tone stays as it is. Beside other points the curve bends anew through all of them, which can move tones between them by up to 23 of 255.
- A drag ends when the curve changes in another way, such as Z. The next press starts a new one.
- With five points, a press takes the nearest one from anywhere.

## By keyboard and by ear

- Tab reaches every point. An arrow moves it by 1 and ⇧ with an arrow by 10. ⌫ or Delete removes it.
- "Add point" puts one in the middle of the widest gap, and focus goes to it.
- Each point is a slider with a name and a value: "Point 1 of 2, in 72, out 74", "Darkest tone, 10".
- The sentence about the sliders is the graph's description. The histogram is for the eye alone, and the line about clipping says its facts.

## States

| State | Shows |
| --- | --- |
| No point and both ends at their own tone | A straight line. "Reset curve" is off |
| An end is chosen | "In" and "Remove point" are off |
| Five points | "Add point" is off |
| A point was removed, or the curve reset | It happens at once. A Toast says so, with Undo, which puts the focus on the point that came back |
| No picture is read yet, or none could be | The graph without a histogram, and no line about clipping. The curve works |

## Never

A curve for one colour. A point on a slider's place. The hue of `accent` or `keep` on the line or a point: only the focus ring has one. A curve on Lightroom's version.

## You provide

The curve, the tones before and after, whose tones they are, and the sentence on what the line leaves out.

## In the app

`ToneCurve.vue`, with `NumberField.vue`. `lib/curve.ts` has the rules for points, `lib/tone.ts` the curve (ADR-0041) and `lib/histogram.ts` the counts.
