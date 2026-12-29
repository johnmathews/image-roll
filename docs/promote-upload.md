# Promote, upload and retention

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-27 ([promote](../tests/promote/), [upload](../tests/upload/) and [retention](../tests/retention/) tests, against a fake immich-go, a fake Immich over local HTTP and one local disk; on the guest the checksum check has met a test Immich (2026-12-26), the sweep has deleted no real photo yet, and §18 ran there on 2026-12-27 with 1,812 files, in 5 s). **Supersedes:** none. **Covers:** `src/image_roll/promote/`, `src/image_roll/upload/`, `src/image_roll/retention/`, `src/image_roll/finished/`.

> Purpose
>
> How a reviewed roll leaves the inbox, reaches Immich, has its kept files archived in `library/`,
> is closed, and loses the files it did not keep 14 days later: what `image-roll promote`,
> `image-roll upload`, `image-roll archive`, `image-roll close` and `image-roll sweep` do step by
> step, the marker files they leave, how each recovers from a crash, and what no test has shown
> yet. §16 covers `image-roll remove-roll`, which backs a roll out before approval, and §17 the finished
> photos of edits. Written for the operator and for an engineer changing
> either command. The reasons are in [ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md),
> [ADR-0006](adr/0006-an-upload-succeeds-only-with-a-clean-log.md), which
> [ADR-0009](adr/0009-the-uploaded-marker-proves-an-upload.md) and
> [ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md) and
> [ADR-0019](adr/0019-in-immich-needs-a-checksum-match.md) amend, and
> [ADR-0010](adr/0010-keep-only-the-keepers.md).

## 1. The commands

| Command | Does | Actor in the event log |
| --- | --- | --- |
| `image-roll promote <roll> [--keep-all \| --keep-nothing]` | marks the roll approved and copies the shots marked keep to `20_outbox/<roll>/`. `--keep-nothing` confirms a roll with no kept shot (§2.2) | `promote` |
| `image-roll upload <roll> [--retry] [--dry-run]` | uploads one roll with immich-go, records the upload, archives the roll's kept files into `library/` (§13), then closes the roll (§14) | `upload`, `archive`, then `close` |
| `image-roll upload --all-ready [--dry-run]` | uploads every roll in the outbox that holds `READY`, finishes the record of every roll that holds `UPLOADED`, finishes the archive of every uploaded roll that still has a folder in `30_done/`, and closes every roll that is ready to close and is not closed | `upload`, `archive`, then `close` |
| `image-roll archive <roll>` | archives an uploaded roll's kept files into `library/`, or finishes an archive that stopped. It never runs immich-go | `archive` |
| `image-roll close <roll>` | closes a roll whose kept files are all archived: reads each `library/` copy back, removes the kept files' inbox copies, moves what remains to `_rejected/<roll>/` and sets those files aside (§14). It never runs immich-go | `close` |
| `image-roll sweep [--dry-run]` | closes every roll that is ready, deletes the set-aside files whose 14 days are up, and retires finished rolls (§15). A systemd timer runs it daily | `close`, then `sweep` |
| `image-roll remove-roll <roll> [--yes]` | removes a roll under review from the catalogue and leaves its files where they are (§16) | `remove-roll` |

Promote, upload, archive, sweep and remove-roll never write to, move or delete anything under `00_inbox/`. Promote opens inbox files for reading only. Upload and archive never open them. The close is the only step that changes an inbox roll (the sweep reaches one only by running the close), and it runs only after the roll's upload is recorded and every kept file has read back from `library/` (§14).

## 2. What promote does

Promote runs on a roll in state `ingested` or `analysed`. The review app's approve button runs the same code.

1. It takes the roll's lock (§2.1). A second promote of the same roll stops here and changes nothing.
2. It refuses a roll whose state it cannot explain (§4) and clears the leftovers of an interrupted promote of the same roll.
3. It sorts the shots. A shot marked keep is kept. Every other shot is not kept: an undecided shot, and a shot that holds a `reject` from a release before [ADR-0013](adr/0013-keep-or-nothing.md). `--keep-all` keeps every shot whatever its decision. A roll with no kept shot stops here unless `--keep-nothing` confirms it (§2.2).
4. It copies every file of every kept shot, sidecars and unknown file types included, from `00_inbox/<roll>/` to `20_outbox/.staging/<roll>/`, keeping relative paths and modification times. The copies are writable.
5. It checks each source file against the catalogue's SHA-256 while copying, then reads each copy back and checks it again. A source file that is missing or no longer matches stops the promote with an error that names the file. The staging folder is removed, nothing reaches the outbox and the roll stays under review.
6. It logs a `promote_approving` event that holds `keep_all`, `keep_nothing` and the rule for an undecided shot (`"undecided": "not_kept"`), and sets the roll to `approved`, both in one transaction. From here decisions are frozen: the catalogue refuses a decision on an approved roll.
7. It reads the decisions again. The review app stays in use while the copy runs, so a decision can change after step 3. When the kept shots are not the ones it copied, it removes the staging folder and copies again from the frozen decisions. Then it writes the stars of the rated keepers into the staging folder as XMP sidecars (§2.3). The stars are frozen with the decisions.
8. It renames the staging folder to `20_outbox/<roll>/` in one step.
9. It checks the outbox folder against the frozen decisions. Every file of every kept shot must be there, and every sidecar of §2.3 with the bytes promote writes, and no file of a shot that is not kept may be. Otherwise it stops and writes no `READY` (§4).
10. It moves the kept shots' files to stage `promoted` and every other shot's files to stage `rejected`, in one catalogue transaction (`Catalogue.move_roll_files`, [catalogue.md](catalogue.md) §3). Either every file moves or none does, and the review app's reads wait for one commit, not one per shot ([#56](https://github.com/johnmathews/image-roll/issues/56)). Those files stay in the inbox until the roll is closed (§14).
11. It logs a `roll_promoted` event and writes `READY` in the outbox folder, last. Only a nudge follows: a short-lived dot file made and removed in `20_outbox/` itself, so the upload path unit sees the marker (§3.1).
12. When a rated keeper holds an XMP sidecar of its own, its message names the shot and says Immich gets no stars for it (§2.3). Its message always states how many shots are not kept: "40 shots are not kept: once the upload is recorded and the roll is closed, their files are set aside in `<root>/_rejected/<roll>` and deleted 14 days later.", or "Every shot is kept." Forgetting to mark a shot deletes it after 14 days, so the count is said before anything is uploaded.

`READY` exists only when the catalogue already records the roll as approved, every stage change is logged, and the folder holds the shots the roll was approved with. The decisions the roll was approved with decide what is uploaded. The contents of the outbox folder never decide a shot's stage.

The copy in step 4 comes before the approval so that a source file that fails its check leaves the roll under review, where its shot's keep can still be cleared. Nothing reaches the outbox before the approval.

Special cases:

1. **No shot marked keep, or a roll with no shots.** Promote refuses the roll until `--keep-nothing` confirms it (§2.2). A roll nobody has reviewed is such a roll.
2. **Run twice.** On a roll that is already `approved`, `uploaded`, `nothing_kept` or `closed`, promote changes nothing, says so and exits 0. An approved roll whose promote was interrupted is finished instead (§4).

### 2.1 One promote of a roll at a time

Promote holds an exclusive `flock` on the file `.promote-<roll>.lock` for its whole run. The file sits beside the catalogue database, which is `10_cull/` unless `IMAGE_ROLL_CATALOGUE_DB` moves the database. `Settings.promote_lock` gives the path.

1. A second promote of the same roll does not wait. The command prints "another promote of this roll is running" and exits non-zero. The review API answers 409 with the code `promote_running`. Neither changes anything.
2. The lock keeps apart two commands, two requests, and a command and a request. Promotes of different rolls do not block each other.
3. The kernel releases the lock when its process ends, however it ends. A promote that died holds nothing.
4. Promote removes the lock file on its way out. A file left by a killed process locks nothing and the next promote reuses it.

### 2.2 A roll with no kept shot

A roll with no shot marked keep, or with no shots, sends nothing to Immich, and every file of it would be deleted. Promote does not finish such a roll unasked: a promote of a roll nobody has reviewed would otherwise delete the whole roll. No other share of a roll asks twice.

1. `image-roll promote <roll>` on such a roll prints an error, exits 1 and changes nothing. The roll stays under review. The error names the command that confirms, `image-roll promote <roll> --keep-nothing`, and `--keep-all`.
2. With `--keep-nothing` promote makes no outbox folder and no `READY`. It sets the roll to `approved`, moves every file to stage `rejected` in one transaction, logs a `nothing_to_upload` event and sets the roll to `nothing_kept`. Nothing reaches Immich. The files stay in the inbox until the roll is closed (item 7).
3. `--keep-nothing` confirms decisions. It clears no keep. On a roll under review with a shot marked keep, promote prints an error, exits 1 and changes nothing. `--keep-all` and `--keep-nothing` cannot be given together.
4. The review API's approve works the same way: `409 no_shot_kept` without the confirmation, and the body `{"keep_nothing": true}` to confirm ([api.md](api.md) §4.9).
5. A decision can change while the copy runs (step 7). When that leaves no kept shot and the run had no `--keep-nothing`, promote stops with the roll `approved`, nothing in the outbox and no stage changed. The decisions are frozen by then, so the roll cannot go back to review. `image-roll promote <roll> --keep-nothing` confirms it. Until then the originals stay in the inbox.
6. The other way round, a shot kept during a run that had `--keep-nothing` is promoted as usual: the flag never removes a kept shot.
7. **What happens to the roll next.** `nothing_kept` means no shot was kept and the reviewer confirmed it. No upload is due, so the roll is ready to close at once. The close moves the whole folder to `_rejected/<roll>/` and sets every file aside, and the files are deleted 14 days later (§14). Promote does not close the roll itself. The daily sweep does (§15), and so do the next `image-roll upload --all-ready` run and `image-roll close <roll>`.

### 2.3 Stars in the outbox

A kept shot can carry 1 to 5 stars ([catalogue.md](catalogue.md) §4, item 9). Promote hands them to Immich as XMP sidecars ([ADR-0022](adr/0022-star-ratings-ride-on-keep.md)). The code is `image_roll.catalogue.xmp`, which the archive reads too.

1. **Which files.** Each RAW, rendered and video file of a kept shot with stars gets a sidecar. A Live Photo's video gets none: Immich stores it as a hidden part of the photo. A sidecar or a file of an unknown type gets none. A shot with no stars gets none.
2. **The name.** `<file>.<ext>.xmp` beside the file, for example `DSCF0001.RAF.xmp` and `DSCF0001.JPG.xmp`. immich-go v0.32.0 looks for that name first and for `<stem>.xmp` second, and sends the first it finds with the file as Immich's `sidecarData` ([`adapters/folder/run.go`](https://github.com/simulot/immich-go/blob/v0.32.0/adapters/folder/run.go), [`immich/upload.go`](https://github.com/simulot/immich-go/blob/v0.32.0/immich/upload.go)). Immich prefers the same name ([XMP sidecars](https://docs.immich.app/features/xmp-sidecars)).
3. **The content.** A fixed XMP packet that holds only `xmp:Rating`. exiftool reads it back as the rating and validates it. immich-go parses it without an error: a sidecar it cannot parse is an `ERROR` in its log, which would fail the upload (§7).
4. **A camera's own sidecar wins.** A shot that holds a catalogued `.xmp` gets no generated sidecar. immich-go would send ours and drop the camera's, and merging the stars into the camera's copy would change a catalogued file whose checksum the outbox, the archive and the close check. Such a shot reaches Immich without stars. The message names up to five of them and says to set their stars in Immich, and `roll_promoted` lists them (§10). An `.aae` does not count.
5. **Never over another file.** Promote writes each sidecar into the staging folder only, after the copy, with a create that fails when the name is taken. Nothing is written in `00_inbox/`.
6. **Not catalogued.** A generated sidecar has no row in the catalogue and no stage. Promote and the archive recognise one by its name, `<a kept file's path>.xmp`, and its exact bytes. A file at such a name that holds other bytes, is a link or cannot be read is not one: promote refuses it as a stranger (§4), and the archive leaves it in `30_done/<roll>/` and names it. The checksum check never asks Immich about a generated sidecar (§7.2), and the archive deletes it (§13.8).

