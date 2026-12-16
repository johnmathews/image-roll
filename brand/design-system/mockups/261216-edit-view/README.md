# The first Edit view

**Question:** how the first Edit view looks and behaves: exposure, contrast and crop on one shot,
opened with ⇧E from the contact sheet, the shot detail or the large view, and left with Save edits
or Cancel. Stays as it is: the word Edit and its key ⇧E (call 66; E stays the large view), the
shot detail, the large view and the sheet around it, every colour role, the 15px type ceiling,
square corners, and the rule that every action has a key. The original is never changed
(CLAUDE.md rule 1): an edit is a list of settings saved with the shot, and the photo on screen is
drawn from it.

**Status:** decided

**Link:** https://claude.ai/artifact/7dci3zEsynBMYv53FHLqv9 (private, made 2026-12-16; slug `35b39d06-bb64-4bc5-a0a4-a1b47e631502`).

## Why

Issue #14. The review app has no Edit view: Edit shows at 40% and says "Edit is coming. Nothing
changed." in four places (call 48, mockup [261212-edit-coming](../261212-edit-coming/README.md)),
and the README's goals and its "Edits (non-destructive)" section promise exposure, contrast and
crop in the browser, with dodge and burn after. John chose "Mockups only" for this run on
2026-12-16. Dodge and burn, presets and LUTs are out of scope.

Checked in the code and docs: Edit's key is **⇧E**, not E. E opens the large view since call 65,
and ⇧E says "Edit is coming." today ([docs/frontend.md](../../../../docs/frontend.md) §5, item 8;
`frontend/src/composables/editComing.ts`).

## Proposed, to confirm with the pick

1. **Edit works on a roll in review.** It is absent on a roll past review and between the two
   presses of Approve roll, as Keep shot is; ⇧E there says what P says. Editing a closed roll's
   keeper is a later question (it would need a second upload).
2. **Saving an edit does not keep the shot.** The panel shows the shot's state word, so an
   undecided shot reads Undecided while it is edited. The alternative, "Save edits keeps the
   shot", saves a press and could keep a shot by accident.
3. **The review keys rest in the Edit view.** L, H, P, U, X, E, G, ⇧A, ⇧J and ⇧K do nothing there;
   `?`, `/`, ⌘K and ⇧T still work. Leaving is Save edits or Cancel, so no key moves to another shot
   with changes not saved.
4. **Z in the Edit view undoes the last change**, one step at a time, with no toast. After leaving,
   the toast's Undo (Z) undoes the save, or brings back what Cancel discarded.
5. **A video has no Edit** (README, decision 12): absent from the side panel and the phone's bar,
   and ⇧E says "Videos aren't edited."
6. **Closing the tab with changes not saved** asks the browser's own question (`beforeunload`).
7. **Straighten is left out of v1.** It needs a rotation in the preview and in the render, the
   largest crop that fits a turned photo, and a third control in crop mode. The crop section has
   room for it under the ratios.

## Options

### 1. Where the controls sit

Both open over the whole window, as the large view does. Drawn at 1280 by 800 and 1000 by 720.

- **A. A side panel, as the shot detail has.** The photo at the left; a 280px panel on `panel` at
  the right (`--candidate-side`) with the shot's number, name and state, the file the edit reads,
  then Light (Exposure, Contrast), Crop, Compare and Reset edits. The chosen slider (the one ← and
  → move) takes the palette's highlighted row: a `tile` fill and the 2px `accent` marker. The head
  holds Cancel at the left and, at the right, what is not saved and Save edits, the one primary
  button. The keys sit along the foot as the ShortcutBar.
- **B. The tools in a row under the photo.** The photo takes the full width, one row of tools on
  `panel` under it, the shot's name in the head. Cost: the row takes height, the scarcer side of a
  landscape window; it wraps to two lines at 1000px; a portrait photo loses most; dodge and burn
  would need a second row; the state word has no place.

Measured on the page, a 3:2 photo is drawn at 934 × 623 in A and 863 × 575 in B at 1280, and at
654 × 436 in A and 683 × 455 in B at 1000.

Recommended: **A.** It is the shot detail's layout, so nothing new to learn; the photo is larger at
1280 and only 4% smaller at 1000; a portrait photo keeps the full height; and the panel has room for
later tools.

### 2. How crop works

