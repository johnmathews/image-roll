# Marks

The grease-pencil mark: a loop for a kept shot. It is image-roll's signature.

- `pencil-loop-dark.svg`, `pencil-loop-light.svg`: the loop, in the dark and the light theme's `keep`.

Each file is drawn in a 312 by 212 box and holds two strokes on one path. Underneath is the halo: the theme's `canvas`, 9.5 wide, at 55% opacity. On top is the wax: 4.4 wide, with round caps and joins, roughened by one SVG filter. The halo keeps the mark visible on any photo.

These two files show one loop. In the app every kept shot draws its own from a seed, so no two marks match and a shot's mark never changes between loads. The function is in `components/bundle.js`, and the rules for drawing a mark over a photo are in the PencilMark component.

A file cannot follow the theme, which is why the mark ships twice. In a page, draw the SVG inline and set the strokes to `var(--canvas)` and to `var(--keep)`.

Never recolour the mark, use it as decoration, or show it without the word Kept beside it.
