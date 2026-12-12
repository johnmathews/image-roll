# Promote and upload

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 ([tests](../tests/upload/test_immich_go.py), against a fake immich-go; no real upload has run). **Supersedes:** none. **Covers:** `src/image_roll/promote/`, `src/image_roll/upload/`.

> Purpose
>
> How a reviewed roll leaves the inbox and reaches Immich: what `image-roll promote` and
> `image-roll upload` do step by step, the marker files they leave, how each recovers from a
> crash, and what no test has shown yet. Written for the operator and for an engineer changing
> either command. The reasons are in [ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md),
> [ADR-0004](adr/0004-rejected-files-stay-in-the-inbox.md) and
> [ADR-0006](adr/0006-an-upload-succeeds-only-with-a-clean-log.md).

## 1. The two commands

| Command | Does | Actor in the event log |
| --- | --- | --- |
| `image-roll promote <roll> [--keep-all]` | copies the kept shots to `20_outbox/<roll>/` and marks the roll approved | `promote` |
| `image-roll upload <roll> [--retry] [--dry-run]` | uploads one roll with immich-go and moves it to `30_done/` | `upload` |
| `image-roll upload --all-ready [--dry-run]` | uploads every roll in the outbox that holds `READY` | `upload` |

Neither command writes to, moves or deletes anything under `00_inbox/`. Promote opens inbox files for reading only. Upload never opens them.

## 2. What promote does

Promote runs on a roll in state `ingested` or `analysed`.

1. It sorts the shots. A shot with decision `reject` is rejected. Every other shot is kept, undecided shots included. `--keep-all` keeps every shot whatever its decision.
2. It refuses a roll whose state it cannot explain (§4) and clears the leftovers of an interrupted promote of the same roll.
3. It copies every file of every kept shot, sidecars and unknown file types included, from `00_inbox/<roll>/` to `20_outbox/.staging/<roll>/`, keeping relative paths and modification times. The copies are writable.
4. It checks each source file against the catalogue's SHA-256 while copying, then reads each copy back and checks it again. A source file that is missing or no longer matches stops the promote with an error that names the file. The staging folder is removed and nothing reaches the outbox.
5. It renames the staging folder to `20_outbox/<roll>/` in one step.
6. It sets the roll to `approved`. From here decisions are frozen.
7. It moves the kept shots' files to stage `promoted` and the rejected shots' files to stage `rejected`. Rejected files stay in the inbox.
8. It logs a `roll_promoted` event and writes `READY` in the outbox folder, last.

`READY` exists only when the catalogue already records the roll as approved and every stage change is logged.

Special cases:

1. **Every shot rejected, or a roll with no shots.** Promote makes no outbox folder and no `READY`. It sets the roll to `approved`, moves the files to `rejected`, logs a `nothing_to_upload` event, sets the roll to `uploaded` and says so. Nothing reaches Immich.
2. **Run twice.** On a roll that is already approved or uploaded, promote changes nothing, says so and exits 0.

## 3. Markers

One marker file at most sits in an outbox roll folder.

| Marker | Written by | Means |
| --- | --- | --- |
| `READY` | promote, as its last step | the roll is approved and complete. The systemd path unit starts an upload |
| `UPLOADING` | upload, by renaming `READY` (or `FAILED` on a retry) before immich-go starts | an upload is running, or it died without finishing. The file holds the start time and the process id |
| `FAILED` | upload, when an attempt fails, or when a run stops before it reaches a roll that was due | the roll waits for a person. After an attempt the file holds the reason, immich-go's exit code, the last lines of its stderr and the log path. For a roll the run never reached it says the upload was not attempted, why the run stopped and the `--retry` command |

A folder with no marker belongs to a promote that did not finish.

The systemd path unit starts the upload service for as long as any `READY` exists. Upload therefore takes `READY` away from every roll a real run was due to upload, whether the roll uploads, fails or is never reached (§8). A dry run renames no marker.

