The grease-pencil mark over a photo: a loop round a kept shot, a cross through a rejected one.

## Use

- An SVG that covers the photo box and 5px more on every side. Its drawing box is 312 by 212 and stretches to fit (`preserveAspectRatio="none"`). It takes no clicks and is hidden from screen readers, because the caption says the state.
- **Two strokes on each path.** Underneath, the halo: `canvas`, 9.5 wide, at 55% opacity. On top, the wax: `keep` or `reject`, 4.4 wide, with round caps and joins.
- **The wax is rough.** The top stroke passes through one SVG filter: fractal noise at 0.8, two octaves, moving the line by 2.4. The halo stays smooth.
- **The loop** is one turn that runs a little past its start.
- **The cross** (mockup `261229-rows-and-picks`, 2A) is two lines from corner to corner, each a little off. Both halos lie under both lines of wax.
- **The seed.** The path comes from the number under the photo, times 97. `ImageRoll.pencilLoop(seed)` in `components/bundle.js` returns the loop's path, and `ImageRoll.pencilCross(seed)` the cross's two. A shot's mark is the same on every load, and no two shots share one.
- **The order:** the photo, then the mark, then the PhotoTags.
- **A rejected photo dims:** 36% opacity and three quarters grey, so the kept photos stand out. Only the picture dims. The mark, the tags, the focus ring and the caption keep full colour, for text people must read is never faded. The browser draws the filter on the picture inside the photo's box, never on the box or the tile.
- Shots sit `space-4` apart so a mark never touches the photo beside it.

## States

| State | Mark | Colour |
| --- | --- | --- |
| Kept | Loop | `keep` |
| Rejected, and its photo shows | Cross | `reject` |
| Rejected, with no photo: "Set aside", "Deleted" | None: there is no photo to cross out | |
| Not viewed | None | |

The mark never stands alone. The caption says "Kept" or "Rejected" with its glyph in the same colour. A suggestion from the analysis draws no mark.

## Where it is not used

On the ShotDetail's large photo, which stays clean so the reviewer can judge it. On the roll list. As decoration anywhere.

## You provide

The state and the shot's number.

## In the app

Declare the filter once per page and point every mark at it. One filter per mark is slow on a sheet of a hundred shots.
