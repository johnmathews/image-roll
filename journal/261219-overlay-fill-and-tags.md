# The overlay's depth fill, role-only tags and the depth colours

> Purpose: the front end of John's D36, D37, D38 and D39 (#81, W16 and W17): the depth bands drawn as shaded areas in the colours kept for the reviewer's account, the object tags reduced to their role, and the Settings row that switches the colours. The server side is [261219-preferences-and-depth-regions](261219-preferences-and-depth-regions.md).

## 1. What John decided

1. **D36.** The depth layer shades each band's area. B, three hues (cyan, violet, magenta at 40%, no line), is the default; A, pale to deep (far to near at 35%, with a 1px `ink` line on a 3px halo between bands), is a setting. Band tags keep their words and gain a chip of the hue.
2. **D37 (2b).** A box's tag names its role alone: "Subject", "Supports", "Competes". The detector's COCO class misnamed everyday things (a towel as "Chair"). Every box keeps its own tag, each role its own line: solid, dotted, dashed.
3. **D38.** The colours belong to the account, not the browser: no localStorage, a new "Your account" heading above "This browser" in Settings, "Kept for your account, on every browser."
4. **D39 (3a).** The Settings row reads like the theme's: three chips and the set's name, one secondary button naming the other set, a line on red-green colour blindness.

The mockup is `brand/design-system/mockups/261218-overlay-depth-fill/`, now marked decided. The calls are 94 to 97 in `docs/brand-design.md` §10.

## 2. The design system first

1. **Tokens.** Six roles in `tokens.json`: `band-hues-far`, `-middle`, `-near` and `band-ramp-far`, `-middle`, `-near`, one value in both themes, because the photo under them does not change with the theme. `npm run tokens` regenerated `tokens.css`.
2. **Foundations.** A Colour bullet, "Cool hues mean a depth band.", and the photo-lines section rewritten: objects and the mask still never tint the photo and no hue tells their lines apart; the depth layer alone shades it.
3. **Cards.** CompositionOverlay (README and preview: role tags, the dotted Supports line, both fills with chips) and SettingsScreen (README and preview: "Your account", both sets, Saving… and a refusal).
4. **`checks.json` unchanged.** The chips sit in a 1px `ink` ring on the tag's `canvas`, so the ring, not the hue, carries contrast, and `ink` on `canvas` is measured already. The fills carry no text.

## 3. The app

