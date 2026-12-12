# Icons

Five glyphs, drawn for image-roll. Each sits beside a word and takes that word's colour.

- `kept`: a tick. Beside "Kept" and the kept count, in `keep`.
- `rejected`: a cross. Beside "Rejected" and the rejected count, in `reject`.
- `undecided`: a ring. Beside "Undecided", in `ink-secondary`.
- `video`: a triangle. On the play disc of a video's poster, in `ink`.
- `error`: a circled exclamation mark. Beside the first sentence of an error, in `error-ink`.

The first four are drawn in a 12px box with strokes of 1.5 to 1.8 and round caps. The error glyph is drawn in a 14px box. They are small on purpose: a caption is 12px type.

The files here are drawn in `#8a6e5c`, the dark theme's `control-border`, because an image cannot follow the theme and that brown shows on both the dark and the light page. In a page, draw the SVG inline with `stroke="currentColor"` (`fill="currentColor"` for the triangle and the dot), so the glyph takes its word's colour.

No glyph stands alone as a button. Need another one? Draw it in the same box at the same stroke, and add it here.
