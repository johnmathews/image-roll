# Rejected files stay in the inbox

**Status:** superseded by [ADR-0010](0010-keep-only-the-keepers.md) (2026-12-12). It was proposed on 2026-12-12 and held until John decided on retention.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Two README rules pull in different directions. Rule 1 says nothing writes to, moves or deletes files in `00_inbox`. Rule 2 says rejects are moved, never deleted, and the folder layout lists `_rejected/`. The README does not say when a file would move to `_rejected/` or how long a roll stays in the inbox.

## 2. Decision

Until John decides, the stricter rule holds.

1. A completed roll in `00_inbox/` is never modified. It is read-only on disk.
2. Promote copies the kept shots to the outbox. It does not move them.
3. Rejecting a shot changes its files' stage to `rejected` in the catalogue. The files stay where they are.
4. Nothing writes to `_rejected/` yet.

## 3. Consequences

1. Every original stays in the inbox, so a wrong reject is recovered by changing the decision.
2. Kept files exist twice until upload: in the inbox and in the outbox or `30_done/`.
3. Disk use grows until a retention rule exists. That rule, and whether `_rejected/` is where rejects go when a roll is cleared out, is John's decision.
