The part of a photo that stays, drawn on the whole photo, with its handles, its grid and a shade over the rest.

## Use

- In the EditView's crop mode only (mockups `261216-edit-view`, option 2A, and `261226-edit-raw-and-presets`, option 3A). Outside it the photo is drawn cropped, with nothing over it.
- **The whole photo** is on the stage, with the tones it has now. A photo that is straightened, or has its perspective corrected, is drawn that way, so its outline is no longer a rectangle.
- **The edge of the crop** is 1px `ink` with a 1px `canvas` halo on both sides, so it holds on a dark photo and on a bright one.
- **The shade** over the part that goes is `canvas` at 72%. It is mixed from the role in place (`color-mix`), and is no token of its own.
- **Eight handles**, at the corners and at the middle of each side: 12px squares in `ink` with a 1px `canvas` border. Each takes a press over 26px each way, and over 44px on a phone. Where two targets meet on a small crop, the nearer handle takes the press.
- **The grid** is `ink` lines at 50%, 1px. It is 3 by 3, and 6 by 6 as soon as Straighten, Vertical or Horizontal is off 0, for then the eye needs lines near every wall.

## No empty corner

The crop never reaches past the edge of the photo. When the photo is straightened, the crop gets smaller by itself until it fits, and it gets its old size back when Straighten goes back to 0. "Size" in the panel shows what is left: in 3:2, 1° costs 5% of the photo and 3° costs 14%.

## A photo turned a quarter

"Turn photo" in the panel, or R, turns the photo a quarter clockwise (mockup `261228-turn-and-auto`). The crop turns with it: the same part of the scene stays, and its size reads the other way round. The handles, the grid and the shade stay upright.

## A RAW file that holds more than its JPG

A camera set to 16:9 or 1:1 cuts its JPG, and the RAW file keeps the rest of the scene. The two share one crop, by these rules:

1. **With no crop,** both files show the JPG's part. On the RAW file, crop mode shows the rest of the scene under the shade.
2. **On the JPG the handles stop at the JPG's edge. On the RAW file they go to the RAW file's edge.**
3. **A crop drawn past the JPG's edge** shrinks to that edge while the JPG is on show, and the larger one returns with the RAW file. A free crop is cut there, and one with a ratio gets smaller in its shape. A drag on the JPG makes a new crop, and the larger one is gone.
4. **The edit remembers it** as `beyond_camera`: true when a hand drew the crop past the camera's own picture, on the RAW file. It is false by default, and always false without a crop.

## With a pointer or a finger

- A drag inside the crop moves it. A drag on a handle moves that side or corner. With a ratio chosen, the shape stays.
- A drag that ends outside the photo stops at the edge of the file on show. Nothing is refused and nothing jumps.

## By keyboard and by ear

- The crop has the focus as crop mode opens, and gets it back after a press elsewhere (EditView, Where the keys go). Tab goes through the eight handles.
- The arrows move the crop, or the handle in focus, by 1% of the photo, and with ⇧ by 5%.
- The crop is a group named with its size: "Crop, 5410 × 4057". A handle is a button: "Bottom right corner of the crop". The new size is said once the keys rest.
- **⌘Z or Z takes back one step,** and ⇧⌘Z or ⇧Z puts it back: a move, a turn, a ratio or a straighten. A drag, or a quick run of one key, is one step. The crop shows the change, so nothing is said until no step is left: "Nothing to undo in this crop." or "Nothing to redo in this crop."
- **Focus:** a solid 2px `focus` ring, 2px outside a handle, and inside the crop's own edge, where the photo's edge can't hide it.

## Never

A crop drawn over a photo outside crop mode. A label or a size on the photo: the panel has it. `accent` or `keep` on a line or a handle. A grid that stays after the crop is applied.

## You provide

The photo with its tones, where its four corners lie once it is straightened, the crop as shares of that photo, and where the JPG lies in the RAW file.
