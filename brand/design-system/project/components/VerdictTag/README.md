The word a preset or a photo ends its check with: Passes or Fails as a tag, anything else as plain words.

## Use

- Beside the title of the photo in the PresetsScreen, one per photo. In the screen's picker the word stands in `caption` and `ink-secondary`, with no tag, so a row of presets stays quiet.
- 18px tall, `space-1-5` of padding at the sides, `radius-sm` corners, `label-small`, as a PhotoTag is.

| Word | Looks | Means |
| --- | --- | --- |
| Passes | `ink` fill, `on-ink` text | Both scores are within their limits, for a preset in every photo of it |
| Fails | `canvas`, a 1px `control-border` border, `ink` text | A score is over its limit, for a preset in at least one photo |
| Rendering | `caption` and `ink-secondary`, no box | The check runs and has not come to it |
| Not finished | the same | The check stopped before it |
| Export missing | the same | Lightroom's version of the photo is not in the folder |
| Chart missing | the same | The preset's export of the chart is not in the folder |
| Not judged | the same | It could not be judged. The page says why |

- One failing photo fails its preset. A preset with a photo that was not judged has no verdict, unless a photo of it failed.

## States

None. The tag changes when the check does.

## Never

`keep` on Passes: green means a kept shot. `error-ink` on Fails: red means that something broke, and a preset that fails is a result. A glyph. A tag round a word that is no verdict: a photo not judged never looks like a pass.

## You provide

The state.

## In the app

`VerdictTag.vue`. The words are `copy.presets.state`.