In both: ratios Free, Original (the photo's own shape), 3:2, 4:3, 1:1 and 16:9 as a radio group; a
ratio keeps the crop about as large as it was and centred where it was; "Swap to portrait" turns it
(absent on 1:1); the crop's edge is 1px `ink` over a 1px `canvas` halo, as the pencil mark has a
halo; eight handles, each a button that Tab reaches and the arrows move; rule-of-thirds lines while
a handle is dragged.

- **A. Crop is a mode.** Outside it the photo is drawn cropped, as it will be. R (or "Crop photo")
  shows the whole photo with the crop on it and the cut-away part shaded in `canvas` at 72%
  (`--candidate-crop-shade`); the arrows move the crop (⇧ for 5%), A steps through the ratios, O
  swaps, ⌫ resets, ⏎ applies and Esc puts the crop back as it was.
- **B. The crop is always on the photo.** The whole photo always shows with the crop, the handles and
  the shade; no mode, no R. Cost: the cropped photo is never seen alone until it is saved, the shade
  sits beside the photo while its exposure is judged, the handles always cover it, and the arrows
  reach the crop only through Tab to a handle.

Recommended: **A.** The photo is judged clean and cropped, as it reaches Immich; the overlay exists
only while cropping, so the brand's "never overlaid" rule (brand design §9.6) gives way in one
state, not always; the arrows have one job at a time.

### 3. Seeing the original

One key, \ (as in Lightroom), and one toggle button with `aria-pressed`. Nothing is drawn over the
photo: the words sit above it.

- **A. In place.** \ draws the original where the edit was, at the same size, with "Showing the
  original" above it; \ again shows the edit.
- **B. Side by side.** \ splits the stage, the original at the left and the edit at the right, each
  under its word. Cost: each photo at under half the size, a crop makes the two shapes differ, and
  on a phone the halves are too small to judge.

Recommended: **A.** Full size, and flipping in one place shows a change in exposure best. A toggle,
not a held key: a held key acts once in this app, and a toggle serves a screen reader and a phone.

### 4. Cancel with changes not saved

In both, the head always says what is not saved: "3 changes not saved" in `ink`, "No changes" in
`ink-secondary`. A change is a control that differs from its saved value, so it counts up to 3.

- **A. Cancel leaves at once; Undo brings the changes back.** Esc or Cancel goes back with nothing
  saved and the toast "Discarded 3 changes on DSCF4133." with Undo, which opens the Edit view again
  with the changes.
- **B. Cancel takes a second press.** As Approve roll: the first press swaps Cancel for "Discard 3
  changes" and "Keep editing", with "Discarded changes can't be brought back."; focus lands on Keep
  editing, so Esc Esc never discards. Cost: a question where Undo serves.

Recommended: **A.** The house rule, undo in place of a question (voice.md).

## With the recommended answers

- **The phone (390px).** No side panel and no keys. The head holds Cancel and Save edits at 36px;
  under it the shot and what is not saved. Under the photo three tabs (Exposure, Contrast, Crop) and
  the one control below them, the thumb and each handle taking presses over 44px. The Crop tab is
  crop mode: another tab applies it, Cancel puts it back. The PhoneActionBar holds "Show original"
  (a toggle) and "Reset edits".
- **The way in.** "Edit shot" in the side panel and the phone's bar and "⇧E Edit" in the
  ShortcutBar and the large view's bar go full colour; the 40% fade, `aria-disabled` and "Edit is
  coming." go (call 48 is retired). The palette's "Edit shot" row runs it.
- **The way back.** Save edits and Cancel go back to where ⇧E was pressed, the shot focused. Save
  edits says "Saved the edits on DSCF4133." with Undo.
- **An edited shot.** On the contact sheet and the shot detail the photo is drawn edited, with an
  "Edited" PhotoTag beside the formats tag. The shot detail's side panel gains an Edits section:
  Exposure, Contrast and Crop with their values.
- **A RAW-only shot,** if design question b is answered as recommended: Edit shot stays faded with
  `aria-disabled`, and ⇧E or a press says "DSCF4140 has only a RAW file, which can't be edited yet."
- **The keys.** ⇧E opens. In the view: ↑ ↓ (or K J) choose Exposure or Contrast, ← → (or H L)
  adjust by one step (0.1 EV, or 5 of contrast), ⇧ with them five steps, ⌫ puts the chosen one back
  to 0, R crops, \ shows the original, ⇧R resets every edit, Z undoes, ⏎ saves, Esc cancels. In crop
  mode: the arrows move the crop or the focused handle, A the next ratio, O swaps, ⌫ resets the
  crop, ⏎ applies, Esc goes back. Every key is free in today's keyboard map; 1 to 5 and 0 are left to
  the stars of issue #7. A held ← or → repeats, as the moves do. The ShortcutSheet gains an Editing
  and a Cropping group.

## The words

| Where | It says |
| --- | --- |
| Buttons | Edit shot, Save edits, Cancel, Crop photo, Apply crop, Reset crop, Swap to portrait, Swap to landscape, Show original, Show side by side (3B), Reset edits, Discard 3 changes, Keep editing (4B) |
| The bar's verbs | Choose, Adjust, Crop, Original, Undo, Save, Cancel; in crop mode Move, Move further, Ratio, Swap, Reset crop, Apply, Back |
| Headings and names | Light, Exposure, Contrast, Crop, Ratio, Size, Compare, File, Edits; the ratios Free, Original, 3:2, 4:3, 1:1, 16:9 |
| Values, in IBM Plex Mono | `+0.7 EV`, `0.0 EV`, `−1.3 EV`; contrast `+12`, `0`, `−20`; crop `3:2 · 6646 × 4431`, `9:16 · …` when turned, or "Not cropped" |
| State | "3 changes not saved", "1 change not saved", "No changes", "Showing the original" |
| Toasts | "Saved the edits on DSCF4133." (Undo) · "Discarded 3 changes on DSCF4133." (Undo) · "Undone. DSCF4133 has its earlier edits again." · "Videos aren't edited." · "DSCF4140 has only a RAW file, which can't be edited yet." |
| Tag | Edited |

"Save edits" follows the verb-and-object rule in place of "Done". The README's own name for the
view is not used on screen; the screen says Edit (voice.md, banned words).

## The colour

No new token. Measured on the page (dark, light):

| Pair | Minimum | Dark | Light |
| --- | --- | --- | --- |
| The slider's rail, `control-border` on `panel` | 3 | 3.9 | 4.0 |
| The rail on the chosen row, `control-border` on `tile` | 3 | 3.6 | 3.2 |
| The fill from 0 to the value, `ink-secondary` on `panel` | 3 | 7.4 | 7.2 |
| The thumb, `ink` on `panel` | 3 | 15.0 | 16.6 |
| The thumb on the chosen row, `ink` on `tile` | 3 | 13.8 | 13.5 |
| The chosen row's marker, `accent` on `tile` | 3 | 8.1 | 4.9 |
| "3 changes not saved", `ink` on `canvas` | 4.5 | 15.8 | 15.3 |
| "No changes", `ink-secondary` on `canvas` | 4.5 | 7.8 | 6.6 |
| The crop's edge against its halo, `ink` on `canvas` | 3 | 15.8 | 15.3 |
| A ratio's border, `control-border` on `panel` | 3 | 3.9 | 4.0 |
| The chosen ratio or tab, `ink` border on `panel` | 3 | 15.0 | 16.6 |
| The chosen ratio's words, `ink` on `tile` | 4.5 | 13.8 | 13.5 |

The crop's shade, `canvas` at 72% over the photo, carries no text and has no minimum; the edge and
the handles carry their own halo.

## What the pick adds to the design system (before any code)

To be added on pick; this mockup changes nothing in the system. What the system lacks today:

- **Every option:** an **EditView** component (the screen, its head, stage, crop overlay and
  states, README and preview); a **Slider** control (rail, fill from 0, the 10 by 18 square-cornered
  thumb, the chosen row, keys, `role="slider"`); a **choice group** for the ratios and the phone's
  tabs (no radio group, segmented control or tabs exist yet); a **pressed** state on Button for a
  toggle (`aria-pressed`: `tile` fill and `ink` border). Both join `checks.json`
  `required_components`.
- **Changed cards:** Button (pressed; "Coming" no longer has a case), ShotDetail (Edit shot live,
  the Edits section), LargeView and ShortcutBar (⇧E Edit full colour), PhoneActionBar (Edit shot
  live), ShortcutSheet (the Editing and Cropping groups), PhotoTag ("Edited"), Toast (the four new
  sentences), Keycap (⌫ "Backspace" and \ "Backslash").
- **Foundations:** two exceptions to "never cropped, tinted or overlaid" and "no photo is dimmed"
  (brand design §9.6): the Edit view draws the photo cropped and toned, and in crop mode draws the
  crop and the shade over it. `accent` gains no job: the chosen slider uses the highlighted row's
  marker, which is already one of its three.
- **voice.md:** the words above in its tables, and "Save edits" in "Instead of, write" for Done.
- **Docs:** `docs/brand-design.md` §10 gains numbered calls (and retires call 48), §7's first
  non-goal goes, and `docs/brand.md` §4 lists this mockup. `docs/frontend.md` §5 gains the keys.
- **A:** the 280px side panel is ShotDetail's, reused. **B:** a tools row as a new part of EditView.
- **2B:** the crop overlay is always drawn, so the §9.6 exception covers the whole view.
- **3B:** a split stage in EditView. **4B:** the two-press pattern of ApproveRoll in EditView's head.

## Design questions for John

Two questions from issue #14 that change the pipeline, not the look. The view differs in two
places only: the "File" line in the panel, and Edit on a RAW-only shot. The third question in #14,
where an edit is stored, is answered by the README ("Each photo's edits are a JSON list in
SQLite"); its consequence for a retired roll is noted under a.

### a. Does an edited render go to Immich beside the original, or instead of it?

**Context.** The README's render pipeline ends in a JPG rendered at full size on the server. Today
promote copies every file of a kept shot to the outbox, immich-go uploads them with
`--manage-raw-jpeg=StackCoverJPG`, and each RAW+JPG pair becomes one stack with the JPG as cover
(runbook §8: 16 such stacks on 2026-12-15). After the upload each original moves to `library/`, so
Immich holds one copy and `library/` the second (README, stage 6; ADR-0010). Rule 1: nothing
changes an original; a file leaves only under ADR-0010's conditions, and only through `Catalogue`
(rule 2). Edits happen before approval (proposed rule 1 above), so the render would be made at
promote.

**Immich and immich-go, checked 2026-12-16** (the latest Immich release is v3.4.3, published
2026-12-16, per <https://api.github.com/repos/immich-app/immich/releases/latest>):

1. Immich's API has no way to replace an asset's original file: `/assets/{id}/original` is `GET`
   only. Its stacks take a list of assets, "first becomes primary", and a stack made with the
   primary of an existing stack merges that stack in; `PUT /stacks/{id}` changes the primary.
   Its own edits, `PUT /assets/{id}/edits`, are "crop, rotate, mirror" only, with no exposure or
   contrast. Source: the v3.4.3 OpenAPI spec,
   <https://raw.githubusercontent.com/immich-app/immich/v3.4.3/open-api/immich-openapi-specs.json>.
2. immich-go v0.32.0 pairs files by the same name with another extension (RAW+JPEG, HEIC+JPEG),
   bursts and Epson FastFoto scans; nothing stacks an edited render with its original. Source:
   <https://raw.githubusercontent.com/simulot/immich-go/v0.32.0/docs/technical.md>.
3. Immich's prose docs on stacks were not checked: <https://docs.immich.app/features/stacks>
   answered 404.

**Options.**

1. **Beside, in one stack, the edit on top.** Promote renders the edit to a JPG of its own,
   named so immich-go does not pair it with the camera JPG (to be proved with a dry run, as the
   RAF+HIF check in runbook §8). After the clean upload, image-roll makes one stack of the render
   and the pair's JPG, render first, so Immich merges the RAW+JPG stack into it with the edit as
   cover. The originals reach Immich and `library/` unchanged. Cost: one more file per edited shot
   in the catalogue, the outbox, Immich and `library/`; one API call after immich-go (the key
   already needs stack permission, runbook §4); a failed stack call after a clean upload leaves
   the files in Immich unstacked, which needs a defined report. The render needs a home in
   `library/` too, or the edit list must outlive the roll's retirement, so the edit can be made
   again.
2. **Beside, as a second asset, no stack.** The same files, no API call. Cost: the timeline shows
   the shot twice, edited and not.
3. **Instead of it.** Only the render goes to Immich; the originals go to `library/` alone. Rule 1
   still holds, but the original then has one copy where today it has two (Immich and `library/`),
   and Immich holds no RAW. Not recommended.
4. **Immich's own edit.** Upload as today and set Immich's crop on the asset. Cost: exposure and
   contrast cannot be carried, so it fails v1's scope; noted for crop-only use later.

**Recommendation: 1.** Immich shows the edit, the originals stay one click away in the same stack
and keep both their copies, and nothing in rule 1 or ADR-0010 moves. It needs an ADR for the new
kind of file (the render) in the catalogue, and the stack call's failure rule beside ADR-0006.

### b. Does v1 read RAW (darktable-cli), or edit JPG and HEIC only?

**Context.** The README says "Editing uses the RAW if there is one, otherwise the rendered file",
and its render pipeline starts RAW with darktable-cli, then a matching LUT per camera (darktable
look to Lightroom look), then the edits. Decision 9 (darktable-cli for final renders, rawpy for
previews) is still **Proposed**, the X100VI's matching LUT is not built, and brand design §7 says
the edit view's design waits for the RAW work. The real rolls recorded so far were all RAW+JPG
pairs (runbook §8), and the X100VI's JPG carries the film simulation chosen in the camera.

**Options.**

1. **RAW in v1.** The pipeline as the README draws it. Cost: decision 9 and the matching LUT first;
   darktable in the install; seconds of render per shot at promote; and a preview (rawpy on a
   proxy) that does not match the render (darktable), so what is seen is not what reaches Immich.
2. **JPG and HEIC only in v1.** A RAW+JPG shot edits its JPG, a HEIC shot its HEIC; a RAW-only shot
   shows Edit switched off with its reason. The preview and the render read the same file, so they
   match. The edit list records the file it was made on, so a later RAW engine never applies a v1
   edit to a different base without saying so. Cost: 8 bits of headroom, so exposure past about
   ±1 EV clips highlights or blocks shadows the RAW could recover; RAW-only shots wait; the README's
   "Editing uses the RAW" line is amended for v1.
3. **JPG and HEIC, and rawpy for a RAW-only shot.** Cost: a second render path whose look matches
   neither the camera's JPG nor a later darktable render; the README rates rawpy as "good for
   previews".

**Recommendation: 2.** It covers every shot of the rolls recorded so far, keeps the camera's look
John already chose, and keeps preview and render the same; RAW comes with decision 9 and the
matching LUT, as its own step. It needs an ADR (v1's source file, and the edit list's record of it).

## Decision

John, 2026-12-16:

1. Where the controls sit: **A**, the side panel ("A").
2. Crop: **A**, a mode: R enters, ⏎ applies, Esc puts it back ("A").
3. Seeing the original: **A**, `\` toggles it in place at full size ("A").
4. Cancel with unsaved changes: **A**, leave at once with "Discarded N changes" and Undo ("A").
5. a. The edited render goes to Immich **stacked with the original, the edit on top** ("stacked
   with the original, edit on top!"). [ADR-0023](../../../../docs/adr/0023-an-edit-stacks-on-its-original.md).
6. b. v1 edits **JPG and HEIC only**; a RAW-only shot shows Edit switched off with the reason ("as
   you recommend"). [ADR-0024](../../../../docs/adr/0024-the-first-edit-view-edits-jpg-and-heic.md).

The smaller rules above stay as proposed until the build, which confirms each with John before it
is coded. The picks become calls in `docs/brand-design.md` §10 when the build adds the EditView,
the Slider and the choice group to the design system.

## Rounds

- **1, 2026-12-16:** questions 1 to 4 with two options each, the proposed rules, the phone, the way
  in and back, the keys and the words; desktop at 1280 and 1000px windows and phones at 390px,
  dark and light; design questions a and b.

## How this mockup is built

`index.html` is the page. Every screen on it is live: `proto.js` draws the Edit view, the shot
detail and the large view in their previews' markup, at a real window size scaled to the page, with
`proto.css` for the components' rules and the candidates. The photo is a drawn stand-in
(`photos.js` links to [`../shared/`](../shared/README.md)); exposure and contrast are CSS filters
standing in for the WebGL preview. A click gives a screen the keyboard; the keys above and the
pointer work as proposed (drag a slider or a crop handle). `try.html` is the view filling the
window, with a switch for each question and the theme; under 640px it is the phone. Build and
render:

```
python3 ~/.claude/skills/design-system/scripts/mockup.py build brand/design-system/mockups/261216-edit-view
node ~/.claude/skills/design-system/scripts/render_mockup.mjs brand/design-system/mockups/261216-edit-view/dist <out-dir> \
  --playwright frontend/node_modules/playwright/index.mjs
```
