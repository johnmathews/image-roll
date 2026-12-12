# Architecture

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 ([test suite](../.github/workflows/ci.yml)). **Supersedes:** none. **Covers:** `src/image_roll/`.

> Purpose
>
> How image-roll's code is organised and which module owns what, for an engineer or agent about
> to change it. The product design is in the [README](../README.md). Decisions and their reasons
> are in the [ADR digest](adr/in-force.md).

## 1. The pipeline

A roll moves through folders on one dataset. Each stage reads one folder and writes the next.

```
card or folder ──ingest──▶ 00_inbox/<roll>/   read-only once complete
                           10_cull/           catalogue, previews, weights
               ──promote─▶ 20_outbox/<roll>/  + READY
               ──upload──▶ 30_done/<roll>/    after immich-go succeeds
               ──archive─▶ library/YYYY/MM/DD/ kept files, by capture date
```

`30_done/<roll>/` is a stop on the way: the archive moves each kept file on to `library/` and removes the folder once it is empty ([promote-upload.md](promote-upload.md) §13). `00_inbox/.incoming/` and `20_outbox/.staging/` hold work in progress. A folder appears in `00_inbox/` or `20_outbox/` only by an atomic rename, so a half-copied roll is never mistaken for a complete one.

## 2. Modules

| Package | Owns | Doc |
| --- | --- | --- |
| `image_roll.config` | `Settings` and every pipeline path | [development.md](development.md) |
| `image_roll.errors` | `ImageRollError`, the error a person reads | [development.md](development.md) |
| `image_roll.cli` | the `image-roll` command and command registration | [development.md](development.md) |
| `image_roll.catalogue` | models, the SQLite store, file formats, metadata, shot grouping | [catalogue.md](catalogue.md), [shots.md](shots.md) |
| `image_roll.ingest` | copy, verify, and turn a card or folder into a roll | [ingest.md](ingest.md) |
| `image_roll.analysis` | previews, burst grouping, signals, scoring | [analysis.md](analysis.md) |
| `image_roll.promote` | copy kept shots to the outbox | [promote-upload.md](promote-upload.md) |
| `image_roll.upload` | run immich-go, record the upload, and archive the kept files into `library/` | [promote-upload.md](promote-upload.md) |
| `image_roll.web` | the review API, and serving the built front end | [api.md](api.md) |
| `image_roll.demo` | a drawn demo roll with every shot shape | [api.md](api.md) |

Outside the package:

| Folder | Holds | Doc |
| --- | --- | --- |
| `frontend/` | the review app (Vue 3, Vite, Tailwind v4). Its build lands in `src/image_roll/web/static/` | [frontend.md](frontend.md) |
| `brand/design-system/` | the brand, its tokens and components | [brand.md](brand.md) |
| `deploy/` | the udev rule, the card-ingest script and the systemd units | [runbook.md](runbook.md) |

## 3. The catalogue is the record

1. Every ingested file has a row: its roll, its shot, its checksum and its stage.
2. The unit of work is a shot. A file always belongs to exactly one shot, and a decision applies to the whole shot.
3. A file's stage changes only through `Catalogue`, which accepts the moves in `LEGAL_STAGE_MOVES` and writes an event row in the same transaction ([ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md)).
4. The types in `image_roll.catalogue.models` carry no I/O. Every other module imports them.

## 4. Dependencies between modules

`errors` and `catalogue.models` depend on nothing in the package. `config` depends on `errors` only. `catalogue.store` depends on the models. `ingest`, `analysis`, `promote` and `upload` depend on the catalogue and on `config`, and they do not import each other. `web` may call any of them. `demo` calls `ingest` and `analysis`. The front end reaches the pipeline only through the API under `/api`.

## 5. How each rule is enforced

| Rule | Check |
| --- | --- |
| Originals are sacred | Rolls are read-only on disk after ingest. Tests compare the inbox tree before and after each operation. The systemd unit mounts the card read-only. |
| No silent loss | `Catalogue` refuses illegal stage moves and logs every change. Tests assert one event row per change. |
| Camera-agnostic | Tests fail if a camera make or model appears in the catalogue, ingest or analysis code. |
| Shots, not files | Fixture rolls cover every shot shape and each stage's tests run on them. |
| Decisions are written down | CI fails when an ADR is missing from the digest. |

Rules 1 and 2 were reworded on 2026-12-12 ([ADR-0010](adr/0010-keep-only-the-keepers.md)): an inbox roll is read-only until its roll is closed, and a file is deleted only when it is a verified duplicate of a `library/` copy, or it is rejected, its roll's upload is recorded and 14 days have passed. The archive is built: its tests show that a kill at each step leaves a whole copy of every kept file in `30_done/` or `library/`, and that a second run changes nothing in `library/`. Close and the deletion are not yet built, so for the inbox the checks above are the ones that run today. The change that builds each of them brings its check: close stops when a `library/` copy fails its checksum, the catalogue hands the deleter only files that meet all three conditions, and a test compares `library/` and every open inbox roll before and after a sweep.

No check has run against a real card, a real camera's files or a real Immich server. [runbook.md](runbook.md) §8 lists what the first real run has to show.
