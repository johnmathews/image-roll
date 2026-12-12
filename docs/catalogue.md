# Catalogue

**Status:** active. **Last updated:** 2026-12-12. **Last verified:** 2026-12-12 ([tests](../tests/catalogue/test_store.py)). **Supersedes:** none. **Covers:** `src/image_roll/catalogue/`.

> Purpose
>
> What the catalogue database holds and how code reads and changes it, for an engineer or agent
> building on `image_roll.catalogue.store.Catalogue`. The reasons behind the design are in
> [ADR-0002](adr/0002-sqlite-catalogue-with-numbered-migrations.md) and
> [ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md).

## 1. What it is

1. The catalogue is one SQLite file. `Settings.catalogue_db` gives its path, `10_cull/catalogue.db` by default.
2. `image-roll init` creates the dataset folders and the database. Running it again changes nothing.
3. `Catalogue` in `store.py` is the only code that reads or writes rows. `db.py` opens the connection and applies migrations.
4. Every connection uses the rollback journal (`journal_mode=DELETE`) with foreign keys on. No connection uses WAL, because WAL fails on a network share. Opening a database that another tool left in WAL mode switches it back.

## 2. Tables

The four tables of migration 0001 are `STRICT`, and so are the three analysis tables of 0002 (§10). Times are ISO 8601 text. Migration `0003_sidecars_share_content` made the `files` table again to change the index on `sha256` (§2.3).

### 2.1 `rolls`

One row per import.

| Column | Meaning |
| --- | --- |
| `id` | primary key |
| `name` | unique, and the name of the roll's folder under `00_inbox` |
| `source` | where the roll came from, for example a camera model slug |
| `state` | `ingested`, `analysed`, `approved` or `uploaded` |
| `created_at` | UTC time `create_roll` wrote the roll |

### 2.2 `shots`

One row per capture. A decision applies to the whole shot.

| Column | Meaning |
| --- | --- |
| `id` | primary key |
| `roll_id` | the shot's roll |
| `key` | unique within the roll, for example `DCIM/100_FUJI/DSCF0001` |
| `shape` | which files make up the shot (`ShotShape`) |
| `decision` | `undecided`, `keep` or `reject` |
| `capture_time`, `make`, `model` | taken from the shot's primary file, each may be null |

### 2.3 `files`

One row per file ever ingested.

| Column | Meaning |
| --- | --- |
| `id` | primary key. Within a shot the primary file has the lowest id |
| `roll_id`, `shot_id` | the file's roll and shot |
| `rel_path` | path inside the roll folder, unique within the roll |
| `size` | bytes |
| `sha256` | checksum. Unique across the whole catalogue for every kind except `sidecar` |
| `kind`, `format` | `FileKind` and the canonical format name |
| `stage` | `inbox`, `rejected`, `promoted` or `uploaded` |
| `capture_time`, `utc_offset_minutes`, `make`, `model`, `width`, `height`, `duration_seconds`, `codec`, `content_identifier` | the fields of `FileMetadata`, each may be null |
| `extra` | `FileMetadata.extra` as a JSON object |

`capture_time` is the camera's local wall-clock time and carries no zone. `FileMetadata` comes back from the store exactly as it went in.

Two indexes cover `sha256`. `files_content_once` is unique and leaves out rows of kind `sidecar`: two photos marked the same way have byte-identical sidecars, and each shot keeps its own. `files_sha256` is a plain index over every row, for lookups by checksum.

### 2.4 `events`

One row per change or recorded fact. Section 5 describes it.

| Column | Meaning |
| --- | --- |
| `id` | primary key, in the order events happened |
| `at` | UTC time |
| `actor` | who or what made the change, for example `ingest` or `web` |
| `action` | what happened |
| `roll_id`, `shot_id`, `file_id` | the entities the event names, each may be null |
| `old`, `new` | the value before and after, for a change |
| `detail` | further facts as a JSON object |

## 3. Stage moves

1. A file is at one stage. A new file starts at `inbox`.
2. `Catalogue.move_shot_files(shot_id, to, actor=...)` moves every file of a shot together. The moves that exist are the pairs in `LEGAL_STAGE_MOVES` in `models.py`:

