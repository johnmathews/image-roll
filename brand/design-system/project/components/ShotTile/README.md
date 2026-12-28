One shot on the contact sheet: its photo with the marks and tags over it, and a caption of two or three lines.

## Use

- **The photo box** is 3:2 with `radius-xs` corners on a `canvas` ground. The photo is fitted whole and never cropped to fit, because the reviewer judges its edges. A shot with edits is drawn with them, in the shape that its own crop gives it. A portrait or a wide photo leaves `canvas` at its sides.
- **Over the photo**, in this order from the bottom: the PencilMark, then the PhotoTags. Pick or Suggested skip sits at the top left. The formats sit at the bottom left, and "Edited" beside them, `space-1` after, on a shot with edits, or "Quick version" while the exact picture is not there yet. Both corners' tags are `space-2` from the edge.
- **The caption** sits `space-2` under the photo, its lines `space-0-5` apart.
  1. The number of the shot's place on the roll in `code` and `ink`, then the file name in `code` at weight 400 and `ink-secondary`, cut with an ellipsis. On the right, "Score" in `caption` and `ink-secondary` and the figure in `code`.
  2. The state: its glyph and its word. After "Kept", a kept shot's stars: one filled star glyph per star of its rating, 11px each with 1px between, `space-1-5` after the word, in `keep` like the word (mockup `261216-star-ratings`, A and 1). A keeper with no stars shows none and looks as it always did. On the right, the rank in its group, "2 of 5", in `caption` and `ink-secondary`. When the state and its stars leave the rank no room (five stars on a tile under about 150px wide, a window from 1000px to about 1100px), the rank drops to a line of its own, at the right.
  3. The reasons in `caption` and `ink`, joined by middle dots. Absent when there are none.
  4. Only for a change the server refused: the error glyph and "Keep wasn’t saved", "Change wasn’t saved" for a keep the server would not clear, "Stars weren’t saved" for a rating it refused, or "Turn wasn’t saved" and "Exposure wasn’t set" for R and A, in `caption-strong` and `error-ink`.

## States

| State | The photo | The caption |
| --- | --- | --- |
| Undecided | Clean | The ring and "Undecided" in `caption` and `ink-secondary` |
| Kept | A pencil loop round it | The tick and "Kept" in `caption-strong` and `keep` |
| Kept, with stars | A pencil loop round it, and nothing more: the photo carries no star | The tick, "Kept" and as many filled stars as the rating, all in `keep` |
| Edited | As the edits make it, with the "Edited" tag beside the formats. The mark goes round the photo as always | Unchanged: the score and the reasons are about the photo as it was taken |
| Quick version | As the edits make it, from the JPG, with the "Quick version" tag in the place of "Edited" (mockup `261228-turn-and-auto`, 2A). On a tile too narrow for both tags it sits above the formats. The tile keeps its size when the exact picture comes | Unchanged |
| Edit not shown | The plain photo, with the "Edit not shown" tag in the place of "Edited". On a tile too narrow for both tags it sits above the formats | Unchanged. The opened shot says why |
| Suggested pick | The Pick tag | Unchanged. A pick that is then kept shows the loop under the tag |
| Suggested skip | The Suggested skip tag | Still "Undecided". The reasons say why |
| Focused | A 4px `focus` ring at a 2px offset round the whole tile, `radius-md`: the keep ring's weight, so the current shot is the heaviest line on the sheet | Unchanged |
| Not scored yet | Clean | No score and no rank. The third line says "Not scored yet" in `ink-secondary` |
| No preview | An empty `canvas` box that says "No preview" in `caption` and `ink-secondary`, on a patch of `canvas`. Tags and marks as usual | No score and no rank. The third line says "Not scored" in `ink-secondary` |
| Decision not saved | As the server has it: the mark of the state it still holds | The state the server holds, then the fourth line. It goes when the InlineError above the sheet is retried or dismissed |
| Kept, past review | A pencil loop round it, whether the shot was marked keep or the approval kept everything | The tick, "Kept" and its stars, if it has any. They can no longer change |
| Rejected, past review | Clean | "Rejected" in `caption` and `ink-secondary`, with no glyph. No shot of an approved roll says "Undecided" |
| Set aside | An empty `canvas` box that says "Set aside" in `caption` and `ink-secondary`, on a patch of `canvas`. Tags as usual | "Rejected", with the score and the rank it had |
| Deleted | The same box, saying "Deleted" | As Set aside |
| Preview error | The error glyph and "Preview didn’t load." in `caption-strong` and `error-ink`, and a secondary Button "Retry preview", 26px tall | Unchanged: the score and the rank are known |

A state is always said in words. The mark and the colour repeat it.

"No preview" means the analysis could not read any file of the shot. "Set aside" means the roll is closed, the shot was rejected and its files are in `_rejected/<roll>/` on the server: nothing is missing and nothing failed. "Deleted" means those files have since been deleted. No photo dims and no shot is crossed out: a shot is kept or it is not. "Preview error" means the browser could not load a preview that exists.

The score shows as a whole number from 0 to 100.

## Pointer and touch

A click or a tap on a shot that does not have focus gives it focus and nothing else. A click or a tap on the focused shot opens it in the ShotDetail, however long after the first. Nothing is drawn on the photo to say so: on a phone the PhoneActionBar's "Open shot" does. A double click has no meaning of its own.

## You provide

The shot's number, file name, preview, formats, state, stars, score, rank, reasons and the analysis's suggestion.

## In the app

An `<article>` that can take focus. Its accessible name carries what the eye reads: "Shot 22, DSCF4127, kept, 3 stars, edited, score 91, 1 of 5 in its group, pick". When the photo can't be shown with its edits, the server's reason ends the name: "… pick. DSCF4127 is shown without its edit: its preset 'Warm evening' doesn't fit this photo any more." "edit not shown" stands in the place of "edited" then, and "edited, quick version" for a quick version. The stars are one `role="img"` named "3 stars" ("1 star" for one).
