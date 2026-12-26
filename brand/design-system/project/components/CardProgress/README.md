A plain band at the top of every screen while a camera card is copied: the step, one bar, the figures and the time left.

## Use

- It sits at the top of the AppShell's main column, above the SheetHeader, on every screen and at every width, a phone included. With no card copy on the server it is absent and the screen is as it was.
- A `notice` fill edge to edge, with no border and no corners. `space-3` of padding above and below, `space-5` at the sides (`space-3` below 640px). Its lines sit `space-2` apart.
- Everything on it is `on-notice`: the step in `label`, the time left in `body`, the figures in `caption`, the ProgressBar's fill, and its buttons.
- **The first line** holds the step on the left and the time left on the right. Below 640px the time left takes a line of its own, on the left.
- **Then the ProgressBar**: the bytes copied, then the shots analysed. It never runs back.
- **Then the figures** in `caption`: "81 of 1,844 files · 4.8 of 109 GB · 85 MB/s". A figure the server does not give is left out.
- **Buttons** are 26px tall, "Open roll" a secondary Button and "Dismiss message" a quiet one. Under 640px each takes presses 10px above and below itself, 44px in all, and looks the same (Button). On the band their text and the secondary border are `on-notice`. Hovered, a button takes an `on-notice` fill with `notice` text: `tile`, the usual hover, sits within 1.04:1 of `notice` in light and would not show. The hovered pair measures 7.81:1 in dark and 12.52:1 in light, and the `focus` ring holds 4.28:1 and 5.11:1 on the band.

## The steps

The server's phases, and the band's words for each.

| Phase | The band says | Time left |
| --- | --- | --- |
| `scanning` | Listing the card’s files | "Measuring the speed" |
| `checking` (`checksumming` before the card is read once) | Checking for files already in a roll · "46 of 120 files" | "The card can be removed in about 22 minutes" |
| `copying` | Copying the card · "81 of 1,844 files · 4.8 of 109 GB · 85 MB/s" | The same |
| `reading_metadata` | Grouping the files into shots · "1,120 of 1,844 files" | The same |
| `saving` | Saving the roll | The same |
| The ingest finished, no analysis yet | "`<roll>` is saved." and "The analysis starts next." A heading and one fact, so no bullet | None |
| `analysing` | "The card can be removed." "Don’t format it until the roll is in Immich." Then "Analysing 412 of 936 shots of `<roll>`" | "About 6 minutes left" |
| `finished` | "`<roll>` is ready for review." with "Open roll" and "Dismiss message" on its row, then the list "It holds 936 shots." · "The card can be removed.", then "Don’t format it until the roll is in Immich." | None |
| `finished`, no new file | "The card holds no new files." with "Dismiss message" on its row, then the list "No roll was made." · "The card can be removed." | None |

- **The time left is words, not a clock**: "about 22 minutes", down to "about 2 minutes", "about 1 minute", "under a minute"; over an hour, "about 1 hour 5 minutes", to the nearest 5 minutes. Until the server has a speed it reads "Measuring the speed". It counts down each second between the server's updates, and each update replaces it. The analysis has its own.
- **During the copy** the words depend on who unmounts the card. When the server unmounts it as the copy ends (`card_unmounts`), the time left is the time until the card can be removed: "The card can be removed in about 22 minutes", as in the table. A card that a person mounted by hand stays mounted after the copy, so the band promises nothing about it and says how long the copy still takes: "About 22 minutes left", as the analysis does. An answer without `card_unmounts` counts as mounted by hand.
- **The card can be removed** is said only when the server says so (`card_removable`).
- **A stall** is no error and keeps the `notice` fill. The time left becomes "No progress for 3 minutes" in `label`, the bar and the figures stay where they stopped, and a list says what is safe, then the command that shows why: "The card reader may have stopped answering." · "Nothing on the card changed." / "To see why, on the server run:" `journalctl -u 'image-roll-ingest@*' -n 20`. An analysis that stalls says "The analysis may have stopped." · "The roll’s files are safe." and the same command.
- **A list on the band** (Foundations, Lists) takes `body` for its items and `on-notice` for its bullets, as for everything else on it. The heading keeps its row with the buttons.
- **A failure** is no work under way, so it is no notice. The band turns to `panel` with a 1px `line` rule below, and holds the InlineError's lines with no panel of their own: "The card wasn’t copied.", then "Nothing on the card changed." · "The card can be removed." and "Put it back in to copy it again." (the second item and the line only when the server says the card can be removed), the server's message in `caption` and `ink-secondary`, its hint, and "Dismiss message". A failed analysis says "The analysis of `<roll>` didn’t finish." and "The roll is saved." · "The card can be removed."
- **The roll list** shows the new roll once it is saved, with "Analysing 412 of 936 shots" while the analysis runs (RollList).
- **Open roll** opens the roll's contact sheet, and the band goes. "Dismiss message" takes the band away for that copy. An ended copy also goes by itself 10 minutes after it ends.

## In the app

A `<section aria-label="Card copy">`. The step and the removal line are said once to a screen reader, through one polite status line that changes only when the step does. The time left and the figures are not announced as they change. A failure is the InlineError's `role="alert"`.

## Never

`keep` anywhere on it: green means kept. `accent` for the fill or a button: Approve roll stays the one amber action. A dialog, a toast or a sound. A clock ("21:43") for the time left.

## You provide

The runs from `GET /api/progress`, the roll list's figures, and what "Open roll" and "Dismiss message" do.
