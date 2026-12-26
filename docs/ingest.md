# Ingest

**Status:** active. **Last updated:** 2026-12-26. **Last verified:** 2026-12-26 for §3.1 rule 3 ([tests](../tests/ingest/test_run.py)), 2026-12-13 for the rest ([tests](../tests/ingest/test_run.py), [one-read tests](../tests/ingest/test_one_read.py), [copy tests](../tests/ingest/test_copy.py), [re-insert tests](../tests/ingest/test_reinsert.py), [progress tests](../tests/progress/), on a synthetic card, and on a real 117 GB card on a VM guest with an NFS dataset: one roll of 1844 files, copied once and read back from the dataset, in 37 minutes ([runbook.md](runbook.md) §8)). **Supersedes:** none. **Covers:** `src/image_roll/ingest/`, `src/image_roll/progress/`.

> Purpose
>
> How `image-roll ingest` turns a card or folder into a roll: the steps in order, what it leaves
> out, how it recovers from a crash, and what a person does when it fails. Written for the
> operator and for an engineer changing the command. The catalogue it writes to is described in
> [catalogue.md](catalogue.md), and shot grouping in [shots.md](shots.md).

## 1. What a run does

`image-roll ingest <path> [--source NAME]` reads one folder, which may be a mounted card. When the folder holds a `DCIM` folder at its top (§2.1), the run reads that folder only. It opens source files for reading only. It never writes to, renames, changes the mode of or deletes anything under `<path>`. Its actor in the event log is `ingest`.

1. It checks the arguments and the dataset. `<path>` must be a readable folder that does not hold the dataset. The dataset must have been set up with `image-roll init`. exiftool must be installed.
2. It finishes any roll an earlier run left half done (§6). It warns about every catalogued roll whose folder is missing from the dataset (§6.3). A closed roll has no inbox folder and gives no warning.
3. It walks the folder without following symbolic links and sorts what it finds into files to ingest, housekeeping (§2), entries outside `DCIM` (§2.1) and entries it cannot copy (§2). When the folder has a top-level `DCIM`, the walk goes into that folder alone.
4. It looks up each file's path and size in the catalogue. A file whose path and size match a catalogued file is read and its SHA-256 computed, and nothing is written for it (§3.3). Every other file is read once, during the copy in step 7.
5. Of the files read in step 4, it sets aside duplicates (§3) and the files the catalogue has already kept, set aside or deleted (§3.2), and checks that the catalogued copy of each file it relies on is on the dataset (§6.3). When no file is left to copy, it makes no roll, prints "Nothing new" with the counts and exits 0.
6. It checks that the files to copy fit in the free space of the dataset.
7. It copies them into a work folder of its own, `00_inbox/.incoming/ingest-<random>/`, keeping each file's path relative to `<path>` and its modification time. It computes each file's SHA-256 as it writes the copy, and verifies the copy by reading it back from the dataset (§5). A copy is named `<name>.image-roll-part` until it is verified. Then it applies step 5 to the copied files: the copy of a file whose content turns out to be known is removed from the work folder, and a copied file whose catalogued copy is missing stops the run once the run has removed its work folder (§6.3). When no copied file is new, it removes the work folder and makes no roll.
8. It reads the copies' metadata with exiftool and groups the files into shots.
9. It checks that the work folder holds exactly the files it copied, chooses the roll name (§4) and renames the work folder to `00_inbox/.incoming/<roll>/`.
10. It writes the roll, its shots and its files to the catalogue in one transaction.
11. It renames the folder to `00_inbox/<roll>/` in one step and makes it read-only: files `0444`, folders `0555`, the roll folder itself last. A filesystem that refuses or ignores the mode change gives a warning, never an error: the roll is complete.
12. It logs one `duplicate_skipped` event per duplicate and clears leftover folders of earlier runs (§6).
13. It prints a summary: the roll, files copied, shots by shape, duplicates skipped, how many of those were already kept and how many already set aside or deleted, housekeeping left out, the entries left out beside `DCIM` when there are any, and each entry it did not copy with the reason.

A catalogued file is at `00_inbox/<roll>/<rel_path>` until its roll is closed, where `rel_path` is the file's path on the source in POSIX form with its case kept. The close removes the roll from the inbox ([promote-upload.md](promote-upload.md) §14): a kept file is then at `library/<library_path>` and one that was not kept at `_rejected/<roll>/<rel_path>` until it is deleted.

## 2. What is left out

