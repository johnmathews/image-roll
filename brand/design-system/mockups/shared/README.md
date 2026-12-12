# Shared files for the 261212 mockups

The six mockups dated 261212 (questions 1 to 6 of work unit W7) draw the same app. These three
files draw it once. Each mockup folder holds a link to each file, and `mockup.py build` copies the
linked files into that mockup's `dist/`.

| File | What it holds |
| --- | --- |
| `screen.css` | The components' own rules, copied from `../../project/components/<Name>/preview.html`. A preview folds at a window width. These rules fold at the width of the device a screen is drawn in, so a 390px phone sits beside a desktop on one page. Also the page's own layout: a state, a device |
| `screen.js` | `window.IR`: functions that return a screen's HTML in the previews' markup (the shell, the header, a group, a shot, the shot view, the bars, a toast, an error), the roll every page draws, and the contrast measures. The seeded pencil marks are a copy of `../../project/components/bundle.js` |
| `photos.js` | The drawn stand-ins for photos, copied from the ContactSheet preview. No photograph is loaded |

A later mockup can link to these files too. A change to a component's preview is copied here by
hand.

The desktop device is 1000px wide inside its border, the narrowest width at which the roll list
sits at the side. The phone device is 390px wide.

After these mockups were picked, the reject state was removed (ADR-0013, 2026-12-12): a shot is kept or undecided, and what the mockups call rejected is now every shot not kept. These files still draw the reject state and its pencil cross, which the components no longer have, so the six mockups stay as they were picked.
