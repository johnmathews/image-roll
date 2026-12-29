# Icons

Eight glyphs, drawn for image-roll. Each sits beside a word and takes that word's colour, except `out`, which takes `ink-secondary` beside a path in `ink`.

- `kept`: a tick. Beside "Kept" and the kept count, in `keep`.
- `rejected`: a cross. Beside "Rejected" and the rejected count, in `reject`.
- `not-viewed`: a ring. Beside "Not viewed", in `ink-secondary`.
- `video`: a triangle. On the play disc of a video's poster, in `ink`.
- `error`: a circled exclamation mark. Beside the first sentence of an error, in `error-ink`.
- `out`: an arrow up and to the right, ↗. After the underlined path of a row that opens a doc on the documentation site in a new tab (a SearchPanel source), in `ink-secondary`.
- `star`: a five-pointed star, filled. After "Kept", one per star of a kept shot's rating, in `keep` (mockup `261216-star-ratings`, A and 1). A keeper with no stars shows none.
- `star-empty`: the same star outlined. Only in a rating control, for a place above the rating, in `ink-secondary`. Never on a tile.

`kept`, `rejected`, `not-viewed`, `video` and `out` are drawn in a 12px box with strokes of 1.5 to 1.8 and round caps. The two stars share that box: ten points round (6, 6.45), 5.7 to the tips and 2.45 to the inner corners, with round joins, filled with a 0.6 stroke for `star` and a 1.1 stroke alone for `star-empty`. On a tile a star is drawn at 11px, with 1px between stars. The error glyph is drawn in a 14px box. They are small on purpose: a caption is 12px type.

The files here are drawn in `#8a6e5c`, the dark theme's `control-border`, because an image cannot follow the theme and that brown shows on both the dark and the light page. In a page, draw the SVG inline with `stroke="currentColor"` (`fill="currentColor"` for the triangle and the dot), so the glyph takes its word's colour.

## The tab icon

`tab-icon.svg` is the picture a browser shows on the app's tab: the focused shot. A 3:2 photo box in `tile` with the `focus` ring round it, on a square of `canvas` with rounded corners, in the dark theme's values. It is drawn in a 32px box and holds no letter. It is no logo and no app icon: it is used on the tab and nowhere on a screen. The app serves a copy as `/favicon.svg`, and a test fails when the copy differs.

## More glyphs

No glyph stands alone as a button, with one exception: a rating control's stars are buttons, each named for a screen reader ("3 stars"), in a group named "Stars for DSCF4128" (ShotDetail, LargeView, PhoneActionBar). Need another one? Draw it in the same box at the same stroke, and add it here.
