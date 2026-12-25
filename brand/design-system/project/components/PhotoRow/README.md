A preset's photos as one row of small pictures, each with its name and its result under it.

## Use

- In the PresetsScreen, for the photos of the preset on screen: above the photo, and on a phone after its buttons (mockup `261225-preset-verdict`, option B).
- **One row at every width,** in the order of the file names. It never wraps and never sorts by result. What doesn't fit scrolls sideways.
- **The photo on screen is always in view.** When it changes, by key, by "Next photo" or by a press, the row moves it to the middle if it was out of sight. The row moves at once, without an animation. Scrolling it by hand changes nothing else.
- **One photo** is a button: a picture of 84 by 56px, the file's name in `code-small`, and its word in 18px. `space-1` of padding, `radius-sm` corners, `space-1` between two.
- **The picture** is image-roll's version, `radius-xs`. An upright photo is shown whole, in the middle of the same 84 by 56px. An adjusted preset's pictures have its sliders, curve and points.
- **The word:** a VerdictTag for "Fails" and "Fails badly". "Passes", "Rendering" and "Not finished" in `caption` and `ink-secondary`. "Not compared", "Export missing" and "Chart missing" in `caption` and `ink`, because the first two count as failing.
- A name longer than the picture ends in "…". The title of the screen has it whole.

## States

- **The one on screen:** a `tile` fill and a 1px `control-border` border, with `aria-pressed`. Hover: the fill.
- **No picture,** because the photo has no result or its picture didn't load: a 1px `control-border` border, 84 by 56px, with nothing in it. The name and the word stay. A picture that didn't load is asked for again when the photo has a new result, and once when the check ends.
- **Focus:** the 2px ring, inside the row's own `space-1` of padding, so the row never cuts it off.

## By keyboard and by ear

Every photo is a button in the Tab order, and focus brings one that is out of sight into view. A screen reader hears the group "Photos", then each name with its word, and which one is pressed. The pictures have an empty description: they add nothing to the name. The screen's own keys, L and H, work from the row too. Focus brings a photo that is cut off at the edge into view whole, but a press doesn't move it before it is let go.

## On a phone

The same row, with no scrollbar. The last picture is cut off at the edge, which shows that there is more. It takes 112px, however many photos there are.

## Never

A picture alone with no word. A mark or a colour on the picture for the result: the word says it, and the picture stays as it is. A second row.

## You provide

The photos, each with its name, its state and its small picture, the preset's look, where each photo's own tones end, and which one is on screen.

## In the app

`PhotoRow.vue`. The pictures are the `small` ones of the check, made for a screen with 3 pixels to a point (docs/api.md §4.19).