```
inbox ──▶ rejected ──▶ inbox
inbox ──▶ promoted ──▶ uploaded
```

3. The state of the file's roll decides which of those moves the store makes. `STAGE_MOVES_BY_ROLL_STATE` in `models.py` holds the table:

| Roll state | Moves allowed | Who makes them |
| --- | --- | --- |
| `ingested`, `analysed` | none | nobody. Review changes decisions, never stages |
| `approved` | `inbox` to `rejected`, `rejected` to `inbox`, `inbox` to `promoted`, `promoted` to `uploaded` | promote, upload, and a rerun of either after a crash |
| `uploaded` | none | nobody. The roll has finished |

4. Promote approves a roll before it changes a stage, and upload sets the roll to `uploaded` after its last stage change ([promote-upload.md](promote-upload.md) §2 and §5). So every stage change of the pipeline falls in `approved`, and a file of a finished roll cannot be walked back to `inbox` and on to `promoted` without a copy.
5. A move outside the table raises `IllegalStageMoveError` and changes nothing. The message names the file, its stage and the roll's state. If one file of the shot cannot make the move, no file moves.
6. Nothing leaves `uploaded`.
7. Moving a shot whose files are already at the target stage changes nothing and writes no event, whatever the roll's state.
8. A new stage adds its pairs to `LEGAL_STAGE_MOVES` and to the roll state they belong to in `STAGE_MOVES_BY_ROLL_STATE`. A test holds the two together: the table has an entry for every roll state, and its pairs are exactly the legal moves.

## 4. Decisions and roll states

1. `Catalogue.set_decision` changes a shot's decision while its roll is `ingested` or `analysed` (`REVIEWABLE_ROLL_STATES`). On any other roll it raises `RollNotReviewableError`, whatever the value.
2. `Catalogue.set_decisions(roll_id, decisions, actor=..., action=...)` sets the decisions of several shots of one roll and logs one event named `action` for the roll, all in one transaction. `decisions` is a sequence of `(shot_id, decision)` pairs. The review API uses it for a batch and for an undo, so a decision and the record that undo reads exist together or not at all.
   1. Each real change writes its own `decision_changed` event, as `set_decision` does. The `action` event follows them. Its detail is the caller's `detail` plus `changes`: one `{"shot_id", "old", "new"}` entry per real change, in the order given.
   2. It returns the real changes as `DecisionChange` values. A shot that already has the decision is not a change.
   3. When no decision changes, it logs nothing. `always_record=True` logs the `action` event even then, with an empty `changes` list: an undo uses it to close an action whose shots are already back.
   4. Any failure rolls the whole call back: no decision changes and no event is written. A roll past review raises `RollNotReviewableError`, and an unknown shot raises `UnknownShotError`.
   5. A shot of another roll, an empty action name and a name in `STATE_CHANGE_ACTIONS` are faults in the caller and raise `ValueError`.
3. `Catalogue.set_roll_state` accepts the moves in `LEGAL_ROLL_MOVES` and raises `IllegalRollMoveError` for any other.
4. Setting a decision or a roll state to the value it already has changes nothing and writes no event. This holds for `analysed` to `analysed` too. A unit that wants a record of a repeated analysis calls `record_event`.

## 5. The event log

1. Every change writes its event in the same transaction as the change. Either both exist or neither does.
2. The store writes these actions:

| Action | Written by | Names | `old` and `new` |
| --- | --- | --- | --- |
| `roll_created` | `create_roll` | the roll | null. `detail` holds the source and the shot and file counts |
| `decision_changed` | `set_decision`, `set_decisions` | the roll and the shot | the decision before and after |
| `stage_changed` | `move_shot_files` | the roll, the shot and the file, one event per file | the stage before and after |
| `roll_state_changed` | `set_roll_state` | the roll | the state before and after |

3. `Catalogue.record_event` logs a fact that changes no state, for example `duplicate_skipped` during ingest. It refuses the four action names above, so an event with one of those names always stands for a real change.
4. `set_decisions` also writes one event under the name its caller gives, for example the review API's `decision_action`. It refuses the four action names above too.
5. Events are append-only. Two triggers in the schema abort any `UPDATE` or `DELETE` on the table.
6. `Catalogue.events(roll_id=..., shot_id=..., file_id=...)` returns matching events, oldest first. An undo is a new event, so the log shows the action and its reversal.

