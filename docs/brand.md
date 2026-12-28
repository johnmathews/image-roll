# Brand and design system

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-28 (`python3 scripts/check_design_system.py brand/design-system --complete`). **Supersedes:** none. **Covers:** `brand/design-system/`.

> Purpose
>
> This document says where image-roll's brand lives, how its design system is kept, and how to
> change it. Read it before designing any page.

## 1. The direction

The direction is Safelight with grease-pencil marks: warm near-black surfaces, one amber accent (and a pale amber `notice` for work under way, its one exception), groups of shots on bands of film, and a pencil loop round a kept shot. A shot is undecided or kept ([ADR-0013](adr/0013-keep-or-nothing.md)): the `reject` colour, the pencil cross, the rejected glyph and the dimmed photo of the first build are withdrawn ([brand design](brand-design.md) §10, call 49). Linear lends its density, its calm and its shortcuts kept in view. The darkroom lends the safelight, the contact sheet and the pencil. The app writes in plain words. The reasons, goals and anti-goals are in the [brand design](brand-design.md).

## 2. The design system

The design system is a private claude.ai artifact: <https://claude.ai/artifact/PXMu14tLrbx2CHuyHdmbGb>. `brand/design-system/SYSTEM.md` records the same URL. It holds the brand book, the tokens in 2 themes (dark first, then light), 46 components with live previews and guidelines, a cover, and the assets. Agents designing for image-roll read its README first.

Its source lives in this repository, at the same paths the artifact uses.

| Path | Contents |
| --- | --- |
| `brand/design-system/SYSTEM.md` | The artifact's URL |
| `brand/design-system/checks.json` | The gate's settings: required components, extra contrast pairs, banned words |
| `brand/design-system/project/design-system.json` | The index: title, asset records (upload ids) |
| `brand/design-system/project/tokens.json` | Every colour, type style, space, radius and shadow |
| `brand/design-system/project/README.md`, `foundations.md`, `voice.md` | The brand book |
| `brand/design-system/project/components/<Name>/` | Each component's `README.md` and `preview.html` |
| `brand/design-system/project/components/bundle.js` | The two functions that draw a pencil mark from a seed |
| `brand/design-system/project/assets/`, `fonts/`, `licenses/` | The pencil marks, the glyphs and the tab icon as SVG, the self-hosted fonts and their licence |

`scripts/check_design_system.py` is the gate. It measures every colour pairing in both themes, checks that each component has a README and a preview, and fails on a banned word in a preview or an asset.

```bash
python3 scripts/check_design_system.py brand/design-system --complete   # the gate, silent when it passes
python3 scripts/design_preview.py brand/design-system                   # an offline gallery
```

The gallery lands in the git-ignored `brand/design-system/preview/`. Open `index.html` there.

## 3. Changing it

1. Edit the files under `brand/design-system/project/`.
2. Run the gate and the tests.
3. Publish only the changed files to the artifact with `root: brand/design-system`. Send `design-system.json` only when its own keys change, and last.
4. Upload a new or changed SVG as an asset first, and record its id, size and type in the index.
5. Regenerate the app's `tokens.css` whenever `tokens.json` changes: `python3 scripts/design_preview.py brand/design-system --tokens-css <path> --font-base <url>`.

Edits made on the artifact page itself are not in the repository. Read the changed files back before editing here.

The banned words in `checks.json` match letters anywhere in a preview or an asset, class names and comments included. A preview names its classes with the product's words: shot, photo, group.

## 4. Mockups

A visual change starts as a mockup and waits for a pick before any code. Each question gets a folder in `brand/design-system/mockups/<yymmdd>-<slug>/`: `index.html` (the options, built from the tokens, both themes side by side) and `README.md` (the question, the options, the decision and the link to the private artifact it was published as). The design-system skill's `references/mockups.md` has the loop and its commands. `dist/` folders are builds and are not committed.