## 3. Markers

An outbox roll folder holds one marker file at most, except in the cases the second table lists.

| Marker | Written by | Means |
| --- | --- | --- |
| `READY` | promote, as its last step | the roll is approved and complete. The systemd path unit starts an upload |
| `UPLOADING` | upload, by renaming `READY` (or `FAILED` on a retry) before immich-go starts | an upload is running, or it died without finishing. The file holds the start time and the process id |
| `FAILED` | upload, when an attempt fails, or when a run stops before it reaches a roll that was due | the roll waits for a person. After an attempt the file holds the reason, immich-go's exit code, the last lines of its stderr and the log path. For a roll the run never reached it says the upload was not attempted, why the run stopped and the `--retry` command |
| `UPLOADED` | upload, after immich-go exits 0 with a clean log (§7) and before the folder moves to `30_done/` | immich-go uploaded the roll and the catalogue does not record it yet. The file holds the finish time, the log path, the files immich-go left out (§7.1), the files the checksum check found Immich lacks (§7.2) and the command that finishes the record. Upload removes it last, once the catalogue records the upload. It is the only proof of an upload that the next run accepts |

A folder with no marker belongs to a promote that did not finish.

When a folder holds more than one marker, the first of `UPLOADED`, `READY`, `FAILED`, `UPLOADING` counts:

| Markers | How it arises | What upload does |
| --- | --- | --- |
| `UPLOADED` beside any other | a clean upload whose folder could not move to `30_done/` (`FAILED` is beside it), or a crash right after `UPLOADED` was written | finishes the record. immich-go does not run again |
| `READY` beside `FAILED` or `UPLOADING` | a person added `READY` to ask for a new attempt, or a run died between writing `FAILED` and removing `READY` | uploads the roll as a retry and removes the older marker |

The systemd path unit starts the upload service for as long as any `READY` exists. Upload therefore takes `READY` away from every roll a real run was due to upload, whether the roll uploads, fails or is never reached (§8). That holds for a `READY` beside another marker too. A dry run renames no marker.

### 3.1 How the path unit sees `READY`

