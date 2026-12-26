# A photo shown without its edit

**Question:** a photo has an edit that the app can't show: its preset is gone, a file is damaged, or its RAW file is not ready. The plain photo stands in, and only a screen reader hears it on the contact sheet and in a search. How do both say it on screen? Opening the photo says why, as before.

**Status:** decided 2026-12-26

**Link:** https://claude.ai/artifact/G88nojCMU2eePgkUwHybHE (private, created 2026-12-26; slug `7a78163e-c6f0-49c7-8498-0259c0893735`).

## Options

- **A. The tag says it.** "Edit not shown" in place of "Edited", above the formats where the two don't fit side by side. In a search row the same words come after the time, in `ink`. (Recommended: the tag says which picture this is, so it stops saying "Edited" on a plain photo. No error colour, for some of these pass by themselves.)
- **B. The tag says it, in the error colour.** The same places and words, with the error sign, in `error-ink`.
- **C. A line of its own.** No tag for the edit. A line under the caption, and under the state in a search row, in `error-ink`. Such a tile is one line taller.

## Decision

**A** (the owner, 2026-12-26: "A"). Call 160 in [brand-design.md](../../../../docs/brand-design.md) §10. It goes for the shot view's tag and the large view's bar too, which said "Edited" in the same case. The owner had asked for it the same day: "the app (and search row) should say if an edit cannot be shown. its ok to only know _why_ an edit cant be shown upon opening the image."

## Rounds

- **1, 2026-12-26:** the first options, drawn from the ShotTile and SearchPanel cards.
