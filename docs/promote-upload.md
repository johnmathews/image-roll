# Promote and upload

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 ([promote tests](../tests/promote/test_promote.py), [upload tests](../tests/upload/test_immich_go.py), against a fake immich-go. No real upload has run). **Supersedes:** none. **Covers:** `src/image_roll/promote/`, `src/image_roll/upload/`.

> Purpose
>
> How a reviewed roll leaves the inbox and reaches Immich: what `image-roll promote` and
> `image-roll upload` do step by step, the marker files they leave, how each recovers from a
> crash, and what no test has shown yet. Written for the operator and for an engineer changing
> either command. The reasons are in [ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md),
> [ADR-0004](adr/0004-rejected-files-stay-in-the-inbox.md) and
> [ADR-0006](adr/0006-an-upload-succeeds-only-with-a-clean-log.md), which
> [ADR-0009](adr/0009-the-uploaded-marker-proves-an-upload.md) amends.

## 1. The two commands

| Command | Does | Actor in the event log |
| --- | --- | --- |
| `image-roll promote <roll> [--keep-all \| --reject-all]` | marks the roll approved and copies its kept shots to `20_outbox/<roll>/`. `--reject-all` confirms a roll with no kept shot (§2.2) | `promote` |
| `image-roll upload <roll> [--retry] [--dry-run]` | uploads one roll with immich-go and moves it to `30_done/` | `upload` |
| `image-roll upload --all-ready [--dry-run]` | uploads every roll in the outbox that holds `READY`, and finishes the record of every roll that holds `UPLOADED` | `upload` |

Neither command writes to, moves or deletes anything under `00_inbox/`. Promote opens inbox files for reading only. Upload never opens them.

## 2. What promote does

Promote runs on a roll in state `ingested` or `analysed`. The review app's approve button runs the same code.

1. It takes the roll's lock (§2.1). A second promote of the same roll stops here and changes nothing.
2. It refuses a roll whose state it cannot explain (§4) and clears the leftovers of an interrupted promote of the same roll.
3. It sorts the shots. A shot with decision `reject` is rejected. Every other shot is kept, undecided shots included. `--keep-all` keeps every shot whatever its decision. A roll with no kept shot stops here unless `--reject-all` confirms it (§2.2).
4. It copies every file of every kept shot, sidecars and unknown file types included, from `00_inbox/<roll>/` to `20_outbox/.staging/<roll>/`, keeping relative paths and modification times. The copies are writable.
5. It checks each source file against the catalogue's SHA-256 while copying, then reads each copy back and checks it again. A source file that is missing or no longer matches stops the promote with an error that names the file. The staging folder is removed, nothing reaches the outbox and the roll stays under review.
6. It logs a `promote_approving` event that holds `keep_all` and `reject_all`, then sets the roll to `approved`. From here decisions are frozen: the catalogue refuses a decision on an approved roll.
7. It reads the decisions again. The review app stays in use while the copy runs, so a decision can change after step 3. When the kept shots are not the ones it copied, it removes the staging folder and copies again from the frozen decisions.
8. It renames the staging folder to `20_outbox/<roll>/` in one step.
9. It checks the outbox folder against the frozen decisions. Every file of every kept shot must be there and no file of a rejected shot may be. Otherwise it stops and writes no `READY` (§4).
10. It moves the kept shots' files to stage `promoted` and the rejected shots' files to stage `rejected`. Rejected files stay in the inbox.
11. It logs a `roll_promoted` event and writes `READY` in the outbox folder, last.

`READY` exists only when the catalogue already records the roll as approved, every stage change is logged, and the folder holds the shots the roll was approved with. The decisions the roll was approved with decide what is uploaded. The contents of the outbox folder never decide a shot's stage.

The copy in step 4 comes before the approval so that a source file that fails its check leaves the roll under review, where its shot can still be rejected. Nothing reaches the outbox before the approval.

Special cases:

