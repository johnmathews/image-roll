# Ask: sources that look like links, and what Ask is doing

**Question:** two questions about the Ask answer in the `/` search panel. 1: how a source row shows
that it opens its doc on the documentation site in a new tab. 2: what the panel says while the
documentation server works, which took 22.7 s for John's question. Stays as it is: the panel, the
field, the answer's look, Stop, Esc and the foot.

**Status:** decided (2026-12-14): 1A and 2B.

**Link:** https://claude.ai/artifact/3K1ZJ3gXmDuAe9AaEjpbhJ (private, published 2026-12-14; slug `12b60220-ec36-4505-8a61-b8567a918dc1`).

## Why

John, 2026-12-14, on the deployed app: a click on a source does open the doc, but "i didnt try
because it didnt look clickable". And the answer was slow, with "Writing the answer…" the only
sign of progress, although the documentation server already sends each step: a search, with the
words its chat chose, and each doc it reads.

## Options

1. **The sources.**
   - **1A. The path underlined, with ↗ after it.** (Recommended.) The path in `code`, underlined in
     its own colour, 1px and 3px below the text; a new ↗ glyph after it in `ink-secondary`. It reads
     as a link on a phone too.
   - **1B. "Opens in a new tab ↗" at the row's end.** The path stays plain; the row's end says where
     it goes, in `caption` and `ink-secondary`. On a phone the words drop, as every row-end text
     does there, and the ↗ stays.
   - Either adds a fifth glyph, ↗, to the system's set (a 12px box, 1.5px stroke, round ends).
2. **While Ask works.**
   - **2A. One line, the step now.** "Searching the docs for “backup files storage”…", then
     "Reading `README.md`…", then "Writing the answer…", beside Stop.
   - **2B. The steps as a list.** (Recommended.) A row per step, the done ones in `ink-secondary`,
     the one now in `ink`. A doc read twice is listed once. The list goes when the answer arrives.
   - **2C. One line, with the seconds.** As 2A, with "· 12 s" at its end.

## Decision

**1A and 2B**, both the recommended options. John's picks, 2026-12-14: "1A underline + ↗
(Recommended)" and "2B step list (Recommended)". With them, the docs type-ahead is calmed ("Calm
it (Recommended)"): a longer pause before a docs search, none once Ask is sent, and at most one
docs search in flight from image-roll's server. That last change shows nothing new.

## The colour

No new colour. Measured on the page (light, dark):

| Pair | Minimum | Ratio |
| --- | --- | --- |
| ↗, `ink-secondary` on `panel` | 3 | 7.2, 7.4 |
| ↗, `ink-secondary` on the highlighted row's `tile` | 3 | 5.8, 6.8 |
| The underline, `ink` on `tile` | 3 | 13.5, 13.8 |
| 1B's row end, `ink-secondary` on `tile` | 4.5 | 5.8, 6.8 |

## The words

| Step | Now | Done (2B) |
| --- | --- | --- |
| Before the first step | Asking the documentation server… | (left out once a step follows) |
| A search | Searching the docs for “<words>”… | Searched the docs for “<words>” |
| A doc read | Reading `<path>`… | Read `<path>` |
| After the last step | Writing the answer… | |

## How it would be built

The documentation server sends the steps already; image-roll's relay (`search/ask.py`) turns a
search into `{"step": "searching"}` today and drops the words. It would pass the words on, cut to
120 characters, as text. `api.ask` in `client.ts` would report each step as it arrives, and the
panel would draw them. The words are the chat's, so they are shown as text, never as markup.

## Rounds

1. 2026-12-14: first round, 1A and 1B, 2A to 2C. Decided the same day: 1A and 2B.