Every regular file is ingested, including files of an unknown type such as a camera's own index and settings files. They become shots of shape `other`. Five kinds of entry stay behind. A folder with a top-level `DCIM` also leaves out everything beside it (§2.1).

1. **Operating-system housekeeping.** The summary counts these entries and names the first five. The list is `HOUSEKEEPING_NAMES` in `run.py`. A name matches as a whole, in any letter case, at any depth, for a file or a folder. A housekeeping folder counts as one entry and ingest does not look inside it.

| Entry | Written by |
| --- | --- |
| `.DS_Store`, `.metadata_never_index`, `.Trashes`, `.Spotlight-V100`, `.fseventsd`, `.TemporaryItems`, `.DocumentRevisions-V100` | macOS |
| files named `._<anything>` (AppleDouble) | macOS |
| `Thumbs.db`, `ehthumbs.db`, `desktop.ini`, `System Volume Information`, `$RECYCLE.BIN` | Windows |
| `.Trash-<number>` | Linux desktops |

2. **Symbolic links and special files** (pipes, sockets, devices). The summary names each one with the reason. Ingest copies regular files only, and a link can point outside the source.
3. **Names that are not valid UTF-8.** The catalogue stores paths as text and cannot record such a name. The summary names the file or folder and says to rename it or copy it by hand.
4. **Empty folders.** A roll holds files. A folder with no file in it leaves no trace.
5. **Unfinished copies.** A file whose name ends in `.image-roll-part`, in any letter case, is a copy that an interrupted ingest never verified (§5). The summary names it with the reason. Such a file appears when a leftover folder under `.incoming/` is the source (§6.1). The suffix is image-roll's own.

A file or folder that cannot be read stops the run with an error (§8). Ingest never skips an unreadable file.

### 2.1 Cards with a DCIM folder

`DCIM` is the folder every camera writes its pictures to (the DCF standard), so the rule names no camera. A card also holds files of its own beside it: logs, index databases, firmware folders. Some of them change each day the camera is used, so ingesting them would bring a new `other` shot with every card.

1. When the folder given to ingest holds a folder named `DCIM` at its top, in any letter case and not a symbolic link, ingest walks only that folder (each one, when a case-sensitive card holds two spellings). Every other entry at the top is left out and not opened. A folder counts as one entry.
2. Paths in the roll keep the `DCIM/...` prefix, in the case the card uses. The duplicate check, the free-space check and the roll's source name see only the files ingest copies.
3. The summary counts the entries left out and names the first five, as it does for housekeeping: `left out beside DCIM  3 (ACTIVITY, FFDB, UPD)`. The line is absent when nothing was left out. Housekeeping at the top (`.Trashes`) stays in the housekeeping count. A link, a special file or a name that is not valid UTF-8 at the top is still named under "not copied" (the list in §2 above), so nothing goes unreported.
4. A folder with no top-level `DCIM`, such as a phone export or a folder of files, is ingested whole. So is a folder where `DCIM` is a file or sits deeper, such as `backup/DCIM`.
5. A card inserted again after the camera wrote a new log beside `DCIM` imports nothing and makes no roll.

## 3. Duplicates

1. A file whose SHA-256 is already in the catalogue is skipped. This makes a second ingest of the same card safe.
2. When two files on one source have the same content, the first by path is ingested and the second is skipped. The summary names the second and the file it repeats.
3. Each skip is one `duplicate_skipped` event with the path, the checksum, the reason (`already_catalogued`, `already_kept`, `already_rejected` or `repeated_on_source`) and the source folder. The event names the new roll when the run made one. Ingest writes these events after the roll is complete, so a failed run logs none.
4. A file is skipped as catalogued or as kept only while its catalogued copy is on the dataset. When the copy is missing, the run stops (§6.3). A file that was not kept, and so set aside or deleted, is skipped whatever the dataset holds (§3.2).
5. A roll removed by hand ([runbook](runbook.md) §7.3) keeps its catalogue rows. Its files are no longer skipped: a card or folder that holds one of them stops the run (§6.3), and every run warns that the roll's folder is missing.

### 3.1 Sidecars

Rules 1 and 2 leave sidecars out. Two photos marked the same way get byte-identical sidecars, and each shot keeps its own.

