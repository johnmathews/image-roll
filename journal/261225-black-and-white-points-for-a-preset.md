# Black and white points for a preset (W17)

2026-12-25. A preset can now set how far each photo's darkest tones go to black and its lightest to white, and the app can show what is clipped (#14, [ADR-0042](../docs/adr/0042-a-preset-has-a-black-and-a-white-point.md)).

## 1. Why the number is not a share of the pixels

1. The mockup's slider set the share that is clipped, from off to 5%. Its first step moved the darkest tone by 7 to 58 of 255, depending on the photo.
2. The slider now goes from 0 to 100, the part of the way that each photo's own darkest tones go. John agreed: "yes, thats ok."
3. This works on the finished picture. So the browser draws it, and no render from before the LUT is needed.

## 2. What was measured

1. **Reduced against full pictures.** The browser reads a photo's tones from the picture of 960px. On 75 pictures exported from Lightroom its darkest 0.1% was 1.6 tones from the full picture's on average and 9 at most, its lightest 0.6 and 6. The largest differences were in a preset with a faded black.
2. **Not image-roll's own renders.** The Mac has darktable 5.4.0 and the recipe needs 5.8.0.
3. **Speed.** 15 pictures of 960px with a filter each follow the slider at 60 pictures a second on an M2 Max.

## 3. On the way

1. **A browser cuts a painted tone down.** The curve's darkest tone at 30 was painted as 29, because 30 of 255 is 0.117647 in the filter's table. The tables with a black or a white point now say whole tones, a hair over. The table without one is as it was, so no saved look changed, and it still paints up to one tone low.
2. **"Clipped" has another meaning.** It counted pure black after the look. With the darkest tone at 30 that is always 0%, also when a tenth of the photo is one flat tone. It now counts what ends at the lowest tone the look can give, and what was clipped before the look too.
3. **A flick on a zoomed photo lost the next tap,** left over from the curve. Chromium reads it as a fling. The photo now prevents `touchstart` while it is zoomed, as the graph does.

## 4. Open

1. The flick on the split line of a photo that is not zoomed can still lose the next tap. Preventing the touch there would stop the page from scrolling.
2. The Edit view, with points for one photo, and the same formula in the renderer.
