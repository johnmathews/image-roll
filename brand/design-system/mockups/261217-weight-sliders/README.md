# Weight sliders

**Question:** where do the scoring weights live in the review app? The controls are fixed: one slider per signal from `GET /api/tuning`'s `signals` (Sharpness, Exposure, Subject sharpness, Closed eyes), the blur floor, Reset to defaults, Save weights, and the preview from `POST /api/tuning/preview` ("Picks change in 12 of 139 groups", with a way to see which). Only the place changes.

**Status:** decided

**Link:** https://claude.ai/artifact/KSrFquApMKZbQsfgo2tah4 (private)

## Options

- **A. A panel beside the review view** (`a-panel.html`). Best feedback: the sheet's Pick tags move as a slider moves, and each changed group says "Pick moves from shot 3 to shot 2". Costs 340px of the sheet. Under 1000px the panel stacks above the sheet. (Recommended.)
- **B. A scoring page in Settings** (`b-settings.html`). Roomiest, with a roll picker, the listed groups and a pinned save bar. The sheet is out of sight, so the reviewer sees a count and a list, not the picks.
- **C. A popover from the roll's header** (`c-popover.html`). No room until opened. "Show the groups that change on the sheet" filters the sheet. It covers part of the sheet, and is a bottom sheet under 640px. The popover casts `shadow-overlay`, which the system names for the toast and the command palette only.

## Notes for the build

- New component in the system: `WeightSlider` (README, preview, `checks.json`).
- The blur floor slider runs 0 to 0.5 here. The API allows 0 to 1.
- Messages are a heading and bullets. No copy says reject, and each page says a suggestion is a hint and keeps are untouched.
- The pages are live stand-ins: a made-up rule gives the preview counts. `Closed eyes` also shows a "Suggested skip" reason on one shot.
- Checked: both themes, 1280px and 390px, no overflow, axe clean on all four pages.

## Decision

**A, a panel beside the review view** (D15, 2026-12-17). John's words: "D15 - A". The blur floor keeps the 0 to 0.5 range shown here.

## Rounds

- **1, 2026-12-17:** three options, each a live page, and an index that shows them side by side.