1. Two sidecars on one source with the same content are both ingested.
2. A sidecar never makes a file of another kind a duplicate, and a file of another kind never makes a sidecar one.
3. A sidecar is skipped when the catalogue holds a sidecar with the same content at the same path, and no file it can belong to is new: a file in its folder with its stem, or for an `IMG_O0901.aae` with no such file on the source, the photo `IMG_0901` ([shots.md](shots.md) §1 rule 6). A second ingest of the same card therefore skips its sidecars and adds no row.
4. A sidecar beside a new file is ingested with it, whatever the catalogue holds. [shots.md](shots.md) §1 defines the stem.
5. Rule 3 reads a retired roll's sidecars too (§3.2), so the sidecars of a card whose photos were kept or deleted long ago are skipped with their photos.

### 3.2 A card inserted again after its roll is finished

A roll's files leave the inbox when the roll is closed, and its rows leave the live tables when the roll is retired ([catalogue.md](catalogue.md) §11). The same card inserted again must not be imported twice, and a photo that was not kept must not come back for a second review ([ADR-0008](adr/0008-a-duplicate-needs-its-copy-on-disk.md) §4). For each card file ingest asks the catalogue for its checksum in the live rolls (`catalogued_copies`) and in the retired ones (`retired_copies`).

| What the catalogue says about the checksum | What ingest does | Reason in the event |
| --- | --- | --- |
| in a live roll, at stage `inbox`, `rejected`, `promoted` or `uploaded` | skips it when the roll's copy is on the dataset (§6.3). Stops when it is not | `already_catalogued` |
| in a live roll, at stage `archived` | skips it when a copy is on the dataset: the `library/` copy, or the inbox copy until the close removes it. Stops when neither is (item 2) | `already_kept` |
| in a live roll, at stage `set_aside` or `deleted` | skips it. The dataset is not looked at | `already_rejected` |
| in a retired roll, with fate `archived` | skips it when the `library/` copy is on the dataset. Stops when it is not (item 2) | `already_kept` |
| in a retired roll, with fate `deleted` | skips it | `already_rejected` |
| in a retired roll, with any other fate | imports it: the file is not known (item 3) | |
| nowhere | imports it | |

1. A live roll's row decides before a retired one. Where a sidecar's content is in several rolls, a copy that is on the dataset counts first, then a missing copy, then a file that was set aside or deleted.
2. **A kept file whose `library/` copy is missing.** This is the one case where a finished card can hold the only copy outside Immich. Ingest does not skip the file and does not import it: the catalogue allows a checksum once, so a second row is refused. The run stops before it copies anything, as for any missing copy (§6.3). The error names the file's place under `library/` and says to restore it, from a snapshot or by copying the card's file there by hand.
3. A retired roll's file counts as known only when its fate is `archived` or `deleted`. Any other fate is treated as not known and the file is imported. A roll removed from the catalogue before it is approved (`image-roll remove-roll`, [promote-upload.md](promote-upload.md) §16) carries the fate `removed`, so its card can be ingested again, and so can the folder the removal leaves in `00_inbox/`.
4. The summary has one line for these files, for example `42 files already kept, 17 already set aside or deleted: not imported again.` They are also part of the `duplicates skipped` count.
5. A card whose every file is known makes no roll. The run prints "Nothing new" and that line, and exits 0.
6. Ingest reads a file's stage and fate, never a shot's decision.

### 3.3 Which files are read before the copy

A new file is read once, during the copy (§5). To find the files the catalogue already knows without writing them, ingest reads some files before the copy ([ADR-0015](adr/0015-a-card-file-is-read-once.md)).

1. A card file whose path (`rel_path`) and size match a file the catalogue records is read and checksummed before the copy, in the phase `checking` (§9). Nothing is written for it. A file of a live roll counts at any stage, and so does a file of a retired roll that was archived or deleted. A file of a removed roll does not count: ingest imports it again (§3.2 item 3). `Catalogue.recorded_sizes` answers the lookup.
2. The checksum decides, as in §3 and §3.2. A matching file whose content is not known is copied, and so is read a second time. So is a sidecar that the catalogue holds beside a file that is new (§3.1 rule 4).
3. Every other file is copied in one read. A copied file whose content turns out to be known, such as a photo of an earlier roll under another name or folder, is a duplicate as in §3: its copy is removed from the work folder, it is counted and logged, and the roll is made of the rest.
4. The catalogue stores no modification time, so path and size alone choose. A wrong choice costs time and never a file. A known file under a new path is written and then removed. A new file with the path and size of an earlier one, from a camera whose counter restarted and whose files all have one size, is read twice.
5. A card inserted again is read once and nothing is written to the dataset.

## 4. The roll name

The name is `<date>_<source>_<nn>`, for example `2026-12-11_x100vi_01`.

