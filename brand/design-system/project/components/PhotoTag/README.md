A small solid tag over a photo: the analysis's suggestion, the shot's file formats, or a video's length.

## Use

- 18px tall, `space-1-5` of padding at the sides, `radius-sm` corners.
- Always solid, so its contrast never depends on the photo under it. Most tags are `canvas` with `ink` text in `code-small`.
- A tag sits `space-2` from the photo's corner, above the PencilMark.

| Tag | Looks | Where | Says |
| --- | --- | --- | --- |
| Pick | `ink` fill, `on-ink` text, `label-small` | Top left | The analysis ranks this shot best in its group. One or two per group |
| Suggested reject | `canvas`, `ink`, `code-small` | Top left | The analysis found a clear failure: closed eyes, a blurred subject, an exact duplicate |
| Formats | `canvas`, `ink`, `code-small` | Bottom left | The shot's files, joined by a plus sign: "RAW+JPG", "RAW", "JPG", "HEIC", "HEIC+MOV" |
| Length | `canvas`, `ink`, `code-small` | Bottom right | A video's length: "0:42" |
| Play disc | 30px, `canvas`, `radius-full`, the triangle glyph | Centre | This shot is a video |

- A RAW file from any camera reads "RAW". A rendered file reads its own format. A video reads its container and resolution: "MOV 4K".
- Pick and Suggested reject never share a photo.

## States

A tag has none. It does not change when the shot is kept, rejected or focused.

## Never

`keep`, `reject` or `accent` on a tag. A suggestion is neutral until the reviewer decides. A see-through tag. Two tags in one corner.

## You provide

The text.
