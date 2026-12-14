# Ask's sources and steps, and a calmer docs type-ahead

> Purpose: what changed in the `/` search panel's Ask after John tried it on the guest on 2026-12-14, and the calls made on the way.

## 1. Why

John, on the deployed app: a source row opens its doc, "i didnt try because it didnt look clickable", and Ask was slow, with "Writing the answer…" its only sign of progress. The lead's investigation, checked in Loki, found the slow first search of an Ask was image-roll's own docs type-ahead: 14 docs searches while one question was typed (a search per 200 ms pause), each run to its end by the documentation server behind one inference slot, so Ask's first search waited 11.7 s of a 22.7 s answer.

## 2. The calmer type-ahead

1. **A longer pause for passages.** Passages are asked for after a 500 ms pause (`DOCS_PAUSE_MS` in `lib/search.ts`); shots keep 200 ms, since their search is local and cheap.
2. **None once Ask is sent.** Ask forgets the docs search waiting for its pause and aborts the one on its way, and none starts while the answer is written or shown. Esc back to the results asks straight away for the words on screen when no passages are there for them, so the Docs part does not stay empty.
3. **One in flight from the server.** `DocsSearches` in `search/docs.py` keeps at most one docs search on its way to the documentation server, and the newest one waiting goes next. An older one still waiting, and one whose browser has gone by its turn, never reaches it.
4. **The superseded outcome.** Such a search answers `200` with `{"state": "superseded", "passages": []}` at once, not `no_answer`: nothing failed, and `no_answer` draws a red line under Docs. The panel drops a `superseded` answer as it drops an aborted one, so a person still typing sees nothing wrong. In practice the browser has already aborted its own older search before the newer one leaves; the state matters when another tab's search supersedes it.
5. **In-process is enough.** `serve` runs one uvicorn process with one worker, so an `asyncio` event inside the process covers every search. A second worker would need another way; `docs/api.md` §4.15 item 7 says so.
6. **Not held by it:** Ask (`POST /api/search/ask`) and the startup check. A search on its way runs to its end; cancelling it would not free the documentation server's slot, which finishes the search anyway.

## 3. Sources as links, and the steps (John's 1A and 2B)

1. **The ↗ glyph** joined the system first as its fifth glyph (`assets/Icons/out.svg`, foundations §Glyphs, the Icons README), drawn like the others in a 12px box at a 1.5 stroke with round ends. It is the one glyph that does not take its word's colour: `ink-secondary` after a path in `ink`. `StateGlyph` draws it as `out`.
2. **1A, a source row:** the path in `code`, underlined 1px at a 3px offset in its own colour, the ↗ after it. Click and ⏎ still open the doc in a new tab.
3. **2B, the steps:** the relay passes the chat's search words on (`words`, its search tool's `query` when it is a string, stripped and cut to 120 characters). `api.ask` reports each `status` to an `onStep` callback through an allowlist (`readStep`), and `stepRows` in `lib/search.ts` turns the steps into the list beside Stop. The list goes when the answer arrives.
4. **Rules the mockup's prototype only implied** (brand-design §10, call 82): "Asking the documentation server…" stands alone until a search or a read; "Writing the answer…" comes when the chat thinks after a step and is only ever the last row; a doc read again adds no row; a search with no words reads "Searching the docs…"; at most the 20 newest rows show.
5. **The list's status** sits on a block around the `ul`, not on the `ul` as the mockup drew it (call 83): a `ul` with another role loses its list, and axe fails each `li` outside one.
6. **Text only.** The words and the paths come from another server, so the panel sets them as text nodes, and a test sends markup in both to check nothing renders.
7. **Tests:** the relay's words (passed, cut, a non-string or empty query left out); `stepRows` and `stepText`; `api.ask`'s steps as they arrive and the ones it drops; the panel's list as steps arrive and the sources drawn as links; an end-to-end test that feeds the ask stream an event at a time through a replaced `fetch`, since a Playwright route answers in one piece, with axe in both themes at a mid moment.

## 4. For the lead

The design system's index (`project/design-system.json`) does not list `out.svg` yet: an SVG is an upload to the artifact, and its blob id comes from that upload. Publishing the system after the merge uploads it and adds it to the Icons group's `order` and `files`.

## 5. After review

1. **Superseded per panel.** One number for the whole process let another tab's search supersede this panel's newest one, which the panel then dropped: its Docs part stayed empty for good. Each panel now sends a random id (`X-Search-Tab`), allowlisted by the server (1 to 64 letters, digits and hyphens, else one shared default), and a search supersedes only the waiting searches of its own id. Searches of different ids wait in arrival order, still one at a time. The server forgets an id once it has nothing waiting. A `superseded` answer for the words on screen, which only a client without an id can now get, makes the panel ask again after the pause instead of waiting for an answer that never comes.
2. **The slot is handed over.** A waiter woken by a newer search could take the free slot before that newer one, when the search ahead finished in between. The slot now passes straight to the first waiter, and a waiter handed it after a newer search from its own panel arrived passes it on and answers `superseded`.
3. **A doc read again** shows as the last row, "Reading `README.md`…", like "Writing the answer…" never kept as a done row (brand-design call 85). Adding no row had left the search before it showing as current while the chat read.
4. **A lone surrogate** in the chat's words or reply made the event unencodable outside the relay's error handling, so the connection dropped without the `error` event. Events are now written as ASCII-only JSON.
5. **Smaller things:** the words are stripped again after the cut to 120, and the panel keeps the newest 200 steps of an answer, of which it shows 20.
6. **The docs** now say that aborting a docs search when Ask is sent drops its answer and keeps a waiting one from being sent, but cannot stop one already at the documentation server.

## 6. On the guest

1. **Deployed** 2026-12-14 at 16:54 CET (#52), with the web app down for 2 seconds. No migration, no new dependency.
2. **One question, timed** through the app's own relay on the guest against the documentation server: 17.1 s, with no docs search queued ahead of it. Its first search took 6.5 s, 3.3 s of it in the dense lookup while the documentation server was ingesting; the next two took 2.3 s and 3.4 s.
3. **An empty reply.** That chat stopped at the public chat's limit of 3 tool rounds while still searching, and its reply was empty (`reply_len=0`), as one on 2026-12-11 was. The panel drew an empty answer above its sources. An empty reply is now no answer, and the panel says "The documentation server didn’t finish the answer. Press ⏎ to ask again." (brand-design call 86). The documentation server's own fix, a last round without tools that must answer, belongs to that project.