1. `<date>` is the earliest capture date among the roll's files. When no file has a capture time it is the date of the run.
2. `<source>` is `--source` when given. It must be lower-case letters, digits and hyphens, starting with a letter or digit, 40 characters at most. Otherwise it is a slug of the camera model that most files in the roll name: lower-cased, accents dropped, every run of other characters turned into one hyphen, cut to 40 characters. `X100VI` gives `x100vi` and `iPhone 15 Pro` gives `iphone-15-pro`. Two models with the same count resolve alphabetically. When no file names a model the source is `unknown`. The code holds no table of cameras.
3. `<nn>` is one more than the highest counter already used for that date and source by a catalogued roll, a retired roll, a folder in `00_inbox/` or a folder in `00_inbox/.incoming/`. It has at least two digits.

Two runs that pick the same name at the same moment both finish. One of them gets the name, and the other takes the next counter.

## 5. Verification

Each new file is read once from the source, and its copy once from the dataset ([ADR-0015](adr/0015-a-card-file-is-read-once.md)).

1. The copy reads the source, writes the bytes and computes their SHA-256 as it goes. A file that step 4 read already (§3.3) must give the same SHA-256 again. A difference means the card or the reader returned different data on two reads.
2. The copy is flushed to disk (`fsync`), then read back. The SHA-256 of the read-back must match.
3. Before it reads, the read-back asks the kernel to drop the copy's pages from the page cache: `posix_fadvise` with `POSIX_FADV_DONTNEED` on Linux, `F_NOCACHE` on macOS. Without that, the read-back of a copy on an NFS mount can read the guest's memory, not the NAS. With it, every byte came from the NAS on the homelab's guest ([measured 2026-12-22](../journal/261222-the-read-back-reads-the-nas.md)). Promote, the archive and the close share the call (`image_roll.readback`). Where neither call exists, the read-back may be served from the cache.
4. The read-back of one file runs in a second thread while the next file is copied. While the dataset reads faster than the card, the read-back costs no time.

A mismatch stops the run with an error that names the file and both checksums. Ingest removes the copy that failed, makes no roll and writes nothing to the catalogue.

1. Ingest writes each copy as `<name>.image-roll-part` and reads it back under that name. The file gets its own name by one rename, after the read-back matches. A file under its own name in a work folder is therefore always a whole, verified copy, also after a run that was killed in the middle of a file.
2. A copy never replaces an existing file. Ingest creates the `.image-roll-part` file exclusively and refuses to start or to rename when anything already sits at the file's own name.
3. The suffix adds 16 bytes to the name. A name too long to take it (over 239 bytes) is copied under a short name made from the name's hash, with the same suffix.

## 6. Crash points and what a rerun does

Run the same command again after any failure. The source is never changed, so a rerun is always safe.

| The run stopped | State left behind | The next run |
| --- | --- | --- |
| while reading the files that match a catalogued file (§3.3) | nothing | starts from the beginning |
| during the copy, on a file that cannot be read, or on a failed verification | a partial work folder `00_inbox/.incoming/ingest-<random>/` that holds verified copies. A run that was killed can also leave one unfinished file there, named `<name>.image-roll-part`, or two: one being written and one being read back. Nothing in `00_inbox/<roll>/`, nothing in the catalogue | copies every new file again into a fresh work folder and makes the roll. Then it removes the old work folder, the unfinished files with it |
| after the copy, on a copied file whose catalogued copy is missing (§6.3) | nothing: the run removes its work folder first | stops the same way until the catalogued copy is back |
| after the copy, before the catalogue write | a complete folder under `.incoming/`, named `ingest-<random>` or `<roll>`. Nothing in the catalogue | the same. The new roll takes the next counter when the old folder already carries a roll name |
| after the catalogue write, before the rename | the roll is in the catalogue and its files are in `.incoming/<roll>/` | checks the folder against the catalogue (same paths, same sizes), renames it into `00_inbox/` and makes it read-only. Then it reports "Nothing new" for the source |
| after the rename, before the roll is read-only | the roll is complete and still writable | makes it read-only. This repair covers rolls in state `ingested`. On a filesystem that refuses or ignores the mode change the run warns and carries on |
| before the `duplicate_skipped` events | the roll is complete | nothing to repair. The rerun skips every file as a duplicate and logs those skips |
| after the catalogue write, and the folder's rename to `<roll>` did not last (a power cut on a share that does not flush folders) | the roll is in the catalogue and its files are in `.incoming/ingest-<random>/`. No folder carries the roll's name | stops with `Couldn't ingest <path>: … missing from the dataset` for the same source (§6.3). For another source it makes that source's roll, keeps the folder and names the roll. Renaming the folder to `.incoming/<roll>/` lets the next run check it and finish the roll |

