# How does the contact sheet show groups, picks and rejects?

**Question:** how groups are kept apart (1), how a rejected photo looks (2) and which words the app uses for a pick (3). The photo size control, the picked-only filter, the new name of the weights panel and the count of photos not viewed stand on the page as proposals.

**Status:** decided (2026-12-29)

**Link:** https://claude.ai/artifact/5iNTiZtAKLHDxD5yFsZNLB (private, created 2026-12-29; slug `262b4658-ee99-4a6a-a825-74a3a2c7432c`)

## Options

- **1A.** Every group has its own row, single photos too: what the owner asked for, word for word.
- **1B.** As 1A, but single photos that follow each other share a row.
- **1C.** Groups share a row, each in a box with a border and a 28px gap. (Recommended: on a wide screen the owner's roll takes about 90 rows, against 310 in 1A.)
- **2A.** The red pencil cross, and the photo dims, as in the first build. (Recommended.)
- **2B.** The red pencil cross alone.
- **3A.** Picked, Rejected, Not viewed, and Suggested for the app's tip. (Recommended: "Pick" and "Picked only" would mean two things.)
- **3B.** Kept, Rejected, Not viewed, and Pick for the app's tip, as today.

## Settled before the mockup

The owner, 2026-12-29: a photo gets no mark until it has been viewed or focused and decided on, by a key or by moving on. The text keeps its size and the photos get smaller. There is a picked-only filter.

## Decision

The owner, 2026-12-29:

1. "a toggle - each group on its own row, and the other option is 1C". So 1A and 1C, with a button "One group per row" (V).
2. **2A**, the cross with dimming.
3. **3B**, with "Suggested" for the app's tip in a group.
4. "yes" to the photo size control, the filter ("Kept only"), and the count of photos not viewed before an approval.
5. The weights panel is called "Suggestions". It gets no first line: the explanation is a tooltip on the button.

The key V, that the toggle starts on, and that a browser remembers it are the builder's calls.

## Rounds

- **1, 2026-12-29:** the first options, with a live contact sheet at full size.
- **2, 2026-12-29:** the decisions drawn: the toggle, the words and the tooltip.
