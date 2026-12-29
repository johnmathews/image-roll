# Review API

**Status:** active. **Last updated:** 2026-12-29. **Last verified:** 2026-12-29 for §2, §4.2, §4.3, §4.6, §4.7, §4.14, §4.27 and §5, 2026-12-28 for §4.5.1, §4.20 and §4.24 to §4.26, 2026-12-26 for §4.11 and §4.21 to §4.23, 2026-12-19 for the rest ([tests](../tests/web/), against a demo roll and a fake documentation server). **Supersedes:** none. **Covers:** `src/image_roll/web/`, `src/image_roll/search/`, `src/image_roll/demo/`, `Dockerfile`.

> Purpose
>
> What the review API serves and how to run it, for the engineer building the front end and for
> anyone changing `image_roll.web`. It covers search, the demo roll that development and the
> tests run against, and the container image. The data behind the API is described in
> [catalogue.md](catalogue.md) and [analysis.md](analysis.md).

## 1. Run it locally

```bash
export IMAGE_ROLL_PHOTOS_ROOT="$PWD/.local/photos"   # a local folder. The repo git-ignores /.local/
uv run image-roll demo-roll                          # one analysed roll of drawn pictures
uv run image-roll serve                              # http://127.0.0.1:8420
curl http://127.0.0.1:8420/api/rolls
```

1. `image-roll serve [--host 127.0.0.1] [--port 8420]` runs the API with uvicorn in one process.
2. It listens on `127.0.0.1` by default and, run this way, needs no login: every host name it answers to is this machine's own (§1.2). Before anything else can reach it, set the login, put HTTPS in front of it, and list the name the app is then opened under in `IMAGE_ROLL_ALLOWED_HOSTS` (§1.1).
3. The API sends no CORS headers. It serves the front end from its own origin (§7). A front-end dev server on another port has to proxy `/api` and send the API a `Host` header and an `Origin` header that name the same host and port (§1.1). `frontend/vite.config.ts` sets both to the API's own address.
4. FastAPI's own pages, `/api/docs` and `/api/openapi.json`, are off. `IMAGE_ROLL_DEBUG=1` turns both on (§1.3).
5. `serve` prints the host names it answers to when it starts, and whether the API needs a login.

### 1.1 Who may call it

A proxy in front of the app does not keep other web pages out. A page from any site, open in a browser that can reach the app, can send the app requests, and the browser adds the session cookie to some of them. Three checks keep such a page out, before the login (§1.2) is looked at. `src/image_roll/web/guard.py` holds them.

1. **Host names.** Every request, for a page or for the API, must carry a `Host` header whose name is in `IMAGE_ROLL_ALLOWED_HOSTS`. The setting is a comma-separated list of names without ports, and defaults to `localhost,127.0.0.1,::1`. The port and the letter case of the header are ignored. Any other host gets `400 host_not_allowed`: the message names the host and the hint names the setting and its current names. This stops a page that points its own host name at the server's address (DNS rebinding). A lone `*` turns the check off, for use behind a proxy that checks the name itself.
2. **Other sites.** A request with any method but `GET` or `HEAD` gets `403 cross_site_request` when its `Sec-Fetch-Site` header is `cross-site` or `same-site`, or when its `Origin` header names a host and port other than the request's own `Host`. The scheme is not compared, because a proxy that ends TLS hands the app plain HTTP. A missing port counts as the default port of the origin's scheme. A request with neither header passes: `curl` and scripts send neither, and a browser sends `Origin` with every write.
3. **JSON only.** Every `PUT` and `POST` endpoint, `POST /api/session` included, takes `Content-Type: application/json` and nothing else. Any other type, or none, gets `415 unsupported_media_type` before the body is read. An HTML form cannot send that type, and a script on another site cannot send it without a preflight request, which the API refuses.

A `GET` from another site is still answered once its host passes check 1. A read changes nothing, and without CORS headers the other site's script cannot see the answer.

Every response, pages and refusals included, carries four headers:

| Header | Why |
| --- | --- |
| `Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY` | a page on another site cannot show the app in a frame, so it cannot have its visitor click Keep or Approve unseen |
| `X-Content-Type-Options: nosniff` | a browser uses the type the server names and never guesses another from the bytes |
| `Referrer-Policy: same-origin` | a link out of the app tells the other site nothing, a roll's name included |

A reverse proxy must pass the browser's `Host` header on. Traefik does unless `passHostHeader` is turned off. When the proxy replaces `Host` and leaves `Origin` as the browser sent it, every write answers `403 cross_site_request`.

### 1.2 Login

The app has one user. `src/image_roll/web/auth.py` and `session.py` hold the login.

1. **Three settings turn it on:** `IMAGE_ROLL_LOGIN_USER`, `IMAGE_ROLL_LOGIN_PASSWORD_HASH` and `IMAGE_ROLL_SESSION_SECRET` ([runbook.md](runbook.md) §4). `image-roll hash-password` makes the hash. It reads the password from a prompt or from standard input, never from an argument. Once the password is changed, the catalogue's hash replaces the setting's (item 10).
2. **With the three set,** every path under `/api` needs a session, except `GET /api/health` and `POST /api/session`. Previews are under `/api`, so they need one too. A request without a session gets `401 login_required` before its body is read. Pages and the front end's files are not under `/api` and need none, so the login screen loads.
3. **With none set,** the API answers without a login, and only when every name in `IMAGE_ROLL_ALLOWED_HOSTS` is this machine's own: `localhost`, `::1` or an address in `127.0.0.0/8`. With any other name in the list, or `*`, `serve` refuses to start and says which settings to add. With one or two of the three set it refuses too.
4. **The session** is a signed cookie, `image_roll_session`: `HttpOnly`, `SameSite=Lax`, `Path=/api`, and `Secure` whenever a name in the list is not this machine's own. A browser sends a `Secure` cookie over HTTPS only, so such a server needs HTTPS in front of it. The cookie lasts 7 days from the last request and 30 days from the login at most. A new password, however it is set, or a new session secret ends every session: the cookie carries a stamp made from the password hash and the secret, and a session whose stamp no longer matches is refused.
5. **Log out** (`DELETE /api/session`) clears the cookie in the browser. The server keeps no list of sessions, so a copy of the cookie made before stays good until it runs out. Change `IMAGE_ROLL_SESSION_SECRET` to end every session at once.
6. **The password** is stored as an scrypt hash with its own salt and cost: `scrypt:<n>:<r>:<p>:<salt>:<key>`, the last two in hexadecimal. A login runs the same scrypt work whether the user name is right or not, and compares both in constant time. The answer to a failed login never says which of the two was wrong.
7. **Failed logins start a hold.** One counter covers the whole server. The fifth failure in a row starts a hold of 1 second, and each further failure one of double that: 2, 4, 8, 16, then 30 seconds each time. During a hold the server checks no login, the right password included: it answers `429 login_held` at once, so a hold ties up no request. A login refused that way changes neither the counter nor the hold, so asking early neither shortens the wait nor lengthens it. The server's log gets one line for each hold that refused any (§4.10 item 7). Every refused login says how many whole seconds are left (§4.10). A success sets the counter back to zero. Logins are checked one at a time, and when eight wait for the one being checked the next gets `429 login_busy`.
8. **The demo login** is `demo` with the password `demo-password`, for a server on this machine only. `image-roll serve --demo-login` sets it, with a session secret made for that run. The server refuses to start with that password, however it was set, when a name in `IMAGE_ROLL_ALLOWED_HOSTS` is not this machine's own.
9. **`--host`** is the address the server listens on. With no login, `serve` refuses to start on an address that is not loopback, such as `0.0.0.0`, because anyone who reaches the port could send `Host: localhost`, read the photos and approve a roll ([ADR-0020](adr/0020-no-login-on-a-reachable-address-is-refused.md)). The refusal names two ways on: set the login, or publish the port on this machine only and set `IMAGE_ROLL_LOCAL_PORT_ONLY=1`, as a container run with `-e IMAGE_ROLL_LOCAL_PORT_ONLY=1 -p 127.0.0.1:8420:8420` does (§8). The setting takes `1` or nothing; any other value stops every command, since all of them read the settings. With it, `serve` starts with no login and says the port must stay on this machine. The server cannot check how the port is published, so the setting is the promise of whoever runs it. The demo password is public, so a login that uses it, from `--demo-login` or set by hand, is refused on such an address under the same rule. A loopback address with no login needs no setting.
10. **The password can be changed** in the app (§4.12) or on the server with `image-roll reset-password` ([runbook.md](runbook.md) §7.7). The catalogue then holds its hash ([catalogue.md](catalogue.md) §13, [ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md)), and while it was set for the user `IMAGE_ROLL_LOGIN_USER` names, it logs in and the setting's hash does not. The login reads the catalogue at every check, so a change made by the command applies at once. `image-roll reset-password --forget` removes the catalogue's hash, and the setting's logs in again. With no catalogue file (a dataset that is not mounted) the setting's hash logs in. A catalogue file that cannot be read refuses every login and every session with its error, `503 catalogue_busy` for one, and never falls back to the setting.

### 1.3 Limits and debug

1. **Request bodies** are capped at 64 KiB. A larger one, or one whose `Content-Length` says it is larger, gets `413 body_too_large` and is not read further. The largest body the review app sends is a few KiB.
2. **Paths in responses are relative to the photos root.** `outbox_path` and every path in a message or hint are given as `20_outbox/<roll>`, never as the server's full path. A catalogue kept outside the root (`IMAGE_ROLL_CATALOGUE_DB`) shows as its file name. The server's log holds the full text of every `500` and `503`. One answer is the exception: `GET /api/settings` names the photos folder as the setting gives it, because the Settings page shows it (§4.13).
3. **`IMAGE_ROLL_DEBUG=1`** serves `/api/docs` and `/api/openapi.json`. The docs page loads its script from a public CDN, which then runs on the app's own origin with the session, so leave the setting off on a server anything else can reach. Both paths are under `/api` and need a session like any other.
4. Without the debug setting, `/api/openapi.json` is still served by a server that has no login (item 3 of §1.2), because the front end's end-to-end tests read it. `/api/docs` is not.

### 1.4 The documentation server

Search lists passages of image-roll's own docs and asks the documentation server's chat for a written answer ([ADR-0017](adr/0017-docs-search-goes-through-the-image-roll-server.md)). The image-roll server makes both calls: the browser asks image-roll, behind its login, and never sees the documentation server's address or token. `src/image_roll/search/` holds the code.

1. **Three settings, no defaults:** `IMAGE_ROLL_DOCS_SERVER`, the documentation server's API address (`http://` or `https://`, a LAN address on the guest); `IMAGE_ROLL_DOCS_TOKEN`, a service token the documentation server knows by its SHA-256; and `IMAGE_ROLL_DOCS_LINK_BASE`, the documentation web app's address, which every passage links to, for example `https://documentation.itsa-pizza.com` ([runbook.md](runbook.md) §4).
2. **All or none.** With none set, `GET /api/search/docs` answers `"state": "not_set"`, `POST /api/search/ask` answers `409 docs_server_not_set`, and shot search works as before. With one or two set, `serve` refuses to start and names the missing ones. It refuses as well an address that is not `http://` or `https://` with a host, one that holds a user, a `?`, a `#`, a space, a tab or any character outside printable ASCII, and a token with a space or a character outside ASCII. Each refusal names the setting and gives a hint, without quoting the token.
3. **Two scopes.** The documentation server gives a caller it knows by a service token its private scope, and anyone else on the network its public scope: only the sources marked `public: true` there, read-only, with nothing stored. Passages are searched with the token: `GET /api/search?q=…&source=image-roll&limit=20`, within 5 seconds, with `Authorization: Bearer <token>`. An answer is asked with no token, so the chat runs on the public scope and reads only public docs (§4.16): `POST /api/chat/stream`. Neither call follows a redirect or takes a proxy from the environment, so the token goes to the documentation server alone.
4. **The token** is never logged and never returned. `Settings` leaves it out of its `repr`. `image_roll.search` sets the `httpx` and `httpcore` loggers to `WARNING`, because at `INFO` and below they log each request's address and query.
5. **Didn't answer.** A redirect (the `302` Cloudflare Access gives an unknown caller on the public name), any status but `200`, a refused connection, a timeout, a reply that is not the expected shape and a reply nested too deeply to read all give the same state: `no_answer` (§4.15, §4.16). The server's log names the kind of failure, never the token or the address.
6. **A wrong token is not refused.** The documentation server answers an unknown token as it answers no token, on its public scope, so a search with a wrong token lists what is public there, or nothing: it can't be told from a search that found nothing. At startup the web app checks, beside the startup and without holding it up: `GET /api/session` with the token answers `{"scope": "private"}` for a token the documentation server knows, and `GET /health` with no token lists the public sources. The app logs a warning when the token gets the public scope, when image-roll is not among the public sources, and when the documentation server doesn't answer the check ([runbook.md](runbook.md) §4 item 11).
7. **For the settings screen,** `image_roll.search.docs.docs_server_fact(settings)` gives whether the documentation server is set, the link address (public by design) and the three setting names. It holds neither the API address nor the token.

## 2. The demo roll

`image-roll demo-roll [--seed N] [--force]` draws a synthetic card in a temporary folder, runs the real ingest on it and then the real analysis, without the model signals. It needs no camera file, no exiftool and no model file: a metadata reader inside the package supplies the metadata for the files it writes.

1. The roll is named `2026-12-11_demo_01` and has the source `demo`. It holds 43 shots: 25 RAW with a rendered file, 2 RAW alone, 12 rendered, 1 Live Photo, 2 videos and 1 file of an unknown type. Building the roll takes about three seconds, and the preset check of item 13 about 16 more.
2. It covers every shot shape: RAW with a rendered file, RAW alone, a rendered JPEG, a rendered HEIC, a Live Photo, a video and a file of an unknown type. One shot carries an XMP sidecar.
3. The pictures are drawn with Pillow: twelve scenes, bursts of one scene where one frame is sharp and the others are blurred by different amounts, two near-identical frames far apart in time, an over-exposed frame, a portrait-orientation frame and an exact duplicate.
4. The RAW files are stand-ins that no decoder reads. A RAW with a rendered file is seen through the rendered file. A RAW alone has no preview, which is the state the contact sheet has to show.
5. The first video is a 1.2-second clip, 1920 by 1080, that the build writes with PyAV, so it has a poster. The second is a stand-in no decoder reads, so the sheet also shows a video with no poster.
6. The same seed gives the same files. Another seed gives other bytes for the same pictures.
7. Run again on a dataset that holds a demo roll, the command says so, adds nothing and exits 0.
8. The command refuses a dataset that holds a roll from any other source, so test pictures never land in a real library by accident. `--force` overrides that.
9. To start again, delete the folder `IMAGE_ROLL_PHOTOS_ROOT` names and run the command again.
10. The command ends by naming the two ways to serve the roll: `image-roll serve`, and `image-roll serve --demo-login` for the demo login of §1.2.
11. Every shot starts undecided and with no stars, and `undoable` and `redoable` are 0. A test that needs a keeper or stars sets them through the API. Nine shots start as viewed (§4.3 item 14), those taken from 50 to 60 minutes after the first: the café burst, the harbour, the second video and half of the bridge burst, so one group has both kinds.
12. The analysis runs no model pass, so nothing measures a subject, an object or a depth band. `image_roll.demo.overlay` writes each photo's composition overlay from the shapes its picture was drawn with ([analysis.md](analysis.md) §2.6): a person, a boat, a car or a tree as the subject, the things round it with their roles, and the bands of its ground. The forest's trunk touches the top and bottom edges. The mountain, a HEIC, has none, so the roll also shows a photo analysed before the overlay was kept (§4.17). The overlays change no reading, score or reason.
13. It writes a made-up preset check too (`image_roll.demo.presets`), so the Presets page can be seen without Lightroom: six drawn photos as RAW stand-ins and exports in `presets/`, and the real check of them with drawn renders in place of darktable's. "Warm evening" passes with one photo that fails, "Faded green" fails because DSCF4103 fails badly, "Clean sky" passes with one export missing and "Soft mono" with one that shows another photo. A dataset that has a `presets/` folder keeps it and gets none of this.

### 2.1 A demo card copy

`image-roll demo-card STATE [--once]` writes progress records (§4.11) for a made-up card into the dataset's progress folder, so the app's band can be seen and tested without a card. Only a real ingest or analysis writes progress otherwise. The records go through `image_roll.progress.writer.save_record`, the same writer the commands use. Each run first removes the records an earlier `demo-card` wrote (run ids that start `demo-`) and touches no other record.

| `STATE` | What `GET /api/progress` then returns |
| --- | --- |
| `live` | A whole card copy, played in about two minutes: listing, copying 1,844 files of 5.1 GB at 85 MB/s, grouping, saving, then the analysis of 936 shots and both runs finished. The command exits at the end |
| `checking`, `copying`, `measuring`, `metadata` | A running ingest of the 109 GB card in that step. `measuring` is the copy before it has a speed |
| `removable` | The ingest finished and its analysis running: `card_removable` true |
| `ready` | The ingest and its analysis both finished |
| `nothing-new` | An ingest that found no new file, and the analysis after it |
| `stalled` | A copy whose record last changed 3 minutes ago |
| `failed` | An ingest that failed while copying, with a message and a hint |
| `analysis-failed` | The ingest finished and its analysis failed |
| `clear` | Nothing: the demo's records are removed |

