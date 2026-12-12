# Brand and design system

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 (`python3 scripts/check_design_system.py brand/design-system --complete`). **Supersedes:** none. **Covers:** `brand/design-system/`.

> Purpose
>
> This document says where image-roll's brand lives, how its design system is kept, and how to
> change it. Read it before designing any page.

## 1. The direction

The direction is Safelight with grease-pencil marks: warm near-black surfaces, one amber accent, groups of shots on bands of film, a pencil loop round a kept shot and a pencil cross through a rejected one. Linear lends its density, its calm and its shortcuts kept in view. The darkroom lends the safelight, the contact sheet and the pencil. The app writes in plain words. The reasons, goals and anti-goals are in the [brand design](brand-design.md).

## 2. The design system

The design system is a private claude.ai artifact: <https://claude.ai/artifact/PXMu14tLrbx2CHuyHdmbGb>. `brand/design-system/SYSTEM.md` records the same URL. It holds the brand book, the tokens in 2 themes (dark first, then light), 21 components with live previews and guidelines, a cover, and the assets. Agents designing for image-roll read its README first.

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
| `brand/design-system/project/assets/`, `fonts/`, `licenses/` | The pencil marks and glyphs as SVG, the self-hosted fonts and their licence |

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
<<<<<<< HEAD
| [261212-approve](../brand/design-system/mockups/261212-approve/README.md) | What the Approve step says about rejects, and how to look them over | Waiting for John's pick |
| [261212-refused-decisions](../brand/design-system/mockups/261212-refused-decisions/README.md) | Where a refused decision's message sits | Waiting for John's pick |
| [261212-login](../brand/design-system/mockups/261212-login/README.md) | What the login screen looks like | 3a: a panel in the middle, with the message above it as an InlineError (2026-12-12). Built with the countdown, in seconds as words under the message: the API gives the seconds left |
=======
| [261212-approve](../brand/design-system/mockups/261212-approve/README.md) | What the Approve step says about rejects, and how to look them over | 1a: one line in the header with the counts and the days, and "Show rejected" filters the sheet (2026-12-12). Built with days in place of a date: no date exists before the upload ends |
| [261212-refused-decisions](../brand/design-system/mockups/261212-refused-decisions/README.md) | Where a refused decision's message sits | 2c: a message pinned above the sheet with the server's reason and three buttons, and a line on the shot's caption (2026-12-12) |
| [261212-login](../brand/design-system/mockups/261212-login/README.md) | What the login screen looks like | 3a: a panel in the middle, with the message above it as an InlineError (2026-12-12). Built without the countdown: the API gives no time to count |
>>>>>>> eng-keepers-only-h
| [261212-opening-a-shot](../brand/design-system/mockups/261212-opening-a-shot/README.md) | How a tap opens a shot, and where next and previous sit on a phone | Waiting for John's pick |
| [261212-edit-coming](../brand/design-system/mockups/261212-edit-coming/README.md) | How Edit shows before it is built | Waiting for John's pick |
| [261212-blurry-and-soft](../brand/design-system/mockups/261212-blurry-and-soft/README.md) | How a tile says Blurry or Soft | 6a: "Blurry" and "Soft", set like any other reason (2026-12-12) |
