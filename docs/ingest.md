# Ingest

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 ([tests](../tests/ingest/test_run.py), on a synthetic card, with no real card ingested). **Supersedes:** none. **Covers:** `src/image_roll/ingest/`.

> Purpose
>
> How `image-roll ingest` turns a card or folder into a roll: the steps in order, what it leaves
> out, how it recovers from a crash, and what a person does when it fails. Written for the
> operator and for an engineer changing the command. The catalogue it writes to is described in
> [catalogue.md](catalogue.md), and shot grouping in [shots.md](shots.md).

## 1. What a run does

`image-roll ingest <path> [--source NAME]` reads one folder, which may be a mounted card. It opens source files for reading only. It never writes to, renames, changes the mode of or deletes anything under `<path>`. Its actor in the event log is `ingest`.

1. It checks the arguments and the dataset. `<path>` must be a readable folder that does not hold the dataset. The dataset must have been set up with `image-roll init`. exiftool must be installed.
2. It finishes any roll an earlier run left half done (§6).
3. It walks the folder without following symbolic links and sorts what it finds into files to ingest, housekeeping (§2) and entries it cannot copy (§2).
4. It reads every file to ingest and computes its SHA-256.
5. It sets aside duplicates (§3). When no file is left, it makes no roll, prints "Nothing new" with the counts and exits 0.
6. It checks that the new files fit in the free space of the dataset.
7. It copies the new files into a work folder of its own, `00_inbox/.incoming/ingest-<random>/`, keeping each file's path relative to `<path>` and its modification time, and verifies each copy (§5).
8. It reads the copies' metadata with exiftool and groups the files into shots.
9. It checks that the work folder holds exactly the files it copied, chooses the roll name (§4) and renames the work folder to `00_inbox/.incoming/<roll>/`.
10. It writes the roll, its shots and its files to the catalogue in one transaction.
11. It renames the folder to `00_inbox/<roll>/` in one step and makes it read-only: files `0444`, folders `0555`, the roll folder itself last.
12. It logs one `duplicate_skipped` event per duplicate and clears leftover folders of earlier runs (§6).
13. It prints a summary: the roll, files copied, shots by shape, duplicates skipped, housekeeping left out, and each entry it did not copy with the reason.

A catalogued file is at `00_inbox/<roll>/<rel_path>`, where `rel_path` is the file's path on the source in POSIX form with its case kept.

## 2. What is left out

Every regular file is ingested, including files of an unknown type such as a camera's own index and settings files. They become shots of shape `other`. Four kinds of entry stay behind.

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

A file or folder that cannot be read stops the run with an error (§8). Ingest never skips an unreadable file.

## 3. Duplicates

1. A file whose SHA-256 is already in the catalogue is skipped. This makes a second ingest of the same card safe.
2. When two files on one source have the same content, the first by path is ingested and the second is skipped. The summary names the second and the file it repeats.
3. Each skip is one `duplicate_skipped` event with the path, the checksum, the reason (`already_catalogued` or `repeated_on_source`) and the source folder. The event names the new roll when the run made one. Ingest writes these events after the roll is complete, so a failed run logs none.
4. A roll removed by hand ([runbook](runbook.md) §7.3) keeps its catalogue rows, so its files still count as duplicates.

## 4. The roll name

The name is `<date>_<source>_<nn>`, for example `2026-12-11_x100vi_01`.

1. `<date>` is the earliest capture date among the roll's files. When no file has a capture time it is the date of the run.
2. `<source>` is `--source` when given. It must be lower-case letters, digits and hyphens, starting with a letter or digit, 40 characters at most. Otherwise it is a slug of the camera model that most files in the roll name: lower-cased, accents dropped, every run of other characters turned into one hyphen, cut to 40 characters. `X100VI` gives `x100vi` and `iPhone 15 Pro` gives `iphone-15-pro`. Two models with the same count resolve alphabetically. When no file names a model the source is `unknown`. The code holds no table of cameras.
3. `<nn>` is one more than the highest counter already used for that date and source by a catalogued roll, a folder in `00_inbox/` or a folder in `00_inbox/.incoming/`. It has at least two digits.