1. A running state is written again every second until Ctrl+C, so it never reads as stalled. `--once` writes it once and exits, as the end-to-end tests do: a record then reads as stalled 60 seconds later.
2. The ingest's roll is the demo roll, `2026-12-11_demo_01`, so "Open roll" opens it.
3. The other states are written once. An ended run is shown for 10 minutes, as any run is.

### 2.2 A demo roll with files not in Immich

`image-roll demo-upload LEFT_OUT` takes the demo roll past review, so the app's note of files not in Immich (§4.2.2) can be seen and tested without Immich. It marks keep the best shot of each burst and every single, approves the roll, then runs the real upload, archive and close. The stand-ins are immich-go, a script the command writes into a temporary folder, which contacts no server and writes a log that names the files to leave out as immich-go 0.32.0 names a file it does not upload, and a small Immich on 127.0.0.1, which answers the upload's checksum check and holds every file it is asked about.

| `LEFT_OUT` | The roll's `not_in_immich` then lists |
| --- | --- |
| `none` | no file |
| `one` | `DCIM/MISC/INDEX.BIN`, "discovered unknown file: useless file" |
| `many` | 14 files: every kept file that is not a JPEG or a HEIC. The RAW stand-ins and the videos read "discovered unsupported file: unsupported file type", the sidecar and `INDEX.BIN` "discovered unknown file: useless file". These reasons are the demo's, not a real log's |

1. The roll ends `closed`, its kept files in `library/2026/12/11/` and the others set aside.
2. Only the demo roll is touched, and only while it is under review. On a dataset with no demo roll, or one already approved, the command changes nothing and says what to do.

### 2.3 The demo's RAW files

`image-roll demo-raws HOW [--kept] [--watch] [--seconds N]` answers the requests for a RAW file that the Edit view made (§4.21), without darktable. The demo's RAW files are stand-ins, so `image-roll render-queue` prepares none of them.

| `HOW` | What each request ends as |
| --- | --- |
| `ready` | `ready`, with a flatter and paler picture than the JPG. The place is really measured |
| `unplaced` | `ready` with no `place`: `no_match` |
| `failed` | `failed`: `no_picture` |
| `program` | `failed`: `program`, as when darktable is missing |

1. It answers what is in the queue and exits. With `--watch` it goes on until Ctrl+C. `--seconds` is how long each takes, so the wait can be seen.
2. A request that nobody answers stays `waiting`. While `image-roll demo-card removable` holds its analysis, the state is `waiting_for_analysis`.
3. It runs only on a dataset that holds the demo roll alone, so no stand-in ever passes for a real photo.
4. `--kept` also prepares the RAW files of the edited shots, and then of the kept ones, that nobody opened, one after another. So quick versions give way to exact ones (§4.5.1), and the count of §4.23 moves. With `failed` each is given up, and with `program` none is prepared and `held_up_by` is `program`. It needs no free space and works in the quiet hours, unlike the render queue.

### 2.4 The demo's finished photos

`image-roll demo-finished STATE [--seconds N]` edits four photos of the demo roll and brings their finished photos to a state (§4.22), without darktable and without an Immich.

| `STATE` | What becomes of them |
| --- | --- |
| `preset-gone`, `preset-damaged` | The roll stays in review, and the last photo's preset can't be used |
| `making` | Three are in Immich and the last is being made, for `--seconds` or until Ctrl+C. Then it is in Immich too |
| `failed` | Three are in Immich and the last failed. Another try can help |
| `stuck` | The same, but its preset is gone, so another try can't help |
| `done` | All four are in Immich |

The approval, the upload and the close are the real ones. The command writes only what the render queue and Immich would. It runs only on a dataset that holds the demo roll alone.

## 3. Errors

Every error has one shape, FastAPI's own validation errors included.

```json
{"error": {"code": "unknown_roll", "message": "No roll named 'x' is in the catalogue at …", "hint": "The newest rolls are: 2026-12-11_demo_01."}}
```

`message` says what failed and why. `hint` says what to do, and is `null` when there is nothing to do. Paths in both are relative to the photos root (§1.3). Some errors carry more fields beside the three: `login_failed`, `login_held` and `current_password_wrong` carry the wait before the next password is checked (§4.10), and `password_too_short` and `password_too_long` carry the counts (§4.12).

| Status | `code` | When |
| --- | --- | --- |
| 400 | `host_not_allowed` | the request's `Host` header names a host that is not in `IMAGE_ROLL_ALLOWED_HOSTS` (§1.1). Any path, pages included |
| 401 | `login_required` | a path under `/api` was asked without a session, or with one that has run out (§1.2) |
| 401 | `login_failed` | `POST /api/session` with a user name or password that is not right. The body is the same for both, and carries the wait before the next login (§4.10) |
| 401 | `current_password_wrong` | `POST /api/account/password` with a current password that is not right. It counts toward the login's failures and carries the wait (§4.12) |
| 403 | `cross_site_request` | a request that is not a `GET` or `HEAD` came from another site (§1.1) |
| 404 | `unknown_roll`, `unknown_shot` | no roll has that name, no shot has that id |
| 404 | `unknown_preset` | `PUT /api/presets/{id}/look` for an id that is not in the last preset check (§4.19) |
| 404 | `no_preview` | the shot has no cached preview. The message gives the reason |
| 404 | `no_picture` | the picture of the preset check was replaced by a newer check's (§4.19) |
| 404 | `raw_not_ready` | the picture of a shot's RAW file was asked for before it was ready (§4.21) |
| 404 | `no_lut` | a preset's LUT was replaced, went, or can't be read (§4.21) |
| 404 | `not_found` | no such path |
| 405 | `method_not_allowed` | the path exists and does not take that method |
| 409 | `no_raw_file` | a shot's RAW file was asked for, and the shot has none (§4.21) |
| 409 | `roll_not_reviewable` | a decision, a mark as viewed (§4.27), an edit, an undo, a redo, a re-rank or a request for a RAW file (§4.21) on a roll that is no longer under review: `approved`, `uploaded`, `nothing_kept` or `closed` |
| 409 | `already_approved` | approve on a roll that is `approved`, `uploaded`, `nothing_kept` or `closed` |
| 409 | `no_shot_kept` | approve on a roll with no shot marked keep, without `keep_nothing`. Nothing changed. Send it again with `{"keep_nothing": true}` to confirm (§4.9) |
| 409 | `shots_kept` | approve with `keep_nothing` on a roll under review that has a shot marked keep. Nothing changed. Read the roll again (§4.9) |
| 409 | `edit_conflict` | `PUT /api/shots/{id}/edit` with another `version` than the stored edit's. Nothing changed. Read the shot again (§4.20) |
| 409 | `edit_unreadable` | an undo or a redo of a change to an edit that can't be read. The edit was left as it is, and the next one reaches the action after it in its list (§5) |
| 409 | `nothing_to_undo` | the roll has no action left to undo |
| 409 | `nothing_to_redo` | nothing was undone in the roll, or something was changed since |
| 409 | `roll_not_analysed` | a ranking was asked for a roll that is still `ingested` |
| 409 | `outbox_conflict` | the outbox and the catalogue disagree about the roll |
| 409 | `login_not_set_up` | `POST /api/session` or `POST /api/account/password` on a server that has no login |
| 409 | `docs_server_not_set` | `POST /api/search/ask` on a server without the documentation server's settings (§1.4) |
| 409 | `promote_running` | approve while another promote of the same roll runs, from the command or from another request. Nothing changed. Ask for the roll again to see how it ended |
| 413 | `body_too_large` | the request body is larger than 64 KiB (§1.3) |
| 415 | `unsupported_media_type` | a `PUT` or `POST` endpoint got a `Content-Type` other than `application/json`, or none (§1.1) |
| 422 | `invalid_request` | a field is missing, has the wrong type or is out of range. The message names the field. A decision of `reject` is one of these, with a message of its own (§4.6) |
| 422 | `password_empty` | `POST /api/account/password` with one or more of its three fields empty. Nothing changed (§4.12) |
| 422 | `password_too_short`, `password_too_long` | a new password of fewer than 15 or more than 1024 characters. Nothing changed (§4.12) |
| 422 | `passwords_differ` | the new password and the new password again are not the same. Nothing changed (§4.12) |
| 422 | `preference_invalid` | `PUT /api/preferences` with no preference, a name that is not a preference, or a value the preference does not take. The message names the preference and the values it takes. Nothing changed (§4.18) |
| 422 | `preset_look_invalid` | `PUT /api/presets/{id}/look` without all eight parts, with another name, or with a slider, level or point that is out of range or out of order. The message names the part. Nothing changed (§4.19) |
| 422 | `preset_takes_no_look` | the same for the photos with no preset. Nothing changed (§4.19) |
| 422 | `edit_invalid` | `PUT /api/shots/{id}/edit` with a field too few, one that does not exist, a value the field does not take, or a preset that the photo can't have. The message names the field. Nothing changed (§4.20) |
| 422 | `no_edit_possible` | the same for a video, or a shot with no RAW, JPG or HEIC. Nothing changed (§4.20) |
| 429 | `login_held` | `POST /api/session` or `POST /api/account/password` during a hold after failed passwords in a row. The password was not checked. The body and `Retry-After` carry the seconds left (§1.2, §4.10) |
| 429 | `login_busy` | eight logins or password changes already wait for the one being checked (§1.2) |
| 500 | `operation_failed` | an expected failure with its own message and hint, for example a file missing from the inbox |
| 500 | `internal_error` | anything unexpected. The body carries a reference and no detail. The server log holds the traceback under the same reference |
| 503 | `dataset_not_ready` | the dataset has no catalogue yet. Run `image-roll init`. Also when the disk does not say which photos are ready to edit (§4.23): the message names what it did not give |
| 503 | `preset_check_unreadable` | the record of the last preset check is damaged. Run the check again (§4.19) |
| 503 | `edited_picture_waiting` | the photo with its edit is not made yet, and others are made before it. Ask again after some seconds (§4.5.1) |
| 503 | `luts_not_read` | the disk did not give the LUTs of the last preset check. Nothing was changed. Ask again: it is never taken for "no LUT" (§4.5.1, §4.20 to §4.22) |
| 503 | `catalogue_busy` | another process held the catalogue's lock for five seconds. Try again |

## 4. Endpoints

All paths start with `/api`. Bodies are JSON. Every `PUT` and `POST` needs the header `Content-Type: application/json` and a JSON object as its body, `{}` when it has nothing to say. On a server with a login, every path but `GET /api/health` and `POST /api/session` needs a session (§1.2).

| Method and path | Does |
| --- | --- |
| `GET /api/health` | says the server is up |
| `GET /api/session` | says who is logged in |
| `POST /api/session` | logs in |
| `DELETE /api/session` | logs out |
| `GET /api/rolls` | lists the rolls |
| `GET /api/rolls/{name}` | one roll arranged for the contact sheet |
| `GET /api/shots/{id}` | one shot in full |
| `GET /api/shots/{id}/preview?size=thumb\|preview` | the shot's cached JPEG |
| `GET /api/shots/{id}/preview?size=thumb\|preview&edit=…` | the photo with its saved edit, as a JPEG (§4.5.1) |
| `GET /api/shots/{id}/overlay` | what the shot's composition overlay draws, or `null` |
| `GET /api/shots/{id}/raw` | how the shot's RAW file stands: not asked for, waiting, ready or failed |
| `POST /api/shots/{id}/raw` | asks the server to prepare it |
| `GET /api/shots/{id}/raw/picture` | the reduced picture of it, for the Edit view |
| `PUT /api/shots/{id}/decision` | sets one shot's decision |
| `PUT /api/shots/{id}/edit` | saves or removes one shot's edit |
| `POST /api/shots/{id}/edit/turn` | turns the shot's photo a quarter clockwise, on top of its edit |
| `POST /api/shots/{id}/edit/auto-exposure` | works out an exposure for the shot and saves it in its edit |
| `GET /api/shots/{id}/auto-exposure` | works it out and saves nothing |
| `GET /api/rolls/{name}/edited-pictures?shots=1,2,3` | the pictures of those shots with their edits, and when to ask again |
| `PUT /api/rolls/{name}/decisions` | sets the decision of several shots in one action |
| `POST /api/rolls/{name}/viewed` | marks several shots as viewed, or takes the mark away (§4.27) |
| `POST /api/rolls/{name}/undo` | undoes the last action: a decision or an edit |
| `POST /api/rolls/{name}/redo` | brings back the action that was undone last |
| `GET /api/tuning` | reads the scoring weights and thresholds |
| `PUT /api/tuning` | writes them and re-ranks one roll |
| `POST /api/tuning/preview` | ranks one roll with unsaved values and writes nothing |
| `POST /api/rolls/{name}/approve` | promotes the roll to the outbox |
| `POST /api/rolls/{name}/finished-photos/retry` | has the roll's failed finished photos tried again |
| `GET /api/rolls/{name}/ready-to-edit` | how many of the roll's kept photos the Edit view opens at once |
| `GET /api/progress` | the ingests and analyses running now or ended in the last 10 minutes |
| `GET /api/account` | the user, where the password came from and when it was changed |
| `POST /api/account/password` | changes the password and ends every other session |
| `GET /api/settings` | the server's settings, each with the setting that changes it |
| `GET /api/preferences` | the reviewer's preferences, defaults filled in |
| `PUT /api/preferences` | sets one or more of them, all or none |
| `GET /api/presets` | what the last preset check found |
| `PUT /api/presets/{id}/look` | saves the look of one preset: its sliders, its curve and its black and white points |
| `GET /api/presets/pictures/{key}/{kind}` | one picture of it |
| `GET /api/search/shots?q=&roll=` | finds shots by file name, date, camera, reason or state |
| `GET /api/search/docs?q=` | finds passages of image-roll's docs on the documentation server |
| `POST /api/search/ask` | streams the documentation server's answer to a question |

### 4.1 `GET /api/health`

```json
{"status": "ok", "version": "0.1.0", "dataset_ready": true, "models_not_ready": [], "writes_in_progress": 0}
```

It opens no file and creates none. `dataset_ready` is false until the catalogue exists. `models_not_ready` lists by name each model file that is missing or the wrong size in the models folder, in the order `image-roll models check` prints them, and is empty when every one is there ([analysis.md](analysis.md) §11). It reads each file's size and hashes nothing, so a file of the right size with the wrong bytes is not listed: `image-roll models check` finds that. `status` stays `ok` either way. `writes_in_progress` counts the requests that may change something and are not answered yet, such as an approve that is copying: an upgrade of the server waits for them ([self-upgrade.md](self-upgrade.md) §1).

### 4.2 `GET /api/rolls`

```json
{"rolls": [{
  "name": "2026-12-11_demo_01", "source": "demo", "state": "analysed", "reviewable": true,
  "created_at": "2026-12-12T00:41:07.123456+00:00",
  "counts": {"shots": 43, "kept": 0, "not_kept": 43, "not_viewed": 34, "deleted": 0, "videos": 2},
  "upload": {"status": "none", "reason": null},
  "closed": false, "retention_days": 14, "set_aside": null,
  "not_in_immich": null, "finished_photos": null
}]}
```

1. Rolls come newest first. `state` is `ingested`, `analysed`, `approved`, `uploaded`, `nothing_kept` or `closed` ([catalogue.md](catalogue.md) §4). `reviewable` is true while decisions can change.
2. `upload.status` comes from the marker file in the roll's outbox folder: `ready`, `uploading`, `failed` or `none`. `reason` is text for a person when the roll needs attention: why the upload failed and the command that retries it, what an `UPLOADING` marker means, or that a promote did not finish.
3. An approved roll whose upload finished and whose record did not (an `UPLOADED` marker, in the outbox or in `30_done/`) shows `uploading`. Its `reason` gives the command that finishes the record ([promote-upload.md](promote-upload.md) §9).
4. `counts` follow the roll ([ADR-0013](adr/0013-keep-or-nothing.md)). While the roll is under review, `kept` is the shots marked keep and `not_kept` is every other shot: what an approval now would keep and would not. `deleted` is 0. Once the roll is approved they say what the approval did. For an `approved` roll that is the rule it was approved with, so a roll promoted with `keep_all`, or approved by a release before ADR-0013, counts its undecided shots as kept. From `uploaded` on they are read from the files' stages. `deleted` is how many of the shots not kept have every file deleted. `kept` plus `not_kept` is always `shots`. `not_viewed` is how many of the shots not kept were never viewed (item 14 of §4.3), and 0 once the roll is approved. `videos` is how many of the shots are videos.

#### 4.2.1 What becomes of the shots not kept

Three fields say what becomes of the files a roll did not keep ([ADR-0010](adr/0010-keep-only-the-keepers.md), [promote-upload.md](promote-upload.md) §14). They are part of every roll object the API returns: here, in 4.3 and in 4.9.

