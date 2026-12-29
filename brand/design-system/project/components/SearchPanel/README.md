Shots and passages of image-roll's own docs, found from the keyboard with `/`, with a row that asks the documentation server for a written answer.

## Use

- **One look with the CommandPalette** (mockup `261213-search`, decisions 5 and 6): the same panel (`panel`, a 1px `control-border`, `radius-lg`, `shadow-overlay`, at most 520px wide, in the upper third of the window, no scrim), field, rows, highlighted row (`tile` and the 2px `accent` marker) and foot. Search adds two-line rows. One panel is open at a time.
- **The field:** its label in `caption` and `ink-secondary` says which kind is searched: "Search", "Search docs" after `docs:`, "Search shots" after `file:` or `image:`. The placeholder is the example "how is a shot scored", or "DSCF4127" with no documentation server set. `/` typed in the field is a slash.
- **One list, in a fixed order:** the Ask row when the query is a question, then "Shots in this roll" (or "Shots in all rolls"), then "Docs". A section with nothing in it is left out.
- **A shot row,** at least 56px tall (44px and `space-1-5` above and below): the photo at 48 by 32 px, with its edits on it when it has some ("Edit not shown" in `ink` after the time when it can't be shown with them), the number and file name in `code`, then in `caption` and `ink-secondary` where it is (the roll on all rolls, the group, the time), its reasons and "Suggested" for the app's suggestion (never for a shot alone in its group), and its state on the right with its glyph, as on its tile: Kept in `keep`, Rejected in `reject`, or Not viewed. A closed roll's rejected shot has "Set aside" or "Deleted" in its photo's place. The small photo has no pencil mark and does not dim. The reason searched for is in `ink`, set as text. ⏎ opens the shot in the shot view, on its own roll.
- **A passage row:** the doc's title in `body`, its section path in `caption` and `ink-secondary`, and the snippet under them in two lines. ⏎ opens the doc at that section in a new tab.
- **The Ask row:** "Ask: how is sharpness computed", with "Written answer" at its end in `caption`. After `docs:` the prefix is left out: "Ask: sharpness".
- **More shots than 6:** the first 6, then "Show all 15 shots". **Matches in other rolls:** a row "Search all rolls" with "3 more matches" at its end. On the roll list, Profile and Settings every roll is searched.
- **The answer** replaces the list: "Answer from the documentation server" in `caption` and `ink-secondary`, the question in `label`, then the answer in `body`, then "Sources" and one row per image-roll doc the chat read: its number, its path in `code` and `ink`, underlined in its own colour (1px, 3px below the text), and the ↗ glyph after it in `ink-secondary`, `space-1` from the path (mockup `261214-ask-answer`, 1A). The underline and the ↗ say the row is a link that leaves the app, on a phone too. ⏎, a click or a tap on a source opens it in a new tab.
- **While Ask works** (mockup `261214-ask-answer`, 2B) the panel lists the steps the documentation server reports, beside a secondary "Stop" Button, in place of the answer: one row per step in `caption`, each with a 4px dot in its colour at its left and its text `space-3` in, the rows `space-1` apart. The done rows are `ink-secondary`, the last row, the step now, `ink`. A row is one line: long words or a long path are cut with an ellipsis. The list goes when the answer arrives, and the Sources take its place.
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
| The answer while it is asked for | The steps as a list in `caption` (`role="status"`) beside a secondary "Stop" Button. The words are in the table below |
| The answer didn't arrive | "The documentation server didn’t finish the answer. Press ⏎ to ask again." ("Press Enter to ask again." where the keys are words, Keycap) in `error-ink` with the error glyph, and a secondary "Ask again" Button where "Stop" stood, for a pointer and a phone |

The answer arrives whole: the documentation server's chat sends its reply in one event, so the steps stay until it is all there. A stream that ends early, an error, no answer within its time, a refusal and a used-up allowance all read "didn't arrive".

## The steps

| Step | The step now (`ink`) | Done (`ink-secondary`) |
| --- | --- | --- |
| Before the first step | Asking the documentation server… | Left out once a step follows |
| A search, with the words the chat chose | Searching the docs for “backup files storage”… | Searched the docs for “backup files storage” |
| A search with no words | Searching the docs… | Searched the docs |
| A doc read | Reading `README.md`… | Read `README.md` |
| The same doc read again | Reading `README.md`… | Never kept: a step after it takes its place |
| The chat writing, after at least one step | Writing the answer… | Never kept: a step after it takes its place |

- **A doc read again is listed done once.** The chat often reads a doc twice. While it reads it again, the last row says "Reading `README.md`…", and the earlier "Read `README.md`" stays where it was.
- **"Writing the answer…" and a doc read again are only ever the last row.** The next step takes their row: neither is kept as a done row.
- **The search words are the chat's own,** cut to 120 characters by the server, set as text inside curly quotes in the row's own colour. A path is in `code`.
- **At most the 20 newest rows** are listed. The public chat takes at most 3 tool rounds, so a real answer lists far fewer.
- **On a phone** the list is the same, at the panel's width less Stop; each row is cut with an ellipsis there sooner.

## Never

A chip for the prefix. A Recent section. A tag or a person (later sections, none drawn). A command in this panel, or a shot or doc in the CommandPalette. Server text or typed text set as HTML: the answer's markdown is read into a small set of parts (paragraphs, lists, headings, code, bold, italic, links) and set as text, and a link opens only an `http` or `https` address.

## You provide

The roll on screen, or none, and whether a documentation server is set with the address its links go to. The panel asks the server for the shots, the passages and the answer itself.

## In the app

`SearchPanel.vue`: Reka UI's `DialogRoot` and `DialogContent`, with the field a `combobox` that controls a `listbox` and keeps focus while ↑↓ move the highlight (`aria-activedescendant`). The label changes with the prefix, so a screen reader hears which kind is searched. The answer is a polite live region. Shots and passages are asked once the typing pauses, and only the answer for the words and the scope on screen is shown, so ⏎ never acts on an older one; Ask is sent only on ⏎ or a press of its row, and closing the panel, Stop, Esc or a new question ends it. Each step comes from `api.ask` as it arrives, read against an allowlist: a step the panel does not know, or a read whose path is not text of 1 to 1000 characters, is dropped, never shown; search words that are not text of 1 to 120 characters are left out, and the row reads "Searching the docs…". The words and the paths are text in Vue's text nodes, never HTML.
