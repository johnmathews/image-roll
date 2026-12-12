# SQLite catalogue with numbered migrations and a rollback journal

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The catalogue records every file ever ingested. It has one writer at a time and one user, and it must survive a crash mid-ingest. The README places it in `10_cull/` on the TrueNAS dataset. SQLite's own documentation says WAL mode "does not work over a network filesystem" (https://sqlite.org/wal.html, read 2026-12-12), and the dataset may reach the app over NFS or SMB.

## 2. Decision

1. The catalogue is one SQLite database, opened with Python's `sqlite3` module. No ORM.
2. The schema is a series of numbered SQL files in `src/image_roll/catalogue/migrations/`. `PRAGMA user_version` records the last one applied. An applied migration is never edited: a change is a new file.
3. Connections use the rollback journal (`journal_mode=DELETE`) with foreign keys on. WAL is not used.
4. The database path defaults to `10_cull/catalogue.db`. `IMAGE_ROLL_CATALOGUE_DB` moves it to local disk when the dataset is a network share.
5. `image_roll.catalogue.store.Catalogue` is the only code that runs SQL.

## 3. Consequences

1. Readers block while a write transaction commits. With one user that is acceptable, and write transactions stay short.
2. A database newer than the code refuses to open, so an old binary cannot damage a new schema.
3. Backups are a file copy while nothing is writing, or a ZFS snapshot of the folder.
4. Even with the rollback journal, SQLite's file locking is unreliable on some network filesystems. The runbook says to keep the database on local disk in that case.