| Field | Type | Meaning |
| --- | --- | --- |
| `closed` | boolean | true when `state` is `closed`: the kept files are in `library/`, the roll has left the inbox and the files it did not keep are set aside |
| `retention_days` | integer | how many days a file that was not kept stays in `_rejected/` after it is set aside, before it is deleted. Today 14. Always present, on every roll |
| `set_aside` | object or `null` | where the roll's set-aside files are and when they go. `null` unless the roll is closed and at least one of its files is at stage `set_aside` |

`set_aside`, when it is an object:

```json
{"path": "_rejected/2026-12-11_demo_01", "files": 3, "shots": 2,
 "set_aside_at": "2026-12-12T09:30:00.123456+00:00",
 "delete_after": "2026-12-26T09:30:00.123456+00:00"}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `path` | string | the folder that holds the set-aside files, relative to the photos root. Always `_rejected/<roll name>`, never an absolute path |
| `files` | integer | how many of the roll's files are at stage `set_aside` |
| `shots` | integer | how many of the roll's shots have a file at stage `set_aside` |
| `set_aside_at` | string | when the files were set aside: an ISO 8601 time in UTC with its offset |
| `delete_after` | string | the earliest time the files may be deleted: `set_aside_at` plus `retention_days` days, in the same form. A file is deleted by the first retention run at or after this time, not at this instant |

1. **Before the close** `closed` is false and `set_aside` is `null`. The number of shots that will be set aside is `counts.not_kept`, and they are deleted `retention_days` days after the roll is closed, which follows the upload. A front end has what it needs to say how many shots are not kept and when they are deleted (Approve roll's list: "N shots not kept", "Deleted 14 days after the upload") from `counts.not_kept` and `retention_days`. It never writes the number 14 itself.
2. **After the close** of a roll with files that were not kept, `closed` is true and `set_aside` is the object above. The app has no Restore: `image-roll bring-back` puts them under review again ([promote-upload.md](promote-upload.md) §18), or a person rescues a file from `path` by hand before `delete_after`.
3. A closed roll with nothing set aside has `closed` true and `set_aside` `null`. `counts` tell the two cases apart: `not_kept` is 0 when every shot was kept, and `deleted` is above 0 when the set-aside files have been deleted.
4. The fields read each file's stage, never a shot's decision, and past review so do `counts` (item 4 of §4.2). A roll promoted with `keep_all` has undecided shots, `counts.not_kept` 0 and nothing set aside.
5. `retention_days` comes from `REJECT_RETENTION` in `image_roll.catalogue.models`, the one place the number is written.

#### 4.2.2 Files not in Immich

`not_in_immich` names the kept files that Immich does not hold although the upload finished cleanly: immich-go left them out, for example a file type it does not take ([ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md), [promote-upload.md](promote-upload.md) §7.1). It is part of every roll object the API returns, as the fields of 4.2.1 are.

It is `null` until the roll's upload is recorded: under review, `approved` and `nothing_kept`. For an `uploaded` or `closed` roll it is an object, with an empty list when Immich holds every kept file:

```json
{"count": 1, "files": [
  {"path": "DCIM/100_FUJI/NOTES.TXT", "library_path": "library/2026/05/25/NOTES.TXT",
   "reason": "discovered unknown file: useless file"}
]}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `count` | integer | how many of the roll's files are not in Immich |
| `files` | array | every one of them, in the order catalogued |
| `files[].path` | string | the file's path in the roll |
| `files[].library_path` | string or `null` | where its copy is, relative to the photos root: `library/YYYY/MM/DD/<name>`. `null` until the archive has moved it there |
| `files[].reason` | string | why the file is not in Immich: what immich-go's log said (the event's name, and its reason when the log gives one), or "not found in Immich by checksum" or "in Immich's trash" from the check after the upload ([ADR-0019](adr/0019-in-immich-needs-a-checksum-match.md)) |

1. A file counts as in Immich, and is not listed, only when Immich holds an asset with its SHA-1 that is not in Immich's trash. A file immich-go reports as a duplicate is no exception.
2. The list is read from the catalogue, never from immich-go's log. A roll uploaded before the catalogue kept the fact lists nothing.
3. Such a file is a kept file like the others: it is archived into `library/`, and `counts` count its shot as kept. To put it in Immich, a person uploads it from `library_path` by hand.

### 4.3 `GET /api/rolls/{name}`

```json
{
  "roll": {"name": "…", "state": "analysed", "…": "as in 4.2", "undoable": 0, "redoable": 0, "cannot_be_finished": []},
  "groups": [{
    "id": 2, "position": 1, "kind": "burst", "capture_time": "2026-12-11T13:35:00",
    "pick_shot_id": 3,
    "shots": [{
      "id": 3, "key": "DCIM/100DEMO/DEMO0003", "name": "DEMO0003", "frame": 3,
      "shape": "raw+rendered", "decision": "undecided", "rating": null, "viewed": false, "edited": false,
      "outcome": null,
      "capture_time": "2026-12-11T13:35:00.600000",
      "format_label": "RAW+JPG",
      "formats": [{"kind": "rendered", "format": "jpeg"}, {"kind": "raw", "format": "dng"}],
      "duration_seconds": null, "resolution": null,
      "analysis": {
        "position": 1, "rank": 1, "score": 98.34, "reasons": [],
        "suggestion": "pick", "suggestion_reason": null,
        "has_preview": true, "no_preview_reason": null
      },
      "thumb_url": "/api/shots/3/preview?size=thumb",
      "preview_url": "/api/shots/3/preview?size=preview",
      "edited_pictures": null
    }]
  }],
  "not_scored": []
}
```

1. `groups` holds the analysis groups in display order. `kind` is `burst`, `similar` or `single`. `capture_time` is that of the group's earliest shot. `pick_shot_id` is the suggested pick, or `null`.
2. Inside a group the shots come best first: by `rank`, then the shots with no score in capture order. `analysis.position` is the shot's place in capture order from 0.
3. `not_scored` holds the shots analysis does not score, in capture order. On an analysed roll these are the videos. A video's `analysis` holds only its poster's state: `has_preview` and `no_preview_reason`, with `rank`, `score` and `suggestion_reason` `null`, `reasons` empty and `suggestion` `none` ([analysis.md](analysis.md) §2.5). On a roll that is still `ingested` it holds every shot and `groups` is empty, and their `analysis` is `null`. So is a video's on a roll analysed before videos had posters.
4. `frame` is the shot's place in the roll by capture time, from 1. A decision or a new ranking never changes it. `name` is the last part of `key`.
5. `format_label` joins the shot's formats for a badge: `RAW` for any RAW file, then each rendered and video format (`JPG`, `HEIC`, `MOV`), as in `RAW+JPG` and `JPG+MOV`. Sidecars are left out. `formats` gives every file's kind and format for a front end that draws its own.
6. `capture_time` is the camera's local time with no zone. `duration_seconds` is the length of the shot's video file, or `null`. `resolution` is a video's size as it is shown, `{"width": 1920, "height": 1080}`: exiftool's width and height from ingest, swapped when the file's `Rotation` is a quarter turn, so a phone's portrait clip reads `{"width": 1080, "height": 1920}`. It is `null` for every other shape and for a video whose metadata has no size.
7. `score` runs from 0 to 100. `reasons` are the signals' reasons. `suggestion` is `pick`, `skip` or `none`, and `suggestion_reason` says why a frame is a suggested skip. The catalogue stores `skip` under an older name ([analysis.md](analysis.md) §6). A suggestion is a hint and never changes `decision`.
8. `thumb_url` and `preview_url` are `null` when `has_preview` is false or the shot was not analysed. `no_preview_reason` says why in plain words. Both are also `null` for a shot whose files are all set aside or deleted: the close removes those previews from the cache ([promote-upload.md](promote-upload.md) §14.2). `has_preview` still says whether analysis made one.
9. `roll.undoable` is the number of actions an undo can still reverse, decisions and edits together. `roll.redoable` is the number of undone actions a redo can bring back. Every answer that has the one has the other.
10. `decision` is `keep` or `undecided`. Every shot starts `undecided`. A `reject` that an earlier release stored reads as `undecided`, and no read rewrites the row.
11. `rating` is the shot's stars, 1 to 5, or `null` for none. Only a kept shot has stars, so it is `null` for every other shot. A roll past review shows its keepers' stars as they were when it was approved ([ADR-0022](adr/0022-star-ratings-ride-on-keep.md)).
12. `edited` is true for a shot with a saved edit that changes the photo (§4.20 item 8), in every state of the roll. `edited_pictures` then has the addresses of the photo with that edit (§4.5.1). `thumb_url` and `preview_url` always give the photo without it.
13. `outcome` says what became of the shot once its roll is past review. It is `null` while the roll is under review.

| `outcome` | Meaning |
| --- | --- |
| `kept` | the approval kept the shot: its files are in the outbox, in Immich or in `library/`. On an `approved` roll this follows the rule the roll was approved with (item 4 of §4.2) |
| `not_kept` | the approval did not keep the shot. Its files are still in the inbox, until the roll is closed |
| `set_aside` | its files are in `set_aside.path` |
| `deleted` | its files are deleted |

14. `viewed` is true once the reviewer moved on from the shot or decided on it ([ADR-0056](adr/0056-a-shot-is-viewed-or-not.md)). It is always true for a shot marked keep. Under review the app shows `keep` as Kept, any other viewed shot as Rejected and the rest as Not viewed. Past review `outcome` says what became of the shot, and `viewed` stays as it was at the approval. An approval never reads it.

### 4.4 `GET /api/shots/{id}`

The fields of 4.3, plus `roll`, `make`, `model`, `files`, `edit` (§4.20) and, inside `analysis`, `signals` and `analysed_at`.

```json
{"shot": {
  "id": 3, "roll": "2026-12-11_demo_01", "make": "Demo", "model": "Demo Camera", "…": "…",
  "files": [{
    "id": 6, "path": "DCIM/100DEMO/DEMO0003.JPG", "name": "DEMO0003.JPG", "kind": "rendered",
    "format": "jpeg", "size": 239771, "stage": "inbox", "sha256": "…",
    "metadata": {"capture_time": "…", "utc_offset_minutes": 60, "make": "…", "model": "…",
                 "width": 960, "height": 640, "duration_seconds": null, "codec": null,
                 "content_identifier": null, "extra": {}}
  }],
  "analysis": {"…": "…", "analysed_at": "…", "signals": [
    {"name": "sharpness", "value": 5445.27, "score": 0.982, "reasons": []},
    {"name": "exposure", "value": 0.0054, "score": 0.989, "reasons": []}
  ]}
}}
```

`path` is relative to the roll's folder. `stage` is `inbox`, `not_kept`, `promoted`, `uploaded`, `archived`, `set_aside` or `deleted`. `not_kept` is the catalogue's stage `rejected` under the API's name: the file of a shot the approval did not keep, still in the inbox. Every other stage keeps the catalogue's name. `files` come in the catalogue's order. Each signal's `score` runs from 0 to 1 on a fixed scale, and `value` is the raw reading. The shot's own `score` counts sharpness on its roll's scale instead, so it is not built from the sharpness `score` shown here ([analysis.md](analysis.md) §5.2).

### 4.5 `GET /api/shots/{id}/preview`

`size` is `thumb` (640 px on the longest edge) or `preview` (2048 px), and defaults to `thumb`. The body is the cached JPEG.

1. The response carries `ETag` and `Cache-Control: private, no-cache`. A browser keeps the image and asks again with `If-None-Match` each time. The answer is `304` with no body while the image is unchanged.
2. The `ETag` is built from the cache version, the checksum of the source file, the size name, and the cached file's modification time and length. A new analysis that rebuilds the file or sees the shot through another file changes the tag, so a stale image is never shown.
3. With no proxy to serve, the answer is `404` with code `no_preview`. The message gives the reason: the roll is not analysed (for a video, not since videos had posters), no file of the shot could be decoded, the cache file is missing (which includes a set-aside shot of a closed roll), or the cache entry is a link that leads outside the cache. While the roll is under review the hint names the command that makes the preview on the server, `sudo image-roll-analyse <roll>` ([runbook.md](runbook.md) §6). The hint also says where the shot's original is: in the inbox, in `library/`, or set aside in `_rejected/<roll>`. For a shot whose files were deleted the message says so.
4. The endpoint reads only inside `10_cull/previews/`. The path comes from the shot's catalogue rows, never from the request. The server resolves it and refuses a file that lies outside the cache, a symbolic link included. Any `size` other than the two names is a `422`.

#### 4.5.1 The photo with its saved edit

A shot with a saved edit that changes the photo (§4.20 item 8) has `edited_pictures`, on the contact sheet (§4.3) and in full (§4.4). So has the answer to a save (§4.20), beside `edit`, and the answer to an undo (§4.7), inside its `edit`.

```json
"edited_pictures": {
  "thumb_url": "/api/shots/3/preview?size=thumb&edit=9c41d07be2a85f36",
  "preview_url": "/api/shots/3/preview?size=preview&edit=9c41d07be2a85f36",
  "problem": null,
  "quick": false
}
```

1. **It is `null`** when the shot has no saved edit that changes the photo, and when `thumb_url` is `null`: the photo then has no picture at all.
2. **Use an address as it comes, and build none.** `edit` stands for all that the picture depends on: the saved edit, the look and the LUT of its preset, and whether the RAW is ready. It is not the edit's `version`. As long as answers give the same address, the picture is the same. When something changes, the next answer has another one, so an `<img>` loads the new picture by itself.
3. **The sizes** are those of the plain picture: 640 and 2048 px at most on the longest edge. A crop gives other proportions, and can give a smaller picture. The composition overlay (§4.17) belongs to the plain picture.
4. **`problem`** is `null`, or says why the photo can't be shown with its edit: `code`, `message` and `hint`, for a person to read. Both addresses then give the **plain** picture, so a page that shows it has to say so. The app says "Edit not shown" on the sheet and in a search, and the message once the shot is open.

   | `code` | Means |
   | --- | --- |
   | `raw_not_ready` | the edit has a preset, or there is no preview for a quick version (item 12), and the RAW's reduced picture is not there. Under review, `POST /api/shots/{id}/raw` prepares it (§4.21). Read the shot again after that |
   | `preset_missing` | the edit's preset has no LUT that fits the photo any more |
   | `damaged` | what is in a file that the picture is made from is no good, the LUT for the edit's look or the record beside it among them, or there is no preview to make it from, or the stored edit can't be read. It holds until the file changes, and is noticed then |
   | `not_made` | a disk or the server itself failed while the picture was made: a file that didn't open, a full disk, a link in the cache, LUTs that the disk does not give. With the last one the addresses answer `503 luts_not_read` and not the plain picture: ask again. The log says why. It says nothing about the photo's files, and the server tries again after a minute |

5. **The mark on the picture itself.** An answer with the plain picture in place of the edited one has the header `X-Edit-Problem` with the code. `damaged` and `not_made` can be found only while the picture is made. The header says it at once, and `problem` from the next answer on. An `<img>` can't read a header.
6. **A picture that is not made yet.** The server makes one at a time, in seconds. A request waits for it for 2.5 seconds at most, and one for a thumbnail that will not be there by then does not wait. It then gets `503 edited_picture_waiting`, never the plain picture. An `<img>` reports that as an error. So a page:
   - asks the same address again, for as long as the photo is in view. `Retry-After` says when the picture may be there, by what is made before it: 1 to 15 seconds. An `<img>` can't read it;
   - can add `&behind=true` to a thumbnail's address, as a search row does. The picture is the same, and it is made after those that the contact sheet asks for;
   - asks at least once a minute. What was asked for last is made first, and a large picture before the thumbnails. A picture that nobody has asked for in 60 seconds goes behind the rest, and is still made;
   - has two of these requests on their way at a time. A browser has six connections to one server, and each request that waits takes one.

   A save has its picture made at once, so mostly it is there. One that is there took 2 ms longer than a plain one on a Mac.
7. **An old address** gives the photo as it is now, under the same rules. So a tab that is behind shows no removed edit. When the shot has no edit any more, that is the plain picture, with nothing to mark. An `edit` that is not 16 hexadecimal digits is `422 invalid_request`.
8. **Where the RAW can't be lined up with the JPG** (`place_reason`, §4.21), the picture is the RAW's own with the whole of it as the frame, as in the Edit view. That is no `problem`.
9. **After the approval** the picture still follows its preset: a new look of the preset changes the photos of an approved roll here too. After the close the reduced picture is gone: an edit with a preset has the problem `raw_not_ready`, and another one that reads the RAW shows its quick version for good. One of the shape alone is still shown.
10. The cache rules are those of items 1 and 4 above. The server makes the picture from files of the cache alone, and opens no original. How it does is in [edit.md](edit.md) §2.
11. Search results (§4.14) have the same `edited_pictures`, with the same addresses.
12. **`quick` is true while the picture is a quick version:** the edit reads the RAW and has no preset, the RAW is not ready, and the picture is made from the preview of the JPG or HEIC, or the RAW's own when it is alone ([edit.md](edit.md) §2.1). `problem` is `null` then. Once the RAW is ready, the next answer has `quick` false and other addresses, and an old address gives the exact picture. The server prepares the RAW by itself ([render.md](render.md) §10.6), and §4.25 says when to look again. A RAW that can't be prepared leaves `quick` true. Opening the photo in Edit asks for it once more and gives the reason (§4.21).

