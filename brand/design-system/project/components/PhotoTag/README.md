A small solid tag over a photo: the analysis's suggestion, the shot's file formats, whether it has edits, or a video's length.

## Use

- 18px tall, `space-1-5` of padding at the sides, `radius-sm` corners.
- Always solid, so its contrast never depends on the photo under it. Most tags are `canvas` with `ink` text in `code-small`.
- A tag sits `space-2` from the photo's corner, above the PencilMark.
- **Wrapping** (`wrap`): a tag that can be wider than the room it has, the CompositionOverlay's on an upright photo on a phone, takes the room's width as its most and wraps its words onto more lines, at least 18px tall with 1px above and below. Every other tag is one line, 18px tall, and never wraps.

| Tag | Looks | Where | Says |
| --- | --- | --- | --- |
| Suggested | `ink` fill, `on-ink` text, `label-small` | Top left | The analysis ranks this shot best in its group. One or two per group |
| Suggested skip | `canvas`, `ink`, `code-small` | Top left | The analysis found a clear failure: closed eyes, a blurred subject, an exact duplicate |
| Formats | `canvas`, `ink`, `code-small` | Bottom left | The shot's files, joined by a plus sign: "RAW+JPG", "RAW", "JPG", "HEIC", "HEIC+MOV" |
| Edited | `canvas`, `ink`, `code-small` | Bottom left, `space-1` after the formats | The photo is drawn with the edits saved for it, or that picture is on its way. Where there is no photo to see ("Preview didn’t load.", "Set aside", "Deleted", "No preview") it says only that the shot has edits |
| Quick version | `canvas`, `ink`, `code-small` | On a tile, in the place of "Edited". Above the formats where both don't fit, `space-1` between them | The edits are drawn on the JPG until the RAW file is ready, so the colours can still change (mockup `261228-turn-and-auto`, 2A) |
| Edited, quick version | `canvas`, `ink`, `code-small` | In the shot view, in the place of "Edited" | The same: a large photo has room for both words |
| Edit not shown | `canvas`, `ink`, `code-small` | In the place of "Edited". Where a narrow tile has no room for both, it goes above the formats, `space-1` between them | The photo has edits and can't be shown with them, so this is the plain one. The opened shot says why (mockup `261226-edit-not-shown`, A) |
| Length | `canvas`, `ink`, `code-small` | Bottom right | A video's length: "0:42" |
| Version | `canvas`, `ink`, `code-small` | Bottom left, or both corners with the split | Whose version the ComparisonView shows: "image-roll", "Lightroom", "Difference map" |
| Play disc | 30px, `canvas`, `radius-full`, the triangle glyph | Centre | This shot is a video |

- A RAW file from any camera reads "RAW". A rendered file reads its own format. A video reads its container and resolution: "MOV 4K".
- Suggested and Suggested skip never share a photo.
- "Suggested" is the app's tip (mockup `261229-rows-and-picks`, 3B). It does not say "pick", because picking is what the reviewer does.

## States

A tag has none. It does not change when the shot is kept, rejected or focused: a rejected photo dims under it and the tag does not.

## Never

`keep`, `reject` or `accent` on a tag. A suggestion is a hint and never a state. A see-through tag. Two tags in one corner: "Edited", its two quick versions or "Edit not shown" with the formats is the one exception, for both say which picture this is, and Suggested may hold the corner above.

## You provide

The text.