Two runs that pick the same name at the same moment both finish. One of them gets the name, and the other takes the next counter.

## 5. Verification

Each new file is read three times.

1. Step 4 reads the source and records its SHA-256.
2. The copy reads the source again while writing. The bytes of this second read must have the same SHA-256. A difference means the card or the reader returned different data on two reads.
3. After the copy is flushed to disk, ingest reads the copy back. Its SHA-256 must match too.

A mismatch stops the run with an error that names the file and both checksums. Ingest removes the copy that failed, makes no roll and writes nothing to the catalogue. A copy never replaces an existing file: ingest creates each destination file exclusively.

## 6. Crash points and what a rerun does

Run the same command again after any failure. The source is never changed, so a rerun is always safe.

| The run stopped | State left behind | The next run |
| --- | --- | --- |
| while reading or hashing the source | nothing | starts from the beginning |
| during the copy, or on a failed verification | a partial work folder `00_inbox/.incoming/ingest-<random>/` that holds verified copies. A run that was killed can also leave one unfinished file there. Nothing in `00_inbox/<roll>/`, nothing in the catalogue | copies every new file again into a fresh work folder and makes the roll. Then it removes the old work folder, or keeps and names it when it holds an unfinished file |
| after the copy, before the catalogue write | a complete folder under `.incoming/`, named `ingest-<random>` or `<roll>`. Nothing in the catalogue | the same. The new roll takes the next counter when the old folder already carries a roll name |
| after the catalogue write, before the rename | the roll is in the catalogue and its files are in `.incoming/<roll>/` | checks the folder against the catalogue (same paths, same sizes), renames it into `00_inbox/` and makes it read-only. Then it reports "Nothing new" for the source |
| after the rename, before the roll is read-only | the roll is complete and still writable | makes it read-only. This repair covers rolls in state `ingested` |
| before the `duplicate_skipped` events | the roll is complete | nothing to repair. The rerun skips every file as a duplicate and logs those skips |

The design keeps three promises at every point.

1. A partial copy exists only under `.incoming/`. A folder reaches `00_inbox/` by one rename, after its catalogue rows exist.
2. A catalogued file always exists on disk, under `.incoming/<roll>/` or `00_inbox/<roll>/`. Ingest flushes the files and folders to disk before the catalogue write.
3. A folder in `00_inbox/` holds exactly the files the catalogue lists for it. Ingest checks this before the catalogue write and again before it finishes an interrupted roll.

### 6.1 Leftover folders

1. A run never deletes a file the catalogue does not know.
2. When a run ends well, it looks at each folder in `.incoming/` that belongs to no catalogued roll and reads its files. It removes the folder when every file in it has a checksum in the catalogue.
3. Otherwise it keeps the folder and names it in the summary with the first file that is not catalogued. Such a folder can hold the only copy of a photo, for example when a card failed halfway. `image-roll ingest <that folder>` adds its files to a roll.
4. A run never removes the folder it reads from. A later run removes it.
5. A leftover folder with no file in it is left alone, because a run that has just started looks the same.

### 6.2 Two runs at once

1. Each run has its own work folder, so two cards can be ingested at the same time.
2. A run can name another run's work folder as a kept leftover. The summary says to act only when no other ingest is running.
3. When both cards hold the same new file, one run fails at the catalogue write with a message that says to run it again. The rerun skips that file as a duplicate.
4. A run that starts in the instant another run finishes a roll can report that roll as finished too. The roll itself is unaffected.

## 7. Notifications

When `IMAGE_ROLL_NTFY_URL` is set, the command sends one plain-text HTTP POST to that URL per run.

| Outcome | Message |
| --- | --- |
| a roll was made, or an interrupted roll was finished | one line per roll: its name, the number of shots and how many of them are videos. A count of entries not copied follows when there are any |
| nothing new | none |
| the run failed | the source folder and the reason |

1. A notification that cannot be sent prints a warning on stderr. It never changes the result or the exit code.
2. The request times out after five seconds.
3. The warning names the server's host and leaves out the rest of the URL, because an ntfy topic name works as a password.
4. The command sends the notification. Code that calls `ingest()` directly sends none.