### 4.6 `PUT /api/shots/{id}/decision` and `PUT /api/rolls/{name}/decisions`

```json
{"decision": "keep"}
{"decision": "keep", "rating": 3}
{"decision": "keep", "shot_ids": [4, 5, 6]}
```

`decision` is `keep` or `undecided`: `undecided` clears a keep. `reject` is a `422 invalid_request` whose message begins "'reject' is no longer a decision" and names the two values. The second form takes 1 to 500 shots of the roll in the path and is one action. An id given twice counts once. A shot of another roll is a `422` and an unknown shot is a `404`. In both cases nothing changes.

`rating` sets a shot's stars ([ADR-0022](adr/0022-star-ratings-ride-on-keep.md)). Only the one-shot form takes it:

| Body | Does |
| --- | --- |
| `{"decision": "keep", "rating": 3}` | keeps the shot with 3 stars. `rating` is a whole number from 1 to 5 |
| `{"decision": "keep", "rating": null}` | keeps the shot and clears its stars |
| `{"decision": "keep"}` | keeps the shot and leaves its stars as they are |
| `{"decision": "undecided"}` | clears the keep and the stars |

1. `rating` with `undecided` is a `422 invalid_request`, even `null`: only a kept shot has stars, and `undecided` clears them. So is a `rating` outside 1 to 5, or one that is not a whole number (`3.5`, `"3"`, `true`).
2. The batch form takes no `rating`: the key there is a `422`.
3. On a roll past review a rating is refused as a decision is: `409 roll_not_reviewable`.
4. Nothing changes on any of these answers.

```json
{
  "roll": "2026-12-11_demo_01", "action": "3f9c1a2b4d5e", "decision": "keep",
  "changed": [{"shot_id": 4, "from": "undecided", "to": "keep", "from_rating": null, "to_rating": 3,
               "from_viewed": false, "to_viewed": true}],
  "unchanged": [5],
  "counts": {"shots": 43, "kept": 2, "not_kept": 41, "not_viewed": 32, "deleted": 0, "videos": 2},
  "undoable": 1,
  "redoable": 0
}
```

1. `changed` lists the shots whose decision or stars moved. A change of stars alone is a change, shown as `keep` to `keep`. `unchanged` lists the shots that already had the decision and the stars.
2. `action` identifies the action for undo. It is `null` when nothing changed, and such a request leaves nothing to undo.
3. One request is one call to `Catalogue.set_decisions` with the actor `web`. It saves every change of the request or none (§5).
4. `from` and `to` are `keep` or `undecided`. A shot that held an old `reject` reads `undecided` in `from`, and `undecided` sent for it counts as a change, shown as `undecided` to `undecided`: the stored value becomes `undecided`.
5. `from_rating` and `to_rating` are the stars before and after, 1 to 5, or `null` for none.
6. `from_viewed` and `to_viewed` say whether the shot was viewed before and is now (item 14 of §4.3). A decision marks each shot in `changed`, so `to_viewed` is true here. A shot in `unchanged` keeps what it had: `undecided` sent for a shot that is undecided and not viewed marks nothing. Use §4.27 for that.

### 4.7 `POST /api/rolls/{name}/undo` and `POST /api/rolls/{name}/redo`

The body of both is `{}`, sent as JSON. Any key in it is a `422`. An undo reverses the most recent action of the roll that has not been undone: a decision request, or a save or removal of an edit. A batch is one action. A second call goes one action further back.

```json
{
  "roll": "2026-12-11_demo_01", "action": "3f9c1a2b4d5e",
  "restored": [{"shot_id": 4, "from": "keep", "to": "undecided", "from_rating": 3, "to_rating": null,
                "from_viewed": true, "to_viewed": false}],
  "counts": {"shots": 43, "kept": 1, "not_kept": 42, "not_viewed": 33, "deleted": 0, "videos": 2},
  "undoable": 0,
  "redoable": 1,
  "edit": null
}
```

`edit` is `null` for a decision. For an edit it is `{"shot_id": 4, "edited": true, "edited_pictures": {"…": "§4.5.1"}}`, with `edited` false and `edited_pictures` `null` when the shot has no edit now that changes the photo (§4.20 item 8), and `restored` is empty. Read the shot again for the edit itself.

An undo restores the decision and the stars together: each `restored` entry carries `from_rating` and `to_rating` as in §4.6. An action recorded before stars existed restores no stars. An action that an earlier release recorded can have `reject` as its old value. Undoing it sets the shot to `undecided`. Where the row itself still held an old `reject`, `restored` shows that change as `undecided` to `undecided`.

It also restores whether each shot was viewed before the action, in `from_viewed` and `to_viewed`:

1. **It gives back what was true before the action, whatever §4.27 set since.** A shot that was viewed before its keep stays viewed. One that was not has no mark again.
2. **A mark set after an undo stays when a redo is undone,** because the redo is a new action and records what each shot had when it ran.
3. **An action from before migration 0016 does not say it.** Its undo leaves `viewed` as it is.
4. A shot that has its decision and stars already, and only changes `viewed`, is in `restored` too.

A redo ([ADR-0055](adr/0055-an-undone-action-can-come-back.md)) brings back the action that was undone last, and a second call the one undone before that. Each shot gets the decision and stars, or the edit, that the action had given it, and a decision marks it viewed again. The answer has the same shape: `restored` holds what the redo changed, and `action` is the id of the new action that the redo made, which an undo takes back like any other. A new decision or edit ends what a redo can bring back.

With nothing left the answer is `409` with code `nothing_to_undo` or `nothing_to_redo`. On a roll past review it is `409` with code `roll_not_reviewable`. Section 5 describes the record behind it.

### 4.8 `GET /api/tuning`, `PUT /api/tuning` and `POST /api/tuning/preview`

```json
{
  "tuning": {"weights": {"sharpness": 0.8, "exposure": 0.2, "subject_sharpness": 2.4,
                         "closed_eyes": 0.1, "placement": 0.2, "subject_size": 0.0,
                         "subject_prominence": 0.2, "depth": 0.1, "aesthetic": 0.1},
             "blur_floor": 0.05, "burst_gap_seconds": 2.0, "similar_distance": 8,
             "look_alike_similarity": 0.951},
  "defaults": {"…": "the same keys with the values a new dataset starts with"},
  "signals": ["sharpness", "exposure", "subject_sharpness", "closed_eyes", "placement",
              "subject_size", "subject_prominence", "depth", "aesthetic"]
}
```

`PUT` and the preview take the same body:

```json
{"tuning": {"weights": {"sharpness": 0.2, "exposure": 0.8}}, "roll": "2026-12-11_demo_01"}
```

1. A key left out of `tuning` keeps its stored value. A signal left out of `weights` keeps its stored weight.
2. A weight is a number of 0 or more for a known signal. `blur_floor` runs from 0 to 1. `burst_gap_seconds` is 0 or more. `similar_distance` is a whole number from 0 to 64. `look_alike_similarity` runs from 0 to 1. Anything else, a number sent as a string and an unknown key included, is a `422` that names the field and the value, and nothing is written.
3. `PUT` writes the tuning file, then re-ranks the roll named in `roll` with `rerank_roll`, which rebuilds the roll's sharpness scales ([analysis.md](analysis.md) §5.2). `roll` may be left out, and then only the file changes. The server checks the roll before it writes, so an unknown roll (`404`), a roll still `ingested` (`409 roll_not_analysed`) or a roll past review (`409 roll_not_reviewable`) leaves the file alone.
4. The preview needs `roll`. It ranks the roll's stored readings with the values given through `rank_stored_roll`, the function the re-rank stores the result of ([analysis.md](analysis.md) §7), and writes nothing, for a slider that moves. It works on a roll past review too.
5. Both answer with `tuning`, `saved` (true for `PUT`) and, when a roll was named, `roll`, `groups` and `not_scored` exactly as in 4.3, in the new order.
6. The tuning file belongs to the whole dataset. Other analysed rolls keep their stored ranking until they are re-ranked. `burst_gap_seconds`, `similar_distance` and `look_alike_similarity` change the groups, so they take effect at the next `image-roll analyse` ([analysis.md](analysis.md) §3): a re-rank does not regroup.

### 4.9 `POST /api/rolls/{name}/approve`

The body is a JSON object with two optional fields. A request with no body is a `422`.

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `keep_all` | boolean | `false` | keep every shot whatever its decision |
| `keep_nothing` | boolean | `false` | the confirmation that no shot of the roll is kept. It clears no keep |

Both are strict booleans: `"yes"` or `1` is a `422`. Both `true` in one request is a `422`.

```json
{
  "roll": {"name": "…", "state": "approved", "…": "as in 4.2"},
  "status": "promoted", "outbox_path": "20_outbox/2026-12-11_demo_01",
  "counts": {"shots_promoted": 3, "shots_not_kept": 40, "files_promoted": 6},
  "message": "Promoted roll '2026-12-11_demo_01': …"
}
```

1. It runs `promote_roll` ([promote-upload.md](promote-upload.md) §2). Only the shots marked keep are kept. An undecided shot is not kept: its files are set aside when the roll is closed and deleted `retention_days` days later. `counts.shots_not_kept` and `message` say how many.
2. `status` is `promoted` or `nothing_to_upload`. The second comes only from a request with `keep_nothing` (items 7 to 10): no shot was kept, `outbox_path` is `null`, `counts.shots_promoted` is 0 and the roll's `state` is `nothing_kept` ([promote-upload.md](promote-upload.md) §2.2). The roll's files stay in the inbox until the roll is closed, which the next upload run or `image-roll close` does. They are then set aside and deleted `retention_days` days later (§4.2.1). `outbox_path` is relative to the photos root.
3. A second approve is `409` with code `already_approved`. The message says where the roll is, and the hint says what happens to the roll next: the upload command for an `approved` roll, the close and the 14 days for one that is `nothing_kept`, and where the files are for one that is `closed`.
4. A call on an approved roll whose earlier promote was interrupted finishes that promote and answers `200`.
5. An approve while another promote of the roll runs is `409` with code `promote_running` and changes nothing. One promote of a roll runs at a time, whoever starts it ([promote-upload.md](promote-upload.md) §2.1).
6. A decision that arrives while the copy runs is either part of the approval or refused with `409 roll_not_reviewable`. The outbox always matches the decisions the roll was approved with.
7. **A roll with no kept shot.** When no shot of the roll is marked keep, or the roll has no shots, an approve without `keep_nothing` or `keep_all` is refused and changes nothing. A roll nobody has touched is such a roll.

```json
{"error": {
  "code": "no_shot_kept",
  "message": "Couldn't promote roll '2026-12-11_demo_01': no shot of its 43 shots is marked keep, so nothing would go to Immich and every file of the roll would be set aside and deleted 14 days later. Nothing was changed and the roll is still under review.",
  "hint": "To confirm that nothing of the roll is kept, send the approve again with the body {\"keep_nothing\": true}. To keep a shot, mark it keep first."
}}
```

   The status is `409`. The code `no_shot_kept` is stable: a client acts on the code and shows the message. The roll stays under review, so decisions and undo still work.
8. The same request with `{"keep_nothing": true}` goes ahead. It answers `200` with `status` `nothing_to_upload`, as in item 2. The roll is then `nothing_kept`, and a further approve is `409 already_approved`.
9. `keep_nothing` on a roll under review that has a shot marked keep is `409` with code `shots_kept` and changes nothing. It means the decisions changed after the client asked for the confirmation. The client reads the roll again.
10. A roll can be `approved` and still have no kept shot and no confirmation: `image-roll promote` ran from the command line while the last keep was cleared in the app. An approve of that roll is `409 no_shot_kept` too. Its message says the roll is approved already, and its hint names only `keep_nothing`, because the decisions are fixed. `{"keep_nothing": true}` confirms it with `200`, and the roll is `nothing_kept`.
11. On a roll that is approved with kept shots, or already `uploaded`, `nothing_kept` or `closed`, `keep_nothing` changes nothing about the answer: items 3 and 4 apply.
12. No other share of a roll asks twice. A roll with one keep among 43 shots is approved at the first request, and `counts.shots_not_kept` is 42.

### 4.10 `GET`, `POST` and `DELETE /api/session`

```json
{"username": "demo", "password": "demo-password"}
```

`POST` takes the user name and the password and answers with the session, and with the cookie of §1.2:

```json
{"username": "demo", "login_required": true}
```

1. `GET` answers the same shape for the session the request carries. On a server with a login it is `401 login_required` without one, which is how the front end learns to show the login screen. On a server with no login it answers `{"username": null, "login_required": false}`.
2. A wrong user name or password is `401 login_failed`. The message says that one of the two is not right and never which. A user name or password longer than 1024 characters fails the same way.
3. **A refused login says how long the next one waits.** `login_failed` and `login_held` carry two more fields in `error`:

   ```json
   {"error": {"code": "login_held", "message": "…", "hint": "…", "retry_after_seconds": 4, "failures_before_wait": 5}}
   ```

   1. `retry_after_seconds` is the whole seconds until the server checks a login again, rounded up, so a client that waits that long is never early. It is `0` while no hold runs: after the first four failures in a row.
   2. `failures_before_wait` is how many failures in a row start a hold. It is always 5.
   3. With a wait above 0 the answer also has the header `Retry-After` with the same figure.
   4. `429 login_held` is the answer to any login sent during a hold (§1.2 item 7). The login was not checked, so the answer is the same for a right password and a wrong one.
   5. Neither field depends on the user name or the password sent. After the same earlier logins, a wrong password, an unknown user and an empty pair get the same status, body and headers.
   6. The wait is the server's to keep. A client counts it down to show it, and the server refuses a login sent early whatever the client shows.
4. `DELETE` takes no body and answers `{"username": null, "login_required": true}` with a cookie that has run out. Without a session it is `401 login_required`.
5. `POST` on a server with no login is `409 login_not_set_up`, and `DELETE` there changes nothing.
6. A `POST` or `DELETE` from another site is `403 cross_site_request` (§1.1), so a page elsewhere can neither log a browser in nor out.
7. A failed login is written to the server's log with the caller's address and the count of failures in a row. The user name and the password are never logged. A login refused during a hold was not checked and gets no line of its own. When the hold is over, one line gives how many attempts it refused, how long it was and the count of failures in a row, with no address: `Refused 214 login attempts unchecked during a hold of 30 seconds, after 12 failures in a row.` A password change refused during the hold (§4.12) counts in it. A hold that refused nothing gets no line. A server that stops during a hold loses that hold's line.

### 4.11 `GET /api/progress`

The runs of `image-roll ingest`, `image-roll analyse` and `image-roll render` that are running, or that ended in the last 10 minutes, oldest first. Each run writes its own record ([ingest.md](ingest.md) §9), and this endpoint reads them. It opens no catalogue. The review app asks for it every few seconds and shows the newest card copy in a band on every screen ([frontend.md](frontend.md) §11). `image-roll demo-card` writes demo records (§2.1).

```json
{"runs": [{
  "run_id": "20261213T101500Z-ingest-3f2a1c", "kind": "ingest",
  "source_label": "card-sdb1", "source_path": "/run/image-roll/card-sdb1",
  "roll": null,
  "started_at": "2026-12-13T10:15:00.120000+00:00",
  "updated_at": "2026-12-13T10:20:31.004000+00:00",
  "ended_at": null,
  "phase": "copying",
  "files_done": 412, "files_total": 1850,
  "bytes_done": 28120000000, "bytes_total": 109000000000,
  "later_files": 1850, "later_bytes": 0,
  "bytes_per_second": 85000000.0, "files_per_second": 1.2,
  "error": null,
  "stalled": false, "eta_seconds": 1045, "card_removable": false,
  "card_unmounts": true
}]}
```