1. **Every shot rejected, or a roll with no shots.** Promote refuses the roll until `--reject-all` confirms it (§2.2).
2. **Run twice.** On a roll that is already approved or uploaded, promote changes nothing, says so and exits 0. An approved roll whose promote was interrupted is finished instead (§4).

### 2.1 One promote of a roll at a time

Promote holds an exclusive `flock` on the file `.promote-<roll>.lock` for its whole run. The file sits beside the catalogue database, which is `10_cull/` unless `IMAGE_ROLL_CATALOGUE_DB` moves the database. `Settings.promote_lock` gives the path.

1. A second promote of the same roll does not wait. The command prints "another promote of this roll is running" and exits non-zero. The review API answers 409 with the code `promote_running`. Neither changes anything.
2. The lock keeps apart two commands, two requests, and a command and a request. Promotes of different rolls do not block each other.
3. The kernel releases the lock when its process ends, however it ends. A promote that died holds nothing.
4. Promote removes the lock file on its way out. A file left by a killed process locks nothing and the next promote reuses it.

### 2.2 A roll with no kept shot

A roll whose every shot is rejected, or that has no shots, sends nothing to Immich. Promote does not close such a roll unasked: one wrong batch of rejects would otherwise end the review of a whole roll.

1. `image-roll promote <roll>` on such a roll prints an error, exits 1 and changes nothing. The roll stays under review. The error names the command that confirms: `image-roll promote <roll> --reject-all`.
2. With `--reject-all` promote makes no outbox folder and no `READY`. It sets the roll to `approved`, moves every file to stage `rejected`, logs a `nothing_to_upload` event and sets the roll to `uploaded`. Nothing reaches Immich and the files stay in the inbox.
3. `--reject-all` confirms decisions. It rejects no shot. On a roll under review with a kept shot, undecided shots included, promote prints an error, exits 1 and changes nothing. `--keep-all` and `--reject-all` cannot be given together.
4. The review API's approve works the same way: `409 all_rejected` without the confirmation, and the body `{"reject_all": true}` to confirm ([api.md](api.md) §4.9).
5. A decision can change while the copy runs (step 7). When that leaves no kept shot and the run had no `--reject-all`, promote stops with the roll `approved`, nothing in the outbox and no stage changed. The decisions are frozen by then, so the roll cannot go back to review. `image-roll promote <roll> --reject-all` closes it. The originals stay in the inbox either way.
6. The other way round, a shot kept during a run that had `--reject-all` is promoted as usual: the flag never removes a kept shot.
7. **The closed roll's state.** The catalogue has four roll states and none means "closed with nothing uploaded". Adding one needs a migration, which this change does not make. A confirmed roll therefore ends at `uploaded`, the only state that means the pipeline has finished with the roll. Three facts tell it apart from a roll Immich holds: every file is at stage `rejected` and none at `uploaded`, the log holds a `nothing_to_upload` event, and it holds no `upload_succeeded` event.

## 3. Markers

An outbox roll folder holds one marker file at most, except in the cases the second table lists.

| Marker | Written by | Means |
| --- | --- | --- |
| `READY` | promote, as its last step | the roll is approved and complete. The systemd path unit starts an upload |
| `UPLOADING` | upload, by renaming `READY` (or `FAILED` on a retry) before immich-go starts | an upload is running, or it died without finishing. The file holds the start time and the process id |
| `FAILED` | upload, when an attempt fails, or when a run stops before it reaches a roll that was due | the roll waits for a person. After an attempt the file holds the reason, immich-go's exit code, the last lines of its stderr and the log path. For a roll the run never reached it says the upload was not attempted, why the run stopped and the `--retry` command |
| `UPLOADED` | upload, after immich-go exits 0 with a clean log (§7) and before the folder moves to `30_done/` | immich-go uploaded the roll and the catalogue does not record it yet. The file holds the finish time, the log path and the command that finishes the record. Upload removes it last, once the catalogue records the upload. It is the only proof of an upload that the next run accepts |