## 8. Errors and what to do

Every error below exits non-zero, prints what failed, why, and what to do, and leaves the catalogue without the roll.

| Message starts with | Cause | What to do |
| --- | --- | --- |
| `Couldn't ingest <path>: no such folder`, `it is not a folder` or `it cannot be read` | the card is not mounted, or the path is wrong | mount the card or correct the path |
| `Couldn't ingest <path>: the photos dataset at … is inside it` | the path is a parent of the dataset | name the card or folder itself |
| `Couldn't ingest into the dataset at …` | `00_inbox/.incoming/` or the catalogue is missing | check that the dataset is mounted, then run `image-roll init` |
| `Couldn't use the source name` | `--source` is empty, too long, or has a character outside lower-case letters, digits and hyphens | pass a name such as `x100vi` |
| `Couldn't read file metadata: the exiftool program … was not found` | exiftool is missing | install exiftool 12.88 or later, or set `IMAGE_ROLL_EXIFTOOL` |
| `Couldn't read <file>` | a source file or folder failed to read, typically because the card was pulled or is damaged | reinsert the card and run again. Try another reader when it repeats |
| `Couldn't ingest <path>: the new files need … and … is free` | the dataset is too full | free space, then run again |
| `Couldn't write <file>` or `Couldn't create a work folder` | the dataset refused a write | check free space and permissions under `00_inbox/.incoming/`, then run again |
| `Couldn't verify the copy of <file>` or `Couldn't read back the copy` | the copy does not match the source (§5) | run again. When it repeats, check the card, the reader and the dataset's disk |
| `Couldn't catalogue the copies in …` | something changed the run's work folder during the run | check that nothing else writes to `00_inbox/.incoming/`, then run again |
| `Couldn't find a free roll name` | fifty roll names in a row were taken or could not be claimed | check permissions under `00_inbox/.incoming/`, then run again |
| `Couldn't finish roll <roll>` | an interrupted roll's folder in `.incoming/` no longer matches the catalogue, a folder with the roll's name already sits in `00_inbox/`, or the move itself failed | follow the hint in the message. Nothing was moved |
| `Couldn't create roll …: … has the same content` | another ingest catalogued the same file at the same moment | run again |

After a failed copy the partial work folder stays in `00_inbox/.incoming/` ([runbook](runbook.md) §7.1). The next successful run removes it.

## 9. Calling ingest from code

```python
from image_roll.ingest.run import ingest

result = ingest(folder, settings, source_name="demo", reader=None, today=None)
result.roll          # the new Roll, or None when nothing was new
result.roll_path     # 00_inbox/<roll>
```

1. `reader` is any `MetadataReader`. The default is `ExiftoolReader(settings.exiftool)`.
2. The dataset folders and the catalogue must exist first. `settings.ensure_layout()` and one `Catalogue.open(settings.catalogue_db)` create them, as `image-roll init` does. Ingest refuses to create them itself: on a dataset whose mount is down, the photos would land on the disk underneath.
3. `IngestResult` carries every count the summary prints. `image_roll.ingest.cli.format_summary(result)` gives the summary lines.

## 10. Not verified on real hardware

1. No real card has been ingested. The tests use a synthetic card on the test machine's own disk, with the source made read-only by file mode.
2. Read errors are simulated by a file object that raises. A card pulled from a real reader has not been tried.
3. Read-only rolls rely on file modes. On a dataset whose filesystem ignores `chmod` (some SMB mounts), the roll stays writable and each run prints a warning. This has not been tried on such a mount.
4. A run flushes each copy and each folder to disk before the catalogue write. Behaviour after a power cut has not been tried, and on NFS it depends on the server.
5. One `duplicate_skipped` event is one catalogue transaction. Re-inserting a card with thousands of files writes thousands of them. The time this takes on the homelab's disks has not been measured.
6. The ntfy tests post to a local fake server. No real ntfy server has received a message.
7. A name that is not valid UTF-8 is tested with a stand-in, because the test machine's filesystem refuses such names.
8. Two names on a source that differ only in letter case stop the run on a dataset whose filesystem ignores case. The error names the file. This has not been tried.