1. `kind` is `ingest`, `analysis` or `render`. No screen shows a render yet. `phase` is one of `scanning`, `checking`, `copying`, `reading_metadata`, `saving` (ingest), `analysing` (analysis), `rendering` (render), then `finished` or `failed`. A record written by an ingest from before [ADR-0015](adr/0015-a-card-file-is-read-once.md) can carry `checksumming` in place of `checking`. [ingest.md](ingest.md) §9 says what each phase counts.
2. `files_done`, `files_total`, `bytes_done` and `bytes_total` count the current phase, and are null where it counts nothing. An analysis counts shots in `files_*`, and a render the RAW files still to render. A finished ingest counts the files and bytes it copied. `later_files` and `later_bytes` are the work of the ingest phases still to come.
3. `roll` is the roll's name once it is known: an ingest names it in `saving`, an analysis from the start. An analysis record with `roll` null and `phase` `finished` is an `analyse --pending` that found no roll waiting.
4. `error` is null, or for a `failed` run `{"message": "…", "hint": "…", "phase": "copying"}`: the message and hint the command printed, and the phase it stopped in. A run that SIGTERM or SIGHUP stopped is `failed` too, with the message "The run was stopped before it finished." ([ingest.md](ingest.md) §9 item 6).
5. `bytes_per_second` and `files_per_second` are measured by the run over its last 30 seconds. They are null for its first 3 seconds and once it has ended.
6. `eta_seconds` is the whole seconds left, rounded up, counted from the moment of the answer. For an ingest it covers the bytes still to check, every byte still to copy and an allowance for metadata, so it does not jump when the copy starts. For a render it is the files left at the average time of the files done, null until the first is done. It is null until there is a rate, for a stalled run and for an ended one. A client counts it down between two requests.
7. `stalled` is true for a run that has not ended and whose record has not changed for 60 seconds: it was killed outright, or a read is hanging.
8. `card_removable` is null for a run that reads no card, such as an analysis, and false until an ingest has ended. **It is always false for an ingest of any path but the card script's own mount folder,** exactly `/run/image-roll/card-<device>`: the script unmounts only what it mounted, so nothing proves that a card at `/mnt/card`, or a folder inside a mounted card, can come out. For the script's own card:
   1. **The mount folder answers first.** The card script makes `/run/image-roll/card-<device>` for the mount. After the ingest, whatever its result, it unmounts the card and removes the folder, which the system refuses while anything is mounted there (`deploy/bin/image-roll-ingest-card`). So a folder that is gone means true, for a failed or stopped ingest too, and a folder that is still there means false: the unmount has not happened yet, or it failed.
   2. **Where the app cannot see that folder,** as in a container, it is true once the ingest has finished and an analysis record exists for its roll, or an analysis started after the ingest ended: the script unmounts between the two. A failed ingest then stays false, because nothing proves the unmount.
9. `card_unmounts` says whether the card script unmounts this card when the ingest ends. It is true for an ingest of the script's own mount folder (item 8), from its start, and false for an ingest of any other path, such as a card that a person mounted by hand. It is null for a run that reads no card. It says nothing about whether the card is free now: `card_removable` does.
10. Paths follow §1.3's rule: a path under the photos root or the catalogue's folder is made relative. A card's mount point is outside both and is shown as it is.
11. The reader removes an ended record older than 10 minutes. A record that cannot be read is left out.

### 4.12 `GET /api/account` and `POST /api/account/password`

What the Profile page reads and sends ([ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md)).

`GET` answers:

```json
{
  "username": "demo", "login_required": true,
  "password": {"source": "catalogue", "changed_at": "2026-12-13T13:02:00.123456+00:00", "changed_by": "web"},
  "password_rules": {"min_characters": 15, "max_characters": 1024}
}
```

1. `password.source` is `settings_file` while the setting's hash logs in, with `changed_at` and `changed_by` null, and `catalogue` once the catalogue's hash does (§1.2 item 10). `changed_by` is `web` for a change made here and `reset-password` for one made with the command.
2. On a server with no login it answers `{"username": null, "login_required": false, "password": null, "password_rules": {…}}`: there is no password to change.
3. It reads the catalogue and never creates one. With no catalogue file the source is `settings_file`.

`POST /api/account/password` takes the current password and the new one twice:

```json
{"current": "the password that logs in now", "new": "a new password of 15 or more", "again": "a new password of 15 or more"}
```

4. The checks run in this order, and the first that fails answers. None changes anything.
   1. A server with no login: `409 login_not_set_up`.
   2. A field that is empty: `422 password_empty`. The message names the empty fields.
   3. A new password of fewer than 15 characters: `422 password_too_short`, or of more than 1024: `422 password_too_long`. Characters are Unicode code points, as NIST SP 800-63B counts them: an emoji counts once, where a browser's `String.length` counts it twice. Beside the three fields, `error` carries `characters`, the count of the new password, and `min_characters` or `max_characters`.
   4. `new` and `again` differ: `422 passwords_differ`.
   5. No catalogue: `503 dataset_not_ready`. The password is never stored anywhere else.
   6. The current password, checked as a login is: one at a time, and through the same count of failures (§1.2 item 7). During a hold it is not checked and answers `429 login_held`. A wrong one is `401 current_password_wrong` and counts as a failed login, so the next login and the next change wait as after a failed login. Both carry `retry_after_seconds` and `failures_before_wait`, and `Retry-After` while a wait runs (§4.10 item 3). A right one sets the count back to zero.
5. A change stores the new hash in the catalogue with `changed_by` `web`, and answers `200` with the body of `GET`, now with `source` `catalogue`. The answer sets a new session cookie, so this browser stays logged in. Every other session, on any browser or device, carries the old stamp and gets `401 login_required` at its next request.
6. A wrong current password is written to the server's log with the caller's address and the count of failures in a row, as a failed login is. No password and no hash is ever logged or returned.
7. It needs `Content-Type: application/json` and comes from the app's own pages only (§1.1).

### 4.13 `GET /api/settings`

What the Settings page lists: the server's settings, each with the setting in the settings file that changes it. It is read-only. It opens no catalogue itself, and the login finds no catalogue file on a dataset that is not mounted and checks the session against the setting's hash (§1.2 item 10), so it answers there too.

```json
{
  "version": "0.1.0",
  "photos_root": {"value": "/mnt/photos", "setting": "IMAGE_ROLL_PHOTOS_ROOT"},
  "immich_server": {"value": "https://photos.example.org", "setting": "IMAGE_ROLL_IMMICH_SERVER",
                    "answered": true, "checked_at": "2026-12-13T13:02:00.123456+00:00"},
  "immich_api_key": {"set": true, "setting": "IMAGE_ROLL_IMMICH_API_KEY"},
  "login_user": {"value": "demo", "setting": "IMAGE_ROLL_LOGIN_USER"},
  "session": {"idle_days": 7, "lifetime_days": 30, "setting": null},
  "retention": {"days": 14, "setting": null},
  "docs_server": {"set": true, "link_base": "https://documentation.itsa-pizza.com",
                  "settings": ["IMAGE_ROLL_DOCS_SERVER", "IMAGE_ROLL_DOCS_TOKEN",
                               "IMAGE_ROLL_DOCS_LINK_BASE"]}
}
```

1. `setting` names the variable that changes the value. `null` means the value is fixed in image-roll: the session's 7 days unused and 30 days at most (§1.2 item 4), and the 14 days before a set-aside file is deleted.
2. `photos_root.value` is the folder as `IMAGE_ROLL_PHOTOS_ROOT` gives it, the one path this API names in full (§1.3 item 2).
3. `immich_server.answered` says whether Immich answered `GET <server>/api/server/ping` with `{"res": "pong"}` while this request waited, and `checked_at` when it was asked. The check sends no API key, follows no redirect and gives up after 2 seconds in all, so the answer never waits on Immich for longer. A redirect, an error status, a timeout or a server that is not an `http` or `https` address is `false`. With no server set, `value`, `answered` and `checked_at` are null.
4. `immich_api_key.set` says whether a key is set. The key itself is never returned or logged.
5. `login_user.value` is null on a server with no login.
6. `docs_server.set` says whether all three of the documentation server's settings are set (§1.4), and `link_base` is the address passages link to, null when it is not set. The API's address and the token are never returned.

### 4.14 `GET /api/search/shots`

Finds shots by what the catalogue knows about them. The search panel calls it as the query is typed ([frontend.md](frontend.md)).

```json
{"query": "blurry", "matched": "Blurry", "roll": "2026-12-11_demo_01", "count": 7, "other_rolls": 0,
 "shots": [{
   "id": 5, "roll": "2026-12-11_demo_01", "key": "DCIM/100DEMO/DEMO0005", "name": "DEMO0005",
   "frame": 5, "shape": "raw+rendered", "capture_time": "2026-12-11T13:35:01.800000",
   "make": "Demo", "model": "Demo Camera", "group": {"id": 2, "position": 1, "size": 5},
   "reasons": ["Blurry"], "suggestion": "skip",
   "decision": "undecided", "viewed": false, "outcome": null, "state": "not_viewed",
   "thumb_url": "/api/shots/5/preview?size=thumb", "edited_pictures": null
 }]}
```

1. `q` is the query without a prefix: the panel reads `docs:`, `file:` and `image:` itself. It is trimmed, letter case is ignored and a run of spaces counts as one. Under 2 characters it finds nothing. Over 200 characters it is `422 invalid_request`.
2. **A query that is one word of this list** finds by that word alone, and `matched` names it:

   | Query | Finds a shot |
   | --- | --- |
   | `blurry`, `soft`, `exact duplicate` or `duplicate`, `highlights clipped` or `highlights` or `clipped`, `shadows crushed` or `shadows` or `crushed` | that shows the reason in `reasons` |
   | `eyes closed` or `closed eyes` or `eyes` | that shows "Eyes closed" in `reasons`, alone or with its count of faces, "Eyes closed (2 of 5 faces)" ([analysis.md](analysis.md) §4.2) |
   | `subject cut off` or `cut off` | that shows "Subject cut off" in `reasons` ([analysis.md](analysis.md) §4.4) |
   | `cluttered` or `clutter` | that shows "Cluttered" in `reasons` |
   | `flat depth` or `flat` | that shows "Flat depth" in `reasons` |
   | `subject in a softer layer`, `softer layer` or `soft layer` | that shows "Subject in a softer layer" in `reasons` |
   | `kept`, `rejected`, `not viewed` | whose `state` it is. `viewed` or `not` alone is any other query (item 3) |
   | `undecided` | that is not kept, in a roll under review: `rejected` and `not_viewed` |
   | `suggested`, `pick` | that the analysis suggests in its group, when the group has other shots too. `matched` is "Suggested" |
   | `video`, `videos` | that is a video |

3. **Any other query** finds a shot when it is part of the name of one of its files (`DEMO00`, `IMG_0001.MOV`), part of its camera's make and model with or without the spaces (`demo camera`, `democamera`), the start of its capture date and time from the year on (`2026`, `2026-12-11`, `2026-12-11 14:05`), or the start of its time of day from the hour and a colon on (`14:05`, `9:05`). `matched` is `null`. The search compares the stored text and assumes no camera.
4. **Scope.** With `roll`, `shots` and `count` are that roll's matches and `other_rolls` counts the matches in every other roll. Without it every roll is searched and `other_rolls` is `null`. An unknown roll is `404 unknown_roll`.
5. **Order.** Newest roll first. Inside a roll the contact sheet's order: groups in order, best rank first, then the shots with no score in capture order (§4.3).
6. `shots` holds the first 200 matches. `count` counts them all.
7. **A shot.** `frame`, `name`, `shape`, `capture_time`, `decision`, `viewed`, `outcome`, `thumb_url` and `edited_pictures` (§4.5.1) are as in §4.3, and `make` and `model` as in §4.4. `group` is the shot's analysis group, or `null` for a video and a roll not analysed. Its `size` counts the shots of the group: the panel shows no "Suggested" for a shot alone in its group. `reasons` are what its tile shows: each signal's reason, then why it is a suggested skip, with "Soft" left out for a "Blurry" shot ([analysis.md](analysis.md) §5.1). `suggestion` is `pick`, `skip`, `none`, or `null` for a video and without analysis. A video's `thumb_url` is its poster's, as in §4.3.
8. **`state`** is the word that the contact sheet has for the shot: `kept`, `rejected` or `not_viewed`. While the roll is under review it comes from `decision` and `viewed`: a shot that is not kept is `rejected` once it was viewed, and `not_viewed` until then (item 14 of §4.3). Past the approval it is `kept` or `rejected`, from `outcome`: a shot whose `outcome` is `not_kept`, `set_aside` or `deleted` is `rejected`, viewed or not.
9. `Catalogue.search_shots` finds the candidates in one query. A reason is always a parameter of that query, never part of its text. For "Eyes closed" it also matches a reason that starts with "Eyes closed (", compared with `substr`, so nothing in a reason acts as a wildcard. The state and the reasons are then worked out as for the contact sheet, and a query for a reason or a state keeps the shots that show it.
10. **What the edits cost.** One query asks which of the listed shots have an edit, and only those have their files read. The looks and the LUTs are read once. On a Mac, in a roll of 2,000 shots, 100 rows with no edit took 12 ms, as before the edits were looked up, and each edited row added 0.2 ms: 200 edited rows took 75 ms and not 33. The files of the preview cache are looked at too, up to three for a row. On the homelab guest a look took 0.1 ms, and 0.7 ms the first time (2026-12-26), so 200 edited rows would add about 50 ms there, or 0.3 s. That is worked out from the looks, with the disks awake.

### 4.15 `GET /api/search/docs`

Finds passages of image-roll's docs on the documentation server (§1.4).

```json
{"state": "ok", "passages": [{
  "title": "Analysis",
  "section": "5. Scoring and the tuning file › 5.1 Blurry and Soft",
  "path": "docs/analysis.md",
  "snippet": "One sharpness score gives one word. John picked the plain words \"Blurry\" and \"Soft\", set like any other reason. Sharpness score · The tile reads …",
  "link": "https://documentation.itsa-pizza.com/doc/image-roll%3Adocs%2Fanalysis.md#51-blurry-and-soft"
}]}
```

