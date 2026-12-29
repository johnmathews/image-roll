# What gives way in a low window?

**Question:** at 200% browser zoom in a window of 1280 by 800 (640 by 400 CSS pixels) the sheet's header takes 213px and the key bar 89px, so the photos get 53px. What gives way there?

**Status:** decided 2026-12-29

**Link:** https://claude.ai/artifact/Tu818JzNyvcss3hgQvjgkf (private, created 2026-12-29; slug `d9d498b0-6f45-4284-90d0-fa39c186d860`)

## Options

Each works only in a window lower than 560px. The pictures are the app on its demo roll with each option's rules added.

| Option | Photos on opening | Photos after a scroll |
| --- | --- | --- |
| Today | 53px | 53px |
| **A.** The header scrolls with the photos, as on a phone | 53px | 266px |
| **B.** As A, and no key bar (recommended) | 142px | 355px |
| **C.** A header of two rows that stays, with no counts and no approve line, and no key bar | 270px | 270px |

## Decision

The owner, 2026-12-29: "B".
