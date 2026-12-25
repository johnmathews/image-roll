The word a preset or a photo ends its check with: Passes or Fails as a tag, anything else as plain words.

## Use

- In the title of the PresetsScreen, twice: after the preset's name for the preset, and after the photo's name for the photo.
- In a PhotoRow, for a photo that fails. The others have their word there without a tag, so what fails stands out.
- On the buttons of the presets the word stands in `caption` and `ink-secondary`, with no tag.
- 18px tall, `space-1-5` of padding at the sides, `radius-sm` corners, `label-small`, as a PhotoTag is.

| Word | Looks | Means |
| --- | --- | --- |
| Passes | `ink` fill, `on-ink` text | A photo: both scores are within their limits. A preset: few enough photos fail, and none badly |
| Fails | `canvas`, a 1px `control-border` border, `ink` text | A photo: a score is over its limit. A preset: too many photos fail, or one fails badly |
| Fails badly | the same | A photo alone: a score is over the higher limit, so its preset can't pass |
| Rendering | `caption` and `ink-secondary`, no box | The check runs and has not come to it |
| Not finished | the same | The check stopped before it |
| Not compared | the same | A photo alone: its two versions could not be compared. The page says why |
| Export missing | the same | A photo alone: Lightroom's version of it is not in the folder |
| Chart missing | the same | The preset's export of the chart is not in the folder |
| Not judged | the same | A preset alone: none of its photos could be compared. The page says why |

- **The rule** is the check's (docs/presets.md §7.3): a preset passes when at most 1 in 5 of its photos fail and none fails badly. A photo that can't be compared, and one with no export, count as failing.
- **The count** of a preset follows its word in `caption`, `space-2` after a tag. It counts the word before it: "Passes 13 of 15", "Fails 5 of 15", "Rendering 9 of 15". A preset that fails on bad photos alone reads "Fails 1 badly". A word that is no verdict and no progress has no count.

## States

None. The tag changes when the check does.

## Never

`keep` on Passes: green means a kept shot. `error-ink` on Fails: red means that something broke, and a preset that fails is a result. A glyph. A tag round a word that is no verdict: a photo that was not compared never looks like a pass. A count of what passes after "Fails".

## You provide

The state and its word.

## In the app

`VerdictTag.vue`. The words are `copy.presets.photoWord` and `copy.presets.presetWord`, and the counts `copy.presets.countWord`.