1. `state` is `ok`, `not_set` (none of the three settings), `no_answer` (§1.4 item 5) or `superseded` (item 7). `passages` is empty unless it is `ok`.
2. `q` follows item 1 of §4.14. Under 2 characters the answer is `ok` with no passages, and the documentation server is not asked.
3. **The score.** The documentation server ranks passages with a cross-encoder (`ms-marco-MiniLM-L6-v2`), whose score is a logit: 0 is even odds, higher is better. A passage is listed only at -5 or more. Measured on image-roll's docs on 2026-12-14: passages that answer a question scored from +6 down to about -5 (for "how is sharpness computed", the best passage of `analysis.md` +0.8, the next relevant ones -3.5 to -5); words no doc holds scored -6.7 and lower (a file name that appears in no doc), and nonsense -10.6 and lower. So a file name lists no doc unless a doc names it. The design-system READMEs use `DSCF4127` and its neighbours as examples and outscore every doc for `DSCF41`, so only passages under `docs/` and `README.md` are listed: the search asks for 20 and lists at most 8.
4. **One passage per doc.** The documentation server returns each doc's best passage, eight docs at most.
5. **A passage.** `title` is the doc's title. `section` is the heading path of the passage under that title, joined with ` › `. `snippet` is the passage's text with the markdown flattened: a table row's cells joined with ` · `, formatting marks and the heading path removed, about 200 characters, ending in `…` when cut. `path` is the doc's path in the repository. `link` is `IMAGE_ROLL_DOCS_LINK_BASE` followed by `/doc/<doc id, URL-encoded>` and the section's anchor, as the documentation web app makes them.
6. **No answer.** Besides item 5 of §1.4: a search that ran without its reranker (the answer's `X-Search-Degraded` header names `rerank`) is `no_answer` too, because its scores are not on the scale of item 3.
7. **One search at a time.** The documentation server runs each search to its end behind one inference slot, so the image-roll server keeps at most one docs search on its way there. The others wait in the order they arrived, and the slot passes straight to the first of them when it frees.
   - **Per panel.** The panel sends a random id of its own in the header `X-Search-Tab`, one per open tab. The server takes it only when it is 1 to 64 letters, digits and hyphens; any other value, or none, shares one default id. A search supersedes only the searches of its own id: a newer search from the same panel, and nothing another tab or device sends.
   - **Superseded.** A search that is still waiting when a newer one from its panel arrives, one that is handed the slot after a newer one from its panel has arrived, and one whose browser has closed the connection by its turn never reach the documentation server: each answers `200` with `{"state": "superseded", "passages": []}`. Nothing failed, so it is not `no_answer`. The panel never shows it: its own older requests are already dropped, and for the words on screen it asks again after the pause ([frontend.md](frontend.md) §14 item 3).
   - A search on its way runs to its end. The server forgets a panel's id once it has no search waiting, so the bookkeeping holds no more ids than searches waiting.
   - **At most 8 wait** (`MAX_WAITING`). Each waits up to 5 s for every search ahead of it, so the last waits 40 s at most. One more search, from a panel with none waiting, is never sent: it answers `no_answer` at once, and the server logs a line. A newer search from a panel already waiting replaces its own and is never refused. One person's open tabs stay far below the cap; it stops one client with many ids from holding the server's memory or the slot.
   - The order is kept in the server process (`DocsSearches` in `search/docs.py`), which covers every search because `serve` runs one uvicorn process with one worker (§1). The startup check (§1.4 item 6) and `POST /api/search/ask` are not held by it.

### 4.16 `POST /api/search/ask`

Asks the documentation server's chat a question and streams the answer back as server-sent events (§1.4).

```json
{"question": "how is sharpness computed"}
```

The answer is `text/event-stream`:

```
event: status
data: {"step": "thinking"}

event: status
data: {"step": "searching", "words": "sharpness score"}

event: status
data: {"step": "reading", "source": "image-roll", "path": "docs/analysis.md"}

event: answer
data: {"answer": "Sharpness is measured on each shot's cached preview…", "sources": [{"source": "image-roll", "path": "docs/analysis.md", "link": "https://documentation.itsa-pizza.com/doc/image-roll%3Adocs%2Fanalysis.md"}]}
```

1. `question` is 1 to 1000 characters once trimmed. Anything else is `422 invalid_request`. Without the documentation server's settings it is `409 docs_server_not_set`, before any stream.
2. **The public scope.** The server sends `POST /api/chat/stream` with no `Authorization` header (§1.4 item 3), so the documentation server answers on its public scope: the chat reads only the sources marked `public: true` there, on its public chat model with at most 3 tool rounds, and stores nothing. image-roll is one of those sources once the home server marks it ([runbook.md](runbook.md) §4 item 11). The body is `{"message": <question>, "page_context": {"source": "image-roll"}}`. The chat API takes no source filter: `page_context` tells the chat the person is browsing image-roll's docs, and the chat may still read other public sources.
3. **`status`** events come while the chat works: `thinking`, `searching` (it searches the docs) and `reading` with the `source` and `path` of an image-roll doc it opens. A doc of another source sends no event. The same event twice in a row is sent once.
   - **`words`** on `searching` are the words the chat chose to search for: its search tool's `query`, passed on only when it is a string, stripped of spaces at both ends, cut to 120 characters and stripped again, so it never ends in a space. With none, or an empty one, `searching` comes without `words`. They are the chat's own text, so the panel sets them as text, never as markup.
   - The panel draws each `status` as a step: before the first, "Asking the documentation server…"; a search, "Searching the docs for “<words>”…"; a read, "Reading <path>…" (once per doc); and `thinking` after a step, "Writing the answer…" ([frontend.md](frontend.md) §14 item 5).
4. **`answer`** comes once, whole: the chat sends its reply in one event, so nothing arrives word by word. `answer` is the reply as the documentation server wrote it, in markdown, and may draw on another public source. `sources` are the image-roll docs the chat opened, in order, each once, with links made as in §4.15. A chat that only searched, or read only other sources, gives no sources.
5. **`error`** with `{"state": "no_answer"}` ends the stream when no answer arrives: every case of §1.4 item 5, an `error` event from the chat, nothing from the documentation server for 45 seconds (it sends a keep-alive every 15 while it works), no answer within 180 seconds, an event over 256 KiB, an empty reply (the public chat sends one when it runs out of tool rounds before it has written anything), a stream that ends without an answer, or any other failure while it streams. The cause goes to the server's log.
6. **The public chat's refusals** are `no_answer` too, since the panel has no words of its own for them. A `429` means the allowance is used up. image-roll sends neither `X-Docs-Client-IP` nor the documentation web app's proxy secret, so the documentation server counts every question from image-roll against one visitor, the guest's address: 10 an hour by default, within the daily total all public visitors share. The log says the allowance is used up and gives the `Retry-After` seconds. A `400` or a `503` (the chat is not set up) is logged with the documentation server's message.
7. Each event's `data` is JSON with every character outside ASCII escaped (`\u2019`), so a lone surrogate in the chat's words or reply cannot stop the stream from being written. The escaping adds no bytes to the answer: the documentation server sends its reply escaped the same way, so the `answer` event is the size of the `reply` event it came from (measured 2026-12-16 with replies of ASCII, CJK and emoji at the 256 KiB cap). Its chat writes at most 2048 tokens, a few tens of KiB, far below the browser's 512 KiB limit on the stream. The stream ends after `answer` or `error`. Each keep-alive of the documentation server is passed on as the comment `: keep-alive`, so a proxy keeps the connection open. The answer carries `Cache-Control: no-store` and `X-Accel-Buffering: no`.
8. **When the browser closes the connection,** the server stops reading the documentation server's stream and closes it.
9. Every question costs the documentation server tokens and one of the allowance's questions, so only this endpoint asks, and the panel calls it only on ⏎.

### 4.17 `GET /api/shots/{id}/overlay`

What the shot view's composition overlay draws ([frontend.md](frontend.md) §5): the objects the detector found with their roles, the subject's outline, the lines between the depth bands and the area each band covers. The server reads the shot's overlay file from the preview cache ([analysis.md](analysis.md) §2.6) and traces it, so the app draws paths and does no image work.

```json
{
  "overlay": {
    "aspect": 1.5,
    "objects": [
      {"left": 0.229, "top": 0.547, "right": 0.29, "bottom": 0.878, "name": "person", "role": "subject"},
      {"left": 0.344, "top": 0.672, "right": 0.656, "bottom": 0.875, "name": "diningtable", "role": "supporting"}
    ],
    "subject": {
      "outlines": [[[0.258, 0.54], [0.231, 0.62], [0.258, 0.54]]],
      "box": [0.2344, 0.5349, 0.2969, 0.8837],
      "edges": [{"side": "right", "from": 0.125, "to": 0.875}]
    },
    "depth": {
      "lines": [[[0.0, 0.725], [1.0, 0.725]], [[0.0, 0.35], [1.0, 0.35]]],
      "bands": [
        {"band": "foreground", "share": 0.275, "top": 0.725, "subject": false},
        {"band": "middle", "share": 0.375, "top": 0.35, "subject": true},
        {"band": "background", "share": 0.35, "top": 0.0, "subject": false}
      ],
      "regions": [
        {"band": "foreground", "outlines": [[[0.0, 0.725], [1.0, 0.725], [1.0, 1.0], [0.0, 1.0], [0.0, 0.725]]]},
        {"band": "middle", "outlines": [[[0.0, 0.725], [1.0, 0.725], [1.0, 0.0], [0.0, 0.0], [0.0, 0.725]],
                                        [[0.0, 0.35], [1.0, 0.35], [1.0, 0.0], [0.0, 0.0], [0.0, 0.35]]]},
        {"band": "background", "outlines": [[[0.0, 0.35], [1.0, 0.35], [1.0, 0.0], [0.0, 0.0], [0.0, 0.35]]]}
      ]
    }
  }
}
```

1. **Positions.** Every position is a fraction of the photo's width (`x`, `left`, `right`) or height (`y`, `top`, `bottom`), 0 to 1 from the top left, to four places. `aspect` is the width over the height of the maps the outlines came from, the preview's shape, or `null` when the file holds no map.
2. **Objects.** The boxes whose role is `subject`, `supporting` or `competing`, in the detector's order. A `minor` box, and every box of a shot with no subject, is left out: the overlay does not draw them ([brand-design.md](brand-design.md) §10, call 92). `name` is the COCO class as the model names it (`person`, `diningtable`): the app turns it into words.
3. **Subject.** `outlines` are closed lines round the mask's cells at half strength (`composition.CELL_THRESHOLD`), one per boundary, the edge of a hole included, the first point repeated last; a part that meets the photo's edge is closed along it. `box` is `[left, top, right, bottom]` round those cells. `edges` lists each stretch of a side that the subject's cells touch, `side` being `top`, `right`, `bottom` or `left` and `from` and `to` fractions along it. A mask with no subject cell has no outline, `box` `null` and no edge.
4. **Depth.** `lines` are where the foreground meets the rest and where the background meets the rest, each traced on the band map softened by one cell, so they follow the ground and not the cells' steps; a line runs from edge to edge or closes on itself. With no middle band the two are one line. `bands` lists the bands present, near to far: `share` of the photo, `top` (the first row the band holds most of, or the band's first cell when it never holds most of a row) and `subject`, true for the band that holds the subject (`depth.subject_band`).
   - **`regions`** has one entry per band in `bands`, in the same order: `band` and `outlines`, a list of closed paths (the first point repeated last), each point `[x, y]` as above. Filled with SVG's `fill-rule="evenodd"`, a band's outlines cover exactly that band's area, holes included: each path is made of the points of the lines in `lines` and the photo's edge and corners, nothing else, so a fill never strays from its line. The foreground is the photo less the area past the first line, the background the area past the second, and the middle the area between, given as both areas' outlines, which `evenodd` turns into the band. Together the regions tile the photo, with no overlap and no gap: where the foreground meets the background with no middle between, the two lines are simplified apart and can leave a sliver up to 0.002 wide.
   - One band alone is the whole photo, `[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]`, and `lines` is empty. With the middle band empty there are two regions, which share the one line. A band of a few cells that the softening smooths away is listed with no outline.
5. **Lines are simplified** to within 0.002 of the traced line, under a pixel of a phone's photo. Every line is sent three times, once in `lines` and once in each region beside it, so the regions make the depth part about three times what its lines alone take. The demo roll's overlays are 1.1 to 3.6 KB with the regions, against 0.6 to 1.9 KB without them (measured 2026-12-19). A band map with ragged edges takes more: synthetic maps of 64 by 43 cells cut from noise smoothed into a ground plane came to 13 KB for the depth part with regions, 4.5 KB without, at the median. No overlay the real models wrote has been measured (§9 item 3).
6. **No overlay.** A shot that exists and has nothing to draw answers `200` with `{"overlay": null}`: a video, a shot with no preview, one analysed before the overlay was kept, one whose file was deleted or cannot be read, and one whose file leads outside the cache. That is a normal state of a shot, not an error, so the app shows no overlay and no message. A part the file lacks is `null` in its place. An unknown shot is the usual `404` `unknown_shot`.
7. **Where it reads.** As §4.5: only inside `10_cull/previews/`, at a path from the shot's catalogue rows, resolved, with a file outside the cache refused. The file is loaded with no pickled object allowed.

### 4.18 `GET` and `PUT /api/preferences`

The reviewer's preferences, which the Settings page reads and sets ([ADR-0030](adr/0030-reviewer-preferences-live-in-the-catalogue.md)). They belong to the reviewer's account, not to a browser: the catalogue holds them ([catalogue.md](catalogue.md) §14), so every browser and device reads the same values.

`GET` answers every preference the server knows, each with its value, or its default when none was set:

```json
{"depth_colours": "hues"}
```

| Preference | Values | Default | What it sets |
| --- | --- | --- | --- |
| `depth_colours` | `hues`, `ramp` | `hues` | how the composition overlay shades the depth bands (§4.17 `regions`): three hues, or one ramp from pale to deep |

`PUT` takes a JSON object of one or more preferences, each with one of its values, and answers `200` with every preference, as `GET` does:

```json
{"depth_colours": "ramp"}
```

1. **All or none.** Every name and value is checked before anything is written. An empty object, a name that is not a preference, and a value the preference does not take (`"RAMP"`, `null`, a number) each answer `422 preference_invalid` and change nothing. The message names the preference and the values it takes, and the hint gives an example body. A body that is not a JSON object is `422 invalid_request`.
2. **No change.** The value stored, or the default when none is stored, writes nothing and answers `200`. A stored value this release does not take reads as the default, and setting the default replaces it ([catalogue.md](catalogue.md) §14.2 item 3).
3. **The log.** Each value that changes writes a `preference_changed` event with the actor `web`, the value before and after, and the preference's name.
4. **New preferences.** A preference a later release adds appears in `GET` with its default. A client sends only the preferences it knows.
5. Both need a session (§1.2). `PUT` needs `Content-Type: application/json` and comes from the app's own pages only (§1.1), and its body is capped as every body is (§1.3).
6. Both read the catalogue and never create one: with none they answer `503 dataset_not_ready`. A change is checked before the catalogue is opened, so a refused one answers its `422` even then. Another process holding the catalogue's lock gives `503 catalogue_busy`.

### 4.19 `GET /api/presets`, its pictures and `PUT /api/presets/{id}/look`

What the last `image-roll presets check` found ([presets.md](presets.md) §7), for the Presets page, and the look each preset was given: its sliders ([ADR-0039](adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md)), its curve ([ADR-0041](adr/0041-a-preset-has-a-tone-curve-after-its-sliders.md)) and its black and white points ([ADR-0042](adr/0042-a-preset-has-a-black-and-a-white-point.md)). Nothing in the API starts a check.

```json
{
  "folder": "lightroom-exports",
  "running": null,
  "finished_at": "2026-12-23T13:00:00+00:00",
  "stopped": null,
  "limits": {"typical": 3.0, "worst": 8.0, "badly": {"typical": 6.0, "worst": 16.0}, "one_in": 5},
  "presets": [
    {
      "id": "5f0c…", "name": "Faded green", "state": "fails", "verdict": "fails",
      "count": 6, "not_passing": 1, "may_fail": 1, "unjudged": 0,
      "remarks": [], "reason": null, "hint": null,
      "look": {
        "shadows": 20, "midtone_contrast": 35, "highlights": -25,
        "darkest": 10, "lightest": null, "points": [[72, 74], [180, 190]],
        "black_point": 40, "white_point": 0
      },
      "photos": [
        {
          "name": "DSCF4103", "state": "fails", "badly": true, "reason": null, "hint": null,
          "result": {
            "key": "9b1d…", "width": 900, "height": 600,
            "typical": 7.8, "worst": 9.4, "judged": 0.945,
            "within": 0.1002, "seen": 0.4851, "over": 0.4147,
            "kinds": [{"name": "yellows", "typical": 8.2, "direction": "redder and paler"}],
            "spot": {"across": 0.448, "down": 0.562, "side": 0.064, "mean": 11.4}
          }
        }
      ]
    }
  ]
}
```

| Field | Holds |
| --- | --- |
| `running` | `rendering`, `fitting` or `judging` while a check runs, else `null` |
| `finished_at` | when the check was done, or `null`: it runs, it stopped, or there was none |
| `stopped` | why the check ended before it was done, as `message` and `hint`, else `null` |
| `limits` | what a photo may have at most to pass, over what it fails `badly`, and that one photo in `one_in` may fail |
| `presets` | in the order of their names, with no preset first. Empty before the first check |
| `id` | stands for the preset in an address: 16 hexadecimal digits, from the folder's name. It stays through every check |
| `name` | the folder's name. `null` for the photos with no preset |
| `look` | of a preset: its saved sliders, curve and points. With nothing saved the sliders, `black_point` and `white_point` are 0, `darkest` and `lightest` are `null` and `points` is empty. `null` for the photos with no preset. No score or verdict reads it |
| `state` | `passes`, `fails`, `waiting`, `photo_missing`, `chart_missing` or `not_judged` ([presets.md](presets.md) §7.3). `photo_missing` is a photo's alone: a preset without any export is `not_judged`. A preset may be `passes` or `fails` while photos of it still wait |
| `photos` | in the order of their file names, which need not be the order they were taken in. An export without a RAW copy comes after the others |
| `verdict` | of a preset: `passes`, `fails`, or `null` while there is none |
| `count` | how many photos the preset is judged on: every RAW copy, and every photo in its folder without one, in any picture format. A chart is no photo |
| `not_passing`, `may_fail` | how many of them do not pass so far, those that cannot be compared or have no export among them, and how many may |
| `badly` | of a photo: whether it is over one of the limits under `badly`. One such photo fails the preset |
| `remarks` | of a preset: what is worth knowing about its chart, in whole sentences. Often empty |
| `unjudged` | how many of its photos have no figures, for whatever reason, also when the preset has its verdict already |
| `reason`, `hint` | of a photo: why it was not judged and what to do. Of a preset: why none of its photos could be judged, with `chart_missing` too. It is there whenever `verdict` is `null` and no photo waits. Else `null` |
| `result` | the figures of a photo that was judged, else `null` |
| `typical`, `worst` | the two scores, on the one decimal they are judged on |
| `judged` | the share of the photo that was compared. About 0.95 is normal |
| `within`, `seen`, `over` | the shares of what was judged with a score within `limits.typical`, up to `limits.worst`, and over that |
| `kinds` | the kinds of colour in the photo, the furthest off first. `direction` is `null` when image-roll is off in no one direction |
| `spot` | the place furthest off: its middle and its side, in shares of the photo |
| `change` | the photo's own change before the LUT: `stops` of exposure, and `contrast` as a factor. 0 and 1 are no change ([matching.md](matching.md) §4.3). The app does not show it |

A picture is asked for by a result's `key` and a `kind`:

| `kind` | Is |
| --- | --- |
| `ours`, `lightroom` | a JPEG of each version, both of one size and laid on one another |
| `small` | a JPEG of the whole of `ours`, as large as fits 252 by 168 pixels: the page shows it at 84 by 56, and a phone has 3 pixels to a point |
| `ours-reduced`, `lightroom-reduced` | a JPEG of the whole of `ours` or `lightroom`, 960 pixels on the long side at most, for the view of all photos. The server makes it from the stored picture when it is asked for, and stores nothing. About 0.15 MB in place of 1.5 MB, in about 30 ms on a laptop. Two are made at once and other requests wait, which keeps 30 of them to about 20 MB of memory |
| `seen`, `over` | a PNG that is opaque where the score is over `limits.typical` and at most `limits.worst`, and where it is over that |

1. **Names are data.** The name of a preset or a photo is what somebody called a folder or a file. It stands in the JSON and never in an address, and a character that no text can hold is replaced.
2. **No path comes from the request.** `key` is 64 hexadecimal digits and `kind` one of the seven. Anything else is `422 invalid_request`. The file must lie in the folder of the results with links followed.
3. A key names one picture for good, so the answer has an `ETag` and the cache rule of a preview (§4.5), and `If-None-Match` gives `304`.
4. A picture that is gone is `404 no_picture`: a newer check took its place. Read `GET /api/presets` again.
5. A record that cannot be read is `503 preset_check_unreadable`. Running the check again writes a new one.
6. **The catalogue.** The pictures never open it. `GET /api/presets` reads the looks in it. On a dataset without a catalogue it answers with looks that change nothing and creates none. When the catalogue is busy the answer is `503 catalogue_busy`, because a look that changes nothing would be a wrong answer.

