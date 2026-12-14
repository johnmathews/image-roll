Shots and passages of image-roll's own docs, found from the keyboard with `/`, with a row that asks the documentation server for a written answer.

## Use

- **One look with the CommandPalette** (mockup `261213-search`, decisions 5 and 6): the same panel (`panel`, a 1px `control-border`, `radius-lg`, `shadow-overlay`, at most 520px wide, in the upper third of the window, no scrim), field, rows, highlighted row (`tile` and the 2px `accent` marker) and foot. Search adds two-line rows. One panel is open at a time.
- **The field:** its label in `caption` and `ink-secondary` says which kind is searched: "Search", "Search docs" after `docs:`, "Search shots" after `file:` or `image:`. The placeholder is the example "how is a shot scored", or "DSCF4127" with no documentation server set. `/` typed in the field is a slash.
- **One list, in a fixed order:** the Ask row when the query is a question, then "Shots in this roll" (or "Shots in all rolls"), then "Docs". A section with nothing in it is left out.
- **A shot row,** at least 56px tall (44px and `space-1-5` above and below): the photo at 48 by 32 px, the number and file name in `code`, then in `caption` and `ink-secondary` where it is (the roll on all rolls, the group, the time), its reasons and "Pick" for a suggested pick, and its state on the right: Kept in `keep` with the loop's tick, Undecided, Rejected (a closed roll's shot not kept, with "Set aside" or "Deleted" in its photo's place) or Video. The reason searched for is in `ink`, set as text. ⏎ opens the shot in the shot view, on its own roll.
- **A passage row:** the doc's title in `body`, its section path in `caption` and `ink-secondary`, and the snippet under them in two lines. ⏎ opens the doc at that section in a new tab.
- **The Ask row:** "Ask: how is sharpness computed", with "Written answer" at its end in `caption`. After `docs:` the prefix is left out: "Ask: sharpness".
- **More shots than 6:** the first 6, then "Show all 15 shots". **Matches in other rolls:** a row "Search all rolls" with "3 more matches" at its end. On the roll list, Profile and Settings every roll is searched.
- **The answer** replaces the list: "Answer from the documentation server" in `caption` and `ink-secondary`, the question in `label`, then the answer in `body`, then "Sources" and one row per image-roll doc the chat read: its number and its path in `code`. ⏎ on a source opens it in a new tab.
- **The foot:** ↑↓ Move, ⏎ and the highlighted row's verb (Open shot, Open in a new tab, Ask, Show all, Search all rolls), Esc Close. While the answer is written: Esc Stop. Once it is done: ↑↓ Move, ⏎ Open in a new tab, Esc Back to results.
- **On a phone** (under 640px) the panel takes the screen's width less `space-2` at each side and sits `space-2` under the top bar; a quiet "Close" Button beside the field stands in for the foot, which is absent; the text at a row's end ("Written answer", "3 more matches") is dropped; rows are at least 36px tall and the field is 36px tall with 16px text.

## The prefix

`docs:`, `file:` and `image:` are read at the start of the query only, in any letter case, with or without a space after the colon. Anything else is part of the query. The prefix is plain text in the field, typed and deleted like the rest: no chip.

| Typed | Lists |
| --- | --- |
| No prefix | Shots and Docs |
| `docs:` | Docs alone, with the Ask row on top whatever the words |
| `file:` or `image:` (two names for the same) | Shots alone: no Docs and no Ask row |

## The question

A query reads as a question when it starts with how, what, why, when, where, which, who, does, do, is, are, can, should or will, when it ends with "?", or when it has four words or more. Then the Ask row is on top and highlighted, so one ⏎ asks, and shots are not searched (unless after `file:` or `image:`). With no documentation server set there is no Ask row, so the rule does not apply: every query searches shots. A query that is no question can still be asked from the last row of Docs, when Docs found passages.

## States

| State | The panel says |
| --- | --- |
| Nothing typed | "Search by" and a list: File name: `DSCF4127`. Date: `2026-12-11`. Camera: `X100VI`. Reason or state: Blurry, Soft, Exact duplicate, Kept. A question about image-roll: how is a shot scored. Then "Search one kind" and a list: `docs:` documentation only. `file:` or `image:` shots only, two names for the same. No prefix: shots and documentation |
| No documentation server set, nothing typed | The first list alone, without the question. No prefix is listed; `file:` and `image:` are still read |
| A prefix and nothing after it | "Type a question or a few words about image-roll." after `docs:`; "Type a file name, a date, a camera or a reason." after `file:` or `image:`, in `ink-secondary` |
| `docs:` with no documentation server set | "No documentation server is set, so there are no docs to search." |
| Nothing found | "No shot or doc matches “aprove”." After `docs:`: "No doc matches “aprove”." After `file:` or `image:`, or with no documentation server set: "No shot matches “aprove”." |
| The documentation server doesn't answer | Under "Docs", one line in `error-ink` with the error glyph: "The documentation server didn’t answer, so no docs are listed." No Ask row |
| The shot search doesn't answer | Under the shots' heading, the same line: "The server didn’t answer, so no shots are listed." |
| The answer while it is written | "Writing the answer…" in `caption` (`role="status"`) and a secondary "Stop" Button |
| The answer didn't arrive | "The documentation server stopped answering, so the answer isn’t complete. Press ⏎ to ask again." in `error-ink` with the error glyph, and a secondary "Ask again" Button where "Stop" stood, for a pointer and a phone |

The answer arrives whole: the documentation server's chat sends its reply in one event, so "Writing the answer…" stays until it is all there. A stream that ends early, an error, no answer within its time, a refusal and a used-up allowance all read "didn't arrive".

## Never

A chip for the prefix. A Recent section. A tag or a person (later sections, none drawn). A command in this panel, or a shot or doc in the CommandPalette. Server text or typed text set as HTML: the answer's markdown is read into a small set of parts (paragraphs, lists, headings, code, bold, italic, links) and set as text, and a link opens only an `http` or `https` address.

## You provide

The roll on screen, or none, and whether a documentation server is set with the address its links go to. The panel asks the server for the shots, the passages and the answer itself.

## In the app

`SearchPanel.vue`: Reka UI's `DialogRoot` and `DialogContent`, with the field a `combobox` that controls a `listbox` and keeps focus while ↑↓ move the highlight (`aria-activedescendant`). The label changes with the prefix, so a screen reader hears which kind is searched. The answer is a polite live region. Shots and passages are asked once the typing pauses, and only the answer for the words and the scope on screen is shown, so ⏎ never acts on an older one; Ask is sent only on ⏎ or a press of its row, and closing the panel, Stop, Esc or a new question ends it.