The design keeps four promises at every point.

1. A partial copy exists only under `.incoming/`. A folder reaches `00_inbox/` by one rename, after its catalogue rows exist.
2. A file under its own name in `.incoming/` is a whole, verified copy. An unfinished copy is named `<name>.image-roll-part`, is never catalogued and never counts as a copy.
3. Ingest catalogues a file only after its copy and its folders are flushed to disk under `.incoming/<roll>/`. It never takes the catalogue's word that the copy is still there: before a run skips a file as a duplicate or removes a leftover folder, it finds the catalogued copy on disk (§6.3).
4. A folder enters `00_inbox/` holding exactly the files the catalogue lists for it. Ingest checks this before the catalogue write and again before it finishes an interrupted roll.

### 6.1 Leftover folders

1. A run never deletes a file the catalogue does not know, and never deletes a copy of a catalogued file whose catalogued copy is missing from the dataset.
2. When a run ends well, it looks at each folder in `.incoming/` that belongs to no catalogued roll and reads its files. It removes the folder when every file in it has a checksum in a live roll and the catalogued copy is on the dataset somewhere other than this folder (§6.3): in the inbox, in `library/` for an archived file, or in `_rejected/` for one that is set aside. The folder's own files never count as that copy, so a roll that another run catalogued a moment ago is kept and named as waiting to move into the inbox.
3. Otherwise it keeps the folder and names it in the summary with the first file that gave the reason. A file whose catalogued copy was deleted after its 14 days, and a file known only from a retired roll, keep the folder too: this clean-up removes a copy only when it has found another one on disk. It is ingest's own, and is not the retention sweep ([promote-upload.md](promote-upload.md) §15). The summary says the file was kept, set aside or deleted before and that the folder can be removed by hand. Such a folder can hold the only copy of a photo, for example when a card failed halfway. For a file that is not catalogued, `image-roll ingest <that folder>` adds the folder's files to a roll. For a file whose catalogued copy is missing, the summary names the roll and says to rename the folder to `.incoming/<roll>/` when it holds that roll's files.
4. A file named `<name>.image-roll-part` counts as no file. It never keeps a folder, it is removed with the folder, and an ingest of the folder leaves it out and names it (§2).
5. A folder that holds only unfinished copies is kept and named, because a run that is copying its first file looks the same. The summary says to remove it when no other ingest is running.
6. A run never removes the folder it reads from. A later run removes it.
7. A leftover folder with no file in it is left alone, because a run that has just started looks the same.

### 6.2 Two runs at once

1. Each run has its own work folder, so two cards can be ingested at the same time.
2. A run can name another run's work folder as a kept leftover. The summary says to act only when no other ingest is running.
3. When both cards hold the same new file, one run fails at the catalogue write with a message that says to run it again. The rerun skips that file as a duplicate.
4. A run that starts in the instant another run finishes a roll can report that roll as finished too. The roll itself is unaffected.

### 6.3 A catalogued file that is not on the dataset

The catalogue can list a file that the dataset no longer holds: the dataset was rolled back to a snapshot while the catalogue was not, a roll's folder was removed by hand, or a rename did not survive a power cut. A card then holds the only copy of a file that the catalogue calls ingested.

1. A catalogued file is at `00_inbox/<roll>/<rel_path>` until its roll is closed, or at `.incoming/<roll>/<rel_path>` while a run is between its catalogue write and its rename. An `archived` file is also at `library/<library_path>`, and after the close only there. A `rejected` file whose roll is being closed can already be at `_rejected/<roll>/<rel_path>`. Ingest looks in the places that fit the file's stage with one `lstat` each and reads nothing. The file must be a regular file of the size the catalogue recorded.
2. When the source holds a file whose catalogued copy fails that check, the run stops. It makes no roll, logs no skip, exits non-zero and sends the failure notification. The error names the roll and the first files, and says to keep the source. When the card file's path and size match the catalogued file, as on a card inserted again, the run stops before it copies anything. When they do not, the file is found only by its checksum after the copy (§3.3), and the run removes its work folder before it stops.
3. The run stops as a whole, also when the same source holds new files. A roll made from that source would reach Immich, and the card is formatted once its roll is in Immich ([runbook](runbook.md) §7.1). A source with a file that has no copy must never produce a roll.
4. A source that shares no file with the missing copies is ingested as usual. Every run warns on stderr, and in its notification, about each catalogued roll whose folder is in neither `00_inbox/` nor `.incoming/`. Two kinds of roll are left out. A `closed` roll has no inbox folder by design. A roll whose close stopped half way (its upload is recorded, every file is `archived` or `rejected`, and its folder is already at `_rejected/<roll>/` or it has no file at `rejected`) gets a warning of its own, which names `image-roll close <roll>`, and is not listed as missing.
5. To recover, restore `00_inbox/<roll>/` from a snapshot or a backup, or the file under `library/` that the error names. When a folder under `.incoming/` holds the roll's files under another name, rename it to `.incoming/<roll>/`: the next run checks it against the catalogue and moves it into the inbox. Then run the ingest again.
6. The check compares sizes and does not read the files. A catalogued copy with the right size and wrong bytes passes it. Promote reads every file against its checksum before it copies.

