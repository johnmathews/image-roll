A score on a track with a tick at its limit, and one line on what the score means.

## Use

- For the two scores of a photo in the PresetsScreen: Typical and Worst spots. Each has a limit to pass, and a higher one over which the photo fails badly. The check gives all four (docs/api.md §4.19), and the examples here use 3 and 6, and 8 and 16.
- **The name** in `body` at the left and **the score** in `code` at the right, with one decimal: "2.6".
- **The track** is 4px tall, `control-border`, with `radius-sm` corners, and runs from 0 to 10. It is filled with `ink` up to the score. A score over 10 fills it, and the line says how far past its limit it is.
- **The limit** is a tick in `ink`, 2px wide, 4px over the track at both sides, with a 2px `canvas` halo.
- **The line** under it in `caption` and `ink-secondary`: what the score looks like to the eye, then the limit, then what the score covers. "Visible at a glance · over the limit of 3. Half of the photo differs by no more than this."

| Score | The eye |
| --- | --- |
| under 1 | No difference to the eye |
| 1 to 2 | Just visible |
| 2 to 5 | Visible at a glance |
| over 5 | Another colour |

| The score is | The line says |
| --- | --- |
| within its limit | "limit 3" |
| over it | "over the limit of 3" |
| over the higher one too | "more than twice the limit of 3", or "over 7, where a photo fails badly" when the higher limit is not twice the first |

- The words and the limits go by the one decimal shown: 3.04 reads "3.0" and is within 3.
- The four steps for the eye are one scale and no limit, so a photo with Worst spots at 7.0 passes and reads "Another colour · limit 8".

## States

Within the limit, over it, and over the higher one. Only the words tell them apart, never a colour.

## Never

`accent`, `keep` or `error-ink` on the track. A second tick for the higher limit: for Worst spots it lies past the end of the track. A ProgressBar in its place: that one belongs to `notice` and says how far work has come.

## You provide

The name, the score, its two limits and what it covers.

## In the app

`ScoreMeter.vue`. The track is hidden from screen readers: the score and the line say all of it.