## 4. Promote crash points

Running `image-roll promote <roll>` again recovers every case.

| Crash | State left behind | The next run |
| --- | --- | --- |
| while copying, or before the rename | a partial or complete `20_outbox/.staging/<roll>/`. Nothing in the outbox. Catalogue unchanged | clears the staging folder and starts again |
| after the rename, before the roll is approved | `20_outbox/<roll>/` with no marker. Roll still reviewable, so decisions may have changed | removes that folder, logs `promote_restarted`, and starts again from the current decisions |
| after the roll is approved, before `READY` | `20_outbox/<roll>/` with no marker. Some or all stage changes made | finishes: a shot whose files are in the outbox folder goes to `promoted`, every other shot to `rejected`. Then it writes `READY` |
| in the all-rejected case, after the roll is approved | no outbox folder. Some files at `rejected` | finishes the stage changes and sets the roll to `uploaded` |

Promote refuses, and deletes nothing, when the state fits none of these:

1. a roll still under review with a file already past the inbox (`promoted` or `uploaded`),
2. a roll still under review whose outbox folder holds a marker, or holds a file the roll does not have,
3. an approved roll whose outbox folder holds only part of a shot,
4. an approved roll with kept shots and no folder in the outbox or in `30_done/`.

## 5. What upload does

For one roll:

1. It checks the roll is approved and its outbox folder holds `READY`. With `--retry`, `FAILED` and `UPLOADING` are accepted too.
2. It renames the marker to `UPLOADING`. This happens before immich-go starts, so the path unit cannot start a second run for the same roll.
3. It runs immich-go (§6) and waits. There is no timeout.
4. It judges the result (§7).
5. On success it renames the folder to `30_done/<roll>/`, removes the marker, moves the promoted files to stage `uploaded`, logs `upload_succeeded` and sets the roll to `uploaded`.
6. On failure it writes `FAILED`, removes `UPLOADING`, logs `upload_failed`, prints immich-go's stderr and exits non-zero. The files stay at stage `promoted` and the folder stays in the outbox.

`--all-ready` takes every folder in `20_outbox/` that holds `READY`, in name order. A failing roll does not stop the others, and the command exits non-zero if any roll failed. Folders marked `FAILED` or `UPLOADING`, and folders with no marker, are skipped with one line each. Folders whose name starts with a dot (`.staging`, `.logs`) are ignored. With no ready roll the command says so and exits 0.

`--dry-run` passes `--dry-run` to immich-go and changes nothing: no marker is renamed, no stage changes, no folder moves and no event is logged. It writes a log file only.

Run twice: on a roll that is already uploaded, upload changes nothing, says so and exits 0.

## 6. The immich-go command

```
IMMICH_GO_UPLOAD_API_KEY=<key> \
<immich-go> upload from-folder --server=<url> --no-ui --pause-immich-jobs=false \
    --manage-raw-jpeg=StackCoverJPG --log-file=<log> --log-type=JSON [--dry-run] \
    <root>/20_outbox/<roll>
```

1. `<immich-go>` is `IMAGE_ROLL_IMMICH_GO`, `<url>` is `IMAGE_ROLL_IMMICH_SERVER` and `<key>` is `IMAGE_ROLL_IMMICH_API_KEY`.
2. The API key travels in the environment variable `IMMICH_GO_UPLOAD_API_KEY`, which immich-go v0.32.0 reads in place of `--api-key`. A command line is visible to every user on the host through `ps`. The key appears in no output, marker file, event or error message. Upload replaces it with `***` in anything it shows from immich-go.
3. `<log>` is `<root>/20_outbox/.logs/<roll>_<UTC time>.log`, outside the roll folder because immich-go scans that folder. Each attempt gets a new file. A dry run's log name ends in `_dry-run.log`.
4. `--log-type=JSON` makes every log line one JSON object with a `level` field, for example `{"time":"…","level":"ERROR","msg":"Can't create stack","error":"…"}`.
5. immich-go's stdout is discarded: without a terminal it prints a progress line twice a second. Upload keeps the last 200 lines of its stderr and shows the last 20 in the error and in `FAILED`.
6. immich-go masks the key in its own log file and leaves the last four characters readable.
7. immich-go also reads a file named `immich-go.toml`, `.yaml` or `.json` from its working directory when one exists. The flags above take precedence over it.

