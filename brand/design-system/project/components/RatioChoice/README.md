The shape of a crop: free, the photo's own, or one of four.

## Use

- In the EditView's crop mode, at the top (mockup `261216-edit-view`, option 2A).
- **Six choices**, in this order: "Free", "Original", "3:2", "4:3", "1:1", "16:9". A word is `label`, a ratio is `code`. "Original" is the shape of the camera's own picture, its JPG or HEIC, also on a RAW file that holds more.
- They stand three in a row, `space-1` apart, each 28px tall with `radius-sm` corners and a 1px `control-border`. The chosen one has a `tile` fill and an `ink` border.
- **Under 640px** all six are in one row, 36px tall and 44px wide at least, and each takes a press over 44px of height.
- A press gives the crop that shape at once. The crop stays about as large as it was, and its middle stays where it was.
- **Turned:** "Swap to portrait" turns the shape and never the photo ("Turn photo" does that), and then each ratio reads the other way round: "2:3", "3:4", "9:16". "Swap to landscape" turns it back. The button is absent on "1:1".

## States

Default, hover (a `tile` fill), chosen, and focus (a solid 2px `focus` ring at a 2px offset). None is ever off: a crop works on every photo.

## By keyboard and by ear

A radio group named "Ratio". Tab reaches the chosen one and the arrows move the choice. A takes the next one from anywhere in crop mode, and O swaps. After a click or a tap the focus goes back to the crop, by the EditView's rules (Where the keys go).

## Never

A small drawing of the shape in place of the ratio. A ratio of the reader's own: "Free" does that.

## You provide

The chosen ratio, and whether it is turned.
