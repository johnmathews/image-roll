# Stage changes go through the catalogue and are logged

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

README rule 2 says a file only changes stage through an explicit, logged state change, so nothing is silently lost. A rule in prose does not stop a new module from updating a row or moving a folder on its own.

## 2. Decision

1. A file is in one stage: `inbox`, `rejected`, `promoted` or `uploaded`.
2. The legal moves are inbox to rejected, rejected to inbox, inbox to promoted, and promoted to uploaded. They are listed once, in `image_roll.catalogue.models.LEGAL_STAGE_MOVES`. The store refuses any other move.
3. Stage, decision and roll-state changes are methods on `Catalogue`. Each writes a row to the `events` table in the same transaction as the change: what changed, from what, to what, when and by whom.
4. Events are never updated or deleted.
5. A shot's decision can change only while its roll is in a reviewable state (`ingested` or `analysed`).

## 3. Consequences

1. "Where did this file go?" has one answer: its rows in `events`.
2. Undo is a new event, so the log shows both the action and its reversal.
3. A module that moves files on disk must make the matching catalogue call, and tests assert the event exists.
4. Nothing leaves `uploaded`. Removing a photo after upload is done in Immich.
