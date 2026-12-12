The grease-pencil mark over a photo: a loop round a kept shot.

## Use

- An SVG that covers the photo box and 5px more on every side. Its drawing box is 312 by 212 and stretches to fit (`preserveAspectRatio="none"`). It takes no clicks and is hidden from screen readers, because the caption says the state.
- **Two strokes on one path.** Underneath, the halo: `canvas`, 9.5 wide, at 55% opacity. On top, the wax: `keep`, 4.4 wide, with round caps and joins.
- **The wax is rough.** The top stroke passes through one SVG filter: fractal noise at 0.8, two octaves, moving the line by 2.4. The halo stays smooth.
- **The loop** is one turn that runs a little past its start.
- **The seed.** The path comes from the number under the photo, times 97. `ImageRoll.pencilLoop(seed)` in `components/bundle.js` returns the path. A shot's mark is the same on every load, and no two shots share one.
- **The order:** the photo, then the mark, then the PhotoTags.
- **No photo dims.** A shot that is not kept draws no mark and keeps its photo as it is.
- Shots sit `space-4` apart so a loop never touches the photo beside it.

## States

| State | Mark | Colour |
| --- | --- | --- |
| Kept | Loop | `keep` |
| Undecided | None | |

The mark never stands alone. The caption says "Kept" with its glyph in the same colour. A suggestion from the analysis draws no mark.

## Where it is not used

On the ShotDetail's large photo, which stays clean so the reviewer can judge it. On the roll list. As decoration anywhere.

## You provide

The state and the shot's number.

## In the app

Declare the filter once per page and point every mark at it. One filter per mark is slow on a sheet of a hundred shots.