## 7. What counts as success

An upload succeeds only when all of these hold ([ADR-0006](adr/0006-an-upload-succeeds-only-with-a-clean-log.md)):

1. immich-go exits 0.
2. The log file exists and holds at least one entry.
3. Every line of the log is a JSON object with a `level`.
4. No entry has a level of `ERROR` or higher.

Anything else is a failure, an unreadable log included. Upload reads the log line by line.

Entries at `WARN` do not fail the upload. Stage `uploaded` means the roll's upload finished cleanly. Immich can still lack a file of the roll.

immich-go logs a warning for each file it leaves out: a file type it does not support, a banned name, a filtered-out file or a second copy in the same folder. Upload counts those files, one per file, by the entry's `msg` (the list is `NOT_ACCEPTED_MESSAGES` in `src/image_roll/upload/immich_go.py`, taken from immich-go v0.32.0's `internal/fileevent/fileevents.go`). The count leaves out the roll folder's own marker file. When the count is above zero the success message says how many files immich-go did not accept and names the log, and the `upload_succeeded` event carries the count as `files_not_accepted` beside the log path. The catalogue still records those files as `uploaded` with the rest of the roll (§11). Upload counts any other warning and mentions it with the log.

## 8. Failure and retry

1. A failed roll stays in the outbox with `FAILED`. Nothing retries it automatically.
2. `image-roll upload <roll>` on a `FAILED` roll skips it, prints the reason and exits non-zero. `image-roll upload <roll> --retry` uploads it again. immich-go skips files Immich already has.
3. A roll left with `UPLOADING` is treated the same way. Check that no upload is running (`pgrep immich-go`), then use `--retry`.
4. A missing server address, API key or immich-go binary is a failed attempt like any other. The roll gets `FAILED` with the reason. The error names `IMAGE_ROLL_IMMICH_SERVER`, `IMAGE_ROLL_IMMICH_API_KEY` or `IMAGE_ROLL_IMMICH_GO`.
5. `READY` never survives a real upload of a roll that did not succeed. Whatever stopped it (a roll the catalogue does not know, a locked catalogue, a folder already in `30_done/`), the marker becomes `FAILED` holding the error.
6. The command fails closed in the same way when it stops before or between rolls: the catalogue cannot be opened, the outbox cannot be read, or the command's output closes. Each roll that was due in the run and still holds `READY` gets `FAILED`. The file says the upload was not attempted, gives the reason and the `image-roll upload <roll> --retry` command. The command names the rolls it marked on stderr and exits non-zero. For `--all-ready` the rolls due are the ones that held `READY` when the run started. For `upload <roll>` it is that roll only.
7. A dry run that stops the same way exits non-zero and renames nothing.

## 9. Upload crash points

| Crash | State left behind | The next run |
| --- | --- | --- |
| while immich-go runs | `UPLOADING` in the outbox folder. Roll `approved`, files `promoted` | `image-roll upload <roll>` skips it and says why. `--retry` uploads again |
| after the folder moved to `30_done/`, before the roll is `uploaded` | `30_done/<roll>/`, perhaps still holding `UPLOADING`. Roll `approved` | `image-roll upload <roll>` removes the marker and finishes the catalogue changes. immich-go does not run again |
| the run stops before or between rolls with an error it can report (catalogue cannot be opened, outbox unreadable, output closed) | every roll that was due and not reached holds `FAILED` ("was not attempted"). Rolls already uploaded stay uploaded. Catalogue unchanged for the rolls not reached | fix the cause, then `image-roll upload <roll> --retry` for each |
| the process is killed, or the host loses power, before it reaches a roll | that roll still holds `READY`. Catalogue unchanged | the path unit starts the service again and the roll uploads |

