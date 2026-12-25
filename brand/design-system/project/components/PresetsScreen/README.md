Which presets image-roll copies well enough to use, and where one goes wrong: each preset's verdict, its photos in a row with their results, and one photo compared in one place.

## Use

- Opened by the "Presets" row of the AppShell or by "Open presets" in the CommandPalette. Its address is `/presets`. The side column stays, with the Presets row marked (mockup `261223-preset-comparison`, option C, with the photos and the verdict of `261225-preset-verdict`, option B).
- **The head**, as a SheetHeader: "Presets" in `caption`, the folder of the exports in `title-1`, when the check was done in `caption` and `ink-secondary` ("Checked on 2026-12-24 at 14:02", absent while it runs or when it stopped), the counts, then "Check for new results", a secondary Button. The counts are presets, how many pass, how many fail and how many are not finished. A preset with no verdict counts as not finished, whatever the reason.
- **The picker:** a row of quiet Buttons, "Presets", each with its word and count after its name ("Passes 13 of 15"), then a PhotoRow with the photos of the one on screen. "No preset" comes first and has the count alone, of what passes: "13 of 15". It is image-roll's own rendering with no preset. The one shown has `aria-pressed`.
- **The title,** in `title-1`, says both verdicts, because a preset that passes can have a photo that fails: the preset's name, its VerdictTag and its count, then `space-5` on the photo's name in `ink-secondary` and its VerdictTag. "No preset" has no tag and reads "13 of 15 pass". A preset with a saved slider or curve has the word "adjusted" after its count, here and in the picker: "Passes 13 of 15 · adjusted". It is a word in `caption` and `ink-secondary`, with no colour and no tag of its own, because it is no verdict. The title takes focus when a key brings another photo, so a screen reader says which.
- **"Define preset"**, a secondary Button with the A Keycap, at the right end of the title's row. It opens the DefineScreen (mockup `261225-preset-sliders`, option B). "No preset" has none.
- **The photo:** a ComparisonView.
- **The sliders, the curve and the black and white points** of an adjusted preset are on every picture of image-roll's: in the PhotoRow, on the photo and in the split. The scores, the verdicts and the difference map are of the check, which has none of them.
- **The facts**, beside the photo from 1200px, under it below that:
  - "Soft mono is adjusted", first, for a preset with a saved slider, curve or point: the values as a list, "Shadows +15", then the ends that were moved and the points, "Darkest tone 10", "Point 1 of 2, 72 to 74", then a black or white point that is on, "Black point 40". Under it "The check compared it without the changes." When a black or white point is on and a photo can’t be read, a line in `caption` follows: "1 photo can’t be read, and gets no black or white point." That photo's tag does not say "adjusted" when a point is its only change.
  - "Why Warm evening passes", or "fails": the reasons as a list, what decides it first. "2 photos fail. Up to 3 of 15 may.", then "None fails badly." A bad photo is named with its score and the limit. What the check remarks on the preset's chart follows, as items of the same list. While the check runs the heading is "Warm evening has no verdict yet", and the counts end in "so far". A preset with no verdict to come has "Warm evening has no verdict", the reason and what to do. "No preset" has this section only then.
  - "Score": two ScoreMeters, then the same photo's scores with no preset. When it passes there and fails here: "The preset is the cause."
  - "Where it differs": up to four kinds of colour with their typical score, the furthest off first, and from a score of 1 how: "image-roll is redder".
  - "When a preset passes" and "When a photo passes": the rule as two lists, with the limits the check used, at every width.
  - "What the scores leave out", the same for every preset.
  - "What the scores mean", the scale alone, below 1000px.
- **The ShortcutBar** along the foot, absent below 640px. Esc goes back to the roll that was open last, as on the ProfileScreen and the SettingsScreen.

## States

| State | Shows |
| --- | --- |
| Loading | "Loading…" in `caption` and `ink-secondary` |
| Before the first check | The panel "No results yet" with the three steps, then the rule, "What the scores mean" and "What the scores leave out" |
| The check runs | "Rendering" for what it has not come to, and what it found so far. The page updates by itself. It opens on a preset that has a result, and when none has one yet it goes to the first that gets one, unless the person has chosen a preset or a photo |
| The check stopped | An InlineError under the head: what stopped it, and that it carries on where it stopped. "Not finished" for what is left |
| A photo with no export, or one that can't be compared | "Export missing" or "Not compared", the reason and what to do in the facts, and no picture. It counts as failing |
| A preset none of whose photos could be compared | "Not judged" or "Chart missing", and the reason once: a photo repeats it only when it has one of its own |
| A preset with no photos | The presets as always, the preset's name with its word, "No photos" in the photo's place, and the reason and what to do in the facts |
| Checked again | "No new results." or "New results." under the head, in a live region. The line stays through the photos, so it moves nothing |
| Back from the DefineScreen with changes that were not saved | A Toast above the ShortcutBar, "Left Warm evening’s changes unsaved.", with Undo |
| The page can't load | An InlineError with "Load presets again" |

## On a phone

The title and the photo come first, then "Define preset" as wide as the photo and 36px tall, the buttons, the presets in two columns, the PhotoRow, and the facts in one column. The title is always two lines, the preset's and the photo's, each at least 20px. A preset's word and count keep the room of the longest, so a long name wraps the same with each. So "Next photo" stays where it is through the photos. A preset's button is 44px tall at least, its word under its name. The app's bar stays as it is.

## Never

A button that starts the check: it is heavy work for the server, and a person starts it there. A limit written into the page: every number comes with the check. A photo that wasn't compared or has no export left out of the count of what fails. `keep` on a verdict.

## You provide

The check: its limits and its presets, each with its verdict, counts, remarks and saved look, and its photos with their states, scores and pictures.

## In the app

`PresetsView.vue`, with `PresetPicker.vue`, `PresetVerdict.vue`, `AdjustedFacts.vue`, `PhotoRow.vue`, `PresetReasons.vue`, `PresetFacts.vue`, `PresetRule.vue` and `ScoreNotes.vue`. `stores/presets.ts` holds the check from `GET /api/presets` and asks again every 5 seconds while it runs.