1. **Preferences store.** `stores/preferences.ts` reads `GET /api/preferences` once after each login (`App.vue`'s `inApp` watcher) and resets at the login screen. A failed read leaves three hues and says nothing; Settings asks again when it opens. `setDepthColours` takes one press at a time, sends `PUT`, and takes the server's full answer. When the server does not answer it re-reads, and a change the read finds kept is no failure.
2. **The fill.** `depthDrawing` in `lib/overlay.ts` turns `depth.regions` into one `evenodd` path per band, drawn far to near; `lines` become strokes only with `ramp`. The colours come from CSS variables picked by `data-depth-colours` on the overlay and on the legend, so a switch in Settings needs no prop.
3. **Tag placement.** The old percentage offsets could not keep tags apart once every box has its own tag. `placeTags` is a pure function in pixels: edge tags first, then band tags at the right, then box tags above, inside top, below, inside bottom, each 4px inside the photo and moved down past anything in its way, the formats tag included, or up when there is no room below; with no free place at all a tag stays on the photo and may cover another. `CompositionOverlay.vue` measures the tags after layout, on resize and when the fonts arrive, and hides a tag until it is placed.
4. **Legend.** Objects shows a sample only for roles with a box and adds "Only what the detector knows has a box."; Depth lists the bands with chips and "Colours: three hues. Change them in Settings."
5. **Settings.** A FactRow "Depth colours" under "Your account", with `AppButton`'s `busy` (Saving…) and `reach` (44px on a phone), and an `InlineError` for a refusal.

## 4. What the end-to-end run and the review found

1. **A tag wider than the photo.** On a phone the upright forest photo is narrower than "Cut off at the top edge" or "Middle 58% · subject", so the tag left the photo. An overlay tag now has a `max-width` of the photo less 8px and wraps onto a second line, and `placeTags` clamps a band's tag to 4px inside like every other. The first try set `white-space: normal` and `height: auto` in `main.css`'s `@layer components`, which Tailwind v4's `@layer utilities` always beats, so PhotoTag's own `h-4.5 whitespace-nowrap` won: the tag's box shrank and its words ran past its canvas onto the photo, and the end-to-end check, which measured the box, passed. The review found it. PhotoTag now takes `wrap`, which swaps those two for `min-h-4.5 py-px whitespace-normal`, the overlay's tags use it, the tag's measured height feeds `placeTags`, and the check asserts that no tag's words overflow it (`scrollWidth` and `scrollHeight`), with the forest given "Subject cut off" so its edge tag is the longest: it failed before the fix and passes after.
2. **A tag stepped off the photo.** `placeTags` moved a band's tag, or a box's last resort, down while it hit another, checking before the step, so the last step could land below the photo: two bands starting near the bottom of a phone's 3:2 photo put the second tag off it. A tag now steps down only while it still fits, then up from where it started, and with no free place stays at its start inside the photo.
3. **A change on its way at logout.** `setDepthColours` dropped a pending read but never checked again: a change answered after logout wrote the last reviewer's colours for the next one, and a refused change that had dropped the login read left the store at `loading` with the defaults for good. A change now belongs to the session it was sent in, logout ends it, and a refused change that dropped a read reads again.
4. **The forest's Objects layer has no tag:** the detector found no subject there, so the no-overlap test checks only the layers that draw one.
5. **A seam between bands.** With the real regions a hairline of the photo showed where two bands meet: each area's edge is anti-aliased on its own, so two neighbours each half-covering a pixel leave part of it bare, and the back end's simplification leaves a sliver up to 0.002 of the photo where the foreground meets the background. Each area is now stroked 1.5px in its own hue (non-scaling, round joins), drawn far to near, inside the one group that carries the opacity. Measured by drawing the areas opaque over green and then magenta and counting the pixels that change: before, 21,818 to 57,730 over the demo roll's 37 shots with depth (at 1000px and 390px, at 1x and 2x); after, none. `overlay.spec.ts` keeps the check for the café in both sets.
6. **The salmon wedge** at the café's foreground is not a seam: the demo's depth map puts the foreground's top at 0.72 of the height for part of the width, above the drawn ground at 0.74, so the magenta lies on the beige wall there. The fill draws what the depth map says.
7. **A flaky unit test.** The banned-words test in `copy.spec.ts` made one `expect` per sentence and word, tens of thousands of calls: about 0.7s alone, 1s in the full suite, and past the 5-second timeout under load (six full suites at once timed it out in six of six). It now gathers the offenders and makes one assertion, in 9ms. The search spec's 50ms markdown timing test also fails under that load; it is older than this change and left as it is.

## 5. Deviations from the mockup

1. The screen-reader list counts boxes per role ("Subject: 3 boxes."), as the mockup does, with no class name.
2. The mockup's drawn outer edge of the subject is not drawn: the app draws what the server sends.
3. The legend's facts keep the app's existing sentences.
4. `data-depth-colours` sits on the overlay and the legend, not on `<html>`, since the value comes from the account store, not a browser composable.

## 6. Tests

1. Unit: the store (10 tests), the client's two calls and its 422, the Settings row's states, and the overlay's fills, tags and `placeTags` (8 placement cases).
2. End to end, against the real server: the contract for `/api/preferences` and `depth.regions`; role-only tags with no overlap at 1280px and 390px; the fill's computed colours in both sets; a switch in Settings seen on the overlay, after a reload and in a fresh browser context with empty storage; a refusal; a failed read; axe on Settings and the depth layer in both themes and at 390px.