1. `image-roll-upload.path` holds `PathExistsGlob=<root>/20_outbox/*/READY`. systemd watches the deepest folder of that path that exists, which is `20_outbox/` itself. It checks the glob when the path unit starts, when the service it starts goes inactive, and on any event on the watched folder: a name created or moved into it, or the folder itself moved or deleted. systemd v252 also counted a change to the folder's times or mode (`IN_ATTRIB`); v257 does not.
2. A `READY` created inside a roll folder triggers none of these. The rename of the roll folder into the outbox does, but it comes before `READY`, so the check it causes finds no marker. Before the fix an approved roll therefore waited until something else started the upload ([#43](https://github.com/johnmathews/image-roll/issues/43)).
3. Promote nudges the path unit right after it writes `READY`: it makes a file named `.nudge-<random>` in `20_outbox/` and removes it at once. The creation raises the event, and the check then finds the marker. A nudge that fails does not fail the promote: promote logs a warning and `image-roll-upload.timer` starts the upload.
4. A rerun of promote on a roll that holds `READY` nudges again. That covers a crash between `READY` and the nudge.
5. A `.nudge-` file that a crash leaves behind is harmless. The path unit's glob does not match a dot name, the upload's scan passes over dot entries, and every other reader of the outbox opens `20_outbox/<roll>/` by name. Remove it by hand when convenient.
6. `image-roll-upload.timer` starts the upload service every 15 minutes from 09:00 to 23:45, host time, whatever the path unit saw. It does not run from midnight to 09:00, the quiet hours, so the dataset's disks can spin down at night; the path unit still starts an upload at any hour, because it reads nothing while it waits. A boot starts no run: the next quarter hour outside the quiet hours does. A run with nothing ready skips every folder without `READY` with one line each, retries no `FAILED` roll and starts no immich-go (§5). systemd never runs the service twice at once.
7. A `READY` written by hand raises no event the path unit sees. Start the service after it: `touch <root>/20_outbox/<roll>/READY`, then `sudo systemctl start image-roll-upload.service`. Without that the timer starts the upload at its next run: within 15 minutes between 09:00 and 23:45, and at 09:00 for a `READY` written from midnight to 09:00.
8. `tests/promote/test_upload_trigger.py` reproduces the watch with real inotify on Linux: it puts the mask systemd v252 and v257 share on the outbox, checks the glob after each batch of events, and shows that a promote with no nudge, or with a change to the folder's times as the nudge, never leads to a match. No test runs systemd itself ([runbook.md](runbook.md) §8).

## 4. Promote crash points

Running `image-roll promote <roll>` again recovers every case. A run that finishes an approved roll reads `keep_all`, `keep_nothing` and the rule for an undecided shot from the roll's last `promote_approving` event, so it keeps the same shots as the run that approved the roll and asks for no second confirmation.

**A roll approved by a release before ADR-0013 keeps what it kept.** That release kept every shot that was not rejected and wrote no `undecided` entry. An approving event without the entry, and an approved roll with no approving event, are therefore finished under the earlier rule: undecided shots are kept, and only a stored `reject` is not. The event's old key `reject_all` is read as `keep_nothing`. Past promote, every step reads the files' stages and never a decision, so a roll that is `uploaded`, `nothing_kept` or `closed` is not affected at all. `tests/retention/test_built_before.py` and `tests/promote/test_keep_or_nothing.py` hold this.

| Crash | State left behind | The next run |
| --- | --- | --- |
| while copying, or at any point before the roll is approved | a partial or complete `20_outbox/.staging/<roll>/`. Nothing in the outbox. Roll still under review, so decisions may change | clears the staging folder and starts again from the decisions as they are then |
| after the roll is approved, before the rename | roll `approved`. A staging folder, which may match older decisions. Nothing in the outbox. No stage changed | copies again from the frozen decisions, renames and finishes |
| after the rename, before `READY` | `20_outbox/<roll>/` with no marker. Either every stage change is made or none is: one transaction makes them all | checks the folder: every file of a kept shot is there and reads back with its checksum, every sidecar of §2.3 is there with its bytes, and nothing else is there. Then it makes the stage changes if they are not made and writes `READY` |
| the same, and a kept file or a sidecar of §2.3 is missing from the folder or damaged | as above | removes the folder, logs `promote_restarted`, copies again from the inbox, writes the sidecars again and finishes |
| after `READY`, before or during the nudge | `READY` written. The path unit may not have seen it, and a `.nudge-` dot file may be left in `20_outbox/` (§3.1) | says the roll is already promoted and nudges again, which starts the upload. Without a rerun the timer starts it at its next run (§3.1 item 6) |
| in the confirmed nothing-kept case (`--keep-nothing`), after the roll is approved | no outbox folder. Every file at `inbox`, or every file at `rejected`: one transaction moves them all | makes the stage changes if they are not made and sets the roll to `nothing_kept`, with or without the flag |
| the last keep cleared while the copy ran, with no `--keep-nothing` | roll `approved`. No outbox folder. Every file at `inbox` | stops with the same error until it is run with `--keep-nothing` (§2.2) |

A source file that fails its check after the approval (step 7) stops the promote with the roll `approved` and nothing in the outbox. The error says so. Restore the file and run promote again.

Promote refuses, and deletes nothing, when the state fits none of these:

1. a roll still under review with a file at any stage but `inbox`: the catalogue moves no file before the approval,
2. a roll still under review whose outbox folder holds a marker, or holds a file the roll does not have that is not a sidecar of §2.3,
3. an approved roll whose unmarked outbox folder holds a file of a shot that is not kept, or a file the roll does not have that is not a sidecar of §2.3,
4. an approved roll with a file at `promoted` or `uploaded` and no folder in the outbox or in `30_done/`. Files at `rejected` alone are no conflict: a promote that kept nothing and stopped before the roll became `nothing_kept` leaves them (the table above),
5. an outbox folder that lost a file of a kept shot between the rename and the check of step 9. The error names the files. The next run copies them again from the inbox.

A roll still under review can also hold an unmarked `20_outbox/<roll>/` whose every file is a file of the roll or a sidecar of §2.3. Promote removes that folder, logs `promote_restarted` and starts again.

## 5. What upload does

For one roll:

1. It checks the roll is approved and its outbox folder holds `READY`. With `--retry`, `FAILED` and `UPLOADING` are accepted too. A folder that holds `UPLOADED` goes straight to step 6: its upload already finished.
2. It renames the marker to `UPLOADING` and removes any other `READY` or `FAILED`. This happens before immich-go starts, so the path unit cannot start a second run for the same roll.
3. It runs immich-go (§6) and waits. There is no timeout.
4. It judges the result (§7). After a clean run it asks Immich, by SHA-1 checksum, whether it holds each kept file it sent (§7.2).
5. On success it writes `UPLOADED` in the folder, with the files immich-go left out and the files the check found Immich lacks, and removes `UPLOADING`.
6. It renames the folder to `30_done/<roll>/` and moves the promoted files to stage `uploaded`. Then one transaction records the files immich-go left out and the files the check found Immich lacks as not in Immich, logs `upload_succeeded` and sets the roll to `uploaded` (§7.1, §7.2). It removes `UPLOADED`.
7. It archives the roll (§13): each kept file moves from `30_done/<roll>/` to `library/YYYY/MM/DD/` and its stage becomes `archived`. `30_done/<roll>/` is removed once it is empty. The success message says how many files were archived and names the day folders.
8. It closes the roll (§14): it reads every kept file back from `library/`, removes the kept files' inbox copies, renames what is left of `00_inbox/<roll>/` to `_rejected/<roll>/` and sets those files aside. The roll is then `closed`. The success message says how many files were set aside, where, and when they are deleted.
9. On a failed upload, a failed check included, it writes `FAILED`, removes `UPLOADING`, logs `upload_failed`, prints immich-go's stderr and exits non-zero. The files stay at stage `promoted` and the folder stays in the outbox. Nothing is archived and the roll is not closed.

`30_done/<roll>/` is a stop on the way: it exists from the end of a clean upload until the archive has moved its last file out.

Upload records a roll as uploaded only when its folder holds `UPLOADED`. A folder in `30_done/` without it is refused, whoever moved it there: the error gives the `mv` command that puts the folder back and the upload command to run after it.

`--all-ready` first finishes the record of every roll whose folder holds `UPLOADED`, in the outbox or in `30_done/`. It then finishes the archive of every roll the catalogue records as `uploaded` whose folder is still in `30_done/`: an archive that stopped, or a roll uploaded by a release that had no archive. It then closes every roll the catalogue records as `uploaded` or `nothing_kept` whose files are all `archived` or `rejected`: a close that stopped, and a roll that was confirmed as having nothing kept. It finds those rolls by their state in the catalogue, because such a roll has no folder in `30_done/`. It then takes every folder in `20_outbox/` that holds `READY`, in name order. A failing roll does not stop the others, and the command exits non-zero if any roll failed, any record could not be finished, or any archive or close stopped. Folders marked `FAILED` or `UPLOADING` with no `READY`, and folders with no marker, are skipped with one line each. Folders whose name starts with a dot (`.staging`, `.logs`) are ignored. With no ready roll the command says so.

`--dry-run` passes `--dry-run` to immich-go, makes no checksum check and changes nothing: no marker is renamed, no stage changes, no folder moves, nothing is archived, no roll is closed and no event is logged. It writes a log file only. A dry run of a roll that holds `UPLOADED`, or whose folder is in `30_done/`, runs nothing and says how to finish the record.

Run twice: on a roll that is `closed`, upload changes nothing, says so and exits 0. On a roll that is `uploaded` and not yet closed, it removes an `UPLOADED` file that an interrupted run left in `30_done/<roll>/`, finishes the archive and closes the roll. In both cases its message names the files not in Immich, read from the catalogue (§7.1 item 8). On a `nothing_kept` roll it says there is nothing to upload and closes the roll. immich-go does not run again in any of these cases. A folder for such a roll that still sits in the outbox is refused, and a `READY` in it becomes `FAILED`.

## 6. The immich-go command

```
IMMICH_GO_UPLOAD_API_KEY=<key> \
<immich-go> upload from-folder --server=<url> --no-ui --pause-immich-jobs=false \
    --manage-raw-jpeg=StackCoverJPG --tag=image-roll/<roll> --log-file=<log> --log-type=JSON \
    [--dry-run] <root>/20_outbox/<roll>
```

1. `<immich-go>` is `IMAGE_ROLL_IMMICH_GO`, `<url>` is `IMAGE_ROLL_IMMICH_SERVER` and `<key>` is `IMAGE_ROLL_IMMICH_API_KEY`.
2. The API key travels in the environment variable `IMMICH_GO_UPLOAD_API_KEY`, which immich-go v0.32.0 reads in place of `--api-key`. A command line is visible to every user on the host through `ps`. The key appears in no output, marker file, event or error message. Upload replaces it with `***` in anything it shows from immich-go, stderr and log entries alike, before it cuts a long line to length. No part of the key is left at a cut.
3. `<log>` is `<root>/20_outbox/.logs/<roll>_<UTC time>.log`, outside the roll folder because immich-go scans that folder. Each attempt gets a new file. A dry run's log name ends in `_dry-run.log`.
4. `--log-type=JSON` makes every log line one JSON object with a `level` field, for example `{"time":"…","level":"ERROR","msg":"Can't create stack","error":"…"}`.
5. immich-go's stdout is discarded: without a terminal it prints a progress line twice a second. Upload keeps the last 200 lines of its stderr and shows the last 20 in the error and in `FAILED`.
6. immich-go masks the key in its own log file and leaves the last four characters readable.
7. `--tag=image-roll/<roll>` tags every asset the upload adds with its roll, so the roll can be found in Immich and cleared out of it ([ADR-0018](adr/0018-every-upload-is-tagged-with-its-roll.md), [runbook.md](runbook.md) §7.8). An asset Immich already held gets no tag. immich-go treats one in Immich's trash as held, and it stays in the trash. A test Immich 3.4.2 showed this on 2026-12-14. The checksum check records such a file as not in Immich (§7.2).
8. immich-go also reads a file named `immich-go.toml`, `.yaml` or `.json` from its working directory when one exists. The flags above take precedence over it.

## 7. What counts as success

An upload succeeds only when all of these hold ([ADR-0006](adr/0006-an-upload-succeeds-only-with-a-clean-log.md)). Upload writes `UPLOADED` only then:

1. immich-go exits 0.
2. The log file exists and holds at least one entry.
3. Every line of the log is a JSON object with a `level`.
4. No entry has a level of `ERROR` or higher.
5. Immich answers the checksum check (§7.2).

Anything else is a failure, an unreadable log included. Upload reads the log line by line.

Entries at `WARN` do not fail the upload. Stage `uploaded` means the roll's upload finished cleanly. It does not mean Immich holds every file: a file immich-go left out (§7.1) is recorded as not in Immich, and so is a file the checksum check does not find there (§7.2). Upload counts any other warning and mentions it with the log.

### 7.1 Files not in Immich

immich-go exits 0 after it leaves a file out, so upload reads each such file from the log and records it ([ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md)).

1. **Left out** is an entry at `WARN` whose `msg` is in `NOT_ACCEPTED_MESSAGES` in `src/image_roll/upload/immich_go.py`: the names of immich-go v0.32.0's file events for a file it did not upload (`internal/fileevent/fileevents.go`). They cover a file type it does not know or support, a banned name, a filtered-out file, a second copy in the same folder and a file not selected. The entry names the file in `file`, as `<roll folder>:<path in the folder>`. The real run of 2026-12-13 against Immich 3.4.2 logged `{"level":"WARN","msg":"discovered unknown file","file":"<roll>:NOTES.TXT","reason":"useless file"}` and exited 0.
2. **In Immich** is every other file of the roll that the checksum check finds in Immich (§7.2): an uploaded file, and a file Immich already holds. immich-go logs a duplicate of an asset on the server (`server has duplicate`, `discarded server better`) at `INFO`. It counts as in Immich only when Immich holds its exact bytes.
3. image-roll's own marker files (`UPLOADING` and the others of §3) are logged as left out too. They are never files of the roll.
4. Upload matches each name to a file of the roll by its path in the roll. A name that matches no file of the roll is said in the message and kept in the event as `left_out_not_in_roll`. Nothing is recorded for it.
5. Once the files are at stage `uploaded`, `Catalogue.record_upload` sets each left-out file's `not_in_immich` to what the log said (the `msg`, and the `reason` when the entry gives one), logs `upload_succeeded` and sets the roll to `uploaded`, all in one transaction ([catalogue.md](catalogue.md) §12). The fact stays with the file. Nothing reads the log for it again.
6. A clean run writes the left-out entries into `UPLOADED` before the folder moves. A later run that finishes the record (§9) records the same files from that list. An `UPLOADED` written before this list existed has none: that run reads the log the marker names. When the log can no longer be read, it says that which files immich-go left out is not known, and the checksum check (§7.2) asks Immich about every kept file but the sidecars.
7. The stages do not change. A file not in Immich moves to `uploaded`, is archived into `library/` with the other kept files (§13), and the close removes its inbox copy once its `library/` copy reads back (§14).
8. The success message names the files not in Immich, the first ten with what the log or the check said and then a count, and says what to do: each is in `library/` with the roll's other kept files, and one that belongs in Immich is uploaded from there by hand. When the archive or the close stops, the error names them after its own message and hint, in the run that recorded them and in every later `image-roll upload <roll>` that stops there. It says where each file is: in the library, or in the inbox while it is not archived. A run that finds the roll already uploaded, closed or not, names them too. The error and these later runs read the catalogue, whose record is never cleared, so they say that the files *were not* in Immich when the upload was recorded: one that a person has uploaded since is still named. A dry run of a roll that is uploaded and not closed does not: the run that finishes the roll does. A dry run of any other roll names the files an upload would leave out. The review API lists them on the roll ([api.md](api.md) §4.2.2).
9. `upload_succeeded` also carries `files_not_accepted`: how many files the log names as left out, the roll's files and any others.

### 7.2 The check in Immich by checksum

The log's list of message names (§7.1) cannot catch a skip under a name it lacks. So after a clean run, before it writes `UPLOADED`, upload asks Immich whether it holds each file ([ADR-0019](adr/0019-in-immich-needs-a-checksum-match.md)). The code is `image_roll.upload.immich_check`.

1. **Which files.** The roll's files at `promoted`, read from the outbox folder, except the files the log lists as left out (they are recorded already) and sidecars (`.xmp`, `.aae`): immich-go attaches a sidecar to its image, so Immich holds no asset with its checksum. The sidecars promote writes for stars (§2.3) are not the roll's files, so the check never asks about them either.
2. **The request.** `POST <IMAGE_ROLL_IMMICH_SERVER>/api/assets/bulk-upload-check`, header `x-api-key: <IMAGE_ROLL_IMMICH_API_KEY>`, body `{"assets": [{"id": "<file id>", "checksum": "<SHA-1, hex>"}]}`, 500 files a request. The key needs the `asset.upload` permission, which an upload key has. Each request waits 30 seconds at most and follows no redirect.
3. **The answer.** `{"results": [{"id", "action", "reason", "assetId", "isTrashed"}]}`, one result for each file asked about. `action: reject` with `reason: duplicate` means Immich holds the file.
4. **Not in Immich.** A file Immich does not hold (`accept`, or `reject` for another reason) is recorded as not in Immich with the reason `not found in Immich by checksum`. A file Immich holds only in its trash (`isTrashed: true`) gets `in Immich's trash`. The record is §7.1's: the same transaction, the same `not_in_immich` column, the same summary and review API list. `UPLOADED` carries these files too, so a later run that finishes the record records the same ones.
5. **A check that cannot run** fails the attempt like any upload failure (§8): no answer, a timeout, a status other than 2xx (a redirect included), or an answer that is not one result for each file asked about. A kept file that cannot be read for its checksum fails it too. The roll gets `FAILED` with the reason, the folder stays in the outbox, the files stay at `promoted` and nothing is recorded. The message says the check failed and that a retry is safe: immich-go skips what Immich holds. A message never holds the API key, and the server address is shown without any `user:password@`.
6. **A record finished later.** A run that finishes the record from an `UPLOADED` that carries the check's list (§9) does not ask again. An `UPLOADED` written before this check existed carries no list, and neither does one whose list of files left out cannot be read: that run checks the files in `30_done/<roll>/` first. If the check cannot run there, it records nothing, leaves `UPLOADED` in place and says to run `image-roll upload <roll>` again once Immich answers. immich-go does not run again.
7. A dry run makes no check: immich-go uploaded nothing, so every new file would read as not in Immich.
8. The check reads every kept file once more, from the outbox. On a large roll that is minutes, not seconds.

## 8. Failure and retry

1. A failed roll stays in the outbox with `FAILED`. Nothing retries it automatically.
2. `image-roll upload <roll>` on a `FAILED` roll skips it, prints the reason and exits non-zero. `image-roll upload <roll> --retry` uploads it again. immich-go skips files Immich already has.
3. A roll left with `UPLOADING` is treated the same way. Check that no upload is running (`pgrep immich-go`), then use `--retry`.
4. A `READY` file added by hand to a `FAILED` or `UPLOADING` folder asks for the same retry: `touch 20_outbox/<roll>/READY`, then `sudo systemctl start image-roll-upload.service`. The path unit does not see a `READY` made inside a roll folder (§3.1). Without the start the timer starts the upload at its next run (§3.1 item 6). The attempt removes the older marker. Check that no upload is running first.
5. A checksum check that cannot run (§7.2 item 5) is a failed attempt like any other. Once Immich answers, `--retry` runs immich-go again, which skips the files Immich holds, and checks again.
6. A missing server address, API key or immich-go binary is a failed attempt like any other. The roll gets `FAILED` with the reason. The error names `IMAGE_ROLL_IMMICH_SERVER`, `IMAGE_ROLL_IMMICH_API_KEY` or `IMAGE_ROLL_IMMICH_GO`.
7. `READY` never survives a real upload of a roll that did not succeed. Whatever stopped it (a roll the catalogue does not know, a locked catalogue, a folder already in `30_done/`), the marker becomes `FAILED` holding the error.
8. A clean upload whose folder cannot move to `30_done/` is a failed attempt too. The folder keeps `UPLOADED` beside `FAILED`. Once the cause is fixed, `image-roll upload <roll>` moves the folder and finishes the record. immich-go does not run again.
9. A folder in `30_done/` that holds no `UPLOADED` is never recorded as uploaded. This covers a failed roll that a person moved there. The error gives the `mv` command that puts it back in the outbox. A folder with `FAILED` or `UPLOADING` then takes `image-roll upload <roll> --retry`. A folder with no marker takes `image-roll promote <roll>`, which checks it and writes `READY`.
10. The command fails closed in the same way when it stops before or between rolls: the catalogue cannot be opened, the outbox cannot be read, or the command's output closes. Each roll that was due in the run and still holds `READY` gets `FAILED`. The file says the upload was not attempted, gives the reason and the `image-roll upload <roll> --retry` command. The command names the rolls it marked on stderr and exits non-zero. For `--all-ready` the rolls due are the ones that held `READY` or `UPLOADED` when the run started. For `upload <roll>` it is that roll only.
11. A dry run that stops the same way exits non-zero and renames nothing.

## 9. Upload crash points

| Crash | State left behind | The next run |
| --- | --- | --- |
| while immich-go runs, or during the checksum check (§7.2) | `UPLOADING` in the outbox folder. Roll `approved`, files `promoted` | `image-roll upload <roll>` skips it and says why. `--retry` uploads again |
| after immich-go finished cleanly, before the folder moved | `UPLOADED` in the outbox folder, perhaps beside `UPLOADING`. Roll `approved` | `image-roll upload <roll>`, or the next `--all-ready` run, moves the folder and finishes the catalogue changes. immich-go does not run again |
| after the folder moved to `30_done/`, before the roll is `uploaded` | `30_done/<roll>/` holding `UPLOADED`. Roll `approved`. Some files may be at `uploaded` | the same command finishes the catalogue changes and removes the marker. A change already made is not made or logged twice |
| after the roll is `uploaded`, before `UPLOADED` is removed | `30_done/<roll>/` holding `UPLOADED`. Roll `uploaded`. Nothing archived | the same command removes the marker and archives the roll. `image-roll archive <roll>` does the same |
| during the archive | roll `uploaded`. Each kept file is in `30_done/<roll>/`, in `library/`, or in both (§13.6) | `image-roll upload <roll>`, `image-roll archive <roll>` or the next `--all-ready` run finishes it |
| during the close | roll `uploaded` or `nothing_kept`. Every kept file is whole in `library/`. The inbox roll is whole, or lacks some kept files, or is already at `_rejected/<roll>/` (§14.2) | `image-roll upload <roll>`, `image-roll close <roll>` or the next `--all-ready` run finishes it |
| the run stops before or between rolls with an error it can report (catalogue cannot be opened, outbox unreadable, output closed) | every roll that was due and not reached holds `FAILED` ("was not attempted"). Rolls already uploaded stay uploaded. Catalogue unchanged for the rolls not reached | fix the cause, then `image-roll upload <roll> --retry` for each |
| the process is killed, or the host loses power, before it reaches a roll | that roll still holds `READY`. Catalogue unchanged | the path unit checks its glob again when the service ends, and after a power cut when it starts at boot, and starts the service again. The roll uploads |

The path unit starts no run for a roll that holds only `UPLOADED`, for a roll whose archive or close stopped, or for a `nothing_kept` roll: it watches `READY`. The timer's next `--all-ready` run finishes the roll (§3.1 item 6), and so does a run that any `READY` starts or `image-roll upload <roll>`. Until then the review app shows a roll that holds `UPLOADED` as uploading and gives that command. `image-roll close <roll>` finishes a roll whose close stopped and a `nothing_kept` roll.

A fault in image-roll itself (any other error) is handled the same way: the rolls that were due and still hold `READY` are marked `FAILED` naming the error, and the command then ends with its traceback.

## 10. Events

Every stage and roll-state change is a `stage_changed` or `roll_state_changed` event written by `Catalogue` ([catalogue.md](catalogue.md) §5). Promote and upload add these facts with `record_event`:

| Action | Actor | Detail |
| --- | --- | --- |
| `promote_restarted` | `promote` | which leftover folders were cleared: `staging`, `outbox` or both |
| `promote_approving` | `promote` | `keep_all`, `keep_nothing` and `"undecided": "not_kept"`. An event of a release before ADR-0013 holds `keep_all` and `reject_all` and no `undecided` (§4). Logged in the transaction that sets the roll to `approved`, so an approval that stopped leaves none. A run that finishes the promote reads it |
| `roll_promoted` | `promote` | `shots_promoted`, `shots_not_kept`, `files`, `keep_all`, the outbox path, `sidecars_written` (how many sidecars of §2.3 the folder holds) and `stars_not_sent` (the keys of the rated keepers that hold an XMP of their own, §2.3 item 4) |
| `nothing_to_upload` | `promote` | `shots_not_kept`, and `keep_nothing`, which is always true: the roll was closed on a confirmation (§2.2) |
| `upload_started` | `upload` | the log path, whether it is a retry |
| `upload_failed` | `upload` | the reason, the exit code, the log path |
| `upload_succeeded` | `upload` | the log path, the warning count, `files_not_accepted` (how many files the log names as left out), the file count, the `30_done` path, `left_out_not_in_roll` (names the log gives that are no file of the roll), `files_checked` (how many files the checksum check asked Immich about, §7.2), `not_found_by_checksum` (how many of them Immich lacks or holds only in its trash) and `not_in_immich` (each file recorded as not in Immich: its id, its path and what the log or the check said, §7.1, §7.2). Written by `Catalogue.record_upload` in the transaction that sets the roll to `uploaded`. When a later run finishes the record of an earlier upload, the warning count is null and the log path is the one `UPLOADED` names. `files_not_accepted` is null too when that run could not tell which files were left out (§7.1 item 6). |
| `roll_archived` | `archive` | `files` (how many of the roll's files are archived), `folders` (the day folders under `library/` that hold them), `library` (the library's path), `done_removed` and `sidecars_removed` (how many sidecars of §2.3 this run deleted from `30_done/<roll>/`). Logged by each run that finished part of the archive (it archived a file, removed a leftover `30_done` copy or a sidecar of §2.3, or removed the folder), after every kept file is archived. A run that changes nothing logs nothing. Each file's own move is a `stage_changed` event by `archive` whose detail holds `library_path` |

| `roll_closed` | `close` | `keepers_verified`, `inbox_copies_removed` (by this run), `files_set_aside`, `set_aside` (the `_rejected/<roll>` path, or null), `rejects_missing` and `unlisted` (lists of paths, §14.3), and `previews_removed`. Logged once, after the catalogue closed the roll. Each file's own move to `set_aside` is a `stage_changed` event by `close` |

A roll marked `FAILED` without an attempt gets no event: the usual cause is a catalogue that cannot be opened.

## 11. Not verified

No real immich-go binary and no Immich server took part in any test. A fake `immich-go` script stands in, and a fake Immich on a local port answers the checksum check. These points are open.

| Open point | Check that settles it |
| --- | --- |
| The command line, the `IMMICH_GO_UPLOAD_API_KEY` variable and the JSON log shape. They come from reading immich-go v0.32.0's docs and source | upload a test roll to a test Immich user and read the log |
| Immich v4. immich-go v0.32.0 predates it. Stay on Immich 3.4.x | upload a test roll to a v4 test instance |
| RAF+HIF pairs. immich-go may not stack a RAW with an HEIF as it does with a JPEG | `immich-go upload from-folder --dry-run` on a real RAF+HIF pair ([runbook.md](runbook.md) §8) |
| Files immich-go leaves out (§7.1). One real run (2026-12-13, immich-go 0.32.0, Immich 3.4.2) confirmed `discovered unknown file` with the reason `useless file` for a text file and for the `UPLOADING` marker, the `file` field as `<roll folder>:<path>`, and exit code 0. The other names in `NOT_ACCEPTED_MESSAGES`, and the `INFO` names of a duplicate, come from reading the source: no real log has shown them. A skip under a name the list lacks is caught by the checksum check (§7.2) | upload a roll holding a banned name, a filtered file and a file Immich already holds, then compare the log with the roll's `not_in_immich` and with Immich's assets |
| The checksum check against a real Immich (§7.2). The request and answer shapes come from Immich's OpenAPI spec (4.0.0-rc.0 on `main`, read 2026-12-16). A test Immich answered it on the guest on 2026-12-26, in the trial of [runbook.md](runbook.md) §8. The Immich that holds John's photos has not. Two things rest on reading Immich's code: that a Live Photo's video, stored as a hidden asset, is found by its checksum, and that a trashed asset is answered with `isTrashed: true` | upload a test roll with a Live Photo, a RAW+JPEG pair and a file put in Immich's trash first, then read the roll's `not_in_immich` |
| Stars in Immich (§2.3). That immich-go v0.32.0 sends `<file>.<ext>.xmp` as `sidecarData` and parses the generated packet without an error comes from reading its source and running its parser's code on the packet. That Immich 3.4 reads `xmp:Rating` from it comes from Immich's docs. No run has shown how Immich shows the stars of a RAW+JPEG stack | upload a test roll with a rated RAW+JPEG pair and a rated single to a test Immich, and read each asset's rating |
| The promote lock on a network file system. The tests run two promotes at once, and a promote against the review API, on a local disk. `flock` over NFS or SMB depends on the mount | keep the catalogue on a local disk, which SQLite needs too, or run two promotes of a test roll on the real mount |
| Two uploads of one roll at once. The rename of `READY` keeps them apart, and only one of them wins it. `--retry`, or a `READY` added by hand, on a roll that is still uploading starts a second immich-go | check `pgrep immich-go` before either |
| The path unit and the timer under systemd. A Linux test reproduces the path unit's watch with inotify (§3.1); no test ran systemd. A roll left with `UPLOADED`, or with an archive that stopped, waits for the timer's next run (§9) | approve a roll on the host and watch the unit start within seconds ([runbook.md](runbook.md) §8), then stop an upload between its two steps and watch the timer's run finish it |
| The archive on the real dataset. Every archive test ran on one local disk. Three things depend on the mount: hard links (`link`), flushing a folder (`fsync` on a directory), and whether `30_done/` and `library/` are one file system. The archive falls back when a hard link is refused (§13.5) and stops with the `30_done` copy intact when a flush fails | archive a test roll on the NFS mount, read `library/` back with `sha256sum`, and repeat with `30_done/` and `library/` on two datasets |
| The close on the real dataset. Every close test ran on one local disk. Three things depend on the mount: whether `chmod` works (the close needs the inbox roll's folders writable to remove files from them, and makes `library/` files read-only), whether `00_inbox/` and `_rejected/` are one file system (the close renames, and stops when they are not), and whether a rename survives a power cut | close a test roll on the NFS mount, then check the modes under `library/` and that `_rejected/<roll>/` holds exactly the files not kept |

## 12. Calling from code

```python
from image_roll.promote.promote import promote_roll
from image_roll.upload.immich_go import upload_roll

with Catalogue.open(settings.catalogue_db) as catalogue:
    result = promote_roll(catalogue, settings, "2026-12-01_x100vi_01")
    result.status  # PromoteStatus.PROMOTED, NOTHING_TO_UPLOAD or ALREADY_PROMOTED
    result.roll.state  # approved, or nothing_kept after NOTHING_TO_UPLOAD
    result.outbox_path  # the roll's folder in the outbox, or None
```

Both functions raise `ImageRollError` subclasses with a message and a hint, and both pass the catalogue's own errors through (`UnknownRollError` for a roll that does not exist). `promote_roll` raises `PromoteError` (`SourceChangedError`, `CopyVerificationError`, `OutboxConflictError`, and `PromoteRunningError` when another promote of the roll holds its lock). `upload_roll(catalogue, settings, name, retry=False, dry_run=False)` raises `UploadError` (`UploadSkippedError`, `UploadFailedError`). A second `promote_roll` on the same roll, after the first has returned, returns `ALREADY_PROMOTED` and raises nothing. `scan_outbox(settings)` sorts the outbox folders into `ready`, `skipped` and `unrecorded` (the folders that hold `UPLOADED`), and lists the other roll folders in `30_done/` as `in_done`.

`UploadResult.not_in_immich` lists the paths in the roll of the files recorded as not in Immich, by the log or by the checksum check, or, after a dry run, the files an upload would leave out. A call that finds the roll uploaded lists them from the catalogue, as they were when the upload was recorded. When the archive or the close stops there is no result: the `hint` of the `ArchiveError` or `CloseError` ends with the files (§7.1 item 8). `files_not_accepted` is how many files the log names as left out (§7.1), and `None` when a run that finished an earlier upload's record could not tell (§7.1 item 6). It is 0 when the call neither ran immich-go nor finished an earlier upload's record.

`upload_roll` raises `ArchiveError` when the upload is recorded and the archive stops. It is an `ImageRollError` and not an `UploadError`: the upload did not fail. The archive has its own entry points in `image_roll.upload.archive` (§13.9). In the same way it raises `CloseError` when the roll is archived and the close stops (§14.7). `UploadResult.closed` says whether the roll is closed now, `files_set_aside` how many files this call set aside, and `close_warnings` what the close warned about (§14.2 steps 3 and 7). The command prints each warning on stderr. `UploadStatus.NOTHING_TO_UPLOAD` is the answer for a `nothing_kept` roll.

## 13. The archive

After a roll's upload is recorded, each kept file moves from `30_done/<roll>/` to `library/YYYY/MM/DD/`. Immich holds one copy of a keeper and `library/` holds the second ([ADR-0010](adr/0010-keep-only-the-keepers.md)). `Settings.library` is `<root>/library`.

The rule above every other: at every instant each kept file exists whole in `30_done/<roll>/` or in `library/`, and the archive never overwrites, changes or deletes a file in `library/`. The inbox roll is not read and not touched.

### 13.1 What is archived

1. The roll must be `uploaded`. A roll under review or `approved` is refused: its upload is not recorded. A `nothing_kept` roll has nothing to archive, and a `closed` roll is already archived. Both exit 0.
2. Every file at stage `uploaded` is archived: RAW, rendered, video, sidecar and unknown types alike. A file not in Immich (§7.1) is archived too, and keeps its `not_in_immich`. Files at `rejected` are not read.
3. A roll promoted with "keep everything" is archived whole. The archive reads a file's stage and never the shot's decision.

### 13.2 The day folder

1. The folder is the shot's capture date: `library/2026/12/01/` for a shot taken on 1 December 2026. Every file of a shot goes to that one folder, whatever its own metadata says: a RAW and its JPEG, a Live Photo's still and video, and their sidecars stay together.
2. The date is the date part of the shot's `capture_time` exactly as the catalogue holds it. That value is the camera's local wall-clock time with no time zone ([shots.md](shots.md) §3.1). The archive converts nothing: it applies no UTC offset and does not read the server's time zone. A shot taken at 23:59 goes to that day and one taken at 00:01 goes to the next, as the camera's clock read.
3. One limit follows from [shots.md](shots.md) §3.1 item 3. A video whose only timestamp is `QuickTime:CreateDate` is stored as written, and some cameras write UTC there. Such a video is filed by that date, which can be a day off the local date near midnight.
4. A shot with no capture time goes by its roll's date. That is the date that starts the roll's name (`2026-12-01_x100vi_01` gives 1 December 2026), which ingest sets to the earliest capture date in the roll, or to the day of the ingest when no file has a capture time ([ingest.md](ingest.md) §4). A roll whose name starts with no date uses the UTC date the roll was created.
5. The folder never depends on when or where the archive runs, so a rerun picks the same one.

### 13.3 The name

1. A file keeps its own name. The folders it had on the card (`DCIM/100_FUJI/`) are dropped.
2. **Same content already there.** When the name is taken in the day folder by a file with the same SHA-256, that file is the copy. The archive records it and, after that check, removes the `30_done` copy. This is how a rerun recognises its own earlier work.
3. **Different content there.** When the name is taken by a file with different content, every file of the shot that is not yet archived gets the same suffix before its first dot: a hyphen and the first eight characters of the SHA-256 of the shot's first file. `IMG_0001.JPG`, `IMG_0001.RAF` and `IMG_0001.RAF.xmp` become `IMG_0001-1a2b3c4d.JPG`, `IMG_0001-1a2b3c4d.RAF` and `IMG_0001-1a2b3c4d.RAF.xmp`. Both files of the colliding name are kept.
4. The files of a shot share a stem after the suffix as before it. Nothing in image-roll needs that: the catalogue finds each file by its `library_path`, and Immich does not read `library/`. It is kept for a person or a tool that reads the folder later, because `image-roll ingest <folder>` and immich-go both pair a RAW with its JPEG by stem.
5. The suffix comes from the catalogue alone, so a rerun picks the same name. A file of the shot that already sits in the folder under its plain name with the right content keeps that name.
6. When the suffixed name is taken by different content too, the file's own checksum is added: first eight characters, then all of it. If every one of those names holds different content the archive stops with an error.
7. A name taken by a folder or a link counts as different content.

### 13.4 Steps for one file

`<source>` is `30_done/<roll>/<path in the roll>` and `<target>` is `library/YYYY/MM/DD/<name>`.

| Step | What happens | A crash right after it leaves | The next run |
| --- | --- | --- | --- |
| 1 | Pick the day folder and the name (§13.2, §13.3). Create the folder and flush each new level | an empty folder at most. `<source>` whole | starts again |
| 2 | Read `<source>` and compare its SHA-256 with the catalogue. A mismatch stops the archive (§13.7) | nothing changed | starts again |
| 3 | Put the file at `<target>` without replacing anything (§13.5) | `<source>` whole. `<target>` whole or absent, never partial | finds `<target>` by its checksum, or moves the file again |
| 4 | Remove a work name an earlier run left for this file (§13.5), then flush the day folder, so the new name survives a power cut | `<source>` and `<target>` both whole | finds `<target>` by its checksum (§13.3 item 2) |
| 5 | `Catalogue.mark_archived(file, YYYY/MM/DD/<name>)`: stage `archived`, with the path and one event | the catalogue says `archived`. Both copies whole | reads `<target>` back against the catalogue's checksum, then does step 6 |
| 6 | Remove `<source>` | `<target>` whole. The catalogue says `archived` | nothing left to do for this file |

1. The catalogue is told after the file is in place and flushed, and before the source goes. So `archived` in the catalogue always means a verified copy was in `library/` at that moment, and removing the source, the only step that takes a copy away, comes last.
2. A file is checked before any copy of it is removed, every time: in step 2 when this run moves it, and by reading `<target>` back when an earlier run or another roll put it there.
3. After the last file: the four marker files are removed from `30_done/<roll>/`, then its empty folders, then the folder itself (§13.8). A `roll_archived` event is logged.
4. One archive runs at a time. The command holds an exclusive lock on `.archive.lock` beside the catalogue (`Settings.archive_lock`) and a second archive waits for it. The lock ends with its process.
5. The files of a shot are archived one by one. A shot can be part `uploaded` and part `archived` until a rerun finishes it.
6. A flush that fails stops the archive before the source is removed. One case is tolerated: a file system that cannot flush a folder at all (`EINVAL`, `ENOTSUP`, `EOPNOTSUPP`).

### 13.5 How a file is put in place

1. **One file system.** The archive makes a hard link from `<source>` to `<target>`. The link is atomic and fails when the name is taken, so nothing in `library/` can be replaced, even by a program that writes the same name at the same moment. The file has two names until step 6.
2. **Two file systems.** The link fails with `EXDEV`. The archive learns this from the error and never guesses from paths. It then copies `<source>` to `<folder>/.<name>.<first 16 characters of the checksum>.part`, flushes the copy, reads the copy back and compares its SHA-256 with the catalogue, and only then gives it the final name, again by a link that replaces nothing. A half-written file never carries a final name. The copy keeps the source's modification time and mode.
3. **No hard links.** Where the file system refuses hard links (`EPERM`, `ENOTSUP`, `EOPNOTSUPP`, `ENOSYS`, `EMLINK`), the archive checks that the name is free and renames the file. A rename is atomic, and `<source>` is gone the moment `<target>` exists. The check and the rename are two steps, so only the archive lock and the rule that nothing else writes to `library/` keep this path from replacing a file. A rename that fails with `EXDEV` falls back to the copy of item 2, and the copy gets its final name the same way.
4. A `.part` file is the archive's own work name, and the only thing under `library/` the archive ever removes. A rerun removes the one it left and writes a new one. It never opens an old one for writing, because a crash can leave a work name that is a second name of a file already in the library. Once a file is in place, a work name left for it is removed. One case leaves a `.part` behind for a person to remove: a kill between the copy and its naming, followed by a run that picks another name because something else took the first.
5. A name that appears in the folder between step 1 and step 3 stops the archive with an error, and the copy made for that name is removed. The next run picks a name again.
6. A file in `library/` keeps the modification time and the mode it had in `30_done/`. The archive does not make it read-only. The close does (§14.2).
7. On one file system each file is read once, for the check of step 2. Across two file systems it is read three times: the check, the copy, and the copy read back.
8. Every check reads the dataset, not the guest's memory: promote, the archive, the close and the sweep drop a file's cached pages before they compute its SHA-256 (`image_roll.readback`). Before that change promote's read-back of a new copy fetched nothing from the NAS ([journal](../journal/261222-the-read-back-reads-the-nas.md)).

### 13.6 Crash points

Running `image-roll archive <roll>` or `image-roll upload <roll>` again finishes every case. The table in §13.4 says what each leaves. For the copy across two file systems, step 3 has parts of its own:

| Crash | State left behind | The next run |
| --- | --- | --- |
| while copying to `.part`, or before the copy is checked | a partial or whole `.part`. `<source>` whole. No `<target>` | writes over `.part` and carries on |
| after `.part` got its final name, before `.part` is removed | `<target>` and `.part` both whole, as two names of one file. `<source>` whole | finds `<target>` by its checksum and removes the `.part` name |
| after the last file, before `30_done/<roll>/` is removed | every kept file `archived`. An empty folder tree, perhaps a marker | removes the markers and the folders, and logs `roll_archived` |

A crash never leaves a kept file with no whole copy, and a rerun never changes a file that is already in `library/`.

### 13.7 Errors

Every error says which copy is intact. The archive stops at the first one. Files already archived stay archived, and the next run carries on from there.

| What stops it | What the error says is intact | What to do |
| --- | --- | --- |
| `<source>` does not match the catalogue's checksum | nothing was put in `library/`. The inbox original is not touched by this command | check the disk, copy the original from `00_inbox/<roll>/` over the `30_done` copy, run the archive again |
| `<source>` is missing and `library/` holds no copy | the inbox original | the same |
| the copy in `library/` does not read back with the checksum (the `.part` file, or the copy of a file the catalogue already has as `archived`) | the `30_done` copy, which is left in place | check the disk that holds `library/`, then run the archive again |
| a file operation fails (disk full, permissions, a flush that fails with an I/O error) | the error says which copy exists: the `30_done` copy, or, after a rename (§13.5 item 3), the file in `library/` | fix the cause, then run the archive again |
| the name was free when it was picked and taken when the file was put there | the `30_done` copy. Nothing was replaced | find what else writes to `library/`, then run the archive again |
| every name the archive can give a file holds other content (§13.3 item 6) | the `30_done` copy | move those files aside, then run the archive again |
| `30_done/<roll>/` or the lock file cannot be removed, read or made | every kept file, in `30_done/` or in `library/` | check the permissions, then run the archive again |
| the roll's upload is not recorded | everything: nothing was moved | upload the roll first |

When the archive stops inside `image-roll upload`, the upload itself stays recorded and the error says so. `image-roll archive <roll>` finishes it without immich-go.

### 13.8 What is left in `30_done/`

| In `30_done/<roll>/` | What the archive does | Why |
| --- | --- | --- |
| a kept file | moves it to `library/` | §13.4 |
| `UPLOADED` | removes it | the roll is `uploaded` and its `upload_succeeded` event is in the catalogue, so the marker no longer proves anything the catalogue lacks |
| `READY`, `UPLOADING`, `FAILED` | removes them | upload already removes them once the upload is recorded (§5). The reason in a `FAILED` file is in its `upload_failed` event |
| a sidecar promote wrote for stars (§2.3): `<a catalogued file's path>.xmp`, holding exactly the bytes promote writes | deletes it, and counts it in `roll_archived` | Immich holds the stars, and so does the catalogue until the roll is retired. `library/` holds originals only |
| a file the catalogue does not list for the roll, or lists at another stage | leaves it, leaves the folder, and names it in the message | it may be the only record of something. The archive deletes only what it can account for |
| empty folders | removes them, the roll's folder last | |

`30_done/` itself stays. A roll whose folder was left because of a stray file is still fully archived: `image-roll archive <roll>` exits 0 and names what is left.

### 13.9 Calling from code

```python
from image_roll.upload.archive import archive_roll, library_file, verify_library_copy

result = archive_roll(catalogue, settings, "2026-12-01_x100vi_01")
result.status  # ArchiveStatus.ARCHIVED, ALREADY_ARCHIVED or NOTHING_TO_ARCHIVE
result.files_archived  # how many files this call recorded as archived
result.folders  # ("2026/12/01", "2026/12/02")

library_file(settings, record)  # library/<record.library_path> for an archived file
verify_library_copy(settings, record)  # the same path, after reading it back against record.sha256
```

1. `archive_roll` raises `ArchiveError` (an `ImageRollError`) with a message and a hint, and passes the catalogue's own errors through (`UnknownRollError` for a roll that does not exist).
2. `library_file` raises `ArchiveError` for a file the catalogue has not archived. `verify_library_copy` raises it when the copy is missing, is not a regular file or does not match.
3. `capture_day(roll, shot)` gives the date of §13.2, and `sha256_of(path)` reads a file and gives its checksum.

## 14. The close

Closing is the last step for a roll. It is the only code that removes a file from an inbox roll ([ADR-0010](adr/0010-keep-only-the-keepers.md)). `image-roll close <roll>` runs it alone, `image-roll upload` runs it after the archive, and `image-roll upload --all-ready` runs it for every roll that is ready (§5).

The rule above every other: a kept file's inbox copy is removed only after its `library/` copy has been read back in the same run and matches the catalogue's SHA-256. Every kept file of the roll is read back before the first one is removed. One failure stops the close with the inbox roll as it was.

### 14.1 Which rolls close

1. The roll must be `uploaded` or `nothing_kept`: its upload is recorded, or no shot was kept and the reviewer confirmed it (§2.2). Any other roll is refused and nothing changes.
2. Every file must be at stage `archived` or `rejected`. A file at `uploaded` means the archive has not finished: the close refuses and names the file.
3. The close reads a file's stage and never the shot's decision. A roll promoted with "keep everything" has no file at `rejected`, so nothing of it is set aside, whatever its decisions say.
4. A roll that is already `closed` is left alone. The command says so and exits 0.
5. One close runs at a time, and never beside an archive: the close holds the archive's lock (§13.4 item 4).

### 14.2 The steps

`<inbox>` is `00_inbox/<roll>/` and `<aside>` is `_rejected/<roll>/`.

| Step | What happens | A crash right after it leaves | The next run |
| --- | --- | --- | --- |
| 1 | Check the roll's state, every file's stage and the two folders (§14.4). Nothing is changed | nothing changed | starts again |
| 2 | Read every kept file back from `library/` and compare its size and SHA-256 with the catalogue (`verify_library_copy`). One mismatch stops the close (§14.5) | nothing changed | starts again |
| 3 | Make the verified `library/` files read-only (their write bits are removed). A file system that refuses or ignores the change gives a warning, never an error | `library/` files read-only, or some of them | reads them back again and repeats the change |
| 4 | Give the folders of `<inbox>` their owner's write bit, then remove the inbox copy of each kept file. Files keep their modes | `<inbox>` lacks some or all kept files. Every one of them is whole in `library/` | step 2 reads every kept file back again, then removes the copies that are left |
| 5 | Remove the folders of `<inbox>` that are now empty, `<inbox>` itself included | as step 4, with fewer folders | removes the rest |
| 6 | When `<inbox>` still exists, rename it to `<aside>` in one step | `<aside>` holds the files not kept. The catalogue still says `rejected` and `uploaded` or `nothing_kept` | recognises `<aside>` as its own (§14.4) and carries on at step 7 |
| 7 | Remove every cached file made from the files not kept from `10_cull/previews/`, subfolders included ([analysis.md](analysis.md) §2.3 item 8). The reduced RAW files and the photos with their edits go for the whole roll ([edit.md](edit.md) §2.2). What cannot be read or removed never stops the close: it is left, and a warning in the result names it | as step 6, with fewer previews | removes the rest |
| 8 | `Catalogue.close_roll`: every `rejected` file becomes `set_aside` with the time, and the roll becomes `closed`, in one transaction | the roll is `closed` | says the roll is closed and changes nothing |
| 9 | Log a `roll_closed` event (§10) | | |

1. The 14 days before a set-aside file is deleted count from step 8 ([catalogue.md](catalogue.md) §11.2). `REJECT_RETENTION` in `catalogue/models.py` holds the number.
2. Steps 1 and 2 change nothing, so a close that stops there leaves the roll exactly as the archive left it.
3. A roll with no file at `rejected` has an empty folder after step 4. Step 5 removes it, step 6 has nothing to rename, and the roll closes with nothing set aside.
4. A `nothing_kept` roll has no kept file. Steps 2 to 5 do nothing and the whole folder is renamed.
5. Two catalogue rows can share one `library/` file: two sidecars of one name and day with the same bytes. Each row's inbox copy is removed after that one file has read back.
6. Step 4 changes the modes of this roll's folders only. An inbox roll is read-only from ingest ([ingest.md](ingest.md) §1 step 11), and a file can be removed only from a folder its owner may write to. The folders stay writable in `<aside>`, so a file can be taken out by hand and the deletion after 14 days can remove it.
7. Kept shots keep their previews and renders until the roll is retired (§15.1). A set-aside shot's preview URLs are null in the API ([api.md](api.md) §4.3).

### 14.3 What is in the folder

Ingest writes nothing into a roll folder but the files it catalogued, and no later step writes there.

| In `<inbox>` | What the close does | Why |
| --- | --- | --- |
| a file at stage `archived` | removes it, after step 2 | its copy in `library/` read back with the catalogue's checksum |
| a file at stage `rejected` | leaves it. It moves with the folder to `<aside>` | the close never deletes a file |
| a file the catalogue does not list for the roll | leaves it. It moves with the folder, and the message and the `roll_closed` event name it as `unlisted` | it may be the only copy of something. The close deletes only what it can account for |
| something that is not a regular file at a kept file's path | the same | the same |
| a `rejected` file that is missing, or not the size the catalogue recorded | carries on. The message and the event name it as `rejects_missing` | the file was bound for deletion, and every kept file is safe in `library/` |
| a folder left empty | removes it | |

### 14.4 When `_rejected/<roll>/` already exists

The close never merges into or replaces a folder it did not make.

1. **Both folders exist.** The rename of step 6 is one step, so the close never leaves both. `<aside>` is then something else that carries the roll's name. The close stops at step 1, before it removes anything.
2. **Only `<aside>` exists.** An earlier close may have stopped between steps 6 and 8. The close takes the folder as its own when it holds no kept file of the roll and at least one of the roll's files at `rejected`, at its path, with the catalogued size and SHA-256. Otherwise it stops.
3. **Neither exists** and the roll has a file at `rejected`: the roll's folder is lost. The close stops.
4. A roll with no file at `rejected` needs no `<aside>`. With `<inbox>` gone it closes, whatever sits at `<aside>`, and the close does not touch that folder.
5. The way out of 1 to 3 is in each error: move the stray folder aside, or put the roll's folder back at `00_inbox/<roll>/`, then run `image-roll close <roll>`.

### 14.5 Errors

Every error says what failed, why, what to do and which copies are intact.

| What stops it | What the error says is intact | What to do |
| --- | --- | --- |
| a `library/` copy is missing, is not a regular file, or does not match the catalogue's size or checksum | the error names the file and its place in `library/`. No file was removed and nothing was renamed in this run. It says whether the inbox copy of that file is still there and whether it matches its checksum | check the disk that holds `library/`, restore the file from the inbox copy or a snapshot, then run the close again |
| a file is at a stage other than `archived` or `rejected` | everything: nothing was changed | finish the archive: `image-roll archive <roll>` |
| the roll's upload is not recorded | everything: nothing was changed | upload the roll first |
| the folders do not fit (§14.4) | everything: nothing was changed | follow the hint |
| a file operation fails (permissions, `00_inbox/` and `_rejected/` on two file systems) | every kept file, in `library/`. The files not kept, in `<inbox>` or in `<aside>` | fix the cause, then run the close again |
| the clock reads earlier than the newest event ([catalogue.md](catalogue.md) §11.2) | every kept file, in `library/`. The files not kept, in `<aside>`. The roll is not `closed` and no retention has started | fix the clock, then run the close again |

When the close stops inside `image-roll upload`, the upload and the archive stay recorded and the error says so. `image-roll close <roll>` finishes it without immich-go.

### 14.6 After the close

1. `00_inbox/<roll>/` is gone. `library/` holds the roll's kept files, read-only. `_rejected/<roll>/` holds the files it did not keep at the paths they had in the roll, and exists only when the roll had something to set aside.
2. A file at stage `set_aside` is at `_rejected/<roll>/<rel_path>`, where `<roll>` is its roll's name and `<rel_path>` its path in the catalogue. `set_aside_file(settings, roll_name, rel_path)` in `image_roll.upload.close` gives the path, and `set_aside_folder(settings, roll_name)` the folder.
3. The set-aside files keep the read-only mode ingest gave them. The folders under `_rejected/<roll>/` are writable by their owner.
4. The app has no Restore. `image-roll bring-back` puts all of the roll's photos not kept under review again (§18). To rescue a shot that should have been kept within the 14 days, copy or move the file out of `_rejected/<roll>/` by hand ([runbook.md](runbook.md) §7.4). The review API gives the path and the date ([api.md](api.md) §4.2.1). The sweep deletes the file on its day (§15).
5. Inserting the roll's card again imports nothing ([ingest.md](ingest.md) §3.2).

### 14.7 Calling from code

```python
from image_roll.upload.close import close_roll, set_aside_file, set_aside_folder

result = close_roll(catalogue, settings, "2026-12-01_x100vi_01")
result.status  # CloseStatus.CLOSED or ALREADY_CLOSED
result.keepers_verified  # how many library copies read back
result.inbox_copies_removed  # how many inbox copies this call removed
result.files_set_aside  # how many files are now at stage set_aside
result.set_aside_path  # _rejected/<roll>, or None when the roll has no such folder
result.unlisted, result.rejects_missing  # §14.3
result.warnings  # library files that could not be made read-only, cached files that were left
```

`close_roll` raises `CloseError` (an `ImageRollError`) with a message and a hint, and passes the catalogue's own errors through: `UnknownRollError`, and `ClockBehindError` from step 8.

## 15. The sweep

`image-roll sweep` is the only code that deletes a photo for good ([ADR-0010](adr/0010-keep-only-the-keepers.md)). `image-roll-sweep.timer` runs it once a day ([runbook.md](runbook.md) §5.1). Run by hand it does the same.

The rules above every other:

1. The catalogue alone says which files may go. The sweep asks `Catalogue.deletable_files` once, with one time, and deletes nothing that is not in the answer ([catalogue.md](catalogue.md) §11.3). It never reads `_rejected/` to decide what to delete.
2. A file is deleted only when it is found at `_rejected/<roll>/<rel_path>` through real folders, is a regular file, and has the size and the SHA-256 the catalogue holds. Anything else is left as it was and reported.
3. A file the catalogue does not list is never deleted. A folder is removed only when it is empty.
4. The sweep never touches `library/`. It reaches an inbox roll only by closing it (§14).

### 15.1 One run

| Phase | What happens |
| --- | --- |
| 1 | Check the clock against the catalogue (§15.5). Check that the catalogue file exists: a missing one means the dataset is not mounted, and the sweep stops |
| 2 | Close every roll that is ready: `uploaded` or `nothing_kept`, with every file `archived` or `rejected` (§14.1). A close that fails is reported and the run goes on. A roll with a file still at `uploaded` waits for its archive, which `image-roll upload --all-ready` finishes |
| 3 | Take the library lock (§13.4 item 4), read the clock once, and ask `deletable_files` for that time |
| 4 | For each file in the answer, do the steps of §15.2. A failure on one file is reported and the run goes on |
| 5 | Remove the empty folders under `_rejected/<roll>/` of every closed roll. The roll's own folder goes last, and only once no file of the roll is at `set_aside` any more |
| 6 | Retire every roll `Catalogue.retirable_rolls` returns: closed, with every file `archived` or `deleted` ([catalogue.md](catalogue.md) §11.4). Then remove each retired roll's cached previews and renders from `10_cull/previews/` ([analysis.md](analysis.md) §2.3 item 8) |
| 7 | Report what `_rejected/` holds that the catalogue does not list (§15.4), print the report and send the notification (§15.6) |

1. A roll closed in phase 2 has its files set aside at that moment, so they are due 14 days later, never in the same run.
2. A roll with nothing set aside (promoted with "keep everything", or with every shot marked keep) is closed in phase 2 and retired in phase 6 of the same run. The catalogue still says afterwards which of its files Immich did not take, and why ([catalogue.md](catalogue.md) §11.5).
3. The close takes the library lock itself, one roll at a time. The sweep holds the lock from phase 3 to phase 6, so no archive, close or second sweep runs beside a deletion.
4. If files are due and `_rejected/` itself is missing, the sweep stops and records nothing: a missing folder means an unmounted dataset.
5. A cached file that cannot be removed in phase 6 does not stop the retirement. The report names it and the run exits 1. No later run tries again, so remove it by hand. A crash between the retirement and the clean-up leaves the roll's cache in place, and no later run removes it either.
6. If a roll has files due and its own folder `_rejected/<roll>/` is missing, the sweep records nothing for that roll, names it, goes on with the other rolls and exits 1 (§15.3).

### 15.2 The steps for one file

`<file>` is `_rejected/<roll>/<rel_path>`.

| Step | What happens | A crash right after it leaves | The next run |
| --- | --- | --- | --- |
| 1 | `deletable_files(now)` names the file: stage `set_aside`, roll `closed`, set aside 14 days or more before `now` | nothing changed | starts again |
| 2 | Walk from `_rejected/` to the file's folder one name at a time, each through the folder already open, following no link. A link or a non-folder on the way stops the file | nothing changed | starts again |
| 3 | Look at `<file>` in that open folder without following a link: it must be a regular file of the catalogued size. Steps 2 and 3 together are the check that the file is inside `_rejected/<roll>/` with every link resolved: no name on the way is a link | nothing changed | starts again |
| 4 | Open the file without following a link, check that it is the file step 3 saw, and read it whole. Its SHA-256 must be the catalogue's | nothing changed | starts again |
| 5 | Check once more that the name still stands for that file, and remove it through the open folder | the file is gone and the catalogue says `set_aside` | finds the file missing, records it as deleted and counts it under "already gone" |
| 6 | Flush the folder to disk | as step 5 | as step 5 |
| 7 | `Catalogue.mark_deleted(file_id, now=now, actor="sweep")`: the file becomes `deleted`, and a `stage_changed` event is logged. The store asks its own rule again for this file at `now` | the file is `deleted` | the file is no longer in the answer |

1. Steps 1 to 4 change nothing. A file that fails one of them is listed under "Left in place" with the reason, and the command exits 1.
2. A file that is not on disk at step 2 or 3, while its roll's folder `_rejected/<roll>/` is there, is recorded as deleted: nothing is left to delete, and the roll could otherwise never be retired. The summary counts it apart ("already gone from disk"). §15.3 says what that means for a rescue, and what happens when the roll's folder is missing too.
   A crash after phase 5 removed a roll's folder and before phase 6 retired the roll leaves a closed roll with no folder and no file at `set_aside`: nothing of it is due, and the next run retires it.
3. The catalogue records a deletion only after the file is gone. A crash between steps 5 and 7 leaves the catalogue behind the disk, never ahead of it.
4. A crash in phase 5 leaves empty folders, which the next run removes. A crash inside `retire_roll` rolls its transaction back, and the next run retires the roll.
5. A dry run does steps 1 to 4 for every file, reading every byte a real run reads, and stops there.

### 15.3 A file moved away by hand

1. To rescue a shot that should have been kept, move or copy its files out of `_rejected/<roll>/` within the 14 days ([runbook.md](runbook.md) §7.4).
2. A file that was moved away is missing when its day comes. The sweep records it as deleted and the roll retires. The catalogue then says `deleted` for a file that exists elsewhere, and that is intended: the catalogue tracks the copy it managed.
3. A file that was copied leaves its original in `_rejected/`, which the sweep deletes on its day.
4. Ingest treats that file's content as known and not kept from then on, so ingesting the rescued file imports nothing ([ingest.md](ingest.md) §3.2). A rescued file goes to Immich by hand.
5. A file that was edited in place no longer has the catalogue's checksum. The sweep leaves it and reports it on every run until a person moves it away.
6. **Leave the roll's folder `_rejected/<roll>/` in place**, also when every file in it was moved away. The sweep keeps an empty roll folder until the roll's files are recorded. The folder is how the sweep tells "these files are gone" from "the dataset is not mounted": an unmounted dataset whose folder layout exists on the disk underneath shows an empty `_rejected/`.
7. When a roll has files due and its folder is missing, the sweep records nothing for that roll, says so for the roll and exits 1. There are two causes. The dataset is not mounted: mount it and run the sweep again. Or a person removed the folder: put the empty folder back, `mkdir <root>/_rejected/<roll>`, and run the sweep again, which then records the files as gone and retires the roll.

### 15.4 What the sweep leaves and reports

| Found | What the sweep does |
| --- | --- |
| a due file whose size or SHA-256 differs from the catalogue's | leaves it, lists it under "Left in place", exits 1 |
| files due for a roll whose folder `_rejected/<roll>/` does not exist | records nothing for the roll, names the roll and the two causes (§15.3 item 7), exits 1 |
| files due, and `_rejected/` or a due roll's folder cannot be read (a stale NFS handle, any error but "not found") | stops before any file is touched and records nothing, with a message and a hint to check the mount. An unreadable folder never counts as missing |
| a closed roll's folder, or `_rejected/` itself, that cannot be read while it tidies or looks for strays | lists the folder as a problem with a hint to check the mount, leaves it, exits 1 |
| a symbolic link in place of a due file, of a folder on its path, or of the roll's folder | leaves the link and what it leads to, lists the file, exits 1 |
| something that is no regular file in place of a due file | the same |
| a due file that cannot be removed (permissions) | the same. The other files still go |
| a catalogue path that would leave the roll's folder (`..`, an absolute path) | looks for nothing, lists the file, exits 1 |
| the folder of a roll whose `bring-back` stopped half way (§18) | never deletes it. Names the new roll and the command that finishes it |
| a file under `_rejected/<roll>/` that is not at stage `rejected` or `set_aside` for that roll | never deletes it. Names its folder and the file on every run ("Not deleted"). The folder stays |
| a folder in `_rejected/` that belongs to no roll in the catalogue | the same |
| a set-aside file whose 14 days are not up | keeps it and says when it is due ("Kept") |

An unlisted file is reported on standard output only. It changes neither the exit code nor the notification, because it is no failure of the sweep: move it away or remove it by hand.

### 15.5 The clock

1. A deletion is decided by the host's clock. Before it changes anything, the sweep refuses a clock that reads earlier than the newest time in the catalogue's event log (`ClockBehindError`): the 14 days would be counted wrongly. It exits 1 with the two times and what to do.
2. No check can see a clock that runs ahead. A host whose clock is ten days fast deletes ten days early. The host must keep its clock synchronised ([runbook.md](runbook.md) §5.1).
3. The deletion time the catalogue records is the store's own clock reading, not the `now` the sweep asked about.

### 15.6 Output, exit code and notification

1. The report says what was closed, lists each deleted file with its size, gives a count and the bytes per roll, lists each file left in place with the reason, says which set-aside files are kept and until when, names the folders it removed and the rolls it retired, and ends with one summary line.
2. `--dry-run` makes the same selection and the same checks and prints the same file list. It closes no roll, removes no file or folder, writes nothing to the catalogue, takes no lock and sends no notification. A dry run does not know about files a real run would set aside by closing a roll: they are not due for 14 more days.
3. The exit code is 1 when a due file was left in place, a roll with files due has no folder, a roll could not be closed or retired, or an empty folder or a retired roll's cached file could not be removed. Otherwise 0.
4. When `IMAGE_ROLL_NTFY_URL` is set, the sweep sends its summary line when it deleted something or when something failed, and names up to five files it left. A run that had nothing to delete sends nothing. A sweep that cannot start (the clock, a missing catalogue) sends the reason. A notification that cannot be sent is a warning on standard error.

### 15.7 Calling from code

```python
from image_roll.retention.sweep import report, summary, sweep

result = sweep(catalogue, settings, dry_run=False)
result.closed, result.close_failed  # phase 2
result.files  # every file deletable_files returned, each with its outcome
result.deleted, result.missing, result.left  # the same files, by outcome
result.folders_missing  # rolls with files due and no folder: their files are in left, unrecorded
result.bytes_deleted
result.waiting  # set-aside files that are not due, by roll
result.strays  # what _rejected/ holds that the catalogue does not list (§15.4)
result.retired, result.retire_failed
result.ok  # False when the command exits 1
report(result), summary(result)  # the lines the command prints, and its last line
```

`sweep` raises `ClockBehindError` and `SweepError` (both `ImageRollError`) before it deletes anything. A failure on one roll or one file is in the result and never raised.

## 16. Removing a roll

`image-roll remove-roll <roll>` backs a roll out of the catalogue: the wrong card, test files, a folder ingested twice by mistake.

1. The roll must be under review: `ingested` or `analysed`, with every file at stage `inbox`. A roll that is approved or further is refused with nothing changed: from the approval on, the catalogue is the record of where each file went.
2. The command says what the roll holds and what is lost, and asks for `yes`. `--yes` skips the question. Any other answer removes nothing and exits 1. Without a terminal to ask on, it stops and names `--yes`.
3. `Catalogue.remove_roll` removes the roll's rows in one transaction and keeps a record marked `removed` ([catalogue.md](catalogue.md) §11.6). The command then removes every cached file of the roll, subfolders included ([analysis.md](analysis.md) §2.3 item 8). A link, or a folder it cannot read, is left: a warning on stderr names it, and the command still succeeds.
4. What is lost: the decisions, the analysis results and the roll's events. The roll's name is never given to another roll.
5. **The files are not touched.** The roll's folder stays at `00_inbox/<roll>/`, read-only, and belongs to no roll. Nothing deletes it. The command prints the two ways on:
   1. import the files again as a new roll: `image-roll ingest <root>/00_inbox/<roll>`;
   2. discard them: `chmod -R u+w <root>/00_inbox/<roll> && rm -r <root>/00_inbox/<roll>`.
6. The card can be ingested again too: a removed roll's files are not known to ingest. The new roll gets the next free name of its day. After either ingest the old folder is a second copy, to be discarded by hand.
7. A roll whose folder is already gone is removed all the same, and the command says no folder is left.

## 17. The finished photos

[ADR-0048](adr/0048-a-finished-photo-is-frozen-at-approval.md) has the reasons. The tests are in `tests/finished/`, on a stand-in for darktable and a fake Immich that keeps what it is sent. It ran on the guest in a trial against a test Immich on 2026-12-26 ([runbook.md](runbook.md) §8), and has not met the real one. A kept shot with an edit that changes something gets one more photo in Immich: a JPEG at full size, on top of the stack with its originals. The originals go as in §2 to §14 and never wait for it.

### 17.1 The states

Each photo is one row in the catalogue, written in the transaction that approves its roll. Each change of state is an event in the same transaction.

**When the approval stops.** The approval reads the LUTs for the edits of the shots it keeps, and nothing for any other shot. When the disk does not give them, nobody knows what the photos look like: nothing is approved, and the error says which file or folder failed. The roll's page says it before (`cannot_be_finished`, [api.md](api.md) §4.22). Approve the roll again once the disk works. A LUT that is absent or damaged stops nothing: its photos are frozen as `failed` (§17.2), and the originals go to Immich.

| State | Means | On disk | What comes next |
| --- | --- | --- | --- |
| `waiting` | frozen, and not made. Until the roll is closed nothing starts on it | nothing that counts. A file without a recorded SHA-1 is made again | the render queue's unit makes it: `made` or `failed` |
| `made` | the JPEG is whole, and its SHA-1 is recorded. Immich may have it already | `10_cull/previews/finished-v1/<photo id>.jpg` | the upload's service sends it: `in_immich` or `failed`. When the file has gone and Immich lacks it: `waiting` |
| `in_immich` | Immich holds these bytes, with the roll's tag, on top of the stack | nothing. The next run removes a file that a kill left | nothing. This is the end |
| `failed` | with a kind (§17.2), a sentence and the number of tries | the JPEG, when only the sending failed | a kind that may pass is tried again by itself. For the others: `image-roll finish <roll> --retry` |

A retry goes back to `made` when a SHA-1 is recorded, and to `waiting` otherwise. Retiring a roll (§15) changes no row and removes no file of this section.

### 17.2 Why one failed

The pauses are 15 minutes, 1 hour, 4 hours, and then a day each time. **Immich as a whole** is another matter: it is away, or refuses the key or lacks a permission (HTTP 401 and 403). That counts as no try of the photo and starts no pause. The first run that finds Immich again sends every photo, however long it was away. **An error of Immich's own (HTTP 5xx)** can be either. It is about the photo, and starts its pauses, when Immich answered the photo's earlier requests of that run and one of these holds: another photo went in before it in the run, no other photo is due, or the photo has had a pause before. Otherwise it is about Immich. So when all photos that are due get such an error each time, and no other goes in, no pause starts: each run of the timer (§3.1 item 6) sends one of them again. An Immich with a full disk looks the same from here, and with pauses its photos would wait after it is well. Only the first failure of the same kind and words is an event.

Nothing is made or sent in the quiet hours, from midnight to 09:00 by the clock of `IMAGE_ROLL_TIME_ZONE` ([development.md](development.md) §3). The clock is looked at before each photo, so one that has started is the last.

| Kind | Is | Tried again by itself |
| --- | --- | --- |
| `program` | darktable or exiftool is missing, does not run, or is another version | yes |
| `no_room` | the disk is too full | yes |
| `disk` | a file or folder cannot be used: most often the dataset is not mounted | yes |
| `memory` | the process was ended for lack of memory | yes |
| `no_answer` | Immich did not answer, or with an error of its own | yes, with the next run. After its pause when it is about this photo |
| `refused` | Immich refused: the key lacks a permission, or the quota is full | yes. For the key, with the next run |
| `unknown` | anything else, a photo whose run was killed three times included | yes |
| `preset_gone` | the preset's LUT was not there at approval | no, and `--retry` does not help: nothing was frozen to make it from. `--with-new-recipe` does, once the preset has a LUT |
| `preset_damaged` | the LUT or its record was there at approval, and was damaged. Without a preset it can be the LUT of `no-preset`. One of the two files alone is damage too. A LUT whose record is gone or can't be read may be any preset's, so it counts for each look that has no whole one. An older whole LUT of the preset does not stand in, for it has another look | as `preset_gone`: run the preset check first, which makes the LUT anew |
| `original` | the original in `library/` is gone, or its content is not what its checksum says | no |
| `no_picture` | darktable or the decoder makes no picture of this file, or what the catalogue holds for the photo is damaged. The other photos go on | no |
| `recipe` | this release has another recipe than the one that was approved | no, and only `--with-new-recipe` helps (§17.7) |
| `in_trash` | the owner put the finished photo in Immich's trash before its stack was made | no |

### 17.3 Sending one, and a kill at each step

| Step | A kill after it leaves | The next run |
| --- | --- | --- |
| 1. ask Immich by SHA-1 for the finished photo and the shot's originals | nothing new | asks again |
| 2. upload, unless Immich has it. The request names the SHA-1 | the photo in Immich, alone | finds it by its SHA-1 and sends nothing |
| 3. put the tag on it | the photo with its tag | Immich answers `duplicate`, which counts as done |
| 4. look at each original, then make the stack, unless it is right already | the whole stack | finds the finished photo as the cover of all of them |
| 5. ask by SHA-1 again, then record `in_immich` | the file on disk | removes the file |

1. **Which originals.** The shot's RAW, JPG and HEIC files. A sidecar is no asset, and a Live Photo's video is a hidden part of its still.
2. **An original that is not there** (left out, in the trash, deleted, or in Immich's locked folder) stays out of the stack. With none left there is no stack, and the photo is `in_immich` by itself. The event says which were left out.
3. **An original that changes meanwhile** makes Immich refuse the whole stack. The next try looks again.
4. **When Immich does not answer or refuses the key,** the run stops there. The photos behind the first one stay `made`, and go with the first run that finds Immich. One that failed goes after those that did not, so a photo that Immich can't take each time holds up no other. That one gets pauses of its own (§17.2).
5. **A roll goes first.** Before each photo the run looks for a `READY` in the outbox and ends when there is one. systemd then starts the service again, for that roll. So the originals wait for one photo at most, plus the start of the service. Measured on 2026-12-26 on a Mac, with 40 photos of 12 MB and a stand-in for Immich that takes 50 ms for each request: one photo takes 0.6 s, and a roll approved half a second after the start waited 0.05 s. It waited 22 s when all 40 went first. How long a real Immich takes for a photo is not measured.
6. **No redirect is followed,** so the key never goes to another host. A key with a line break, or another character that no key has, is refused before a request, in words that do not show it.
7. **The exit code of `image-roll upload`** is that of its rolls. A finished photo that failed changes nothing in it.

### 17.4 What Immich does with a stack

Read in the server's source at the tag v3.4.3, not tried on a server.

1. **The first asset of the request is the cover** ([`stack.repository.ts`](https://github.com/immich-app/immich/blob/v3.4.3/server/src/repositories/stack.repository.ts#L104-L108), lines 104 to 108).
2. **A stack whose cover is in the request is merged whole:** its other assets join, and the old stack is deleted (lines 66 to 102 and 110 to 117).
3. **A stack whose cover is not in the request stays,** and loses the assets that are (lines 110 to 117). It can be left with one photo. So the request names that cover too.
4. **One asset that the key's user may not change refuses the request** ([`stack.service.ts`](https://github.com/immich-app/immich/blob/v3.4.3/server/src/services/stack.service.ts#L21-L24), line 22). That is a deleted one, or one in the locked folder.

5. **A finished photo in the trash hides its originals** from the timeline until the trash is emptied, for the timeline shows only the cover of a stack ([`asset.repository.ts`](https://github.com/immich-app/immich/blob/v3.4.3/server/src/repositories/asset.repository.ts#L783-L788), lines 783 to 788). Emptying it gives the stack another cover. To see them sooner, restore the finished photo. To be rid of it, take the stack apart first, then delete it.

The key needs `asset.upload`, `asset.read`, `tag.create`, `tag.asset` and `stack.create`. immich-go asks for these five too.

### 17.5 Memory and time

Measured on 2026-12-26 on a Mac with 2 threads, on made-up pictures, after darktable has ended. The limit of the unit is 2200 MB.

| Picture | The most memory, whole | In strips | Time, a crop alone | Time, a turn |
| --- | --- | --- | --- | --- |
| 40 megapixels | 1017 MB | 906 MB | 4 s | 12 s |
| 102 megapixels | 2170 MB | 1725 MB | 11 s | 32 s |

So the photo is made in strips of 512 rows: the tones in place, and the shape straight to 8 bits. The tests compare it with one go, on a picture whose strips end inside the crop, turned and not: every pixel is the same. In the trial on the guest ([runbook.md](runbook.md) §8) a straightened portrait took 99 s with its render, with a peak of 1.8 GB.

**Links and disks.** The cache never makes a link, so a finished photo is neither written nor removed through one: it fails as `disk`. An error of a disk is not taken for a file that is gone or damaged, so it is tried again after its pause.

### 17.6 The file

1. **The picture** is the Edit view's, at full size: the same steps in the same order ([edit.md](edit.md)), held to the cases that the browser's drawing is held to. The darkest and the lightest tones, for the black and the white point, are those of the reduced picture, as the Edit view had them.
2. **The form:** JPEG, quality 95, whole colours, sRGB with its profile, upright.
3. **Its name** is `edited-` and the original's, with `.jpg`. The word comes first, because immich-go and ingest pair files by how a name starts. On the server's disk it has its number as its name, so two shots called alike do not meet.
4. **The tags come from a fixed list:** the time, camera, lens, exposure, place, artist and copyright of the original, and the shot's stars. No preview, no thumbnail and no maker notes.
5. **The capture time is the original's as Immich reads it.** Immich takes the first tag there is of `SubSecDateTimeOriginal`, `SubSecCreateDate`, `DateTimeOriginal`, `CreationDate`, `CreateDate` and six more ([`metadata.service.ts`](https://github.com/immich-app/immich/blob/v3.4.3/server/src/services/metadata.service.ts#L44-L57), lines 44 to 57). A test reads both files in that order with exiftool. With another day, the stack would stand elsewhere in the timeline.
6. **The time zone** is the original's own. When only the camera's notes have it, it comes from the catalogue, which has read it from one of the shot's files. When the catalogue has none either, the file has none. It is never guessed.

### 17.7 The command

`image-roll finish [<roll>]` says how the photos stand, with the reason of each that failed. It makes and sends nothing.

1. **`image-roll finish <roll> --retry`** puts the failed photos of a roll back, and wakes the render queue. One that is made already goes with the next run of the upload, within 15 minutes. "Try again" in the app does the same ([api.md](api.md) §4.22).
2. **`--retry --with-new-recipe`** also takes those that failed as `recipe`, `preset_gone` or `preset_damaged`. They get this release's recipe and the LUT that the preset has now, so they can look different from what was approved. The edit and the look stay. The event has both recipes and both LUTs.
3. **Before a release with another recipe** is installed, `image-roll finish` must say that no photo waits for this one ([runbook.md](runbook.md) §3.1).

## 18. Bringing a closed roll back

`image-roll bring-back <roll>` puts the photos that a closed roll did not keep under review again, for a roll that was approved too early ([ADR-0051](adr/0051-a-closed-roll-comes-back-as-a-new-roll.md)). [runbook.md](runbook.md) §7.4 has the steps for the operator.

1. The photos become a new roll with nothing decided and no photo marked as viewed. It takes the old name with the next free counter: `2026-12-01_x100vi_01` comes back as `2026-12-01_x100vi_02`.
2. The kept photos stay in `library/` and in Immich. The old roll retires with them, and its decisions, history and analysis are gone ([catalogue.md](catalogue.md) §11.7).
3. The command says what comes back and asks for `yes`. `--yes` skips the question.

| Step | What happens | A run that stops right after it leaves |
| --- | --- | --- |
| 1 | Take the lock of the archive, the close and the sweep (§13.4 item 4) | nothing changed |
| 2 | Check that the roll is `closed`, has files at `set_aside` and none at `deleted`. Check that `_rejected/<old>/` holds exactly those files, by name and size, and is on the inbox's file system | nothing changed |
| 3 | `Catalogue.bring_back_roll`: one transaction | the new roll in the catalogue and the folder still in `_rejected/`. No sweep selects its files. The sweep, an ingest and `remove-roll`, which refuses the roll, name the command that finishes it |
| 4 | Rename `_rejected/<old>/` to `00_inbox/<new>/` | the roll complete, and still writable |
| 5 | Make the folder read-only, and drop the old roll's cached previews | done |

4. **Run the same command again after a stop at step 3 or 4.** It finds the new roll by the old name and does what is left, also when that roll was approved meanwhile. The folder is checked as in step 2, wherever it is.
5. It copies, changes and deletes no file. Checksums are not read: promote reads every kept file against its checksum before an upload (§2).
6. A roll of which the sweep has deleted a file is refused. What is left is rescued by hand.
7. The new roll has no previews yet: `image-roll analyse <new>`. From there on it is like any other roll, and its 14 days begin when it is closed.