| Mockup | Question | Decision |
| --- | --- | --- |
| [261212-brand-directions](../brand/design-system/mockups/261212-brand-directions/README.md) | Which brand direction, and which voice | Safelight with grease-pencil marks, and the plain voice (2026-12-12) |
| [261212-approve](../brand/design-system/mockups/261212-approve/README.md) | What the Approve step says about the shots that are deleted, and how to look them over | 1a: one line in the header with the counts and the days, and a filter on the sheet, now "Show discarded" (2026-12-12). Built with days in place of a date: no date exists before the upload ends |
| [261212-refused-decisions](../brand/design-system/mockups/261212-refused-decisions/README.md) | Where a refused decision's message sits | 2c: a message pinned above the sheet with the server's reason and three buttons, and a line on the shot's caption (2026-12-12) |
| [261212-login](../brand/design-system/mockups/261212-login/README.md) | What the login screen looks like | 3a: a panel in the middle, with the message above it as an InlineError (2026-12-12). Built with the countdown, in seconds as words under the message: the API gives the seconds left |
| [261212-opening-a-shot](../brand/design-system/mockups/261212-opening-a-shot/README.md) | How a tap opens a shot, and where next and previous sit on a phone | 4c: "Open shot" as a third button in the phone's bar, nothing drawn on the photo, and "Previous shot" and "Next shot" under the photo with the shot's place between them (2026-12-12) |
| [261212-edit-coming](../brand/design-system/mockups/261212-edit-coming/README.md) | How Edit shows before it is built | 5a: Edit faded to 40% with `aria-disabled="true"`, and a press says "Edit is coming. Nothing changed." (2026-12-12). Retired on 2026-12-26: Edit works ([brand design](brand-design.md) §10, call 123) |
| [261212-blurry-and-soft](../brand/design-system/mockups/261212-blurry-and-soft/README.md) | How a tile says Blurry or Soft | 6a: "Blurry" and "Soft", set like any other reason (2026-12-12) |
| [261213-card-copy-progress](../brand/design-system/mockups/261213-card-copy-progress/README.md) | Where and how the app shows a card copy: its step, its progress, the time left, when the card can be removed, a stall and a failure | A: a plain band at the top of every screen, in a new pale amber role, `notice` shade 2 (2026-12-13). Built as CardProgress and ProgressBar, with the band's button hover chosen in the build ([brand design](brand-design.md) §10, calls 56 to 59) |
| [261213-not-in-immich](../brand/design-system/mockups/261213-not-in-immich/README.md) | Where an uploaded or closed roll says which of its files immich-go left out, so Immich does not hold them | B: a note of its own on `panel` under the header, with the list open and no Dismiss (2026-12-13). Built as NotInImmich ([brand design](brand-design.md) §10, calls 60 and 61) |
| [261213-keyboard-review-flow](../brand/design-system/mockups/261213-keyboard-review-flow/README.md) | Where focus goes after a decision, and what E opens | 1A and 2A: P or U moves to the next shot in order, E fills the app's window with the photo, deciding there loads the next shot still large, Edit moves to ⇧E, the toast names the shot (2026-12-14). Built as the move after a decision and the LargeView ([brand design](brand-design.md) §10, calls 64 to 67) |
| [261213-shortcut-sheet](../brand/design-system/mockups/261213-shortcut-sheet/README.md) | What `?` and ⌘K open, and the full keyboard map | A: `?` opens a shortcut sheet in columns with a filter, ⌘K stays the command palette with a "Keyboard shortcuts" row; new keys ⇧A, ⇧J, ⇧K, ⇧T and G sequences (2026-12-14). Built as ShortcutSheet and one keyboard map, `frontend/src/lib/keymap.ts`, with Edit on ⇧E and the palette named Commands ([brand design](brand-design.md) §10, calls 69 to 72). G then S and G then P joined with Profile and Settings; `/` joined with Search |
| [261213-search](../brand/design-system/mockups/261213-search/README.md) | What `/` opens: shots and the documentation | A: one list, Shots then Docs, an Ask row for a written answer, prefixes `docs:`, `file:` and `image:`, no recent searches; ⌘K is named Commands (2026-12-14). Built as SearchPanel, "/ Search" in the ShortcutBar and the side column's foot, and the top bar's Search button, with the answer's sources listed by path and its markdown set as text ([brand design](brand-design.md) §10, calls 79 to 81) |
| [261213-account-settings-profile](../brand/design-system/mockups/261213-account-settings-profile/README.md) | Where Log out, Settings and Profile sit, and what the two screens hold | A and A: three rows at the bottom of the sidebar, a Profile page with the password change and a Settings page with the theme and read-only facts (2026-12-14). Built as AppShell's account rows, ProfileScreen and SettingsScreen, TextField's hint and InlineError's plain sibling, the result note; G then S and G then P join the keyboard map ([brand design](brand-design.md) §10, calls 73 to 78) |
| [261213-lists-not-prose](../brand/design-system/mockups/261213-lists-not-prose/README.md) | How a message with several facts is written | A: a heading and plain bullets, "discarded" in review and "rejected" once approved (2026-12-14). Built in every message with several facts: the bullet and indent in foundations.md, the words in voice.md ([brand design](brand-design.md) §10, calls 62 and 63) |
| [261215-current-frame](../brand/design-system/mockups/261215-current-frame/README.md) | How to see which shot is current on the contact sheet | A: the current shot's focus ring at 4px, the keep ring's weight; controls keep 2px (2026-12-15). Built in ShotTile ([brand design](brand-design.md) §10, call 89) |
| [261216-edit-view](../brand/design-system/mockups/261216-edit-view/README.md) | How one photo is edited: where the controls stand, how crop works, how the original shows, and what Cancel does (#14) | 1A, a panel beside the photo; 2A, crop as a mode; 3A, the original in place; 4A, Cancel leaves at once and Undo brings the changes back (2026-12-16). In the system as EditView, CropOverlay and RatioChoice, with the "Edited" PhotoTag ([brand design](brand-design.md) §10, calls 123 to 127, 136 and 137). The app does not have it yet |
| [261217-weight-sliders](../brand/design-system/mockups/261217-weight-sliders/README.md) | Where the scoring weights live in the review app | A: a panel beside the review view, where the Pick tags move as a slider moves; the blur floor runs 0 to 0.5 (2026-12-17). Built as WeightSlider and the review app's weights panel, with every weight 0 to 3 (D16) ([frontend.md](frontend.md) §15) |
| [261218-composition-overlay](../brand/design-system/mockups/261218-composition-overlay/README.md) | How the shot view shows the detector's boxes, the subject mask and the depth bands (#81, D21) | Picked 2026-12-18: A, traced lines one layer at a time (#81, G2). Built as CompositionOverlay with O, S and D (S since call 93) on the shot view and the large view, the data in the preview cache (D24), the layer kept through L and H (D25) and drawn in the large view too (D26) ([brand design](brand-design.md) §10, calls 91, 92 and 93) |
| [261218-overlay-depth-fill](../brand/design-system/mockups/261218-overlay-depth-fill/README.md) | How the depth bands are shaded, how role-only object tags read, and how Settings offers the depth colours (#81, D33, D34) | Picked 2026-12-18 and 2026-12-19: B, three hues, as the default with A, pale to deep, as a setting (D36); 2b, every box with its own role-only tag (D37); 3a, a row like the theme's (D39), kept for the reviewer's account, not the browser (D38). Built as the CompositionOverlay's depth fill and tags, the `band-hues-*` and `band-ramp-*` roles, and the SettingsScreen's "Your account" section ([brand design](brand-design.md) §10, calls 94 to 97) |
| [261223-preset-comparison](../brand/design-system/mockups/261223-preset-comparison/README.md) | How the page that compares Lightroom's version with image-roll's is laid out (#94, W9) | C, "Same place": one photo, large, that F switches to Lightroom's version, with a split line, a difference map and the presets as a row (2026-12-23). The recommendation had been A, a list of presets; John picked C. Built as PresetsScreen, ComparisonView, ScoreMeter and VerdictTag, with a Presets row in the AppShell ([brand design](brand-design.md) §10, calls 98 to 101) |
| [261223-overlay-row-phone](../brand/design-system/mockups/261223-overlay-row-phone/README.md) | Where the overlay's buttons sit on a phone, so that Next shot stays still | A: next and previous straight after the photo, the overlay row and its legend under them (2026-12-23). Built in the shot view |
| [261225-preset-verdict](../brand/design-system/mockups/261225-preset-verdict/README.md) | How the Presets page says a preset's verdict, and which photos fail (#94, W13) | B: one row of small pictures in the order of the file names, the result under each, and the reasons as a list beside the photo (2026-12-25). Built as PhotoRow in the PresetsScreen ([brand design](brand-design.md) §10, calls 102 to 105) |
| [261225-preset-sliders](../brand/design-system/mockups/261225-preset-sliders/README.md) | Where the three sliders that set how a preset looks stand (#94, W15) | B: a view of their own with every photo as a pair, and one open photo side by side (2026-12-25). Built as DefineScreen and PhotoPairs, with a WeightSlider that has 0 in the middle and a Button that acts while held ([brand design](brand-design.md) §10, calls 106 to 111) |
| [261225-tone-curve](../brand/design-system/mockups/261225-tone-curve/README.md) | How a person sets a tone curve with up to 5 points, for a preset and for one photo, and how clipped tones show (#14, W16) | 1B, two tabs, Sliders and Curve, and 2A, a grey picture in the photo's place (2026-12-25). 1B is built on the DefineScreen as ToneCurve, PanelTabs and NumberField ([brand design](brand-design.md) §10, calls 112 to 118), and the black and white points and 2A as ClippingControls, with a slider from 0 to 100 in place of a share of the pixels (W17, calls 119 to 122). For one photo, both are in the system's EditView (call 128), which the app does not have yet |
| [261226-edit-raw-and-presets](../brand/design-system/mockups/261226-edit-raw-and-presets/README.md) | How the Edit view uses the RAW file, presets and perspective: the first change of a tone, choosing a preset, straightening, the sliders of one photo, its black and white points, and a RAW file with no preset (#14, W23) | A for all six: Edit asks for the RAW file as it opens, small pictures of this photo, three sliders in crop mode, four sliders for light, a photo's point in place of the preset's, and Lightroom's default look (2026-12-26). In the system as EditView, PresetChoice and PanelNotice, with a WeightSlider that has a unit and a start of its own ([brand design](brand-design.md) §10, calls 129 to 134). The app does not have it yet |
| [261226-finished-photos](../brand/design-system/mockups/261226-finished-photos/README.md) | How the app says what becomes of the edits: before the approval, while the finished photos are made, and when one fails (#14, W30) | A for all three: one more fact by Approve roll, one item in the result that changes in place, and a message with Try again (2026-12-26). Calls 148 to 154 in [brand-design.md](brand-design.md) §10 |
| [261226-ready-to-edit](../brand/design-system/mockups/261226-ready-to-edit/README.md) | How the roll shows which kept photos are ready to edit (#14, W31) | A: a count at the top, "12 of 17 ready to edit", which says why it stands still and goes when all are ready (2026-12-26). Calls 155 to 157 in [brand-design.md](brand-design.md) §10 |
| [261226-edit-not-shown](../brand/design-system/mockups/261226-edit-not-shown/README.md) | How the sheet and the search say that a photo is shown without its edit (#116, W12) | A: "Edit not shown" in the place of the "Edited" tag, and after the time in a search row, with no colour (2026-12-26). Call 160 in [brand-design.md](brand-design.md) §10 |
| [261228-turn-and-auto](../brand/design-system/mockups/261228-turn-and-auto/README.md) | Where the keys R (turn) and A (auto exposure) show in the full-screen bar, and how the app says that a quick version is on screen | 1B, both in the bar and "0 Clear stars" out of it, and 2A, "Edited, quick version", on a tile "Quick version" (2026-12-28). In the system, calls 161 to 168 in [brand-design.md](brand-design.md) §10. In the app since #132 |
| [261228-undo-and-redo](../brand/design-system/mockups/261228-undo-and-redo/README.md) | Which keys the toast's button shows for Undo and Redo, and what one press takes back | A: "Undo ⌘Z" and "Redo ⇧⌘Z", "Ctrl" on Windows and Linux, with Redo in the toast after an undo (2026-12-28). In the system, calls 170 to 175 in [brand-design.md](brand-design.md) §10 |
