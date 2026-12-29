One value on a slider: a name, a value, a track and a hint, for the scoring weights, the blur floor and what defines a preset.

## Use

- **The name** is a `<label>` in `body` and `ink`, on the left. It names the signal in the product's words: "Sharpness, whole photo", "Exposure", "Subject sharpness", "Closed eyes".
- **The value** sits on the right in `code` and `ink`, with the same number of places as the step: "0.80". When it differs from the saved value, "· was 0.20" follows it in `ink-secondary`.
- **The track** is 4px tall with `radius-sm` corners. Up to the thumb it is `ink-secondary`, after it `control-border` (3:1 against `canvas` and `panel`).
- **The thumb** is a fader cap, 10px by 20px, `radius-sm`, filled `ink`, with a 2px border in the colour of the surface under it (`canvas` or `panel`). Never round: a pill is not in the brand.
- **The default** is a 2px by 6px tick in `ink-secondary` under the track, at the default's place. It tells the reader how far a weight has moved. It carries no meaning alone: the value says the same.
- **The hint** sits `space-1` under the track, in `caption` and `ink-secondary`: one sentence on what the signal measures. The input names it as its description (`aria-describedby`).
- **Under 640px** the control is 44px tall and the thumb 14px by 28px, so a thumb is easy to hit. The row of name and value does not wrap.
- A weight of 0 is a legal value: the signal stops counting. No colour changes.

## Ranges

| Slider | Range | Step | Places |
| --- | --- | --- | --- |
| A signal's weight | 0 to 3 | 0.05 | 2 |
| The blur floor | 0 to 0.5 | 0.01 | 2 |
| A preset's Shadows, Midtone contrast and Highlights | −100 to 100, 0 in the middle | 1 | 0 |
| A preset's or a photo's Black point and White point | 0 to 100 | 1 | 0, and "Off" at 0 |
| A photo's Exposure | −5.0 to +5.0 EV, 0 in the middle | 0.1 | 1, with "EV" |
| A photo's Contrast, Shadows, Highlights, Vertical and Horizontal | −100 to 100, 0 in the middle | 1 | 0 |
| Straighten | −15.0° to +15.0°, 0 in the middle | 0.1 | 1, with "°" |

- A weight counts against the others: a shot's score is a weighted average, so only the ratios between the weights matter. No copy calls a weight a percentage or a share, and no slider shows a % sign as its value. A unit stands on a value only where the number means nothing without it: "EV" and "°".
- A stored value past the end of its range (the API takes any weight of 0 or more, and a floor up to 1) shows as it is in the value, with the thumb at the end, until the slider moves.

## With 0 in the middle

For a value that goes both ways from 0, on the DefineScreen (mockup `261225-preset-sliders`, option B).

- **The fill** runs from 0 to the thumb, in `ink-secondary`, so its length is the size of the change. At 0 there is no fill.
- **The tick** stands at 0, which is the default.
- **The value** has a sign: "+20", "−25" with a true minus, and "0" with none. When it differs from the saved value, "· was 0" follows it.
- **The hint** says what a move to one side does: "Right makes the dark parts lighter."
- The name, the thumb, the focus ring and the 44px on a phone are the same.

## With words of its own

For a value where 0 means that nothing happens, on the ClippingControls.

- **The value** reads "Off" at 0 and a whole number after that. The saved value follows in lower case: "40 · was off".
- **There is no tick:** the default is the left end of the track.
- **The hint** says what the value does now, so it changes while the slider moves.

## One photo's sliders

On the EditView (mockup `261226-edit-raw-and-presets`, options 3A, 4A and 5A).

- **A set** has one chosen slider, the one that the arrows move: a `tile` fill `space-2` past the track on both sides and a 2px `accent` line at its left, like the current roll. The thumb's border takes `tile`. On a phone none is marked.
- **A value with a unit** reads "+0.7 EV", "−1.3 EV", "0.0 EV", "+2.6°". It has a sign and one place at every value, and no "was": the EditView's head says how much is not saved.
- **A start that is not 0:** a photo's black or white point starts at its preset's. The fill runs from the left end, and the tick stands at the preset's value.

