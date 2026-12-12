# Decisions in force

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 ([the digest check](../../scripts/check_adr_digest.py)). **Supersedes:** none. **Covers:** `docs/adr/`.

> Purpose
>
> What is decided now, by topic, for anyone about to change image-roll. Each bullet names the
> ADRs that hold it. The ADR wins on why, and the code and specs win on what the system does.
> The README's decision table records the product decisions made before the build.

## 1. Code layout

- One installable package, `image_roll`, under `src/`. The pipeline's parts are its subpackages. (0001)

- **In force:** 0001

## 2. Catalogue

- The catalogue is one SQLite database with numbered SQL migrations, opened with the rollback journal. Its path can be moved to local disk. Only `Catalogue` runs SQL. (0002)
- A file's stage, a shot's decision and a roll's state change only through `Catalogue`, which refuses illegal moves and logs every change in the same transaction. (0003)
- File metadata comes from exiftool 12.88 or later, behind a `MetadataReader` protocol. (0005)

- A card file is a duplicate only while its catalogued copy is on disk with its recorded size. Otherwise ingest stops before it copies anything. Sidecars may share content. (0008)

- **In force:** 0002, 0003, 0005, 0008

## 3. Files on disk

- A completed roll in the inbox is never modified. Promote copies. Rejected files stay in the inbox and are marked in the catalogue. Nothing writes to `_rejected/` yet. (0004)

- **Proposed, in force:** 0004

## 4. Upload

- A roll is uploaded only when immich-go exits 0 with a clean log. `READY` is renamed before immich-go starts, and a failure leaves a `FAILED` marker and waits for a person. (0006)

- A later run records a roll as uploaded only when its folder carries the `UPLOADED` marker a clean run wrote. `READY` beside `FAILED` asks for a retry. One promote of a roll runs at a time, and it ships exactly the shots that were not rejected when the roll became `approved`. (0009)

- **In force:** 0006, 0009

## 5. Review app

- The review front end is a Vue 3 single-page app (Vite, Tailwind v4, TypeScript) in `frontend/`. It talks to the FastAPI review API over JSON, and FastAPI serves its built files. (0007)

- **In force:** 0007
