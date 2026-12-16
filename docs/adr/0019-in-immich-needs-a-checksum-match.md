# A file is in Immich only when Immich holds its checksum

**Status:** accepted (2026-12-16). Amends [ADR-0014](0014-a-file-immich-go-leaves-out-is-not-in-immich.md), sections 2.2 and 3.3, and [ADR-0018](0018-every-upload-is-tagged-with-its-roll.md), section 3.5.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0014 finds the files immich-go left out by a list of log message names. A skip under a name the list lacks reads as in Immich (#34). Immich answers `POST /api/assets/bulk-upload-check` with whether it holds each SHA-1 checksum, and whether only in its trash. The API key needs `asset.upload`, which an upload key has.

## 2. Decision

1. After immich-go exits 0 with a clean log, and before `UPLOADED` is written, upload asks Immich about every kept file it sent, by the SHA-1 of its outbox copy, in batches of 500. The files the log already lists as left out are not asked about, and neither are sidecars: immich-go attaches a sidecar to its image, so it is no asset of its own.
2. A file Immich does not hold is recorded as not in Immich, with the reason `not found in Immich by checksum`. A file Immich holds only in its trash gets `in Immich's trash`. Both go through ADR-0014's record, in the same transaction, and `UPLOADED` carries them.
3. "In Immich" needs a clean log and a checksum match. A file immich-go calls a duplicate is in Immich only when Immich holds its exact bytes.
4. A check that cannot run (no answer, a timeout, a status other than 2xx, an answer of the wrong shape) fails the attempt: `FAILED` with the reason, nothing recorded, the folder stays in the outbox. A retry is safe because immich-go skips what Immich holds.
5. A later run that finishes the record from an `UPLOADED` written before this decision runs the check first, on the copies in `30_done/`. If it cannot run, nothing is recorded and `UPLOADED` stays.
6. A dry run makes no check.

## 3. Consequences

1. The list of message names no longer decides alone.
2. Each upload reads every kept file once more, from the outbox.
3. A roll sent again while its assets are in Immich's trash still records an upload, and each such file reads `in Immich's trash`.
4. An upload needs Immich to answer after immich-go finishes, as well as during.