A folder with no marker belongs to a promote that did not finish.

When a folder holds more than one marker, the first of `UPLOADED`, `READY`, `FAILED`, `UPLOADING` counts:

| Markers | How it arises | What upload does |
| --- | --- | --- |
| `UPLOADED` beside any other | a clean upload whose folder could not move to `30_done/` (`FAILED` is beside it), or a crash right after `UPLOADED` was written | finishes the record. immich-go does not run again |
| `READY` beside `FAILED` or `UPLOADING` | a person added `READY` to ask for a new attempt, or a run died between writing `FAILED` and removing `READY` | uploads the roll as a retry and removes the older marker |

The systemd path unit starts the upload service for as long as any `READY` exists. Upload therefore takes `READY` away from every roll a real run was due to upload, whether the roll uploads, fails or is never reached (§8). That holds for a `READY` beside another marker too. A dry run renames no marker.

## 4. Promote crash points

Running `image-roll promote <roll>` again recovers every case. A run that finishes an approved roll reads `keep_all` and `reject_all` from the roll's last `promote_approving` event, so it keeps the same shots as the run that approved the roll and asks for no second confirmation. A roll with no such event is finished without `keep_all`.

| Crash | State left behind | The next run |
| --- | --- | --- |
| while copying, or at any point before the roll is approved | a partial or complete `20_outbox/.staging/<roll>/`. Nothing in the outbox. Roll still under review, so decisions may change | clears the staging folder and starts again from the decisions as they are then |
| after the roll is approved, before the rename | roll `approved`. A staging folder, which may match older decisions. Nothing in the outbox. No stage changed | copies again from the frozen decisions, renames and finishes |
| after the rename, before `READY` | `20_outbox/<roll>/` with no marker. Some or all stage changes made | checks the folder: every file of a kept shot is there and reads back with its checksum, and nothing else is there. Then it finishes the stage changes and writes `READY` |
| the same, and a kept file is missing from the folder or damaged | as above | removes the folder, logs `promote_restarted`, copies again from the inbox and finishes |
| in the confirmed all-rejected case (`--reject-all`), after the roll is approved | no outbox folder. Some files at `rejected` | finishes the stage changes and sets the roll to `uploaded`, with or without the flag |
| every shot rejected while the copy ran, with no `--reject-all` | roll `approved`. No outbox folder. Every file at `inbox` | stops with the same error until it is run with `--reject-all` (§2.2) |

A source file that fails its check after the approval (step 7) stops the promote with the roll `approved` and nothing in the outbox. The error says so. Restore the file and run promote again.

Promote refuses, and deletes nothing, when the state fits none of these:

1. a roll still under review with a file already past the inbox (`promoted` or `uploaded`),
2. a roll still under review whose outbox folder holds a marker, or holds a file the roll does not have,
3. an approved roll whose unmarked outbox folder holds a file of a rejected shot, or a file the roll does not have,
4. an approved roll with a file at `promoted` or `uploaded` and no folder in the outbox or in `30_done/`,
5. an outbox folder that lost a file of a kept shot between the rename and the check of step 9. The error names the files. The next run copies them again from the inbox.

A roll still under review can also hold an unmarked `20_outbox/<roll>/` whose every file is a file of the roll. Promote removes that folder, logs `promote_restarted` and starts again.

## 5. What upload does

For one roll:

1. It checks the roll is approved and its outbox folder holds `READY`. With `--retry`, `FAILED` and `UPLOADING` are accepted too. A folder that holds `UPLOADED` goes straight to step 6: its upload already finished.
2. It renames the marker to `UPLOADING` and removes any other `READY` or `FAILED`. This happens before immich-go starts, so the path unit cannot start a second run for the same roll.
3. It runs immich-go (§6) and waits. There is no timeout.
4. It judges the result (§7).
5. On success it writes `UPLOADED` in the folder and removes `UPLOADING`.
6. It renames the folder to `30_done/<roll>/`, moves the promoted files to stage `uploaded`, logs `upload_succeeded`, sets the roll to `uploaded` and removes `UPLOADED`, last.
7. On failure it writes `FAILED`, removes `UPLOADING`, logs `upload_failed`, prints immich-go's stderr and exits non-zero. The files stay at stage `promoted` and the folder stays in the outbox.

