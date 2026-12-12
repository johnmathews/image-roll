# A card file is a duplicate only while its catalogued copy is on disk

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Ingest skips a card file whose SHA-256 is already in the catalogue, so a card inserted twice makes no second roll. The first build trusted the catalogue alone. An independent review (2026-12-12) showed two results of that:

1. With a roll folder lost from the dataset and its rows left behind, inserting the card again printed "nothing new" and exited 0.
2. The sweep of `00_inbox/.incoming/` deleted a leftover folder that held the only copies of catalogued files.

It also showed that the second of two shots with byte-identical sidecars lost its sidecar, because the catalogue allowed each checksum once.

## 2. Decision

1. A card file counts as already ingested only when the catalogue holds its checksum **and** the catalogued copy is on disk at its recorded place with its recorded size. The check is one `lstat` per file.
2. When a card holds a file whose catalogued copy is missing, ingest stops before it copies anything. It exits non-zero, names the roll and sends a failure notification.
3. The sweep keeps a leftover folder that holds the only copy of a catalogued file.
4. A catalogued roll with a folder nowhere on the dataset is a warning on every ingest run. It does not stop a card that shares no file with it.
5. Sidecars are exempt from content uniqueness. Migration 0003 replaces the unique column on `files.sha256` with a unique index over every kind except `sidecar`. A sidecar is skipped on a second insert only when the same bytes are catalogued at the same path.

## 3. Consequences

1. "Nothing new" now means every file on the card has a copy on the dataset. It still says nothing about Immich.
2. A card can be refused although most of its files are new. Stopping the whole run is deliberate: a roll made from the rest would reach Immich and the card would look finished.
3. Backing a roll out by removing its folder (runbook §7.3) now needs the catalogue rows removed too. No command does that yet.
4. The check compares size only. Promote hashes every file again before it copies.
