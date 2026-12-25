All photos of a preset at once, each as a pair: Lightroom's version above image-roll's.

## Use

- On the DefineScreen, while no photo is open (mockup `261225-preset-sliders`, option B). It shows whether one setting suits every photo.
- **Three columns**, two below 1024px and on a phone. `space-2` between two, `space-1` on a phone. The order is that of the file names, as in the PhotoRow.
- **One pair** is a button: two pictures of 3 to 2, one on top of the other with `space-0-5` between them, both `radius-xs`. Under them the file's name in `code-small` at the left and its word at the right.
- **The upper picture** is Lightroom's and never changes. **The lower one** is image-roll's with the changes, and follows them while they move. A line above the photos says which is which, once: "Lightroom above, image-roll with your changes below. Press a photo to see it large."
- **While the clipped tones show,** the lower picture is the grey one of the ClippingControls, and the line reads "Lightroom above, what image-roll clips below: black, white, and grey for the rest."
- An upright photo is shown whole, in the middle of the same 3 to 2.
- **The word** is the PhotoRow's: a VerdictTag for "Fails" and "Fails badly", `caption` for the rest.

## States

- **Hover:** a `tile` fill. **Focus:** the 2px ring.
- **No picture,** because the photo has no result or its pictures didn't load: two boxes with a 1px `control-border` border and nothing in them. The name and the word stay. The pair still opens, and the open photo says why.

## By keyboard and by ear

Every pair is a button in the Tab order, named "Open DSCF4103, Passes". The pictures have an empty description: they add nothing to the name. Coming back from an open photo, focus is on its pair.

## Never

A third version in the pair. A mark on a picture for its result.

## You provide

The photos, each with its name, its state and its two pictures, the look as it stands, and where each photo's own tones end.

## In the app

`PhotoPairs.vue`. The pictures are the check's, reduced to 960px by the server when they are asked for (docs/api.md §4.19), and loaded as they come into view.
