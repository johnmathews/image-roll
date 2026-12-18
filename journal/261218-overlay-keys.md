# The overlay's keys: S for the mask, and no key lost

> Purpose: why the composition overlay's mask key moved from M to S, and why a layer key pressed on a shot whose overlay is still loading is now kept (#81, W15).

## 1. What John asked for

After testing the overlay on a real roll, John asked for two changes:

1. S shows the Subject mask, in place of M. S alone was free on the screens: it was only one of G's places (G then S, Settings), and it still is.
2. Any of O, S and D shows its layer at once, whatever layer is shown; the key of the layer shown still hides it. He had seen Depth on, pressed O, seen nothing change, and had to press D to hide Depth and O again to show Objects.

## 2. What the bug was

1. `useOverlayStore().toggle` already swapped one layer for another, and a press of O with Depth on worked in the shot view, the large view over it and the large view over the contact sheet: new end-to-end tests of every pair of keys passed before any change. Walking every demo shot with Depth on and pressing O switched each one too.
2. What did lose the key was timing. The layer belongs to the reviewer and stays on through L and H, but each screen refused a layer key until the new shot's overlay had come (`if (!overlay.value) return` in the shot view, `overlays.of(sheet.focusedId) === null` over the contact sheet). A key pressed in that gap was dropped. Then the overlay came, the layer already on (Depth) came up with it, and the reviewer had to press D to hide it and O to show Objects: John's sequence.
3. On the demo the gap is a few milliseconds. On the guest each answer reads the shot's file from the preview cache and traces the mask and the depth lines on request, so the gap is longer; it was not measured there. The tests hold the overlay request back to make the gap. This is the one way found to lose the key; John's exact moment was not seen.
4. Failing first, in the end-to-end suite: with Depth on, L, then O while the next overlay was held back, `data-layer` was `depth` where `objects` was expected, in the shot view and in the large view over the contact sheet. The unit tests showed the same.

## 3. What changed

1. `takesKeys(shot)` in `stores/overlay.ts`: a photo with a preview whose overlay has come or is still on its way takes O, S and D. A video, a shot with no preview, a shot the server answered has none, and a shot whose request failed take no key, as before. "On its way" is the store's own set of requests in flight: the screens ask for a shot's overlay in a watch that runs before the next key press, so a shot on screen is in it until its answer comes. Review caught a first version that read a failed request as still on its way, so O, S and D flipped a layer nobody could see. Both screens use it.
2. `LAYER_KEYS.mask` is `s`; the keyboard map, the keycaps, the shortcut sheet, the component READMEs, the CompositionOverlay preview and `docs/frontend.md` say S. The call is [brand-design.md](../docs/brand-design.md) §10, call 93. The mockup `261218-composition-overlay` keeps M: it records what was proposed.
