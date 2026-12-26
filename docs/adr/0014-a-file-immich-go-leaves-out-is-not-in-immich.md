# A file immich-go leaves out is recorded as not in Immich

**Status:** accepted (2026-12-13). Amends [ADR-0006](0006-an-upload-succeeds-only-with-a-clean-log.md), section 2.3. Amended by [ADR-0049](0049-a-retired-file-keeps-whether-immich-took-it.md).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0006 counts an upload as clean when immich-go exits 0 with no error in its log, and then moves every file of the roll to `uploaded`. On 2026-12-13 immich-go 0.32.0 skipped `NOTES.TXT` of a real roll with one `WARN` entry (`discovered unknown file`, reason `useless file`) and exited 0. The catalogue recorded ten files as uploaded. The test Immich 3.4.2 held nine. John agreed on 2026-12-13: such a file is recorded as not in Immich, still goes into `library/`, and the summary names it.

## 2. Decision

1. ADR-0006's rule for a clean upload stands. A warning still does not fail an upload.
2. Upload reads from the log each file immich-go left out: a `WARN` entry whose message is one of immich-go's file events for a file it did not upload. A duplicate of an Immich asset counts as in Immich. image-roll's marker files are never files of the roll.
3. The catalogue records each such file as not in Immich, with what the log said, in the transaction that logs `upload_succeeded` and moves the roll to `uploaded`, and keeps it so. `UPLOADED` carries the list, so a later run that finishes the record uses the same one.
4. The stage machine does not change: the file is archived into `library/`, and the close removes its inbox copy, as for any keeper.
5. The summary names the files, the first ten and then a count, and says what to do. The roll in the review API carries the count and the list.
6. A name in the log that is no file of the roll is reported, not recorded.

## 3. Consequences

1. Stage and roll state `uploaded` say that the upload finished cleanly, not that Immich holds every kept file. A file's `not_in_immich` says which files it lacks.
2. Migration 0005 adds the column, one-way. Rows written before it read as in Immich.
3. The list rests on immich-go's event names. A skip under a name the list lacks reads as in Immich, so each new immich-go version has its skip messages checked first (ADR-0012).
4. Retiring a roll drops the fact: `retired_files` does not carry it.
