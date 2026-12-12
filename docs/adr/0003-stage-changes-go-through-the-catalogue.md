# Stage changes go through the catalogue and are logged

**Status:** accepted (2026-12-12). Amended 2026-12-12 (sections 4, 5).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

README rule 2 says a file only changes stage through an explicit, logged state change. Prose does not stop a new module from updating a row or moving a folder.

## 2. Decision

1. A file is in one stage: `inbox`, `rejected`, `promoted` or `uploaded`.
2. The legal moves are inbox to rejected, rejected to inbox, inbox to promoted, and promoted to uploaded. They are listed once, in `image_roll.catalogue.models.LEGAL_STAGE_MOVES`. The store refuses any other move.
3. Stage, decision and roll-state changes are methods on `Catalogue`. Each writes a row to the `events` table in the same transaction as the change: what changed, from what, to what, when and by whom.
4. Events are never updated or deleted.
5. A shot's decision can change only while its roll is in a reviewable state (`ingested` or `analysed`).

## 3. Consequences

1. "Where did this file go?" has one answer: its rows in `events`.
2. Undo is a new event: the log shows the action and its reversal.
3. A module that moves files on disk makes the matching catalogue call, and tests assert the event.
4. Nothing leaves `uploaded`. Removing a photo after upload is done in Immich.

## 4. Amended 2026-12-12

[ADR-0010](0010-keep-only-the-keepers.md) deletes rejects and wants a lean catalogue, so sections 2 and 3.4 change.

1. A keeper moves from `uploaded` to `archived`. A reject moves to `set_aside` when its roll closes, and to `deleted` 14 days or more later. Nothing leaves `archived` or `deleted`.
2. `Catalogue.deletable_files` alone says which files may be deleted.
3. An event is deleted only when `retire_roll` moves a closed roll, whose files are all `archived` or `deleted`, into `retired_rolls` and `retired_files`. The delete trigger lets an event go only when its roll has a `retired_rolls` row, which the schema accepts only for such a roll.
4. The retired record keeps each file's checksum, size, kind, path, fate and times. Decisions, analysis and events are lost.

## 5. Amended 2026-12-12

`remove_roll` takes a roll under review, with every file at `inbox`, out of the catalogue through the retired tables, marked `removed`. The schema accepts that only for such a roll. Its name stays taken. Ingest imports its files again.
