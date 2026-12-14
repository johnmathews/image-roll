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
