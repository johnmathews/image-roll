A video on the contact sheet: its poster, its length, and never a score.

## Use

It is a ShotTile with these differences.

- **The poster** is fitted whole in the same 3:2 box.
- **The play disc** sits in the centre: 30px, `canvas`, `radius-full`, with the triangle glyph in `ink`. It says "this is a video". It is a mark and plays nothing.
- **The tags:** the container and the resolution at the bottom left ("MOV 4K"), the length at the bottom right ("0:42").
- **The caption:** the length takes the score's place on the first line, in `code`. The second line has the state, its glyph and its word as on a photo, and "Not scored" on the right. That it is a video, the disc and the length say.
- A video has no score, no rank, no reasons and no Suggested tag. E does nothing on it.

## States

- **Not viewed:** as above, with the ring and "Not viewed".
- **Kept by hand, and rejected:** the PencilMark, the dimming and the state word, exactly as on a photo. The mark is drawn under the disc and the tags, which keep full colour. "Not scored" stays.
- **Focused:** as the ShotTile.
- **Preview error:** as the ShotTile. The error and "Retry preview" take the disc's place.
- **No preview:** the box has no poster. The play disc takes a 1px `control-border`, so it shows on the `canvas` box, and "No preview" sits `space-1` under it in `caption` and `ink-secondary`. The two are centred together in the room above the tags, and never overlap.

## You provide

The video's number, file name, poster, container, resolution, length and state.
