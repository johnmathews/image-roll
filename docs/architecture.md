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
```

`00_inbox/.incoming/` and `20_outbox/.staging/` hold work in progress. A folder appears in `00_inbox/` or `20_outbox/` only by an atomic rename, so a half-copied roll is never mistaken for a complete one.

## 2. Modules

| Package | Owns |
| --- | --- |
| `image_roll.config` | `Settings` and every pipeline path |
| `image_roll.errors` | `ImageRollError`, the error a person reads |
| `image_roll.cli` | the `image-roll` command and command registration |
| `image_roll.catalogue` | models, the SQLite store, file formats, metadata, shot grouping |
| `image_roll.ingest` | copy, verify, and turn a card or folder into a roll |
| `image_roll.analysis` | previews, burst grouping, signals, scoring |
| `image_roll.promote` | copy kept shots to the outbox |
| `image_roll.upload` | run immich-go and move the roll to done |
| `image_roll.web` | the review API |

`deploy/` holds the udev rule and systemd units. `brand/design-system/` holds the brand and design system.

## 3. The catalogue is the record

1. Every ingested file has a row: its roll, its shot, its checksum and its stage.
2. The unit of work is a shot. A file always belongs to exactly one shot, and a decision applies to the whole shot.
3. A file's stage changes only through `Catalogue`, which accepts the moves in `LEGAL_STAGE_MOVES` and writes an event row in the same transaction ([ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md)).
4. The types in `image_roll.catalogue.models` carry no I/O. Every other module imports them.

## 4. Dependencies between modules

`config`, `errors` and `catalogue.models` depend on nothing in the package. `catalogue.store` depends on the models. `ingest`, `analysis`, `promote` and `upload` depend on the catalogue and on `config`, and they do not import each other. `web` may call any of them.

## 5. How each rule is enforced

| Rule | Check |
| --- | --- |
| Originals are sacred | Rolls are read-only on disk after ingest. Tests compare the inbox tree before and after each operation. The systemd unit mounts the card read-only. |
| No silent loss | `Catalogue` refuses illegal stage moves and logs every change. Tests assert one event row per change. |
| Camera-agnostic | A test fails if a camera name appears in grouping or format code. |
| Shots, not files | Fixture rolls cover every shot shape and each stage's tests run on them. |
| Decisions are written down | CI fails when an ADR is missing from the digest. |

A rule's check exists once the unit that builds its module has landed. Until then the row describes the plan.
