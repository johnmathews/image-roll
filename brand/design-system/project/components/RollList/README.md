Every roll on the server, newest first, each with its state in words.

## Use

- A heading, "Rolls", in `caption` and `ink-secondary`.
- One row per roll, `space-0-5` apart. The first line is the roll's name in `code` and `ink`, cut with an ellipsis if it is too long. The second line is `caption` in `ink-secondary`: the number of shots, a middle dot, and the state.
- A row has `space-1-5` above and below, `space-2` at the sides and `radius-sm` corners. Each row is a link to that roll's contact sheet.
- Progress is said in figures, "Analysing 64 of 112 shots". The list has no progress bar and no spinner.

## States

| The roll is | The second line says |
| --- | --- |
| Copied, analysis not started | "27 shots · waiting for analysis" |
| Being analysed | "Analysing 64 of 112 shots" |
| Ready for review, or part reviewed | "48 shots · in review" |
| Approved, upload not finished | "52 shots · waiting for upload" |
| Approved, upload failed | The error glyph and "Upload failed", both in `error-ink` |
| Uploaded, not closed yet | "81 shots · uploaded" |
| Approved with every shot rejected | "12 shots · nothing kept" |
| Closed: kept files in the library, rejected files set aside | "36 shots · closed" |

- **Current:** a `tile` fill and a 2px `accent` marker down the left edge, with `aria-current="page"`.
- **Hover:** a `tile` fill.
- **Focus:** the 2px `focus` ring.

A failed upload opens the roll's sheet, where an InlineError says what to do.

## You provide

Each roll's name, its number of shots, its state, and the analysis progress while it runs.
