# Reviewer preferences and the depth bands as areas

> Purpose: the server side of John's D36 and D38 (#81, W18): the depth overlay's bands drawn as shaded areas in one of two colour sets, and that choice kept with the reviewer's account. A front-end engineer builds the drawing and the Settings row against the same contract.

## 1. What John decided

1. **D36.** After testing the composition overlay on a real roll, John asked for each depth band (foreground, middle, background) to be a shaded area, not only the dotted lines between them. Two colour sets: `hues` (three hues, the default) and `ramp` (pale to deep). The reviewer picks one in Settings.
2. **D38.** The choice belongs to the reviewer's account and follows them to every browser, not to one browser as the theme does.

## 2. Preferences in the catalogue

1. **Why a table of its own.** The `account` table (0006) holds a row only once the password is changed, and its hash may not be null, so a reviewer who never changed the password would have nowhere to keep a choice. Migration `0008_preferences` adds `preferences(name, value, changed_at, changed_by)`, STRICT, one row per preference set. The decision and the alternatives are [ADR-0030](../docs/adr/0030-reviewer-preferences-live-in-the-catalogue.md).
2. **Names in Python.** `image_roll.catalogue.preferences` names each preference, its values and its default. The schema checks neither, so a new preference needs no migration. A stored value a later release no longer takes reads as the default.
3. **The store.** `Catalogue.preferences()` and `Catalogue.set_preferences(changes, actor=...)`: all or none, one `preference_changed` event per value that changes, and the same value again is no change. The event joins the store's own names, so `record_event` refuses it.
4. **The API.** `GET /api/preferences` answers `{"depth_colours": "hues"}`, every preference with its default. `PUT` takes one or more and answers the same. An empty object, an unknown name or a value not taken is `422 preference_invalid`, checked before the catalogue is opened. Behind the login, JSON only, same-origin only, never creates a catalogue ([api.md](../docs/api.md) §4.18).
5. **Upgrade.** Schema 8 is one-way. The runbook's §3.1 item 12 says to back up first and run `image-roll init` as the service user after the install.

## 3. The depth bands as areas

1. **The contract.** `depth.regions`: one entry per band present, near to far, `{"band", "outlines"}`, each outline a closed path that SVG's `evenodd` fills as exactly that band. `lines` and `bands` are unchanged.
2. **How they are built.** The two traces that make `lines` (the softened maps of `labels >= 1` and `labels >= 2`) are reused, not traced again. `closed_along_edge` joins a trace's lines that run edge to edge into closed outlines along the photo's edge: walking the edge clockwise from the top left corner, the edge is inside the area at the start when the corner cell is, and in and out by turns past each line's end. The same lines with the corner turned over give the rest of the photo. So the foreground is the rest beside the first trace, the background the area of the second, and the middle both areas' outlines, which `evenodd` makes the band between.
3. **Why from the lines.** A first idea, tracing each split again on a map padded with zeros so that its contours close along the edge, puts the closing line half a cell inside the photo wherever the softened edge cell is short of 1. Building from the lines themselves makes every outline point either a line's own point or a point of the photo's edge, so a fill never strays from its line and two neighbours share the same points.
4. **Tiling.** Measured on a 400 by 600 sample grid with the crossing rule: no gap and no overlap on any demo overlay or on 40 synthetic ground-plane maps. Where the foreground meets the background with no middle between, the two lines are simplified apart and can leave a sliver up to the tolerance, 0.002, wide; the tests allow that much.
5. **Size.** Each line now travels three times (in `lines` and in the region on each side). The demo roll's overlays went from 0.6 to 1.9 KB to 1.1 to 3.6 KB. Synthetic maps with ragged edges came to a median of 13 KB for the depth part with the regions, 4.5 KB without. No overlay written by the real models has been measured. `docs/api.md` §4.17 item 5 says so in place of "about 1 KB".
6. **The demo.** The demo writes band maps, and the server traces them, so the demo roll serves regions with no change to `demo/overlay.py`.

## 4. For the front end

1. `frontend/src/api/types.ts`: a `regions: { band: OverlayBandName; outlines: OverlayPoint[][] }[]` field in `Overlay.depth`, and a `Preferences` type, `{ depth_colours: 'hues' | 'ramp' }`.
2. `frontend/src/api/client.ts`: `GET` and `PUT /api/preferences` in `ENDPOINTS`, which `api-contract.spec.ts` checks against `/api/openapi.json`.
3. `frontend/e2e/api-contract.spec.ts`: the fields of `GET /api/preferences`, and `depth.regions` of a demo overlay.