A fault in image-roll itself (any other error) is handled the same way: the rolls that were due and still hold `READY` are marked `FAILED` naming the error, and the command then ends with its traceback.

## 10. Events

Every stage and roll-state change is a `stage_changed` or `roll_state_changed` event written by `Catalogue` ([catalogue.md](catalogue.md) §5). Promote and upload add these facts with `record_event`:

| Action | Actor | Detail |
| --- | --- | --- |
| `promote_restarted` | `promote` | which leftover folders were cleared |
| `roll_promoted` | `promote` | shot and file counts, `keep_all`, the outbox path |
| `nothing_to_upload` | `promote` | the number of rejected shots |
| `upload_started` | `upload` | the log path, whether it is a retry |
| `upload_failed` | `upload` | the reason, the exit code, the log path |
| `upload_succeeded` | `upload` | the log path, the warning count, `files_not_accepted` (the files immich-go left out, by its log), the file count, the `30_done` path. The two counts are null when a later run only finishes the record of an earlier upload |

A roll marked `FAILED` without an attempt gets no event: the usual cause is a catalogue that cannot be opened.

## 11. Not verified

No real immich-go binary and no Immich server took part in any test. A fake `immich-go` script stands in. These points are open.

| Open point | Check that settles it |
| --- | --- |
| The command line, the `IMMICH_GO_UPLOAD_API_KEY` variable and the JSON log shape. They come from reading immich-go v0.32.0's docs and source | upload a test roll to a test Immich user and read the log |
| Immich v4. immich-go v0.32.0 predates it. Stay on Immich 3.4.x | upload a test roll to a v4 test instance |
| RAF+HIF pairs. immich-go may not stack a RAW with an HEIF as it does with a JPEG | `immich-go upload from-folder --dry-run` on a real RAF+HIF pair ([runbook.md](runbook.md) §8) |
| Files immich-go does not accept. Such a file (an unknown type, perhaps an `.aae` sidecar) is recorded as `uploaded` although Immich does not hold it. It stays in the inbox and in `30_done/`. Upload reports the number of such files, counted from the specific file-event entries of v0.32.0 (§7) and from no other warning. The entry names and the `file` field come from reading the source. No real log has confirmed them, nor that immich-go logs the marker file the same way | upload a roll holding such a file, then compare the `WARN` entries in the log with the roll and with `files_not_accepted` |
| Two promotes of one roll at the same time. Nothing locks a roll. Two uploads are kept apart by the rename of `READY`, which only one of them wins, except when `--retry` is used on a roll that is still uploading | run them together on a test roll |

## 12. Calling from code

```python
from image_roll.promote.promote import promote_roll
from image_roll.upload.immich_go import upload_roll

with Catalogue.open(settings.catalogue_db) as catalogue:
    result = promote_roll(catalogue, settings, "2026-12-01_x100vi_01")
    result.status        # PromoteStatus.PROMOTED, NOTHING_TO_UPLOAD or ALREADY_PROMOTED
    result.outbox_path   # the roll's folder in the outbox, or None
```

Both functions raise `ImageRollError` subclasses with a message and a hint, and both pass the catalogue's own errors through (`UnknownRollError` for a roll that does not exist). `promote_roll` raises `PromoteError` (`SourceChangedError`, `CopyVerificationError`, `OutboxConflictError`). `upload_roll(catalogue, settings, name, retry=False, dry_run=False)` raises `UploadError` (`UploadSkippedError`, `UploadFailedError`). A second `promote_roll` on the same roll returns `ALREADY_PROMOTED` and raises nothing.
