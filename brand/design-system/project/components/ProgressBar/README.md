One thin bar that fills as work is done: the bytes of a card copied, then the shots of its roll analysed.

## Use

- 4px tall, one part, `radius-xs` corners. It spans the width it is given.
- It lives on a `notice` fill, in the CardProgress band, and nowhere else. The fill is `on-notice`. The track is `control-border` in light and `canvas` in dark, so the empty part shows on the band and the fill holds 3:1 on it (light 3.75:1, dark 16.96:1).
- The figures sit beside it in words ("81 of 1,844 files · 4.8 of 109 GB · 85 MB/s"). The bar never carries text, a percentage or a stripe.
- It never runs back. A card copy is one bar for the bytes copied: empty while the card is listed and checked, full while the files are grouped and the roll is saved. Then it follows the analysis.

## States

| Work | Fill |
| --- | --- |
| Not started, or a check that copies nothing | Empty |
| Under way | The share done, from the server's figures |
| Done | Full |
| Stalled | Where it stopped. The band says why in words |

- No animation: the fill changes width at each update and does not slide.

## In the app

`role="progressbar"` with `aria-valuemin="0"`, `aria-valuemax="100"`, a whole `aria-valuenow` and an `aria-label` that names the work ("Card copy", "Analysis"). A screen reader is not told each change: the band's status line says the step once.

## Never

A spinner, a stripe or a pulse. A bar on `canvas`, `panel` or `tile`. A second colour for a part of the work. `keep`, `accent` or `error-ink` as the fill.

## You provide

The share done, from 0 to 100, and the name of the work.
