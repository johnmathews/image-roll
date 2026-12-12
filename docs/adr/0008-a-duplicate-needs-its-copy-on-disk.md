# A card file is a duplicate only while its catalogued copy is on disk

**Status:** accepted (2026-12-12). Amended 2026-12-12 (section 4).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Ingest skips a card file whose SHA-256 is in the catalogue. The first build trusted the catalogue alone. A review (2026-12-12) showed:

1. With a roll folder lost and its rows left, the card again gave "nothing new" and exit 0.
2. The `.incoming/` sweep deleted a folder holding the only copies of catalogued files.
3. The second of two shots with identical sidecars lost its sidecar: each checksum was allowed once.

## 2. Decision

1. A card file counts as ingested only when the catalogue holds its checksum **and** that copy is on disk at its recorded place and size: one `lstat` per file.
2. When a card file's catalogued copy is missing, ingest stops before it copies anything, exits non-zero, names the roll and notifies.
3. The sweep keeps a leftover folder holding the only copy of a catalogued file.
4. A catalogued roll with no folder on the dataset is a warning on every run and does not stop a card that shares no file with it.
5. Sidecars may share content: migration 0003 makes `files.sha256` unique for every kind but `sidecar`. A sidecar is skipped only when the same bytes are catalogued at the same path.

## 3. Consequences

1. "Nothing new" means every card file has a copy on the dataset. It says nothing of Immich.
2. A card can be refused although most of its files are new: a roll of the rest would reach Immich and the card would look finished.
3. Backing a roll out by removing its folder needs its rows removed too. No command does that yet.
4. The check compares size only. Promote hashes every file.

## 4. Amended 2026-12-12

[ADR-0010](0010-keep-only-the-keepers.md) archives keepers and deletes rejects, so 2.1 and 2.4 change.

1. An archived file's copy is looked for in `library/`. A missing one stops ingest (2.2).
2. A file set aside or deleted on purpose is known and discarded: skipped and counted whatever the disk holds, in a retired roll too.
3. A file of a roll backed out before approval is imported again.
4. A closed roll has no inbox folder and gives no warning.
