Which presets image-roll copies well enough to use, and where one goes wrong: each preset's verdict in a row, and one photo of it compared in one place.

## Use

- Opened by the "Presets" row of the AppShell or by "Open presets" in the CommandPalette. Its address is `/presets`. The side column stays, with the Presets row marked (mockup `261223-preset-comparison`, option C).
- **The head**, as a SheetHeader: "Presets" in `caption`, the folder of the exports in `title-1`, when the check was done in `caption` and `ink-secondary` ("Checked on 2026-12-24 at 14:02", absent while it runs or when it stopped), the counts, then "Check for new results", a secondary Button. The counts are presets, how many pass, how many fail and how many are not finished. A preset with no verdict counts as not finished, whatever the reason.
- **The picker:** two rows of quiet Buttons, "Presets" and "Photos", each button with its word after it (VerdictTag). "No preset" comes first and counts: "13 of 15". It is image-roll's own rendering with no preset, and only the photos the match was not fitted to. The one shown has `aria-pressed`.
- **The title:** the preset and the photo in `title-1`, the photo's name in `ink-secondary`, and the VerdictTag. It takes focus when a key brings another photo, so a screen reader says which. On a phone the verdict takes the room of the longest one, so a long name wraps the same with each.
- **The photo:** a ComparisonView.
- **The facts**, beside the photo from 1200px, under it below that:
  - "Score": two ScoreMeters, then the same photo's scores with no preset. When it passes there and fails here: "The preset is the cause."
  - "Where it differs": up to four kinds of colour with their typical score, the furthest off first, and from a score of 1 how: "image-roll is redder".
  - "What the scores leave out", the same for every preset.
  - "What the scores mean", below 1000px.
- **The ShortcutBar** along the foot, absent below 640px. Esc goes back to the roll that was open last, as on the ProfileScreen and the SettingsScreen.

## States

| State | Shows |
| --- | --- |
| Loading | "Loading…" in `caption` and `ink-secondary` |
| Before the first check | The panel "No results yet" with the three steps, then "What the scores mean" and "What the scores leave out" |
| The check runs | "Rendering" for what it has not come to, and what it found so far. The page updates by itself |
| The check stopped | An InlineError under the head: what stopped it, and that it carries on where it stopped. "Not finished" for what is left |
| A photo with no export, or one not judged | "Export missing" or "Not judged", the reason and what to do in the facts, and no picture |
| A preset with no photos | The picker as always, the preset's name with its verdict, "No export" in the photo's place, and the reason and what to do in the facts |
| Checked again | "No new results." or "New results." under the head, in a live region. The line stays through the photos, so it moves nothing |
| The page can't load | An InlineError with "Load presets again" |

## On a phone

The title and the photo come first, then the buttons, the picker in two columns, and the facts in one. The app's bar stays as it is.

## Never

A button that starts the check: it is heavy work for the server, and a person starts it there. A pass for a preset with a photo that was not judged. `keep` on a verdict.

## You provide

The check: its presets, each with its photos, their states, scores and pictures.

## In the app

`PresetsView.vue`, with `PresetPicker.vue`, `PresetFacts.vue` and `ScoreNotes.vue`. `stores/presets.ts` holds the check from `GET /api/presets` and asks again every 5 seconds while it runs.
