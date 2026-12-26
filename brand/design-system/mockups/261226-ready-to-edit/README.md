# Which kept photos are ready to edit

**Question:** the server prepares the RAW files of kept photos ahead of time ([render.md](../../../../docs/render.md) §10.6), and the app shows nothing of it. How does the roll show it? Edit opens on every photo, as today: one that is ready opens at once, another takes about a minute.

**Status:** decided 2026-12-26

**Link:** https://claude.ai/artifact/QpUh8gt3YW4Fvq2yaEa8Tw (private, created 2026-12-26; slug `c0e3364e-7071-4179-aded-6b679fb66f2e`).

## Options

- **A. A count at the top of the roll.** (Recommended: one glance, and it goes away when all are ready.) "12 of 17 ready to edit", beside the kept shots. It says why when nothing moves: the quiet hours, a full disk, a photo that failed.
- **B. A line under each photo that isn't ready:** "Not ready to edit yet". It says which ones, and puts a line under most photos while a roll is being reviewed.

Only kept shots with a RAW file count. A roll without RAW files shows neither.

## Decision

**A, a count at the top of the roll** (the owner, 2026-12-26).

## Rounds

- **1, 2026-12-26:** the first options, drawn from the SheetHeader and ShotTile cards.