## 7. Notifications

When `IMAGE_ROLL_NTFY_URL` is set, the command sends one plain-text HTTP POST to that URL per run.

| Outcome | Message |
| --- | --- |
| a roll was made, or an interrupted roll was finished | one line per roll: its name, the number of shots and how many of them are videos. A count of entries not copied follows when there are any |
| nothing new | none |
| a catalogued roll's folder is missing from the dataset (§6.3) | one line per roll, on every run, also when nothing is new |
| the run failed | the source folder and the reason |

1. A notification that cannot be sent prints a warning on stderr. It never changes the result or the exit code.
2. The request times out after five seconds.
3. The warning names the server's host and leaves out the rest of the URL, because an ntfy topic name works as a password.
4. The command sends the notification. Code that calls `ingest()` directly sends none.

## 8. Errors and what to do

Every error below exits non-zero, prints what failed, why, and what to do. Each one leaves the catalogue without a new roll, except a failed move in `Couldn't finish roll`, which says that the roll is catalogued and where its files are.

| Message starts with | Cause | What to do |
| --- | --- | --- |
| `Couldn't ingest <path>: no such folder`, `it is not a folder` or `it cannot be read` | the card is not mounted, or the path is wrong | mount the card or correct the path |
| `Couldn't ingest <path>: the photos dataset at … is inside it` | the path is a parent of the dataset | name the card or folder itself |
| `Couldn't ingest into the dataset at …` | `00_inbox/.incoming/` or the catalogue is missing | check that the dataset is mounted, then run `image-roll init` |
| `Couldn't use the source name` | `--source` is empty, too long, or has a character outside lower-case letters, digits and hyphens | pass a name such as `x100vi` |
| `Couldn't read file metadata: the exiftool program … was not found` | exiftool is missing | install exiftool 12.88 or later, or set `IMAGE_ROLL_EXIFTOOL` |
| `Couldn't read <file>` | a source file or folder failed to read, typically because the card was pulled or is damaged. During the copy, the files copied before it stay in the work folder | reinsert the card and run again. Try another reader when it repeats |
| `Couldn't ingest <path>: the new files need … and … is free` | the dataset is too full | free space, then run again |
| `Couldn't ingest <path>: … of its files are in the catalogue as part of roll <roll>, and the catalogued copies are missing from the dataset` | the catalogue lists files that the dataset no longer holds (§6.3) | keep the card and do not format it. Restore `00_inbox/<roll>/`, or rename the folder under `.incoming/` that holds the roll's files to `.incoming/<roll>/`, then run again. For a kept file the error names its place under `library/`: restore that file (§3.2) |
| `Couldn't write <file>` or `Couldn't create a work folder` | the dataset refused a write | check free space and permissions under `00_inbox/.incoming/`, then run again |
| `Couldn't verify the copy of <file>` or `Couldn't read back the copy` | the copy does not match the bytes read from the source, or a file read before the copy read differently during it (§5) | run again. When it repeats, check the card, the reader and the dataset's disk |
| `Couldn't remove <file>, the copy of a file the catalogue already holds` | the dataset refused to delete a copy in the run's own work folder (§3.3) | check the permissions of `00_inbox/.incoming/`, then run again. The next run that succeeds removes the folder |
| `Couldn't catalogue the copies in …` | something changed the run's work folder during the run | check that nothing else writes to `00_inbox/.incoming/`, then run again |
| `Couldn't find a free roll name` | fifty roll names in a row were taken or could not be claimed | check permissions under `00_inbox/.incoming/`, then run again |
| `Couldn't finish roll <roll>` | an interrupted roll's folder in `.incoming/` no longer matches the catalogue, a folder with the roll's name already sits in `00_inbox/`, or the move itself failed | follow the hint in the message. Nothing was moved |
| `Couldn't create roll …: … has the same content` | another ingest catalogued the same file at the same moment | run again |