`PUT /api/presets/{id}/look` takes all eight parts, and answers `200` with them as they are saved:

```json
{
  "shadows": 20, "midtone_contrast": 35, "highlights": -25,
  "darkest": 10, "lightest": null, "points": [[72, 74], [180, 190]],
  "black_point": 40, "white_point": 0
}
```

| Part | Takes |
| --- | --- |
| `shadows`, `midtone_contrast`, `highlights` | a whole number from -100 to 100 |
| `darkest`, `lightest` | the tone that black and white become, a whole number from 0 to 255, or `null` to leave it |
| `points` | a list of up to 5 pairs, a tone in from 2 to 253 and a tone out from 0 to 255, both whole numbers |
| `black_point`, `white_point` | how far each photo's own darkest tones go to black and its lightest to white, a whole number from 0, which is off, to 100 |

1. **All eight or none.** A part too few, another name, `2.5`, `"20"` or `true` is `422 preset_look_invalid`, and nothing changes.
   1. **Order.** Each point has a higher tone in than the one before it, and a tone out that is no lower. `darkest` is not over the first point's tone out, `lightest` not under the last one's, and `darkest` not over `lightest`. Else the same `422`.
   2. A look that changes nothing takes the adjustment away.
2. **Which preset.** `id` is one of `GET /api/presets`. An id that is not in the last check is `404 unknown_preset`. The photos with no preset take no look: `422 preset_takes_no_look`.
3. **What stays.** The last check, its scores and its verdicts. Saving makes no result old. The look outlives a new check, and a check without the preset ([catalogue.md](catalogue.md) §15).
4. **The log.** A change writes a `preset_sliders_changed` event with the actor `web`, one for all eight parts together. The look it has already is no change.
5. Without a catalogue the answer is `503 dataset_not_ready`, and none is made.

### 4.20 `PUT /api/shots/{id}/edit`, and the edit in a shot

A shot has at most one edit ([catalogue.md](catalogue.md) §16, [ADR-0046](adr/0046-an-edit-is-one-document-in-the-catalogue.md)). `GET /api/shots/{id}` has it as `edit`:

```json
{
  "version": "5d1f0c9a7be24386",
  "document": {
    "preset": "Faded green",
    "exposure": 3, "contrast": 0, "shadows": 20, "highlights": 0,
    "darkest": null, "lightest": null, "points": [[72, 74], [180, 190]],
    "black_point": 45, "white_point": null,
    "turn": 0, "straighten": -12, "vertical": 0, "horizontal": 0,
    "crop": {"left": 0.1, "top": 0.05, "width": 0.8, "height": 0.8},
    "ratio": "original", "ratio_turned": false, "beyond_camera": false
  },
  "reads": 7,
  "frame": {"width": 7728, "height": 5152},
  "presets": ["Faded green", "Warm evening"],
  "presets_off": null,
  "preset_missing": false
}
```

`edit` is `null` for a shot that can't be edited: a video, or one with no RAW, JPG or HEIC.

| Field | Holds |
| --- | --- |
| `version` | stands for the stored edit. `null` when there is none |
| `document` | every field, with what it takes in [catalogue.md](catalogue.md) §16.2. With no edit stored, a document that changes nothing |
| `reads` | the `id` of the file in `files` that the edit reads: the RAW with a preset or a change of a tone, otherwise the JPG or HEIC. A shot with one of the two uses what it has |
| `frame` | for a shot with a RAW and a JPG or HEIC: the size of the RAW's picture as it is seen, which the shape is measured in. Only its proportions count ([edit.md](edit.md) §1.2). It is the size before the edit's own `turn`, so it does not change with the document. `null` for a shot with one file, and where nobody knows the size: the picture on show is the frame then |
| `presets` | the presets that can be chosen for this photo, by name |
| `presets_off` | why there are none: `no_raw`, `no_preset_fits` when no preset was fitted to the photo's camera, or `damaged` when the LUTs of its presets are damaged, or one is that can be any preset's (item 5). Known before the RAW is ready. Else `null` |
| `preset_missing` | true when the edit has a preset that is not in `presets` any more |

While the disk does not give the LUTs, `presets` is empty, `presets_off` is `null` and `preset_missing` is false: nobody knows. The rest of the edit still opens and saves. A save that needs to know whether the photo can have its preset is `503 luts_not_read`, and nothing is changed.

`PUT /api/shots/{id}/edit` takes the version that the change was made on, and the whole document. `"document": null` removes the edit, and so does a document that changes nothing.

```json
{"version": "5d1f0c9a7be24386", "document": null}
```

```json
{"roll": "2026-12-11_demo_01", "shot_id": 4, "action": "3f9c1a2b4d5e", "edit": {"…": "as above"},
 "edited_pictures": {"…": "§4.5.1"}, "undoable": 2, "redoable": 0}
```

1. **All or none.** A field too few (only `turn` may be missing, and is 0 then: a page from before that field can still save), another name, `2.5`, `"20"` or `true` for a number, or a value out of its range is `422 edit_invalid`. The message names the field.
2. **Two tabs.** When the stored edit has another version than the one sent, the answer is `409 edit_conflict`. `version` is `null` for a photo that had no edit. Saving what is stored already answers `200` whatever the version, so a request can be sent again after a lost answer.
3. **When.** Only while the roll is under review, else `409 roll_not_reviewable`. A video is `422 no_edit_possible`. Saving does not keep the shot.
4. **Presets.** A preset is one of `presets`, else `422 edit_invalid`. The preset that the edit has already is taken too when it is gone, so the rest of the edit can still change. The roll's state and the version are checked first. Nothing changes the preset of an edit by itself.
5. **Which presets fit.** Those with a LUT from the last preset check that was fitted to this make and model and by the present recipe ([presets.md](presets.md) §7.5). The verdict does not count. A LUT with a record of another version gives no preset. A damaged one, or one without its record, gives none either, and `looks_problem` (§4.21) and the picture's `problem` (§4.5.1) say so. After a change of the recipe there are none until the check has run again. While a check runs, a preset can have an old and a new LUT, and the new one counts, also when it is damaged.
6. **Undo.** `action` identifies the save for the roll's undo (§4.7), and is `null` when nothing changed.
7. A stored edit that cannot be read is `500 operation_failed`, on the shot and on a save. Nothing overwrites it. The contact sheet still opens and marks the shot.
8. **A stored edit that changes nothing is no edit.** A crop of the whole photo on a shot with one file is one ([edit.md](edit.md) §1.1 item 4). `edit` still has its `version` and its `document`, but `edited` is false and `edited_pictures` is `null`, on the contact sheet, on the shot and after an undo.

### 4.21 `GET` and `POST /api/shots/{id}/raw`, its picture and its LUTs

The Edit view works on the shot's RAW file. The server prepares it on request, which takes about a minute ([render.md](render.md) §10). It prepares the RAW files of kept shots without a request (§10.6 there), so `GET` can say `ready` of a file that nobody asked for.

`POST` takes `{}`, asks for the file and answers as `GET` does. Asking twice does nothing twice: a file that waits moves to the front, and one that is ready stays as it is. `POST` on a failed one tries again.

```json
{
  "state": "waiting_for_analysis",
  "file": "DSCF0074.RAF",
  "analysis": {"roll": "2026-12-26_x_01", "done": 120, "total": 900, "eta_seconds": 840},
  "reason": null,
  "picture": null,
  "drawing": null
}
```

| Field | Holds |
| --- | --- |
| `state` | `not_asked`, `waiting`, `waiting_for_analysis`, `preparing`, `ready` or `failed` ([render.md](render.md) §10.4) |
| `file` | the name of the RAW file |
| `analysis` | in `waiting_for_analysis`: the roll it analyses, how many of how many files are done, and the seconds left, or `null` while they are unknown. Else `null` |
| `reason` | in `failed`: `code`, `message` and `hint`, for a person to read. The codes are in [render.md](render.md) §10.5. Else `null` |
| `picture` | in `ready`: `url`, `width` and `height`. Else `null` |
| `drawing` | in `ready`: what the page needs to draw any edit by itself. Else `null` |

```json
"drawing": {
  "tones": {"light": -1.73, "spread": 2.1},
  "looks": [
    {"preset": null, "lut": "/api/shots/4/raw/luts/3b7e…", "stops": 0.12, "contrast": 1.05, "look": {"shadows": 0, "…": "all eight parts"}},
    {"preset": "Warm evening", "lut": "/api/shots/4/raw/luts/90c1…", "stops": -0.2, "contrast": 0.97, "look": {"…": "as above"}}
  ],
  "looks_problem": null,
  "place": {"left": 0.0004, "top": -0.0011, "width": 0.9991, "height": 1.0008},
  "place_reason": null
}
```

| Field | Holds |
| --- | --- |
| `tones` | the two figures of the full render that a preset's rule goes by ([matching.md](matching.md) §4.3) |
| `looks` | first the start without a preset, with `"preset": null`, then one entry for each of the edit's `presets` (§4.20). Both lists come from one choice |
| `lut` | where the LUT is. `null` only without a preset, when no LUT of `no-preset` fits the camera: the photo then starts from the plain render, with 0 stops and a contrast of 1 |
| `stops`, `contrast` | the photo's own change before this LUT. A person's own come on top, in the same step |
| `look` | the preset's look, as in §4.19 |
| `looks_problem` | `null`, or sentences for a person: which LUTs of this camera are damaged, that one whose record is gone can be any preset's, and that the photo is drawn without the one for no preset when it is that one |
| `place` | where the RAW lies in the shot's frame, in shares of it ([edit.md](edit.md) §1.2 and §1.7). It can reach past the frame. A shot with a RAW alone has the whole frame, from 0 to 1. `null` when nobody can tell |
| `place_reason` | `null` with a `place`. Else `code`, and `message`: a sentence for a person |

| `code` in `place_reason` | Means |
| --- | --- |
| `no_match` | the two pictures could not be laid on one another: two photos, too little detail, or another lens correction |
| `no_preview` | the JPG or HEIC has no preview. When it gets one, by an analysis, the RAW's state goes back to `not_asked`, and the next request measures the place, without a new render when the first one is still there |
| `preview_damaged` | the content of that preview makes no picture |

With `no_match` and `preview_damaged` too, a preview that is written again, seen by its size and its time, sets the state back to `not_asked`, and the next request measures again. A disk that fails under the preview for a moment is no damage: the request fails with the reason `disk`, and *Try again* measures.

Without a place the RAW is `ready` all the same: presets and tones work, and only the shape can't be laid on it. `message` is, for example, "The JPG and the RAW file of DSCF4116 couldn't be lined up."

How a page draws with them, step by step, is in [presets.md](presets.md) §7.6 items 7 to 10.

1. **Only a shot with a RAW file, of a roll under review.** Else every request here answers `409 no_raw_file` or `409 roll_not_reviewable`.
2. **Nothing tells the page of a change.** Ask again every second or two while the state is `waiting`, `waiting_for_analysis` or `preparing`.
3. **A state is read from the disk each time.** Restarting the web app or the server loses no request.
4. **The picture** is `application/octet-stream`: a header of 16 bytes, then plain 16-bit numbers ([render.md](render.md) §10.3). Its cache rules are those of §4.5 items 1 and 4: an `ETag`, `private, no-cache`, `304` while it is unchanged, and only from inside the cache. Before it is ready the answer is `404 raw_not_ready`.
5. **A LUT** is `GET /api/shots/{id}/raw/luts/{key}`, as `application/octet-stream`:

   | Bytes | Hold |
   | --- | --- |
   | 0 to 3 | `irl1` |
   | 4 to 7 | the size: how many nodes a side has, a whole number of 32 bits, low byte first |
   | 8 to 15 | zero |
   | from 16 | red, green and blue of each node, half floats of 16 bits (IEEE 754), low byte first. Red goes fastest, then green, then blue. Values can lie outside 0 to 1: clamp after mixing |

   The key is the checksum of the LUT's file, so a browser keeps the answer for good (`immutable`). One of 33 nodes is 216 KB.
   While the disk does not give the LUTs, a request for a RAW that is ready, and for a LUT, is `503 luts_not_read`, never a drawing without them. Ask again.
6. **A LUT is served only while the photo can have it.** One that was replaced, or whose preset went, or whose file is damaged, is `404 no_lut`, and never another LUT. Ask for the shot's RAW again to get the presets as they are now.
7. **A poll reads no LUT.** They are listed only when the state is `ready`, and a page that has its `drawing` asks no more.
8. When the request cannot be written, for example on a full disk, `POST` answers `500 operation_failed` and nothing changed.

### 4.22 The finished photos of a roll

An edited keeper gets one more photo in Immich after its roll is closed ([promote-upload.md](promote-upload.md) §17). Services of their own make and send it. The API says how that stands, and can ask for another try.

**`finished_photos`** is part of every roll object, here as in 4.2. It is `null` under review, and for a roll without any.

```json
{"in_immich": 3, "making": 1, "waiting": 8, "failed": 1, "waits_until": null, "not_started": null,
 "failures": [{"id": 12, "shot_key": "DCIM/100DEMO/DEMO0003", "name": "DEMO0003",
   "kind": "no_room", "reason": "A disk of the server is too full. Free some room on it.",
   "next_try_at": "2026-12-26T10:15:00.123456+00:00", "can_retry": true}]}
```

1. **Each photo is counted once** in the four numbers. `waiting` holds those to be made and those that are made and to be sent, also before the roll is closed.
2. **`waits_until`** is set while the quiet hours keep a photo waiting, or keep a failed one from being tried again by itself: when they end, with the owner's offset, for example `2026-12-27T09:00:00+01:00`. A `next_try_at` before that time means not before it.
3. **`failures`** has every failed one. `kind` is one of [promote-upload.md](promote-upload.md) §17.2, and `reason` is whole sentences: what happened and what to do. `next_try_at` is when the server tries again by itself, or `null` when it does not. A time that is past means with the next run: Immich was away, say.
4. **`can_retry`** is false when another try cannot help: the preset's LUT was gone or damaged at the approval, the recipe has changed, or what the catalogue holds for the photo is damaged. The command in `reason`, or `image-roll finish <roll> --retry --with-new-recipe`, is for the first three.
5. **`not_started`** is `null`, or `message` and `hint` for a person: a photo waits to be made, and for two minutes nobody has worked off the queue it was put in. Its service is not installed, or does not start. As long as it holds, `waiting` does not go down by itself.

**`cannot_be_finished`** is in the roll of 4.3 alone, while it is under review: the keepers whose finished photo would fail, were the roll approved now. It is `[]` when there are none, and `null` past review. The approval goes through all the same, and their originals go to Immich. With the kind `disk` it does not: the disk does not give the LUTs, and `POST …/approve` answers `503 luts_not_read` with nothing approved, until it does.

```json
[{"shot_id": 3, "name": "DEMO0003", "kind": "preset_gone",
  "reason": "The preset 'Demo' can't be used for DEMO0003: there is no LUT of it for this camera. Run the preset check on the server: image-roll presets check."}]
```

**`POST /api/rolls/{name}/finished-photos/retry`** with `{}` puts the roll's failed photos back, but for those with `can_retry` false. It answers `{"roll": "…", "retried": 1, "finished_photos": {…}}`.

1. Each photo's event has the actor `web`. A second press finds nothing failed, changes nothing and answers `retried` 0.
2. The app starts no render. It wakes the render queue's service, as opening Edit does. In the quiet hours it wakes nothing: the photos wait for their end. A photo that failed on its way to Immich goes with the next run of the upload, within 15 minutes.
3. It works for a retired roll too. A name that no roll and no photo has is a 404, `unknown_roll`.

### 4.23 `GET /api/rolls/{name}/ready-to-edit`

The server prepares the RAW files of kept shots before anyone opens them ([render.md](render.md) §10.6). This says how far it is with a roll. It reads only: it starts nothing.

```json
{"ready": 12, "of": 17, "given_up": 1, "waits_until": null, "held_up_by": null}
```

| Field | Holds |
| --- | --- |
| `of` | how many shots marked keep have a RAW file |
| `ready` | how many of those Edit opens at once: `GET /api/shots/{id}/raw` says `ready` (§4.21) |
| `given_up` | how many are not ready, are not being prepared now, and are not tried again by the server itself. Opening one in Edit still asks for it. Once that made it ready, it counts in `ready` alone |
| `waits_until` | when the quiet hours end, in the form of §4.22, while they last. Also with no photo left to prepare, and then no more come at that time. Else `null` |
| `held_up_by` | why no photo is prepared until a person does something, while one is left to prepare. Else `null` |

What is left to prepare is `of` less `ready` and `given_up`.

| `held_up_by` | Means |
| --- | --- |
| `no_room` | the work stopped for lack of room, or for a missing program, and there is too little room now. It goes on by itself once there is enough |
| `program` | darktable or exiftool was missing, did not run or was another version when the server last tried to prepare a kept photo. Once that is put right, this goes with the next RAW file that gets ready, a kept photo's or one that someone opened. The server tries again by itself within 15 minutes, outside the quiet hours. Until one of the two, the answer still says `program`. When no kept photo is left to prepare in any roll, it forgets the reason in the same time |
| `not_started` | the server asked for the work, and for two minutes no command has come to do it. The service is not installed, or does not start ([runbook.md](runbook.md) §7.9) |