## 6. Using the store

```python
from image_roll.catalogue.store import Catalogue

with Catalogue.open(settings.catalogue_db) as catalogue:
    roll = catalogue.create_roll(name, source, shots, actor="ingest")
    for shot in catalogue.list_shots(roll.id):
        catalogue.set_decision(shot.id, Decision.KEEP, actor="web")
```

1. `Catalogue.open` creates the parent folder and the file when they are missing and applies any pending migration.
2. `create_roll` writes the roll, its shots, their files and one `roll_created` event in one transaction. A failure at any point leaves no rows.
3. `create_roll` refuses a file whose `sha256` the catalogue already holds, or that appears twice in the new roll, with `DuplicateChecksumError`. A sidecar is exempt, and a sidecar's bytes never make a file of another kind a duplicate. Callers ask `catalogued_copies` first and skip those files.
4. `catalogued_copies(checksums)` returns, for each checksum the catalogue holds, a tuple of `CataloguedCopy`: the roll's name, the `rel_path`, the size and the kind of every file with that checksum, in the order catalogued. Only sidecars can give more than one. The file itself is at `00_inbox/<roll>/<rel_path>`. The catalogue says where a file belongs, and the caller checks the disk before it relies on the copy ([ingest.md](ingest.md) §6.3). `known_checksums(checksums)` returns only the set of checksums held.
5. `list_shots` orders by capture time, shots without one last, then by key. `list_rolls` returns the newest roll first. `list_files` returns files by id, which is the order `create_roll` received them.
6. Each write runs inside `BEGIN IMMEDIATE`, so two writers never interleave.

## 7. One thread per Catalogue

1. A `Catalogue` object belongs to the thread that opened it. SQLite raises `ProgrammingError` when another thread uses it.
2. The web API opens one `Catalogue` per request and closes it when the request ends. Opening is cheap: an up-to-date database needs no write.
3. Several processes may hold the same database open. A writer waits up to five seconds for the lock, then raises `CatalogueBusyError`.

## 8. Migrations

1. The schema is a series of files in `src/image_roll/catalogue/migrations/`, named `NNNN_short_name.sql` and numbered from `0001` without gaps. They ship inside the package.
2. `PRAGMA user_version` holds the number of the last migration applied. Opening a database applies every later one, each in its own transaction with the version bump.
3. A new migration is a new file with the next number. No code changes: `db.py` finds migrations by listing the folder.
4. Nobody edits an applied migration. A migration file holds no transaction statement of its own (`BEGIN TRANSACTION`, `COMMIT`, `ROLLBACK`).
5. A database with a higher version than the newest migration refuses to open (`CatalogueTooNewError`), so an old build cannot damage a newer schema.
6. Foreign keys are off while a migration runs, and on again afterwards. SQLite drops a constraint only by making the table again, and it refuses to drop a table that other rows point at. Before the commit, `PRAGMA foreign_key_check` must find every reference intact. One broken reference rolls the migration back with a `MigrationError`.
7. A migration that makes a table again creates the new table, copies every row with its id, drops the old table, renames the new one and creates the indexes again. The test for it runs on a database that holds rows other rows point at.

| Migration | What it does |
| --- | --- |
| `0001_initial` | `rolls`, `shots`, `files` and `events` |
| `0002_analysis` | the three analysis tables (§10) |
| `0003_sidecars_share_content` | makes `files` again without the column's `UNIQUE` on `sha256`, keeps every row and id, and adds the indexes `files_sha256` and `files_content_once` (§2.3) |

## 9. Errors

Every error below is an `ImageRollError` with a message and a hint. `CatalogueError` is their common base.