After a failed copy the partial work folder stays in `00_inbox/.incoming/` ([runbook](runbook.md) §7.1). The next successful run removes it.

A full disk under the catalogue, or a catalogue that refuses writes, stops the run with `Couldn't write to the catalogue at …` ([catalogue.md](catalogue.md) §9).

## 9. Progress

Each new card file is read once (§5). On the guest, with the dataset on NFS, photo files copy at about 50 MB/s and long videos at about 68 MB/s, against a card that reads at 85 MB/s: a 117 GB card takes about 35 minutes, plus the metadata. Each file costs a fixed 0.2 s or so to create, flush and name on the dataset, which dominates for photos. A reader thread that overlaps the card read with the write gained nothing (#45, 2026-12-16). While it runs, the command reports its progress to a file that the review app reads (`GET /api/progress`, [api.md](api.md) §4.11). `image-roll analyse` reports the same way ([analysis.md](analysis.md) §1).

1. **Where.** One JSON file per run, `<run id>.json`, in `progress/` beside the catalogue (`Settings.progress_dir`). With `IMAGE_ROLL_CATALOGUE_DB` set to local disk, as on an install whose dataset is a network share, the progress files are on local disk too. The folder is made at the first write.
2. **How.** Each write goes to a temporary file in the same folder, which is then renamed over the record, so a reader never sees half a record. A run writes at most once a second, and at once at every phase change and at the end.
3. **Phases**, in order. A phase with nothing to do is skipped: a new card goes from `scanning` to `copying`, and a card inserted again from `checking` to `saving`.

| Phase | Steps (§1) | Counts |
| --- | --- | --- |
| `scanning` | 1 to 3, and the lookup of paths and sizes in step 4: the checks, the finishing of earlier rolls and the walk | none |
| `checking` | 4 and 5: reading the files whose path and size match a catalogued file (§3.3). Only when there are any | files and bytes |
| `copying` | 6 and 7: copying to the dataset and reading each copy back | files and bytes |
| `reading_metadata` | 8: exiftool, 100 files at a time | files |
| `saving` | 9 to 12 | none |
| `analysing` | an analysis, its one phase | shots |
| `rendering` | a render, its one phase ([render.md](render.md)) | RAW files still to render |
| `finished` | the run ended well | the files and bytes copied |
| `failed` | the run failed or was stopped (item 6) | as in the phase it stopped in |

A record that an ingest from before [ADR-0015](adr/0015-a-card-file-is-read-once.md) wrote can carry `checksumming`, the earlier name of the phase that read the whole card before the copy. The reader still reads it, and no run writes it.

4. **What a record holds.** The run id, `kind` (`ingest`, `analysis` or `render`), the source's label and path, the roll once it is named, the start, the last update and the end, the phase, and for the phase `files_done`, `files_total`, `bytes_done` and `bytes_total` (null where the phase does not count it). `later_bytes` and `later_files` are the work of the phases still to come: while ingest checks, they count the files it did not match, which it copies next. `bytes_per_second` and `files_per_second` are measured over the last 30 seconds (`ETA_WINDOW`), null for the first 3 (`RATE_MIN_SPAN`). A failed run carries the error's message, hint and the phase it stopped in. The totals are known after the walk: each file is looked up once (`lstat`) and nothing more is read for them.
5. **The ETA** covers all the ingest work left: the bytes still to check, plus every byte still to copy, at the measured rate, plus 0.05 seconds a file for metadata and saving (`METADATA_SECONDS_PER_FILE`). It is null until there is a rate. The reader works it out from the record (`image_roll.progress.record.eta_seconds`). Each run kind has its own rule in `KIND_RULES`, beside whether it reads a card ([api.md](api.md) §4.11 item 8): a new kind must decide both, and a test fails until it does. While ingest checks, the rate is the card's read rate. The copy counts the bytes it reads from the card, so its rate is the card's too unless the dataset is slower, and the ETA then grows as the copy's own rate fills the window. A matching file that turns out to be new is copied as well, so the copy can hold more than `later_bytes` said.
6. **A run that is stopped, or stops answering.** SIGTERM is how systemd stops the card's unit and the analysis's. SIGHUP is what a command gets when its terminal or SSH session ends. On either signal the commands record the run as `failed`, with "The run was stopped before it finished.", and die of the signal as they would without it (`image_roll.progress.stop.recorded_stop`). While the record is written they ignore further SIGTERMs: systemd signals every process of the unit, and `runuser` then signals its child again. Nothing is unwound, so a stop leaves what a kill leaves (§6). A run killed outright (SIGKILL, a power cut) records nothing. A record of a running run that has not changed for 60 seconds reads as stalled (`STALLED_AFTER`): the run was killed, or a read is hanging. The copy reports each chunk it writes, and once a second while it waits for a read-back to end, so a large video never looks stalled.
7. **Clean-up.** An ended record stays for 10 minutes (`KEPT_FOR`), so the app can show how the run ended. The reader drops it after that, and the next run's start removes it with any stalled record. A stalled run that is still alive writes its record again at its next update.
8. **Never in the way.** A progress file that cannot be written gives one warning in the run's summary, and the run goes on without writing progress. Progress is not a stage change and has no catalogue table: rule 2 is about files changing stage. Only `image_roll.progress` writes and removes these files.

## 10. Calling ingest from code

```python
from image_roll.ingest.run import ingest

result = ingest(folder, settings, source_name="demo", reader=None, today=None, progress=None)
result.roll  # the new Roll, or None when nothing was new
result.roll_path  # 00_inbox/<roll>
```

1. `reader` is any `MetadataReader`. The default is `ExiftoolReader(settings.exiftool)`.
2. The dataset folders and the catalogue must exist first. `settings.ensure_layout()` and one `Catalogue.open(settings.catalogue_db)` create them, as `image-roll init` does. Ingest refuses to create them itself: on a dataset whose mount is down, the photos would land on the disk underneath.
3. `IngestResult` carries every count the summary prints. Each `Duplicate` in `result.duplicates` says why it was skipped (`known`), and `result.already_kept` and `result.already_rejected` count the files of §3.2. `image_roll.ingest.cli.format_summary(result)` gives the summary lines. `result.warnings` and `result.rolls_missing` carry what the command prints on stderr.
4. `progress` takes a `ProgressWriter(settings.progress_dir, RunKind.INGEST, source_path=folder)` from `image_roll.progress.writer` (§9). Left out, the run reports no progress, which is how the demo and the tests call it. The command passes one, labelled with `--source` or the folder's name.
5. `ingest()` raises an `ImageRollError` when the run cannot finish. A run that stops before the catalogue write leaves no new roll. A run that stops after it leaves a catalogued roll whose files are complete on disk, and the next run finishes it (§6).

## 11. Not verified on real hardware

1. The tests use a synthetic card on the test machine's own disk, with the source made read-only by file mode. One real card has been ingested (the stamp above).
2. Read errors are simulated by a file object that raises. A card pulled from a real reader has not been tried.
3. Read-only rolls rely on file modes. On a dataset whose filesystem ignores or refuses `chmod` (some SMB and NFS mounts), the roll stays writable and each run prints a warning. The tests simulate both answers. This has not been tried on such a mount.
4. A run flushes each copy and each folder to disk before the catalogue write. Behaviour after a power cut has not been tried, and on NFS it depends on the server.
5. One `duplicate_skipped` event is one catalogue transaction. Re-inserting a card with thousands of files writes thousands of them. The time this takes on the homelab's disks has not been measured.
6. The ntfy tests post to a local fake server. No real ntfy server has received a message.
7. A name that is not valid UTF-8 is tested with a stand-in, because the test machine's filesystem refuses such names.
8. Two names on a source that differ only in letter case stop the run on a dataset whose filesystem ignores case. The error names the file. This has not been tried.
9. The test of a run killed in the middle of a file sends SIGKILL to a real ingest process. A power cut has not been tried.
10. The check for a catalogued copy (§6.3) costs one `lstat` per duplicate file. Its time on a card of thousands of files over a network share has not been measured.
11. Progress (§9) has not been watched on a real card. The rate, the ETA and the 60-second stall rule are tested with a clock moved by hand, and `METADATA_SECONDS_PER_FILE` is an estimate, not a measurement.
12. The read-back's request to drop the cache (§5) is tested by watching the call. The homelab's NFS client honours it: the client's read counter and the network card's rose by the file's size during each read-back ([journal](../journal/261222-the-read-back-reads-the-nas.md)). Whether the NAS answered from its disks or from its own memory was not measured. On macOS `F_NOCACHE` may still serve pages that are already cached.
13. The copy rate of one real card is measured (§9). The cost of the lookup of paths and sizes (§3.3) on a catalogue of many retired rolls has not been measured: SQLite reads the files tables in full for each 500 paths.
