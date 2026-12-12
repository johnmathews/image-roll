# The first build: card to Immich, end to end on synthetic rolls

**Date:** 2026-12-12 (the session began late on 2026-12-11).

The repository held only the README when this session began. It ends with the whole pipeline built and tested on generated rolls: ingest, catalogue, analysis, a review API, a review app, promote, upload, deploy units, a brand and a design system. Nothing has run against a real card, a real camera's files or a real Immich server. This entry records what was done, what was observed and what was left.

## 1. What was built

Eleven units, each by one engineer in a shared worktree, reviewed by the lead before its commit.

| Unit | What | Doc |
| --- | --- | --- |
| W1 | Scaffold: one package under `src/`, `Settings`, the CLI, `ImageRollError`, ruff, mypy, pytest, coverage, CI, the ADR digest and its check | [development.md](../docs/development.md) |
| W2 | Catalogue: SQLite with numbered migrations, STRICT tables, an append-only event log, legal stage moves | [catalogue.md](../docs/catalogue.md) |
| W3 | File formats, metadata through exiftool, grouping files into shots | [shots.md](../docs/shots.md) |
| W4 | Ingest: copy, verify three times, catalogue, rename into a read-only roll, recover after a crash | [ingest.md](../docs/ingest.md) |
| W5 | Deploy: udev rule, card script, systemd units, runbook | [runbook.md](../docs/runbook.md) |
| W6 | Promote and upload with immich-go | [promote-upload.md](../docs/promote-upload.md) |
| W7 | Analysis: previews, burst and similarity groups, sharpness and exposure signals, ranking | [analysis.md](../docs/analysis.md) |
| W8 | Review API, a drawn demo roll, the container image and its workflow | [api.md](../docs/api.md) |
| W9 | Three brand directions as a mockup, then a second round | [brand.md](../docs/brand.md) |
| W10 | The brand spec and the design system: tokens, 19 components, voice, a contrast gate | [brand-design.md](../docs/brand-design.md) |
| W11 | The review app: Vue 3, Vite, Tailwind v4 | [frontend.md](../docs/frontend.md) |

## 2. Decisions

1. **Recorded as ADRs 0001 to 0009.** The digest is [docs/adr/in-force.md](../docs/adr/in-force.md).
2. **The owner's picks.** The Safelight colours with the grease-pencil loop and cross, the plain voice (Group, shot, Edit, Retry preview), and Vue 3 with Vite and Tailwind v4.
3. **Skipped gates.** The owner asked for as much progress as possible, so the clarifying-question round and the plan approval were skipped. Questions that are the owner's were collected and not decided (section 6).
4. **exiftool in CI comes from a pinned clone** (tag 13.55, SHA checked), because Ubuntu 24.04 packages 12.76 and the code needs 12.88.
5. **Only `Catalogue` runs SQL**, so analysis results live in a section of `store.py` and no other module opens the database.

## 3. Two independent reviews, and what they changed

A reviewer with no part in the build read the whole back end, then a second one read the fixes and the front end. Both wrote probe scripts. Their findings were reproduced before each fix, and each fix has a test that failed first.

**First review, 14 findings. All fixed.**

1. Ingest trusted the catalogue without looking at the disk. A card whose roll folder was gone got "nothing new" and exit 0. Now a card file is a duplicate only while its catalogued copy is on disk, and otherwise the run stops (ADR-0008).
2. Promote decided what was kept from the outbox folder and took no lock. A decision changed during the copy, or two promotes at once, shipped the wrong shots. Now one promote runs per roll and the decisions that count are those at the moment of approval (ADR-0009).
3. A filesystem that refuses `chmod` stopped every ingest.
4. A folder moved to `30_done/` by hand was recorded as uploaded. Now only the `UPLOADED` marker of a clean run proves an upload (ADR-0009).
5. A prefix of the Immich API key could reach a failure message, because the line was cut before it was redacted.
6. The API accepted writes from other sites. It now has a host allow-list, refuses cross-site writes and takes JSON only.
7. The service user could become root through the env file. The card script now takes its user, binary and `PATH` from itself.
8. Smaller ones: the card stayed mounted through analysis, `READY` beside `FAILED` could loop the path unit, a half-copied file could be ingested after a kill, identical sidecars lost one copy, a NUL in a path was a 500, a clean upload could stay unrecorded, a full disk surfaced as a traceback.

