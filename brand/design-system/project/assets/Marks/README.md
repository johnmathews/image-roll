# Marks

The two grease-pencil marks: a loop for a kept shot and a cross for a rejected one. They are image-roll's signature.

- `pencil-loop-dark.svg`, `pencil-loop-light.svg`: the loop, in the dark and the light theme's `keep`.
- `pencil-cross-dark.svg`, `pencil-cross-light.svg`: the cross, in the dark and the light theme's `reject`.

Each file is drawn in a 312 by 212 box and holds two strokes on each path. Underneath is the halo: the theme's `canvas`, 9.5 wide, at 55% opacity. On top is the wax: 4.4 wide, with round caps and joins, roughened by one SVG filter. The halo keeps the mark visible on any photo.

These four files show one loop and one cross. In the app every shot draws its own from a seed, so no two marks match and a shot's mark never changes between loads. The two functions are in `components/bundle.js`, and the rules for drawing a mark over a photo are in the PencilMark component.

A file cannot follow the theme, which is why each mark ships twice. In a page, draw the SVG inline and set the strokes to `var(--canvas)` and to `var(--keep)` or `var(--reject)`.

Never recolour a mark, use one as decoration, or show one without the word Kept or Rejected beside it.