1. **The answer is `null`** when there is nothing to say: no kept shot has a RAW file, the roll is past review, or `IMAGE_ROLL_PREPARE_AHEAD=0` turned the work off. A name that no roll has is `404 unknown_roll`.
2. **Ordinary waiting has no value of its own.** An analysis, a card or a photo that someone opens goes first for a while, and `held_up_by` stays `null`.
3. **`waits_until` and `held_up_by` can both be set.** Then the end of the quiet hours alone changes nothing.
4. **A photo that is being prepared now is left to prepare,** also on its third and last try, or when someone opened one that was given up. It counts in `given_up` only once that try has failed or its command was killed.
5. **When to ask again.** The count goes up by itself while a photo is left to prepare, one under way included, and both `waits_until` and `held_up_by` are `null`. A photo takes about a minute. In the quiet hours, ask once and then not before `waits_until`, unless the kept shots changed: the save has just woken the disks: each answer reads two small pieces of the dataset for every photo that is ready, and that can keep its disks awake. An answer with nothing left to prepare reads the same, and for each photo that was given up it looks for its original.
6. **A disk that does not answer** gives `503 dataset_not_ready`, never a count that is too low. So does a folder that the server may not enter. One file that it may not read is a photo that is not ready. A queue that can't be read is `500 operation_failed`.

### 4.24 `POST /api/shots/{id}/edit/auto-exposure` and `GET /api/shots/{id}/auto-exposure`

The server works out an exposure that brings an obviously dark or bright photo to a good one ([edit.md](edit.md) §3). It goes by the photo without its edit, so the same photo always gets the same figure.

`POST`, with the body `{}`, sets `exposure` in the shot's edit as it is stored then, and leaves the rest. It needs no version. The answer is that of a save (§4.20) with three more fields:

```json
{"roll": "2026-12-11_demo_01", "shot_id": 4, "action": "3f9c1a2b4d5e", "edit": {"…": "§4.20"},
 "edited_pictures": {"…": "§4.5.1"}, "undoable": 2, "redoable": 0, "exposure": 13, "held_back": false, "changed": true}
```

`GET` answers `{"exposure": 13, "held_back": false}` and saves nothing. It is for a page with changes that are not saved yet.

1. **`exposure`** is in tenths of a stop, from -20 to 30. 0 leaves the photo alone: it is fine, or `held_back` is true. Then it is dark, and a lighter exposure would turn more than 8% of it white.
2. **`changed` is false** when the edit had that exposure already, or none for a photo that is left alone. Nothing is saved then, and `action` is `null`.
3. **An exposure that a person set is replaced,** also by 0. The undo (§4.7) gives it back.
4. **Refused as a save is,** `GET` too: `409 roll_not_reviewable`, `422 no_edit_possible` for a video, `404 unknown_shot`.
5. **Without a preview** that can be read the answer is `404 no_preview`, and `503 dataset_not_ready` when the disk does not give it.

### 4.25 `GET /api/rolls/{name}/edited-pictures?shots=1,2,3`

For a page that shows quick versions, or edits whose RAW file is not ready, and waits for the exact pictures. It reads only.

```json
{"edited_pictures": {"1": {"…": "§4.5.1"}, "2": null}, "ask_again_after": 15}
```

1. **`edited_pictures`** has an entry for each shot asked for, by its id as a string: what the contact sheet has for it now.
2. **`ask_again_after`** is in seconds, or `null`:

   | Value | When |
   | --- | --- |
   | 5 | the server is on one of these RAW files, or one just got ready |
   | 15 | it is on another one or about to start, or someone opened one of these in Edit |
   | 60 | it starts within 15 minutes, by its timer |
   | `null` | none of the shots waits for its RAW file, or nothing changes soon: the quiet hours, the preparing switched off or held up (§4.23), every one of them given up, or a roll past review |

3. **Do not ask again after `null`** until something changed on the page: each question about an edited shot reads the dataset, and can keep its disks awake.
4. **Ask only for the quick ones and those with the problem `raw_not_ready`,** 1 to 500 ids. Another list is `422 invalid_request`, and so is a shot of another roll. An id that no shot has is `404 unknown_shot`.
5. 200 quick versions took about 0.1 s on a busy Mac. The question makes no picture: the address does.

### 4.26 `POST /api/shots/{id}/edit/turn`

Turns the photo a quarter clockwise, with its crop and all else of its shape ([edit.md](edit.md) §1.9). The body is `{}`, and the answer is that of a save (§4.20).

1. **It works on the edit that is stored when it runs,** so it needs no version. Two quick requests give two quarters.
2. **Four give the same document again.** A photo with no other edit has none after the fourth.
3. **It is an edit like any other:** an undo (§4.7) takes one quarter back, and the shot is not kept by it.
4. **Refused as a save is:** `409 roll_not_reviewable`, `422 no_edit_possible` for a video, `404 unknown_shot`.

### 4.27 `POST /api/rolls/{name}/viewed`

Marks shots as viewed, for a reviewer who moved on from them without a decision, or takes the mark away.

```json
{"shot_ids": [1, 2], "viewed": true}
```

```json
{"counts": {"shots": 43, "kept": 1, "not_kept": 42, "not_viewed": 31, "deleted": 0, "videos": 2}, "kept": [2]}
```

`kept` names those of the request's shots that are marked keep. A page that shows one of them as not kept is out of date, because another window kept it, and should read the roll again.

| Field | Type | |
| --- | --- | --- |
| `shot_ids` | 1 to 500 whole numbers | required. Shots of the roll in the path. An id given twice counts once |
| `viewed` | true or false | required |

1. **Sending what is so already changes nothing** and answers `200`. So does `false` for a shot marked keep, which is always viewed. The other shots of that request still change.
2. **It is no action.** `undoable` and `redoable` stay as they are, and an undo passes over it (§4.7 says what it restores).
3. The ids that changed are in one `shots_viewed` event with the actor `web` ([catalogue.md](catalogue.md) §5). A request that changes nothing writes none.
4. **Send the marks that wait before a decision, an undo or a redo.** An action records what each shot had when it reached the server, so a mark that comes later is not in what its undo gives back.
5. Refused with nothing changed: `409 roll_not_reviewable`, `404 unknown_roll`, `404 unknown_shot`, and `422 invalid_request` for a shot of another roll, no id or more than 500, another type or another key.

## 5. How undo and redo work

`Catalogue` has no undo or redo of its own. The API keeps the record in the event log through the store's public methods.

1. A decision request is one call to `Catalogue.set_decisions` ([catalogue.md](catalogue.md) §4). Each real change writes the store's own `decision_changed` event.
2. The same call records one `decision_action` event for the roll with the actor `web`. Its detail holds an action id, the decision, and each change as `shot_id`, `old`, `new`, `old_rating`, `new_rating`, `old_viewed` and `new_viewed`. These are the stored values, so `old` is `reject` where the shot held an earlier release's reject. A change of stars writes the store's `rating_changed` event too.
3. An undo reads the roll's events, takes the newest `decision_action` whose id no `decision_undone` event names, and makes a second call to `set_decisions`: it sets each shot back to its `old` value (`undecided` where an earlier release recorded `reject`) and its `old_rating` (none where the entry has no rating, which an action before stars never has) and its `old_viewed` (left alone where the entry has none), and records a `decision_undone` event whose detail names the action in `undoes`.
4. The log therefore shows the action and its reversal: two `decision_changed` events per shot, one `decision_action` and one `decision_undone`.
5. An edit has the same record: one call to `Catalogue.set_edit` ([catalogue.md](catalogue.md) §16.3) writes the store's `edit_changed` event and one `edit_action` event, whose detail holds an action id, the `shot_id`, and the documents `old` and `new`. Its undo puts `old` back and records `edit_undone`. When the edit now or `old` can't be read, the undo changes no edit, records `edit_undone` with `unreadable`, and answers `409 edit_unreadable`. So one damaged edit does not end the undo of the roll. Decisions and edits are one series, newest first.
6. A redo makes the undone action again: a new `decision_action` or `edit_action` event with an id of its own, whose detail names the undone action in `redoes`. Nothing in the log is changed or removed. What a redo can reach follows from the log alone: each undone action, the last one first, until a new action that is no redo. An edit that can't be read is passed over, as for an undo, with an `edit_undone` event that has `unreadable`.
7. One lock inside the server process runs decision requests, marks as viewed, saves of an edit, undo, redo, approve and tuning writes one at a time, so two requests never undo the same action. The lock covers one process, which is how `serve` runs.
8. The changes of a request and their `decision_action` or `edit_action` event are one transaction, and so are the changes of an undo or a redo and its event. A request that fails part-way, or a server killed during it, saves nothing and logs nothing. While a roll is under review, undo reaches each decision and each change of an edit made in it.

## 6. Requests and the catalogue

1. Each request opens its own `Catalogue` inside the endpoint function and closes it before the response is built. A `Catalogue` belongs to the thread that opened it, so no dependency or middleware opens one. Endpoints are plain `def` functions, which FastAPI runs on worker threads. The two that call the documentation server, `GET /api/search/docs` and `POST /api/search/ask`, are `async`: they open no catalogue and wait on the network without holding a thread. `GET /api/shots/{id}/preview` is `async` too, because one with an edit can wait for its picture. It opens its catalogue on a worker thread.
2. No request creates the catalogue. On a dataset with none, every endpoint that reads the catalogue answers `503 dataset_not_ready` and creates no file, so nothing lands under a mount point whose share is down. `GET /api/health`, `GET /api/progress` and the two documentation server endpoints read none.
3. `GET /api/tuning` on a dataset with no tuning file writes the file of defaults, as `load_tuning` does everywhere.

## 7. The front end's place

`create_app(settings: Settings, *, static_dir: Path | None = None) -> FastAPI` in `image_roll.web.app` builds the app. Tests and `serve` share it.

1. `static_dir` is a folder of built front-end files. When it is left out the app looks in `DEFAULT_STATIC_DIR`, the folder `static/` inside the installed `image_roll.web` package (`src/image_roll/web/static/` in the repo).
2. When the folder holds `index.html`, the app serves its files at `/`. A path with no file extension that matches no file gets `index.html` with `Cache-Control: no-cache`, so client-side routes load. A missing file with an extension is a `404`. So is a path that holds a NUL character (`%00`). A link in the folder that leads outside it is not followed.
3. When the folder or its `index.html` is missing, `/` answers with one line of plain text that says the front end is not built and where the API is.
4. `/api/*` always goes to the API. An unknown API path is a JSON `404` and never `index.html`.

## 8. The container image

`Dockerfile` builds one image that holds the `image-roll` command, exiftool and immich-go.

| Part | Choice |
| --- | --- |
| Base | `python:3.13-slim-trixie`, pinned by digest |
| Python packages | the locked set, installed by `uv sync --locked --no-dev` with uv 0.13.0 in a build stage. uv is not in the final image |
| Front end | built in a `web` stage on `node:22.22.0-trixie-slim`, pinned by digest |
| exiftool | Debian's package, 13.25 when this was written. The build fails when it is older than 12.88 |
| immich-go | the v0.32.0 release archive for the image's architecture (`amd64` or `arm64`). The `Dockerfile` pins the SHA-256 from the release's own `checksums.txt`, and a download that differs fails the build |
| User | `image-roll`, uid 10001 |
| Data | `IMAGE_ROLL_PHOTOS_ROOT=/photos`, declared as a volume |
| Model files | none: the image has ONNX Runtime and no model file, so its health lists all eight in `models_not_ready`. `image-roll models fetch` inside the container puts them beside the catalogue, under `/photos` unless `IMAGE_ROLL_MODELS_DIR` says otherwise ([analysis.md](analysis.md) §11) |
| Port | 8420 |
| Health | `GET /api/health` every 30 seconds, asked by Python inside the container |
| Command | `image-roll serve --host 0.0.0.0 --port 8420` |

```bash
docker build -t image-roll .
docker run --rm -e IMAGE_ROLL_LOCAL_PORT_ONLY=1 -p 127.0.0.1:8420:8420 -v /path/to/photos:/photos image-roll
docker exec <container> image-roll demo-roll
```

1. Inside a container the server listens on every interface, and the published port decides who can reach it. With no login it refuses to start there unless `IMAGE_ROLL_LOCAL_PORT_ONLY=1` says the port is published on this machine only (§1.2, item 9). The image does not set it: the `docker run` above passes it beside `-p 127.0.0.1:8420:8420`, and so does the image workflow. A container that anything else reaches needs the login instead: pass the three settings of §1.2 with `-e` or `--env-file`, and leave `IMAGE_ROLL_LOCAL_PORT_ONLY` out. The host-name check of §1.1 applies inside the container too: opened as `http://127.0.0.1:8420` or `http://localhost:8420` the app answers, and any other name needs `-e IMAGE_ROLL_ALLOWED_HOSTS=<names>`. The image's health check asks `127.0.0.1`. A list that leaves that name out makes the container report unhealthy, so keep `127.0.0.1` in it.
2. The mounted dataset must be writable by uid 10001.
3. Every `IMAGE_ROLL_*` variable in [development.md](development.md) §3 applies. Set `IMAGE_ROLL_CATALOGUE_DB` to a path on local disk when `/photos` is a network share.
4. `.github/workflows/image.yml` builds the image on every pull request, starts it with `-e IMAGE_ROLL_LOCAL_PORT_ONLY=1` on `127.0.0.1` and asks `/api/health`. Once every job of `ci.yml` has passed on `main` it pushes `ghcr.io/johnmathews/image-roll` with the tags `latest` and the commit SHA, and beside them the files a server installs, tagged `install` ([self-upgrade.md](self-upgrade.md) §2).
5. `.dockerignore` lets only `pyproject.toml`, `uv.lock`, `README.md`, `src/` and `frontend/` reach the builder, and `deploy/` and `release.json` for the install files. It keeps `node_modules` and any local build of the app out.
6. A `web` stage builds `frontend/` with Node, and the build stops if the result has no `index.html`. The final image holds the built files and no Node.

## 9. What is unverified

1. **One client.** The review app in `frontend/` is the only client, and its end-to-end tests are the only thing that has driven the API from a browser. It found three gaps: no video poster or resolution, no analysis progress, and no route for the event log. Posters and the resolution are now in the shot payload (§4.3, [ADR-0021](adr/0021-video-frames-come-from-pyav.md)). Analysis and ingest progress are now served by `GET /api/progress` (§4.11), which the app reads for its card copy band ([frontend.md](frontend.md) §11). The band has been driven only by the records `image-roll demo-card` writes (§2.1).
2. **No real roll.** Every test runs on the demo roll: drawn pictures, stand-in RAW files and metadata from the demo's own reader. No camera file has been served.
3. **The overlay on a real roll.** Every overlay served so far was a fake in the tests or a made-up one of the demo roll (§2 item 12). No overlay the real models wrote has been traced and drawn.
4. **Real video.** Every poster served so far came from a clip PyAV wrote, in the tests and the demo. No camera or phone clip has been served ([analysis.md](analysis.md) §13).
5. **Load.** No timing exists for a roll of several hundred shots. `GET /api/rolls/{name}` reads the roll's whole event log to count the actions to undo and to redo.
6. **The image on `amd64`, beyond its health check.** The workflow builds it on every merge to `main`, starts it, waits for its health check and pushes it to GHCR. The review app in it was used on `arm64` only.
7. **The image against a real dataset.** It ran with an empty scratch volume and the demo roll only. immich-go inside the image was started for its version and uploaded nothing.
8. **Two server processes on one dataset.** The undo lock is per process. The promote lock is a file lock and holds across processes.
9. **A real browser and a real proxy against the checks of §1.1.** The tests send the headers a browser sends (`Origin`, `Sec-Fetch-Site`, `Host`) through the test client. No browser, no Traefik and no Tailscale has been run against them.
10. **The login behind a proxy.** The front end's end-to-end tests log in from a browser on `127.0.0.1` over plain HTTP, and run a hold of 4 seconds against the real server. The cookie's `Secure` flag behind a proxy that ends TLS and a hold of 30 seconds have been driven through the test client only, the hold with a clock moved by hand.
11. **The documentation server.** The search, the answer and the startup check have run only against a fake documentation server in the tests (`tests/search/fake_docs.py`). It models what the documentation server's code, read on 2026-12-14, does in `enforce` mode for a caller on the network: a known token gets the private scope, and a wrong token or none the public scope, which sees only the public sources; `/api/session` and `/health` answer for the scope; the public chat refuses a long message with `400` and a visitor past the hourly allowance with `429`. It does not model the `off` and `log` modes (which give every caller the private scope), the loopback rule, the public search gate or the daily total: a test sets those statuses by hand, as it sets Cloudflare Access's `302`. The score threshold was measured with the real search that day (§4.15 item 3). No request from the guest has reached the real one: that needs the token and the public mark on the home server ([runbook.md](runbook.md) §4).