**Second review, 9 findings. All fixed.**

1. Approve was sent even when the decision queued before it had been refused. The app now sends an approve only when every earlier write was saved and a fresh read matches what the person confirmed.
2. A re-read of the roll could wipe a decision still on its way, so the screen and the server disagreed.
3. Another site could show the app in a frame and have its visitor click Approve. Every response now forbids framing.
4. Holding Z undid every action. A held key now repeats only for movement.
5. Smaller ones: two failed decisions left the wrong one on screen, a queued undo could take back an older action, the leftover sweep could remove a roll another run had just catalogued, a name over 239 bytes stopped the card, the end-to-end helper could write into a developer's catalogue.

A documentation audit by a third agent found 20 mismatches between docs and code. Nineteen are fixed. The README's rule 2 ("Rejects are moved") is left for the owner, because what happens to rejected files is an open question.

## 4. What was observed

**Confirmed (a command ran and its exit code was read):**

1. The Python suite: 1626 passed, exit 0, coverage 99% against a floor of 90, with exiftool required.
2. ruff, ruff format, mypy strict: clean. The ADR digest check and the design-system gate: pass.
3. The front end: 140 unit tests and 96 end-to-end tests pass. The end-to-end tests run Chromium against a real `image-roll serve` with a demo roll, with axe in both themes and an overflow check at 375 px.
4. The real CLI on a synthetic card with real exiftool: `init`, `ingest` (28 files, 18 shots, the roll folder read-only), a second `ingest` (28 duplicates skipped, exit 0), `analyse --pending`, `promote` (`READY` written).
5. The container image built on arm64 and answered its health check, served the app and the API, and refused a foreign `Host`.

**Strongly supported (read, or run only against stand-ins):**

1. Upload. immich-go was never run. Its command line and log format come from the v0.32.0 docs and source, and every upload test uses a stand-in binary.
2. The card script. It passes 97 checks against stub `mount`, `umount` and `runuser` under `sh` and `dash`. Real udev, systemd and `runuser` were not run.
3. The request guard. A test client sends the headers a browser sends. No browser behind a real proxy was tried.

**Not observed at all:** a real card, real camera files (RAF+JPG, HEIC, Live Photos), an LXC or VM with the reader passed through, a real Immich server, Immich v4, the amd64 image, the push to ghcr.io, the CI workflows on GitHub, Safari, Firefox, a phone, a screen reader.

## 5. What is deliberately not done

1. **No real-hardware run.** The runbook's section 8 lists the checks. Until they pass, do not format a card on image-roll's word.
2. **No login on the web app.** It is an open question. The host allow-list and the cross-site checks reduce what the gap costs and do not replace a login.
3. **No command that removes a roll from the catalogue.** Backing a roll out by hand now makes ingest refuse that card (ADR-0008).
4. **No edit view, no weight sliders, no XMP rating sidecars, no video posters, no analysis progress.** The API has tuning routes with no client.
5. **`_rejected/` is never written.** Rejected files stay in the inbox and are marked in the catalogue (ADR-0004, proposed).
6. **No iPhone ingest route.** Ingest takes a card or a folder.
7. **Analysis thresholds are untuned.** They were set on generated pictures.

## 6. Open questions for the owner

1. Approve roll's second press: keep it, or one press?
2. Show "Edit" before editing exists?
3. Count videos inside the shot total?
4. "Soft" as the reason for a blurry shot?
5. How should a pointer open a shot? Today a double click does, and on a phone only the palette's "Open shot".
6. Keep the two batch palette commands ("Keep picks", "Reject suggested rejects")?
7. What happens to rejected files, and how long do rolls stay in the inbox?
8. Web login: none, the proxy's, or the app's own?
9. Where does it run: on TrueNAS, or a VM with a share? VM or LXC?
10. Which Immich version, and when v4?
11. The iPhone route.
12. Real sample files: an X100VI roll with RAF+JPG and a video, and iPhone HEIC with a Live Photo.
13. Does the project land by pull request? `main` has no protection rule, so this was assumed.