| The photo's point | The value reads |
| --- | --- |
| The preset's own | "20 · from Warm evening" |
| Set for this photo | "45 · Warm evening 20" |
| Switched off for this photo | "Off · Warm evening 20" |
| Off in both | "Off" |
| Set, and the preset has none | "30 · Warm evening off" |
| No preset | "30", or "Off" with no tick |

- A long preset name is cut with an ellipsis, so its number is always whole.
- **⌫** puts the chosen slider back: to 0, or to the preset's point.
- **A key** stands after the name in a Keycap where the slider has one: "Straighten" S.
- **A Button after the name** is only on Exposure: "Auto" with A, `space-2` after it, 26px tall, and 36px without a key on a phone. It stands outside the `<label>` and is off when the slider is.
- **The hint** is in sight in crop mode and for the two points, and for screen readers only on the Light tab, where the four names say enough.

| Slider | The hint |
| --- | --- |
| Exposure | "Right makes the whole photo lighter." |
| Contrast | "Right spreads all tones further apart." |
| Shadows | "Right makes the dark parts lighter." |
| Highlights | "Left makes the bright parts darker." |
| Straighten | "Right turns the photo clockwise." |
| Vertical | "Right makes the top wider: for a building that leans back." |
| Horizontal | "Right makes the right side taller." |

## States

- **At the default:** no "was".
- **Moved:** the value shows "was" and the saved number.
- **Focus:** a solid 2px `focus` ring at a 2px offset round the thumb. Arrow keys move one step, Page Up and Page Down about a tenth of the range, Home and End go to the ends.
- **What a screen reader hears:** the label, the value ("0.45") and, once moved, the saved value (`aria-valuetext` "0.45, was 0.20"), then the hint.
- **Off:** the track and the thumb at 40%, and the name and the value at full colour, because they still say what is set. A PanelNotice above says why. Only the EditView switches a slider off, while the RAW file is not ready.
- **Busy:** a slider stays usable while a preview loads. The preview's own message says it is loading.

## Never

A value in `accent`, `keep` or `error-ink`: the 2px line of a chosen slider is the one `accent` here. A slider with no label. A hint that says what a number should be: the hint says what the signal measures. A fill that shades from one colour to another. A slider whose only mark of its value is colour.

The ComparisonView's split line uses the track and the thumb alone, from 0 to 100, with its name for screen readers only.

## You provide

The label and the hint, the range and the step, the unit if there is one, the value, the default, the saved value when it differs, and in a set which one is chosen.

## The Suggestions panel

- **Its title** is "Suggestions" in `title-2`, the word on the button that opens it. No line under it explains it: the button's Tooltip does.
- **Its words speak of suggestions, never of picks:** "Suggestions change in 3 of 14 groups" / "11 groups keep their suggested photo." · "Your keeps stay as they are." With no change: "No change to the suggestions". While it checks: "Checking which suggestions change…". For a group: "The suggestion moves from shot 22 to shot 23". The sheet beside the panel shows it at once: the Suggested tag moves, and with it the blue border where the shot is not viewed yet (ShotTile).
- A slider is still a weight and its button still reads "Save weights": the title says what the panel is for, and the weights are what it holds.

## In the app

A `<label>` and an `<input type="range">`, so a keyboard, a touch and a screen reader work without a primitive. A set of sliders sits in a `<fieldset>` with a `<legend>`. Reka UI's Slider is not needed.

The review app's "Suggestions" panel (mockup `261217-weight-sliders`, A, renamed in `261229-rows-and-picks`) holds one per signal the API lists, then a `line` rule and the blur floor. The panel is `panel` with `--surface` set to it, so each thumb's border matches the fill under it.
