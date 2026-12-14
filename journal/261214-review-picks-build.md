# The five review picks, built

> Purpose: what the build of John's five picks of 2026-12-13 did, what it decided on the way, and what is left to him.

## 1. What shipped

One batch, seven units, each reviewed by an agent that did not build it before its merge.

| Unit | What it built |
| --- | --- |
| W1 | Lists, not prose: every message with several facts is a heading and plain bullets (`FactList.vue`, `voice.md`) |
| W2 | The keyboard review flow: P and U move on, Z returns to the undone shot, E opens the large view, Edit moves to ⇧E, the toast names the shot |
| W3 | One keyboard map (`lib/keymap.ts`), the shortcut sheet on `?`, the palette named Commands, ⇧A, ⇧J, ⇧K, ⇧T and G sequences |
| W4 | The account back end: the password moves into the catalogue once changed (ADR-0016), `reset-password` |
| W5 | Profile, Settings and the three sidebar rows |
| W6 | The search back end: shot search, and the documentation server's passages and Ask (ADR-0017) |
| W7 | `/` search: Shots then Docs, an Ask row for a question |

## 2. Found in review and fixed

1. A held ⏎ on the large view's bar decided a run of shots; a refused decision was hidden behind the view (W2).
2. ⇧A then ⏎ ⏎ approved a roll with nothing kept. The keep-nothing step now always focuses Cancel (W3).
3. A poll in flight during a password change could log the browser that made it out; typed passwords were lost to Esc (W5).
4. The documentation server's fake in the tests did not fall back to the public scope as the real one does (W6).

## 3. Decided by the lead

1. Ask runs on the documentation server's public scope (John's choice). It shares the public allowance, 10 questions an hour, and the answer arrives whole with its sources as a list: the server sends no inline citations.
2. Docs search lists passages from `docs/` and `README.md` only: the design-system READMEs use DSCF names as examples and topped the results for a file name.
3. `reset-password --forget` brings back sessions made with the settings file's password before the first change. The runbook says to replace `IMAGE_ROLL_SESSION_SECRET` to end them.
4. Typed passwords keep Profile open: Esc and the G places act once the fields are empty (call 78, confirmed by John on the local stack).
5. The side column's foot keys are buttons drawn as hints, so the sheet and theme have a pointer route on a desktop (call 80, confirmed by John on the local stack).

## 4. The home-server side

The documentation server takes image-roll's token and its firewall admits the guest; the guest gets the three docs settings in a file of their own (home-server #626, applied 2026-12-14 and checked from the guest).

## 5. On the guest

Deployed 2026-12-14 at 13:17 CET by runbook §3.1, from #50's squash commit:

1. The front end and a wheel were built on the guest first, and `httpx`, new as a runtime dependency, was installed beside the old release, so the stop covered only the backup and the install. The web app was down for 2 seconds.
2. The catalogue was backed up at schema 5 before the first start (integrity `ok`), on the guest's disk and in `10_cull/backup/`. A `sweep --dry-run` then opened it and took it to schema 6, and the integrity check still read `ok`. The dry run would delete nothing.
3. `/api/health` answered 200, the served page loads the new bundle, and `/api/account` answers 401 to a request with no login.
4. The app's own docs search and Ask code, run on the guest with the service's settings, returned six passages for "approve a roll", and Ask answered with `docs/api.md` as its source.