Upload records a roll as uploaded only when its folder holds `UPLOADED`. A folder in `30_done/` without it is refused, whoever moved it there: the error gives the `mv` command that puts the folder back and the upload command to run after it.

`--all-ready` first finishes the record of every roll whose folder holds `UPLOADED`, in the outbox or in `30_done/`. It then takes every folder in `20_outbox/` that holds `READY`, in name order. A failing roll does not stop the others, and the command exits non-zero if any roll failed or any record could not be finished. Folders marked `FAILED` or `UPLOADING` with no `READY`, and folders with no marker, are skipped with one line each. Folders whose name starts with a dot (`.staging`, `.logs`) are ignored. With no ready roll the command says so.

`--dry-run` passes `--dry-run` to immich-go and changes nothing: no marker is renamed, no stage changes, no folder moves and no event is logged. It writes a log file only. A dry run of a roll that holds `UPLOADED`, or whose folder is in `30_done/`, runs nothing and says how to finish the record.

Run twice: on a roll that is already uploaded, upload changes nothing, says so and exits 0. It removes an `UPLOADED` file that an interrupted run left in `30_done/<roll>/`.

## 6. The immich-go command

```
IMMICH_GO_UPLOAD_API_KEY=<key> \
<immich-go> upload from-folder --server=<url> --no-ui --pause-immich-jobs=false \
    --manage-raw-jpeg=StackCoverJPG --log-file=<log> --log-type=JSON [--dry-run] \
    <root>/20_outbox/<roll>
```

1. `<immich-go>` is `IMAGE_ROLL_IMMICH_GO`, `<url>` is `IMAGE_ROLL_IMMICH_SERVER` and `<key>` is `IMAGE_ROLL_IMMICH_API_KEY`.
2. The API key travels in the environment variable `IMMICH_GO_UPLOAD_API_KEY`, which immich-go v0.32.0 reads in place of `--api-key`. A command line is visible to every user on the host through `ps`. The key appears in no output, marker file, event or error message. Upload replaces it with `***` in anything it shows from immich-go, stderr and log entries alike, before it cuts a long line to length. No part of the key is left at a cut.
3. `<log>` is `<root>/20_outbox/.logs/<roll>_<UTC time>.log`, outside the roll folder because immich-go scans that folder. Each attempt gets a new file. A dry run's log name ends in `_dry-run.log`.
4. `--log-type=JSON` makes every log line one JSON object with a `level` field, for example `{"time":"…","level":"ERROR","msg":"Can't create stack","error":"…"}`.
5. immich-go's stdout is discarded: without a terminal it prints a progress line twice a second. Upload keeps the last 200 lines of its stderr and shows the last 20 in the error and in `FAILED`.
6. immich-go masks the key in its own log file and leaves the last four characters readable.
7. immich-go also reads a file named `immich-go.toml`, `.yaml` or `.json` from its working directory when one exists. The flags above take precedence over it.

## 7. What counts as success