| Error | Raised when |
| --- | --- |
| `CatalogueOpenError` | SQLite cannot open the file, the file is no SQLite database, or it stays in WAL mode |
| `CatalogueTooNewError` | the database is newer than the code |
| `CatalogueBusyError` | another process holds the lock past the timeout |
| `CatalogueFullError` | the disk that holds the database has no room for a write. SQLite's own error is the `__cause__` |
| `CatalogueReadOnlyError` | the database file, its folder or its filesystem refuses writes. SQLite's own error is the `__cause__` |
| `MigrationError` | a migration fails or the migration files have a gap or a repeat in their numbers |
| `UnknownRollError`, `UnknownShotError` | no roll or shot has that name or id |
| `InvalidRollError` | a new roll has an unusable name, a repeated shot key or an unusable file path |
| `DuplicateRollError` | a roll with that name exists |
| `DuplicateChecksumError` | the catalogue already holds a file with that content, and neither file is a sidecar |
| `IllegalStageMoveError` | the stage move is outside the legal set, or the roll's state does not allow it (§3) |
| `IllegalRollMoveError` | the roll state move is outside the legal set |
| `RollNotReviewableError` | a caller sets a decision on a roll past review |

## 10. Analysis results

Migration `0002_analysis` adds three `STRICT` tables for what `image-roll analyse` stores. [analysis.md](analysis.md) describes how the values are made. The types are in `analysis_models.py`.

Every row here is a suggestion for the reviewer. The decision stays in `shots.decision`, and no method in this section changes it.

### 10.1 `analysis_groups`

One row per group of shots in an analysed roll.

| Column | Meaning |
| --- | --- |
| `id` | primary key. A new analysis of the roll gives new ids |
| `roll_id` | the group's roll |
| `position` | the group's place in the roll from 0, by its earliest shot. Unique within the roll |
| `kind` | `burst`, `similar` or `single` (`GroupKind`) |

### 10.2 `analysis_shots`

One row per analysed shot. A video has no row. A shot of a roll that has not been analysed has no row.

| Column | Meaning |
| --- | --- |
| `shot_id` | primary key, and the shot the row describes |
| `roll_id`, `group_id` | the shot's roll and group |
| `position` | the shot's place in its group from 0, in capture order |
| `source_file_id` | the file the shot was seen through. Null when no file gave an image |
| `no_preview_reason` | why there is no preview, in plain words. Null when there is one |
| `dhash` | the 64-bit difference hash as 16 hex digits |
| `proxy_digest` | SHA-256 of the cached preview file |
| `rank` | 1 for the best frame of the group. Null for a shot with no score |
| `score` | 0 to 100. Null for a shot with no preview |
| `suggestion` | `pick`, `reject` or `none` (`Suggestion`) |
| `suggestion_reason` | why the shot is a suggested reject |
| `analysed_at` | UTC time of the analysis run. A re-rank leaves it alone |

### 10.3 `analysis_signals`

One row per signal per analysed shot, so a re-rank needs no image.

| Column | Meaning |
| --- | --- |
| `shot_id`, `name` | the shot and the signal, together the primary key |
| `value` | the measurement in the signal's own unit |
| `score` | the same reading from 0 to 1, where 1 is best |
| `reasons` | short reasons in plain words, as a JSON array |

### 10.4 Methods

1. `replace_roll_analysis(roll_id, groups)` stores a roll's results in one transaction and removes the results the roll had. A refused or failed write leaves the previous results in place.
2. `update_rankings(roll_id, rankings)` rewrites `rank`, `score`, `suggestion` and `suggestion_reason` for the shots named. Groups, positions and readings stay as they are.
3. `list_analysis_groups(roll_id)` returns the roll's groups in display order, each with its shots' results in capture order. `AnalysisGroup.pick` is the suggested pick.
4. `get_shot_analysis(shot_id)` returns one shot's `ShotAnalysis`, or `None` when the shot has no row. `ShotAnalysis.source_sha256` is the key of the shot's cached proxies.
5. Both writes raise `RollNotReviewableError` on a roll that is `approved` or `uploaded`. Results are fixed once a roll leaves review. They stay readable.
6. Both writes raise `InvalidAnalysisError` (a `CatalogueError`) for a shot of another roll, a shot named twice, an empty group, a source file of another shot, a shot with no stored result, or a score or rank out of range.
7. Neither write logs an event, because neither changes a stage, a decision or a roll state. The analysis run logs one `roll_analysed` or `roll_reranked` event through `record_event`, with its counts in `detail`.
