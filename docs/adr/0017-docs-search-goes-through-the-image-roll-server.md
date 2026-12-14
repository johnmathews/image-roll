# Docs search goes through the image-roll server

**Status:** accepted (2026-12-14).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The search panel lists passages of image-roll's docs and asks for a written answer. The docs live on the documentation server, which has a REST API and an MCP endpoint and sits on the home network, public behind Cloudflare Access. A caller it doesn't know gets its public scope: only sources marked public, a smaller chat model, an hourly allowance. John chose (2026-12-13 and 2026-12-14): image-roll's server calls the REST API on the LAN, a third setting gives the address links open, and Ask runs on the public scope, so an image-roll login can't read private docs through the chat.

## 2. Decision

1. The image-roll server calls the REST API, not MCP: `GET /api/search` with `source=image-roll` and a service token for passages, `POST /api/chat/stream` with no token for an answer.
2. The browser talks to image-roll alone, behind its login.
3. Three settings, no defaults, all or none: `IMAGE_ROLL_DOCS_SERVER`, `IMAGE_ROLL_DOCS_TOKEN`, `IMAGE_ROLL_DOCS_LINK_BASE`. One or two set: the web app refuses to start. None: the docs endpoints answer "not set".
4. A passage is listed only with a rerank score of -5 or more.
5. A redirect, a refusal, a timeout or an unusable reply is one state, "didn't answer". No response or log line carries the address or the token.
6. An answer is relayed as server-sent events, citing only image-roll's docs, and the relay stops when the browser goes.

## 3. Consequences

1. `httpx` becomes a runtime dependency.
2. The home server stores the token's SHA-256 under the name `image-roll` in `DOCSERVER_SERVICE_TOKENS` and marks image-roll public.
3. An unknown token isn't refused: it gets the public scope. The web app checks the token and the public mark at startup and logs what is wrong.
4. Every question comes from the guest's address, so all share one visitor's allowance, and nothing is stored.
5. The chat may read other public sources: the relay drops them from the progress and sources, not the answer's text.
6. The chat sends its answer in one event.
7. Changes to the documentation server's routes, scopes, scores or links need changes in `image_roll.search`.
8. A doc using a file name as an example matches a search for it.