An upload succeeds only when all of these hold ([ADR-0006](adr/0006-an-upload-succeeds-only-with-a-clean-log.md)). Upload writes `UPLOADED` only then:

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
4. A `READY` file added by hand to a `FAILED` or `UPLOADING` folder asks for the same retry: `touch 20_outbox/<roll>/READY`. The path unit starts the upload, and the attempt removes the older marker. Check that no upload is running first.
5. A missing server address, API key or immich-go binary is a failed attempt like any other. The roll gets `FAILED` with the reason. The error names `IMAGE_ROLL_IMMICH_SERVER`, `IMAGE_ROLL_IMMICH_API_KEY` or `IMAGE_ROLL_IMMICH_GO`.
6. `READY` never survives a real upload of a roll that did not succeed. Whatever stopped it (a roll the catalogue does not know, a locked catalogue, a folder already in `30_done/`), the marker becomes `FAILED` holding the error.
7. A clean upload whose folder cannot move to `30_done/` is a failed attempt too. The folder keeps `UPLOADED` beside `FAILED`. Once the cause is fixed, `image-roll upload <roll>` moves the folder and finishes the record. immich-go does not run again.
8. A folder in `30_done/` that holds no `UPLOADED` is never recorded as uploaded. This covers a failed roll that a person moved there. The error gives the `mv` command that puts it back in the outbox. A folder with `FAILED` or `UPLOADING` then takes `image-roll upload <roll> --retry`. A folder with no marker takes `image-roll promote <roll>`, which checks it and writes `READY`.
9. The command fails closed in the same way when it stops before or between rolls: the catalogue cannot be opened, the outbox cannot be read, or the command's output closes. Each roll that was due in the run and still holds `READY` gets `FAILED`. The file says the upload was not attempted, gives the reason and the `image-roll upload <roll> --retry` command. The command names the rolls it marked on stderr and exits non-zero. For `--all-ready` the rolls due are the ones that held `READY` or `UPLOADED` when the run started. For `upload <roll>` it is that roll only.
10. A dry run that stops the same way exits non-zero and renames nothing.

## 9. Upload crash points

| Crash | State left behind | The next run |
| --- | --- | --- |
| while immich-go runs | `UPLOADING` in the outbox folder. Roll `approved`, files `promoted` | `image-roll upload <roll>` skips it and says why. `--retry` uploads again |
| after immich-go finished cleanly, before the folder moved | `UPLOADED` in the outbox folder, perhaps beside `UPLOADING`. Roll `approved` | `image-roll upload <roll>`, or the next `--all-ready` run, moves the folder and finishes the catalogue changes. immich-go does not run again |
| after the folder moved to `30_done/`, before the roll is `uploaded` | `30_done/<roll>/` holding `UPLOADED`. Roll `approved`. Some files may be at `uploaded` | the same command finishes the catalogue changes and removes the marker. A change already made is not made or logged twice |
| after the roll is `uploaded`, before `UPLOADED` is removed | `30_done/<roll>/` holding `UPLOADED`. Roll `uploaded` | the same command removes the marker and says the roll is already uploaded |
| the run stops before or between rolls with an error it can report (catalogue cannot be opened, outbox unreadable, output closed) | every roll that was due and not reached holds `FAILED` ("was not attempted"). Rolls already uploaded stay uploaded. Catalogue unchanged for the rolls not reached | fix the cause, then `image-roll upload <roll> --retry` for each |
| the process is killed, or the host loses power, before it reaches a roll | that roll still holds `READY`. Catalogue unchanged | the path unit starts the service again and the roll uploads |

Nothing starts a run for a roll that holds only `UPLOADED`: the path unit watches `READY`. The roll is finished by the next `--all-ready` run that any `READY` starts, or by `image-roll upload <roll>`. Until then the review app shows the roll as uploading and gives that command.

A fault in image-roll itself (any other error) is handled the same way: the rolls that were due and still hold `READY` are marked `FAILED` naming the error, and the command then ends with its traceback.

## 10. Events

Every stage and roll-state change is a `stage_changed` or `roll_state_changed` event written by `Catalogue` ([catalogue.md](catalogue.md) §5). Promote and upload add these facts with `record_event`:

