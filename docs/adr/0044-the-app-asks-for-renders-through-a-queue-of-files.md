# The app asks for renders through a queue of files

**Status:** accepted (2026-12-26). Amended 2026-12-26 (section 5). Settles [ADR-0043](0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md) §4 item 3.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Opening Edit asks for a render of the shot's RAW (John, 2026-12-26). A render takes about 30 s and most of the server's memory, so none runs beside an analysis. The web app may not start systemd units. A card's analysis was refused while a render ran.

## 2. Decision

1. A request is one small file in `render-queue/`, beside the catalogue. A systemd path unit sees it and starts `image-roll render-queue`, with the limits of a render started by hand.
2. The photo asked for last comes first.
3. The queue gives way to an analysis: it ends its photo and starts no other until the analysis has ended. The analysis waits for that photo, 15 minutes at most, and is then refused.
4. A render started by hand neither waits nor is waited for, as before.
5. After a render the queue makes a reduced picture for the browser: 2048 px on the long side, 16 bits, before any LUT, as plain numbers behind a header of 16 bytes.
6. A failed request keeps its reason until someone asks again. One whose run was killed is started 3 times at most.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| a table in the catalogue | a one-way migration for requests that live for minutes, and systemd cannot watch a table |
| a service that always runs | it holds memory all day on a server of 4 GB |
| the web app renders | a render that runs out of memory could end the app |
| a 16-bit PNG | a browser gives a page 8 bits of it |

## 4. Consequences

1. A card's analysis can start one photo later, and a request waits for a whole analysis.
2. A reduced picture takes 17 MB. It goes when its roll is closed.
3. Renders made ahead of time will need a lower rank: one more field in a request. That is not built.

## 5. Amended 2026-12-26

Kept photos are prepared without a request. A render started by hand stops them (§2.4).
