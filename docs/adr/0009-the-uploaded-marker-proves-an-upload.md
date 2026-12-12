# The UPLOADED marker proves an upload, and READY asks for a retry

**Status:** accepted (2026-12-12). Amends [ADR-0006](0006-an-upload-succeeds-only-with-a-clean-log.md), sections 2.3, 2.4 and 3.2.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0006 made exit code 0 and a clean log the only proof of an upload. An independent review (2026-12-12) found three ways around it or past it:

1. An approved roll whose folder was in `30_done/` was recorded as uploaded on the next run, whatever put the folder there.
2. A clean upload followed by a busy catalogue left the roll `approved` in `30_done/`, where `upload --all-ready` no longer looked.
3. `READY` beside `FAILED` was skipped and never cleared, so the systemd path unit would start the service again and again.

The same review showed promote could ship the wrong shots when a decision changed during the copy or when two promotes ran at once.

## 2. Decision

1. After immich-go exits 0 with a clean log, upload writes an `UPLOADED` marker in the roll's folder before it moves the folder to `30_done/`. A later run records a roll as uploaded only when its folder carries that marker.
2. `upload --all-ready` first finishes every roll that carries `UPLOADED` and is not yet recorded.
3. `READY` beside `FAILED` or `UPLOADING` means a person asks for a retry. The run drops the stale marker and uploads the roll. No `--all-ready` run exits while a `READY` it saw remains, unless that roll failed in this run and now carries `FAILED`.
4. Promote takes a per-roll lock, so one promote of a roll runs at a time. The decisions that count are those at the moment the roll becomes `approved`. Promote sets each file's stage from those decisions and refuses an outbox folder that disagrees with them.

## 3. Consequences

1. Moving a folder into `30_done/` by hand no longer marks a roll as uploaded.
2. A retry is `image-roll upload <roll> --retry` or a `READY` file added by hand. ADR-0006's "a retry is an explicit command" now covers both.
3. A run that dies between writing `FAILED` and removing `READY` gets one automatic retry.
4. The promote lock is a `flock` on a file beside the catalogue. Its behaviour on NFS or SMB is untested, which is one more reason to keep the catalogue on local disk.