| Action | Actor | Detail |
| --- | --- | --- |
| `promote_restarted` | `promote` | which leftover folders were cleared: `staging`, `outbox` or both |
| `promote_approving` | `promote` | `keep_all` and `reject_all`. Logged just before the roll is set to `approved`. A run that finishes the promote reads it |
| `roll_promoted` | `promote` | shot and file counts, `keep_all`, the outbox path |
| `nothing_to_upload` | `promote` | the number of rejected shots, and `reject_all`, which is always true: the roll was closed on a confirmation (§2.2) |
| `upload_started` | `upload` | the log path, whether it is a retry |
| `upload_failed` | `upload` | the reason, the exit code, the log path |
| `upload_succeeded` | `upload` | the log path, the warning count, `files_not_accepted` (the files immich-go left out, by its log), the file count, the `30_done` path. When a later run finishes the record of an earlier upload, the two counts are null and the log path is the one `UPLOADED` names |

A roll marked `FAILED` without an attempt gets no event: the usual cause is a catalogue that cannot be opened.

## 11. Not verified

No real immich-go binary and no Immich server took part in any test. A fake `immich-go` script stands in. These points are open.

| Open point | Check that settles it |
| --- | --- |
| The command line, the `IMMICH_GO_UPLOAD_API_KEY` variable and the JSON log shape. They come from reading immich-go v0.32.0's docs and source | upload a test roll to a test Immich user and read the log |
| Immich v4. immich-go v0.32.0 predates it. Stay on Immich 3.4.x | upload a test roll to a v4 test instance |
| RAF+HIF pairs. immich-go may not stack a RAW with an HEIF as it does with a JPEG | `immich-go upload from-folder --dry-run` on a real RAF+HIF pair ([runbook.md](runbook.md) §8) |
| Files immich-go does not accept. Such a file (an unknown type, perhaps an `.aae` sidecar) is recorded as `uploaded` although Immich does not hold it. It stays in the inbox and in `30_done/`. Upload reports the number of such files, counted from the specific file-event entries of v0.32.0 (§7) and from no other warning. The entry names and the `file` field come from reading the source. No real log has confirmed them, nor that immich-go logs the marker file the same way | upload a roll holding such a file, then compare the `WARN` entries in the log with the roll and with `files_not_accepted` |
| The promote lock on a network file system. The tests run two promotes at once, and a promote against the review API, on a local disk. `flock` over NFS or SMB depends on the mount | keep the catalogue on a local disk, which SQLite needs too, or run two promotes of a test roll on the real mount |
| Two uploads of one roll at once. The rename of `READY` keeps them apart, and only one of them wins it. `--retry`, or a `READY` added by hand, on a roll that is still uploading starts a second immich-go | check `pgrep immich-go` before either |
| The path unit and `UPLOADED`. No test ran systemd. The unit watches `READY` only, so a roll left with `UPLOADED` waits for the next run (§9) | stop an upload between its two steps on the host and watch the next run |

## 12. Calling from code

```python
from image_roll.promote.promote import promote_roll
from image_roll.upload.immich_go import upload_roll

with Catalogue.open(settings.catalogue_db) as catalogue:
    result = promote_roll(catalogue, settings, "2026-12-01_x100vi_01")
    result.status  # PromoteStatus.PROMOTED, NOTHING_TO_UPLOAD or ALREADY_PROMOTED
    result.outbox_path  # the roll's folder in the outbox, or None
```

Both functions raise `ImageRollError` subclasses with a message and a hint, and both pass the catalogue's own errors through (`UnknownRollError` for a roll that does not exist). `promote_roll` raises `PromoteError` (`SourceChangedError`, `CopyVerificationError`, `OutboxConflictError`, and `PromoteRunningError` when another promote of the roll holds its lock). `upload_roll(catalogue, settings, name, retry=False, dry_run=False)` raises `UploadError` (`UploadSkippedError`, `UploadFailedError`). A second `promote_roll` on the same roll, after the first has returned, returns `ALREADY_PROMOTED` and raises nothing. `scan_outbox(settings)` sorts the outbox folders into `ready`, `skipped` and `unrecorded` (the folders that hold `UPLOADED`).
