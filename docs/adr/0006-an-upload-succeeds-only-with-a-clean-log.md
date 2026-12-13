# An upload succeeds only with exit code 0 and a clean log

**Status:** accepted (2026-12-12). Amended by [ADR-0009](0009-the-uploaded-marker-proves-an-upload.md) (2026-12-12) and [ADR-0014](0014-a-file-immich-go-leaves-out-is-not-in-immich.md) (2026-12-13): a file immich-go leaves out is recorded as not in Immich.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The README moves a roll to `30_done/` when immich-go succeeds. In immich-go v0.32.0 a failure to create a stack is only logged, and a group of files reports only its last asset's error (`app/upload/run.go`, read 2026-12-12). Exit code 0 can therefore follow an incomplete upload.

A systemd `.path` unit watching for `READY` checks its paths again as soon as the service it started exits. If `READY` still exists after a failed upload, the service restarts at once and loops.

## 2. Decision

1. Upload renames `READY` to `UPLOADING` before it starts immich-go.
2. A roll counts as uploaded only when immich-go exits 0 and its log file holds no error entry.
3. On success the roll moves to `30_done/` and its files move to stage `uploaded`.
4. On failure the marker becomes `FAILED` with the reason, the roll stays in the outbox, and its files stay at stage `promoted`. A retry is an explicit command.
5. immich-go runs with `--no-ui` and `--pause-immich-jobs=false`, so it needs no admin key and no terminal.

## 3. Consequences

1. A roll never reaches `30_done/` on exit code alone.
2. A failed upload waits for a person. It does not retry by itself.
3. The log check depends on immich-go's log format. A change of format in a later release must fail closed: an unreadable log is a failure.
4. immich-go v0.32.0 predates Immich v4. Stay on Immich 3.4.x until an upload against v4 has been tested.
