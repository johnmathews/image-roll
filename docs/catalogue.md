# Catalogue

**Status:** active. **Last updated:** 2026-12-29. **Last verified:** 2026-12-29 for §2.2, §4, §5, §8 and §11.7, 2026-12-28 for §16, 2026-12-27 for the rest ([tests](../tests/catalogue/), [removal tests](../tests/catalogue/test_remove_roll.py), [bring-back tests](../tests/retention/test_bring_back.py), [upload record tests](../tests/catalogue/test_not_in_immich.py), [password tests](../tests/catalogue/test_account.py), [rating tests](../tests/catalogue/test_ratings.py), [edit tests](../tests/catalogue/test_edit.py), [finished photo tests](../tests/catalogue/test_finished.py)). **Supersedes:** none. **Covers:** `src/image_roll/catalogue/`.

> Purpose
>
> What the catalogue database holds and how code reads and changes it, for an engineer or agent
> building on `image_roll.catalogue.store.Catalogue`. The reasons behind the design are in
> [ADR-0002](adr/0002-sqlite-catalogue-with-numbered-migrations.md),
> [ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md),
> [ADR-0010](adr/0010-keep-only-the-keepers.md),
> [ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md),
> [ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md),
> [ADR-0030](adr/0030-reviewer-preferences-live-in-the-catalogue.md),
> [ADR-0039](adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md) and
> [ADR-0046](adr/0046-an-edit-is-one-document-in-the-catalogue.md).

## 1. What it is

1. The catalogue is one SQLite file. `Settings.catalogue_db` gives its path, `10_cull/catalogue.db` by default.
2. `image-roll init` creates the dataset folders and the database. Running it again changes nothing.
3. `Catalogue` in `store.py` is the only code that reads or writes rows. `db.py` opens the connection and applies migrations.
4. Every connection uses the rollback journal (`journal_mode=DELETE`) with foreign keys on. No connection uses WAL, because WAL fails on a network share. Opening a database that another tool left in WAL mode switches it back.

## 2. Tables

Every table is `STRICT`: the four of migration 0001, the three analysis tables of 0002 (§10), the two retired tables of 0004 (§11.5), the `account` table of 0006 (§13), the `preferences` table of 0008 (§14), the `preset_sliders` table of 0009, the `preset_curves` table of 0010 and the `preset_points` table of 0011 (§15), the `edits` table of 0012 (§16), and the two tables of 0013 (§17). Times are ISO 8601 text in UTC with microseconds, for example `2026-12-12T09:15:49.123456+00:00`, so text order is time order. Migration `0003_sidecars_share_content` made the `files` table again to change the index on `sha256` (§2.3), `0004_retention` made `rolls` and `files` again for the retention stages (§11), `0005_not_in_immich` added one column to `files` (§12), `0006_account` added the `account` table (§13), `0007_rating` added one column to `shots` (§4), `0008_preferences` added the `preferences` table (§14), `0009_preset_sliders` added the `preset_sliders` table, `0010_preset_curves` the `preset_curves` table and `0011_preset_points` the `preset_points` table (§15), `0012_edits` the `edits` table (§16), `0013_finished_photos` the tables `finished_photos` and `finished_luts` (§17), and `0014_retired_not_in_immich` added two columns to `retired_files` (§11.5).

### 2.1 `rolls`

One row per import.

| Column | Meaning |
| --- | --- |
| `id` | primary key, `AUTOINCREMENT`: an id is never given twice, also after its roll is retired |
| `name` | unique, and the name of the roll's folder under `00_inbox`. A retired roll's name is refused |
| `source` | where the roll came from, for example a camera model slug |
| `state` | `ingested`, `analysed`, `approved`, `uploaded`, `nothing_kept` or `closed` (§4) |
| `created_at` | UTC time `create_roll` wrote the roll |

### 2.2 `shots`

One row per capture. A decision applies to the whole shot.

| Column | Meaning |
| --- | --- |
| `id` | primary key |
| `roll_id` | the shot's roll |
| `key` | unique within the roll, for example `DCIM/100_FUJI/DSCF0001` |
| `shape` | which files make up the shot (`ShotShape`) |
| `decision` | `undecided` or `keep`. The column also allows `reject`, which only a release before [ADR-0013](adr/0013-keep-or-nothing.md) wrote (§4, item 8) |
| `capture_time`, `make`, `model` | taken from the shot's primary file, each may be null |
| `rating` | 1 to 5 stars, or null. Only a shot whose `decision` is `keep` may hold one: a `CHECK` refuses any other row (§4, item 9, [ADR-0022](adr/0022-star-ratings-ride-on-keep.md)) |
| `viewed` | 1 when the reviewer moved on from the shot or decided on it, else 0, the default (§4, item 10, [ADR-0056](adr/0056-a-shot-is-viewed-or-not.md)) |

### 2.3 `files`

One row per file of a roll that is still in the catalogue. A retired roll's files are in `retired_files` (§11.5).

| Column | Meaning |
| --- | --- |
| `id` | primary key. Within a shot the primary file has the lowest id |
| `roll_id`, `shot_id` | the file's roll and shot |
| `rel_path` | path inside the roll folder, unique within the roll |
| `size` | bytes |
| `sha256` | checksum. Unique across the whole catalogue for every kind except `sidecar` |
| `kind`, `format` | `FileKind` and the canonical format name |
| `stage` | `inbox`, `rejected`, `promoted`, `uploaded`, `archived`, `set_aside` or `deleted` (§3) |
| `capture_time`, `utc_offset_minutes`, `make`, `model`, `width`, `height`, `duration_seconds`, `codec`, `content_identifier` | the fields of `FileMetadata`, each may be null |
| `extra` | `FileMetadata.extra` as a JSON object |
| `library_path` | where the keeper is under `library/`, relative to it. Set exactly while the stage is `archived` |
| `archived_at` | UTC time the file was recorded as archived. Set exactly while the stage is `archived` |
| `set_aside_at` | UTC time the file was set aside. Set exactly while the stage is `set_aside` or `deleted`. The 14 days count from it |
| `deleted_at` | UTC time the deletion was recorded. Set exactly while the stage is `deleted` |
| `not_in_immich` | what immich-go's log said about a kept file it left out of the upload, for example `discovered unknown file: useless file`. Null for a file Immich holds and for a file that was never uploaded. Set only by `record_upload`, only at stage `uploaded` or `archived`, and never changed once set (§12) |

`capture_time` is the camera's local wall-clock time and carries no zone. `FileMetadata` comes back from the store exactly as it went in.

`CHECK` constraints tie each of the last four columns to the stage, so a row cannot say `set_aside` without a time or `archived` without a place. A fifth refuses a `set_aside_at` that is not in the time shape of §2: `deletable_files` compares that column as text. A sixth allows `not_in_immich` only on a file at `uploaded` or `archived`, and never as empty or blank text.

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

1. A file is at one stage. A new file starts at `inbox`. A file is at `rejected` when promote did not keep its shot, which is every shot not marked keep. The stage keeps its name (§4, item 8). The review API sends it as `not_kept` ([api.md](api.md) §4.4).
2. The moves that exist are the pairs in `LEGAL_STAGE_MOVES` in `models.py`:

```
inbox ──▶ rejected ──▶ inbox
inbox ──▶ promoted ──▶ uploaded ──▶ archived
          rejected ──▶ set_aside ──▶ deleted
```

3. The state of the file's roll decides which of those moves the store makes. `STAGE_MOVES_BY_ROLL_STATE` in `models.py` holds the table:

| Roll state | Moves allowed | Who makes them |
| --- | --- | --- |
| `ingested`, `analysed` | none | nobody. Review changes decisions, never stages |
| `approved` | `inbox` to `rejected`, `rejected` to `inbox`, `inbox` to `promoted`, `promoted` to `uploaded` | promote, upload, and a rerun of either after a crash |
| `uploaded` | `uploaded` to `archived`, `rejected` to `set_aside` | the archive step (`mark_archived`), then the close (`close_roll`) |
| `nothing_kept` | `rejected` to `set_aside` | the close (`close_roll`) |
| `closed` | `set_aside` to `deleted` | the retention sweep (`mark_deleted`) |

4. Promote approves a roll before it changes a stage, and upload sets the roll to `uploaded` after its last stage change ([promote-upload.md](promote-upload.md) §2 and §5). So a file of a roll past `approved` cannot be walked back to `inbox` and on to `promoted` without a copy.
5. `Catalogue.move_shot_files(shot_id, to, actor=...)` moves every file of a shot together. It makes the four moves of an `approved` roll. The stages in `RETENTION_STAGES` (`archived`, `set_aside`, `deleted`) each carry a place or a time, so each has its own method (§11) and `move_shot_files` refuses them.
6. A move outside the table raises `IllegalStageMoveError` and changes nothing. The message names the file, its stage and the roll's state. If one file of the shot cannot make the move, no file moves.
7. Nothing leaves `archived` or `deleted`. A file at `set_aside` has one other way out than its deletion, and it is no pair in the table: `bring_back_roll` takes it out of the closed roll and into a new one, at `inbox` (§11.7).
8. Moving a shot whose files are already at the target stage changes nothing and writes no event, whatever the roll's state.
9. A new stage adds its pairs to `LEGAL_STAGE_MOVES` and to the roll state they belong to in `STAGE_MOVES_BY_ROLL_STATE`. A test holds the two together: the table has an entry for every roll state, and its pairs are exactly the legal moves.
10. `Catalogue.move_roll_files(roll_id, moves, actor=...)` makes the moves of many shots of one roll in one transaction. `moves` is a sequence of `(shot_id, to)` pairs, made in the order given. Promote uses it for every stage change of an approval, so a 936-shot roll is one commit, not 936: each commit of the rollback journal locks out the review app's reads for a moment ([#56](https://github.com/johnmathews/image-roll/issues/56)).
    1. Each pair follows the rules of `move_shot_files`: the same checks per file, the same refusal of the stages in `RETENTION_STAGES`, the same one `stage_changed` event per file, and no change and no event for a shot whose files are at `to` already.
    2. A later pair sees what an earlier one did. `[(shot, "inbox"), (shot, "promoted")]` takes a shot at `rejected` to `promoted`, with an event for each step.
    3. All or nothing: when any pair's move is refused, it raises `IllegalStageMoveError` and no file of the roll moves. An unknown shot raises `UnknownShotError`, and a shot of another roll is a fault in the caller (`ValueError`). Neither changes anything.

## 4. Decisions and roll states

1. `Catalogue.set_decision` changes a shot's decision while its roll is `ingested` or `analysed` (`REVIEWABLE_ROLL_STATES`). On any other roll it raises `RollNotReviewableError`, whatever the value. Clearing a keep clears the shot's stars too (item 9), and a change of the decision marks the shot viewed (item 10).
2. `Catalogue.set_decisions(roll_id, decisions, actor=..., action=..., ratings=..., viewed=...)` sets the decisions and stars of several shots of one roll and logs one event named `action` for the roll, all in one transaction. `decisions` is a sequence of `(shot_id, decision)` pairs. `ratings` maps a shot id to its new stars, 1 to 5, or to `None` to clear them. A shot it leaves out keeps its stars while it stays kept. The review API uses it for a batch, for one shot's keep and stars, and for an undo, so a decision and the record that undo reads exist together or not at all.
   1. Each real change writes its own events: `decision_changed` when the decision moves, as `set_decision` does, and `rating_changed` when the stars do. The `action` event follows them. Its detail is the caller's `detail` plus `changes`: one `{"shot_id", "old", "new", "old_rating", "new_rating", "old_viewed", "new_viewed"}` entry per real change, in the order given. The last two are true or false. An entry from before stars has no rating keys, and one from before migration 0016 has no viewed keys.
   2. It returns the real changes as `DecisionChange` values, which carry the old and new rating and whether the shot was and is viewed. A shot that already has the decision and the stars is not a change, and is not marked viewed. A change of stars alone is one.
   3. When no decision changes, it logs nothing. `always_record=True` logs the `action` event even then, with an empty `changes` list: an undo uses it to close an action whose shots are already back.
   4. Any failure rolls the whole call back: no decision changes and no event is written. A roll past review raises `RollNotReviewableError`, and an unknown shot raises `UnknownShotError`.
   5. A shot of another roll, the decision `reject`, an empty action name and a name in `STATE_CHANGE_ACTIONS` are faults in the caller and raise `ValueError`. So are stars for a shot that is not set to `keep` in the same call, stars outside 1 to 5 or not a whole number, and stars or a `viewed` value for a shot the call does not name.
   6. Each shot that changes is marked viewed. `viewed` says otherwise for the shots it names: `True` or `False` sets it, and `None` leaves it as it is. A kept shot is viewed whatever `viewed` says. For a shot named there, a change of `viewed` alone is a real change. An undo passes what each shot had, and a redo passes `True`.
3. A roll is in one state. `LEGAL_ROLL_MOVES` holds the moves:

| State | Meaning | Moves on to |
| --- | --- | --- |
| `ingested` | catalogued, under review | `analysed`, `approved` |
| `analysed` | analysis results stored, under review | `analysed`, `approved` |
| `approved` | decisions fixed. Promote and upload are at work | `uploaded`, `nothing_kept` |
| `uploaded` | the upload is recorded: immich-go finished cleanly. Immich holds every kept file except those marked `not_in_immich` (§12) | `closed` |
| `nothing_kept` | no shot was kept and the reviewer confirmed it. Nothing was uploaded, and nothing is waiting to be | `closed` |
| `closed` | every keeper is `archived` and every other file is set aside. The inbox roll is gone | nothing. `retire_roll` removes the roll (§11.4) |

   A roll that is `ingested` or `analysed` can also leave the catalogue whole: `remove_roll` (§11.6).

4. `Catalogue.set_roll_state` accepts those moves and raises `IllegalRollMoveError` for any other. It refuses `closed` too: only `close_roll` closes a roll, because closing sets the files at `rejected` aside in the same transaction (§11.2).
5. A roll reaches `closed` only from `uploaded` or `nothing_kept` (`CLOSABLE_ROLL_STATES`). So `closed` says the roll's upload is recorded, or that it had nothing to upload and the reviewer confirmed that.
6. Promote records a roll confirmed as having nothing kept as `nothing_kept`, with a `nothing_to_upload` event. `close_roll` closes that roll like any other.
7. Setting a decision or a roll state to the value it already has changes nothing and writes no event. This holds for `analysed` to `analysed` too. A unit that wants a record of a repeated analysis calls `record_event`.
8. **Two decisions, and the names that stay** ([ADR-0013](adr/0013-keep-or-nothing.md)). A shot is `undecided` or `keep`. `set_decision` and `set_decisions` refuse `Decision.REJECT` with `ValueError`. A row that holds `reject` from an earlier release is not rewritten, and no migration runs: `Decision.shown` gives `undecided` for it, which is what the review API sends, and promote does not keep it. Setting such a shot to `undecided` or `keep` is a real change and is logged. The internal names keep their old word, because renaming them would rewrite rows, events and a folder on disk for no change in behaviour: the stage `rejected` (`Stage.REJECTED`), the stage `set_aside`, the folder `_rejected/`, the stored suggestion `reject` (`Suggestion.REJECT`) and `REJECT_RETENTION`.
9. **Stars ride on keep** ([ADR-0022](adr/0022-star-ratings-ride-on-keep.md)). `Shot.rating` is 1 to 5 or `None`, and only a kept shot holds stars. Setting a shot to `undecided` clears its stars in the same statement, so a row never holds stars without its keep, and the schema's `CHECK` refuses one that would. Stars change only while the roll is under review, through `set_decisions`. Promote reads them once the roll is approved and writes them into the outbox as XMP sidecars ([promote-upload.md](promote-upload.md) §2.3).
10. **Viewed or not** ([ADR-0056](adr/0056-a-shot-is-viewed-or-not.md)). `Shot.viewed` is true once the reviewer moved on from the shot or decided on it. It is for the review screen alone: promote, upload, the close, the sweep and `deletable_files` never read it.
    1. `Catalogue.set_viewed(roll_id, shot_ids, viewed, actor=...)` marks shots of one roll, or takes the mark away, in one transaction. It returns the ids that changed, in the order given.
    2. It writes one `shots_viewed` event for the call, and none when nothing changed. A kept shot stays viewed: `False` for it changes nothing.
    3. It changes no decision. A roll past review raises `RollNotReviewableError`, an unknown shot `UnknownShotError`, and a shot of another roll `ValueError`. Nothing is changed then.
    4. `create_roll` and `bring_back_roll` make shots that are not viewed.

## 5. The event log

1. Every change writes its event in the same transaction as the change. Either both exist or neither does.
2. The store writes these actions:

| Action | Written by | Names | `old` and `new` |
| --- | --- | --- | --- |
| `roll_created` | `create_roll` | the roll | null. `detail` holds the source and the shot and file counts |
| `decision_changed` | `set_decision`, `set_decisions` | the roll and the shot | the decision before and after |
| `rating_changed` | `set_decision`, `set_decisions` | the roll and the shot | the stars before and after, `1` to `5`, or null for none |
| `shots_viewed` | `set_viewed` | the roll | null. `detail` holds `viewed`, true or false, and `shot_ids`, the shots that changed. A decision writes none: the caller's `action` event holds `old_viewed` and `new_viewed` (§4, item 2) |
| `stage_changed` | `move_shot_files`, `move_roll_files`, `mark_archived`, `close_roll`, `mark_deleted`, `bring_back_roll` | the roll, the shot and the file, one event per file | the stage before and after. `detail` holds `library_path` for an archived file |
| `roll_state_changed` | `set_roll_state`, `close_roll`, `record_upload` | the roll | the state before and after |
| `roll_retired` | `retire_roll` | nothing: the roll's rows are gone | null. `detail` holds the roll's name and its counts |
| `roll_removed` | `remove_roll` | nothing: the roll's rows are gone | null. `detail` holds the roll's name and its counts |
| `roll_brought_back` | `bring_back_roll` | the new roll | null. `detail` holds the old roll's name (`from`) and the shot and file counts |
| `password_changed` | `store_password` | nothing | null. `detail` holds the user name. Never the hash (§13) |
| `password_forgotten` | `forget_password` | nothing | null. `detail` holds the user name of the row it removed (§13) |
| `preference_changed` | `set_preferences` | nothing | the preference's value before and after, its default where none was set. `detail` holds its `name` (§14) |
| `preset_sliders_changed` | `set_preset_look` | nothing | the look before and after: the three sliders, then what its curve has and the points that are on, for example `shadows 20, midtone_contrast 35, highlights -25, darkest 10, point 72 to 74, black_point 40`. The name is from before there was a curve. `detail` holds the `preset` (§15) |
| `edit_changed` | `set_edit` | the roll, the shot and the file the edit belongs to | the edit's document before and after, as JSON, or null for none (§16) |

3. `Catalogue.record_event` logs a fact that changes no state, for example `duplicate_skipped` during ingest. It refuses the action names above, so an event with one of those names always stands for a real change.
4. `set_decisions`, `set_edit` and `record_upload` also write one event under the name their caller gives, for example the review API's `decision_action` and upload's `upload_succeeded`. They refuse the action names above too.
5. Events are append-only. Two triggers in the schema abort any `UPDATE` on the table and any `DELETE` but one: the events of a roll that `retire_roll` or `bring_back_roll` is retiring (§11.4, §11.7) or `remove_roll` is removing (§11.6).
6. `Catalogue.events(roll_id=..., shot_id=..., file_id=...)` returns matching events, oldest first. An undo is a new event, so the log shows the action and its reversal.
7. `Catalogue.newest_recorded_time()` is the newest `at` in the log, or `None` for an empty log. The clock check of §11.3 reads it. Retiring a roll writes a `roll_retired` event and removing one a `roll_removed` event, so the log never loses its newest time. `check_clock(now, doing)` raises `ClockBehindError` when `now` is earlier than that time: the sweep calls it before it changes anything.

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
3. `create_roll` refuses a name a roll has or a retired roll had (`DuplicateRollError`). It refuses a file whose `sha256` the catalogue already holds, or that appears twice in the new roll, with `DuplicateChecksumError`. A sidecar is exempt, and a sidecar's bytes never make a file of another kind a duplicate. Callers ask `catalogued_copies` first and skip those files.
4. `catalogued_copies(checksums)` returns, for each checksum the catalogue holds, a tuple of `CataloguedCopy`: the roll's name, the `rel_path`, the size, the kind, the stage and the `library_path` of every file with that checksum, in the order catalogued. Only sidecars can give more than one. The stage says where the file belongs: `00_inbox/<roll>/<rel_path>` up to `uploaded`, `library/<library_path>` at `archived`, `_rejected/<roll>/<rel_path>` at `set_aside`, and nowhere at `deleted`. The catalogue says where a file belongs, and the caller checks the disk before it relies on the copy ([ingest.md](ingest.md) §6.3). `known_checksums(checksums)` returns only the set of checksums held. Neither reads the retired tables: `retired_copies` does (§11.5).
5. `recorded_sizes(rel_paths)` returns, for each of these paths that the catalogue holds, the sizes recorded there: a live roll's file at any stage, and a retired roll's file whose fate is `archived` or `deleted`. A removed roll's file is left out. Ingest reads it to choose which card files to read before it copies ([ingest.md](ingest.md) §3.3). It says nothing of content: the checksum decides. No index covers `rel_path`, so each 500 paths cost one pass over `files` and `retired_files`.
6. `list_shots` orders by capture time, shots without one last, then by key. `list_rolls` returns the newest roll first. `list_files` returns files by id, which is the order `create_roll` received them. `search_shots(ShotMatch)` finds shots across every roll in one query: by part of a file name or of the camera's make and model, the start of the capture time, or the time of day; a reason, shape or suggestion narrows it. The newest roll comes first, then the contact sheet's order.
7. Each write runs inside `BEGIN IMMEDIATE`, so two writers never interleave.

## 7. One thread per Catalogue

1. A `Catalogue` object belongs to the thread that opened it. SQLite raises `ProgrammingError` when another thread uses it.
2. The web API opens one `Catalogue` per request and closes it when the request ends. Opening is cheap: an up-to-date database needs no write.
3. Several processes may hold the same database open. A writer waits up to five seconds for the lock, then raises `CatalogueBusyError`.

## 8. Migrations

1. The schema is a series of files in `src/image_roll/catalogue/migrations/`, named `NNNN_short_name.sql` and numbered from `0001` without gaps. They ship inside the package.
2. `PRAGMA user_version` holds the number of the last migration applied. Opening a database applies every later one, each in its own transaction with the version bump.
3. A new migration is a new file with the next number. No code changes: `db.py` finds migrations by listing the folder.
4. Nobody edits a migration that a release has shipped. `0004_retention` was amended once before its first release, for the removal of a roll (§11.6). A migration file holds no transaction statement of its own (`BEGIN TRANSACTION`, `COMMIT`, `ROLLBACK`).
5. A database with a higher version than the newest migration refuses to open (`CatalogueTooNewError`), so an old build cannot damage a newer schema.
6. Foreign keys are off while a migration runs, and on again afterwards. SQLite drops a constraint only by making the table again, and it refuses to drop a table that other rows point at. Before the commit, `PRAGMA foreign_key_check` must find every reference intact. One broken reference rolls the migration back with a `MigrationError`.
7. A migration that makes a table again creates the new table, copies every row with its id, drops the old table, renames the new one and creates the indexes again. The test for it runs on a database that holds rows other rows point at.
8. Dropping a table drops its triggers without a word. A migration that makes `rolls`, `files`, `events`, `retired_rolls` or `retired_files` again creates that table's triggers again, and a test lists every trigger the schema must hold. One that makes `rolls` again also keeps its `sqlite_sequence` value, so a retired roll's id is not given out again.
9. A migration runs whole or not at all. A process killed part-way leaves SQLite's rollback journal, and the next open restores the catalogue as it was and applies the migration from the start. `0004_retention` also finishes on a catalogue that holds a stray `rolls_new` or `files_new` table or some of its own triggers, which only a run of its statements by hand can leave. It never reads a stray table: when `rolls` or `files` itself is missing it fails and changes nothing.

| Migration | What it does |
| --- | --- |
| `0001_initial` | `rolls`, `shots`, `files` and `events` |
| `0002_analysis` | the three analysis tables (§10) |
| `0003_sidecars_share_content` | makes `files` again without the column's `UNIQUE` on `sha256`, keeps every row and id, and adds the indexes `files_sha256` and `files_content_once` (§2.3) |
| `0004_retention` | makes `rolls` and `files` again with the retention states, stages and columns, keeps every row and id, adds `retired_rolls` and `retired_files`, and replaces the delete trigger on `events` (§11). The retired tables also take a roll removed under review (§11.6). One-way: older code refuses a catalogue at version 4 |
| `0005_not_in_immich` | adds the column `not_in_immich` to `files` with its `CHECK`, null in every row it keeps, and the trigger `files_not_in_immich_kept` (§12). A row written before it reads as in Immich. One-way: older code refuses a catalogue at version 5 |
| `0006_account` | adds the table `account`, empty, for the login's password once it is changed (§13). No other table changes, and until a password is changed the settings file's logs in as before. One-way: older code refuses a catalogue at version 6 |
| `0007_rating` | adds the column `rating` to `shots` with its `CHECK`, null in every row it keeps: no shot has stars until someone gives them (§4, item 9). A stored `reject` stays as it is. One-way: older code refuses a catalogue at version 7 |
| `0008_preferences` | adds the table `preferences`, empty, for the reviewer's preferences (§14). No other table changes, and every preference reads as its default until the reviewer sets it. One-way: older code refuses a catalogue at version 8 |
| `0009_preset_sliders` | adds the table `preset_sliders`, empty, for the sliders that define a preset's look (§15). No other table changes, and no preset is adjusted until somebody saves its sliders. One-way: older code refuses a catalogue at version 9 |
| `0010_preset_curves` | adds the table `preset_curves`, empty, for the curve of a preset (§15.2). No other table changes, and saved sliders stay as they are. One-way: older code refuses a catalogue at version 10 |
| `0011_preset_points` | adds the table `preset_points`, empty, for the black and the white point of a preset (§15.3). No other table changes, and saved sliders and curves stay as they are. One-way: older code refuses a catalogue at version 11 |
| `0012_edits` | adds the table `edits`, empty, for the edit of a photo (§16). No other table changes. One-way: older code refuses a catalogue at version 12 |
| `0013_finished_photos` | adds the tables `finished_luts` and `finished_photos`, empty, for the photos made of edits (§17). No other table changes, and a roll approved before it gets none. One-way: older code refuses a catalogue at version 13 |
| `0014_retired_not_in_immich` | adds the columns `immich_recorded` and `not_in_immich` to `retired_files`, null in every row it keeps, and creates the trigger `retired_files_match` again so that it compares them (§11.5). A file retired before it reads as not known. One-way: older code refuses a catalogue at version 14 |
| `0015_turn` | changes no table and no row: the document of an edit has a new field, `turn` (§16.2), and an edit from before reads as not turned. One-way: older code would take an edit with the field for a damaged one, and refuses a catalogue at version 15 |
| `0016_viewed` | adds the column `viewed` to `shots`, 0 or 1: 1 in each row whose decision is `keep`, 0 in every other (§4, item 10). It changes no decision and no event, so an action from before it does not say whether its shots were viewed. One-way: older code refuses a catalogue at version 16 |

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
| `IllegalRollMoveError` | the roll state move is outside the legal set, `set_roll_state` is asked to close a roll, or `record_upload` meets a roll that is not `approved` |
| `RollNotReviewableError` | a caller sets a decision or an edit on a roll past review |
| `UnknownFileError` | no file has that id |
| `InvalidLibraryPathError` | a path given to `mark_archived` is absolute, empty or climbs out with `..`, or the file is already archived somewhere else |
| `RollNotClosableError` | `close_roll` meets a roll whose upload is not recorded, or one with a file that is neither `archived` nor `rejected` |
| `ClockBehindError` | the clock reads earlier than the newest time in the event log (§11.3) |
| `FileNotDeletableError` | `mark_deleted` is asked to record a deletion that `deletable_files` does not allow |
| `RollNotRetirableError` | `retire_roll` meets a roll that is not `closed`, or one with a file that is neither `archived` nor `deleted` |
| `RollNotRemovableError` | `remove_roll` or `check_removable` meets a roll that is past review, or one with a file past `inbox` |
| `RollNotReturnableError` | `bring_back_roll` or `check_returnable` meets a roll that is not `closed`, one with nothing set aside, or one with a file already deleted |
| `InvalidPreferenceError` | `set_preferences` gets no change, a name that is not a preference, or a value the preference does not take (§14) |
| `InvalidLookError` | `look.checked` gets a look with a part too few, one that does not exist, or a value out of its range or its order (§15.3) |
| `InvalidEditError` | `edit.checked` gets a document with a field too few, one that does not exist, or a value the field does not take, or `set_edit` gets a preset for a shot with no RAW (§16) |
| `NoEditPossibleError` | `set_edit` meets a video, or a shot with no RAW, JPG or HEIC (§16) |
| `EditConflictError` | `set_edit` is given another version than the stored edit's (§16) |
| `UnreadableEditError` | a stored edit is not one that this release takes (§16) |

## 10. Analysis results

Migration `0002_analysis` adds three `STRICT` tables for what `image-roll analyse` stores. [analysis.md](analysis.md) describes how the values are made. The types are in `analysis_models.py`.

Every row here is a suggestion for the reviewer. The decision stays in `shots.decision`, and no method in this section changes it.

### 10.1 `analysis_groups`

One row per group of shots in an analysed roll.

| Column | Meaning |
| --- | --- |
| `id` | primary key. A new analysis of the roll gives new ids |
| `roll_id` | the group's roll |
| `position` | the group's place in the roll from 0, by its earliest shot, the videos' groups after every group of photos. Unique within the roll |
| `kind` | `burst`, `similar` or `single` (`GroupKind`) |

### 10.2 `analysis_shots`

One row per analysed shot. A video's row holds its poster, or the reason it has none, and no hash, digest, signal, score, rank or suggestion: it sits alone in a `single` group after the photos' groups ([analysis.md](analysis.md) §2.5). A shot of a roll that has not been analysed has no row, and nor has a video of a roll analysed before videos had posters.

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
| `score` | 0 to 100, with sharpness on the roll's scale. Null for a shot with no preview |
| `suggestion` | `pick`, `reject` or `none` (`Suggestion`). The API sends `reject` as `skip` |
| `suggestion_reason` | why the shot is a suggested skip |
| `analysed_at` | UTC time of the analysis run. A re-rank leaves it alone |

### 10.3 `analysis_signals`

One row per signal per analysed shot, so a re-rank needs no image.

| Column | Meaning |
| --- | --- |
| `shot_id`, `name` | the shot and the signal, together the primary key |
| `value` | the measurement in the signal's own unit |
| `score` | the same reading from 0 to 1, where 1 is best, on a fixed scale. Ranking counts sharpness on its roll's scale from `value` instead ([analysis.md](analysis.md) §5.2) |
| `reasons` | short reasons in plain words, as a JSON array |

### 10.4 Methods

1. `replace_roll_analysis(roll_id, groups)` stores a roll's results in one transaction and removes the results the roll had. A refused or failed write leaves the previous results in place.
2. `update_rankings(roll_id, rankings)` rewrites `rank`, `score`, `suggestion` and `suggestion_reason` for the shots named. Groups, positions and readings stay as they are.
3. `list_analysis_groups(roll_id)` returns the roll's groups in display order, each with its shots' results in capture order. `AnalysisGroup.pick` is the suggested pick.
4. `get_shot_analysis(shot_id)` returns one shot's `ShotAnalysis`, or `None` when the shot has no row. `ShotAnalysis.source_sha256` is the key of the shot's cached proxies.
5. Both writes raise `RollNotReviewableError` on a roll that is `approved` or `uploaded`. Results are fixed once a roll leaves review. They stay readable.
6. Both writes raise `InvalidAnalysisError` (a `CatalogueError`) for a shot of another roll, a shot named twice, an empty group, a source file of another shot, a shot with no stored result, or a score or rank out of range.
7. Neither write logs an event, because neither changes a stage, a decision or a roll state. The analysis run logs one `roll_analysed` or `roll_reranked` event through `record_event`, with its counts in `detail`, and for `roll_analysed` the seconds each pass took ([analysis.md](analysis.md) §1).

## 11. Retention

[ADR-0010](adr/0010-keep-only-the-keepers.md) keeps only the keepers. This section is what the catalogue gives the archive step, the close, the retention sweep ([promote-upload.md](promote-upload.md) §15) and ingest for that. The files on disk are theirs to move: each makes the catalogue call that matches what it did.

### 11.1 Archiving a keeper

1. `mark_archived(file_id, library_path, actor=...)` moves one file from `uploaded` to `archived` and records `library_path` and the time. Its roll must be `uploaded`. It returns the `FileRecord`.
2. `library_path` is relative to `library/`, for example `2026/12/01/DSCF0001.RAF`. An absolute path, an empty one and one with `..` raise `InvalidLibraryPathError`.
3. A file already archived at the same path is returned unchanged and nothing is logged, so a rerun after a crash is safe. A different path raises `InvalidLibraryPathError`: an archived file does not move.
4. The files of a shot are archived one by one, so a shot can be part `uploaded` and part `archived` between two calls.

### 11.2 Closing a roll

1. `close_roll(roll_id, actor=...)` sets every `rejected` file of the roll to `set_aside` with one `set_aside_at`, and the roll to `closed`, in one transaction. It logs one `stage_changed` event per file and one `roll_state_changed` event. It returns the `Roll`.
2. It refuses, with `RollNotClosableError` and nothing changed:
   1. a roll that is not `uploaded` or `nothing_kept`: its upload is not recorded;
   2. a roll with a file at any stage but `archived` or `rejected`: a keeper is not in `library/` yet.
3. It refuses a clock that reads earlier than the newest event (`ClockBehindError`), so a `set_aside_at` is never earlier than what the log already holds.
4. A roll that is already `closed` is returned unchanged and nothing is logged.
5. A roll whose files are all `archived` closes with nothing set aside. That is a roll promoted with "keep everything".

### 11.3 Which files may be deleted

1. `deletable_files(now)` is the single source of truth for deletion. Nothing else decides it. It returns a tuple of `DeletableFile`, by file id, that holds exactly the files for which all three hold:
   1. the file's stage is `set_aside`;
   2. its roll is `closed`, so the roll's upload is recorded or the roll had nothing to upload (§4);
   3. its `set_aside_at` is `REJECT_RETENTION` (14 days, in `models.py`) or more before `now`.
2. It reads the file's stage and never the shot's decision.
3. `now` is a time-zone-aware time. A naive one is a fault in the caller (`ValueError`).
4. It raises `ClockBehindError` when `now` is earlier than `newest_recorded_time()`, the newest `at` in the event log. A clock that went backwards would count the 14 days wrongly, so nothing is returned until the clock has passed that time.
5. The check cannot see a clock that runs ahead. A sweep on a host whose clock is days fast deletes that much early.
6. A `DeletableFile` holds the file's id, its roll's id and name, `rel_path`, `size`, `sha256`, `kind` and `set_aside_at`. The file belongs at `_rejected/<roll>/<rel_path>`.
7. `mark_deleted(file_id, now=..., actor=...)` moves one file from `set_aside` to `deleted` and records the time. `now` is the time the caller gave `deletable_files`. The store asks the same query about this one file at that time and raises `FileNotDeletableError` when it is not in the answer, so the catalogue never records a deletion the rule did not allow. A file already `deleted` is returned unchanged.

### 11.4 Retiring a roll

1. `retire_roll(roll_id, actor=...)` moves a finished roll out of the live tables in one transaction. It writes one row to `retired_rolls` and one per file to `retired_files`, deletes the roll's analysis results, events, files, shots and the roll, and logs one `roll_retired` event. It returns the `RetiredRoll`.
2. It refuses, with `RollNotRetirableError`, a roll that is not `closed` and a roll with a file at any stage but `archived` or `deleted`.
3. It is the only code that deletes an event, a file row or a roll row. The schema holds that, with no switch to turn on or leave on:
   1. `events_no_delete` aborts the delete of an event unless the event's roll has a row in `retired_rolls`.
   2. `retired_rolls_only_finished` aborts the insert of that row, when its `outcome` is `finished`, unless a roll with that id and name is `closed` and every file of it is `archived` or `deleted`. `retired_rolls_only_under_review` does the same for the outcome `removed` (§11.6).
   3. `retired_files_match` aborts the insert of a retired file that is not the copy of a finished file's row, or of an inbox file's row when its roll is being removed. The reason in `not_in_immich` is part of the copy.
   4. `files_no_delete` aborts the delete of a file row that has no row in `retired_files`. `rolls_no_delete` does the same for a roll and `retired_rolls`.
   5. Four more triggers abort every `UPDATE` and `DELETE` on the two retired tables.
4. So `DELETE FROM events` fails on every connection and inside any transaction, as before. After a retirement commits, no event of the retired roll is left and a roll id is never given out again (`rolls_not_retired` refuses a retired id or name), so no event can match the exception.
5. A crash inside `retire_roll` rolls the whole transaction back: the roll is live and whole, and the next call retires it.
6. `retirable_rolls()` returns the rolls `retire_roll` accepts, oldest first: each is `closed` and has no file outside `archived` and `deleted`. The sweep retires each of them.
7. What a retirement loses: each shot's decision and who made it, the undo history, the analysis results, the files' metadata, the times of the stages in between, and every recorded fact about the roll. What it keeps is in §11.5.

### 11.5 The retired tables

`retired_rolls` has one row per retired roll.

| Column | Meaning |
| --- | --- |
| `id` | the id the roll had in `rolls` |
| `name` | the roll's name, unique. Ingest never gives it to another roll |
| `source`, `created_at` | as the roll had them |
| `approved_at`, `upload_recorded_at`, `closed_at` | UTC time of the roll's move to `approved`, to `uploaded` or `nothing_kept`, and to `closed`, read from its events. Null when the log held none |
| `retired_at` | UTC time of the retirement |
| `shots`, `files_archived`, `files_deleted`, `events` | how many shots the roll had, how many files ended at each stage, and how many events were removed |
| `outcome` | `finished` for a roll `retire_roll` retired, `removed` for one `remove_roll` took out (`RetiredOutcome`) |
| `files_removed` | how many files a removed roll had. 0 for a finished roll, whose two counts above are then the only ones set |

`retired_files` has one row per file of a retired roll.

| Column | Meaning |
| --- | --- |
| `id` | primary key |
| `retired_roll_id` | the file's roll in `retired_rolls` |
| `rel_path`, `size`, `sha256`, `kind`, `format` | as the file had them. `rel_path` is unique within the roll |
| `fate` | `archived`, `deleted` or `removed` (`FileFate`). `removed` is no stage: the file was in the inbox when its roll was removed, and the catalogue does not know what became of it |
| `library_path` | where the keeper is under `library/`. Set exactly when the fate is `archived` |
| `set_aside_at` | when the file was set aside. Set exactly when the fate is `deleted` |
| `fate_at` | when the file was recorded as archived or as deleted. For `removed`, the time of the removal |
| `immich_recorded` | 1 in every row written since migration 0014. Null in an older row, which was written without the next column: whether Immich held that file is not known. The 1 says that the live row was copied, not how its upload was checked: a roll uploaded before [ADR-0019](adr/0019-in-immich-needs-a-checksum-match.md) was judged by the log alone, and one uploaded before migration 0005 not at all |
| `not_in_immich` | why Immich does not hold the file, as its live row had it (§12). Null for a file Immich holds and for one that was never uploaded. Only a file whose fate is `archived` has one |

1. `retired_files_sha256` indexes `sha256`.
2. `retired_copies(checksums)` returns, for each checksum a retired file has, a tuple of `RetiredFile` with the roll's name and the columns above. Together with `catalogued_copies` it answers "is this checksum known, and what became of it" for a card inserted again. Ingest treats only the fates `archived` and `deleted` as known, so a removed roll's files are imported again.
3. `list_retired_rolls()` returns every `RetiredRoll`, newest first. Ingest reads the names when it picks the next roll name of a day.
4. No screen or command lists the retired files that Immich lacks. This reads them from the catalogue and changes nothing. Its last row counts the kept files of which it is not known:

   ```bash
   sqlite3 -readonly <catalogue.db> "SELECT r.name, f.library_path, f.not_in_immich FROM retired_files f JOIN retired_rolls r ON r.id = f.retired_roll_id WHERE f.not_in_immich IS NOT NULL UNION ALL SELECT 'not known', count(*), '' FROM retired_files WHERE fate = 'archived' AND immich_recorded IS NULL"
   ```

### 11.6 Removing a roll under review

1. `remove_roll(roll_id, actor=...)` takes a roll out of the catalogue before it is approved, for a roll that should never have been ingested. `image-roll remove-roll` calls it ([promote-upload.md](promote-upload.md) §16). It returns the `RetiredRoll`.
2. It refuses, with `RollNotRemovableError` and nothing changed, a roll that is not `ingested` or `analysed` and a roll with a file at any stage but `inbox`. From the approval on, the catalogue is the record of where each file went. `check_removable(roll_id)` raises the same error and changes nothing, for a caller that asks a person first.
3. One transaction writes a `retired_rolls` row with the outcome `removed` and `files_removed` set, one `retired_files` row per file with the fate `removed`, deletes the roll's analysis results, events, files, shots and the roll, and logs one `roll_removed` event with the roll's name and counts.
4. The roll leaves through the exception of §11.4, and the schema holds the rule as it holds the other: `retired_rolls_only_under_review` accepts a `removed` record only for a live roll with that id and name that is `ingested` or `analysed` and has every file at `inbox`. A roll that is approved or further gets no such record, so none of its events can be deleted this way.
5. The roll's name stays taken, and its id is never given out again.
6. The store touches no file on disk. What is lost: the decisions, the analysis results and the roll's events.

### 11.7 Bringing a closed roll back

1. `bring_back_roll(roll_id, name, actor=...)` puts the set-aside shots of a closed roll under review again ([ADR-0051](adr/0051-a-closed-roll-comes-back-as-a-new-roll.md)). `image-roll bring-back` calls it ([promote-upload.md](promote-upload.md) §18). It returns the new `Roll`.
2. One transaction makes the roll `name` in state `ingested`, with the old roll's `source`. It gives it the set-aside shots, undecided, without stars and not viewed, with their files at `inbox` and no `set_aside_at`, and logs one `roll_brought_back` event and one `stage_changed` event per file. Then it retires the old roll as §11.4 says: only its archived files are left, or none.
3. The old roll retires in the same transaction because its events name the shots that moved. While they exist, the new roll could be neither retired nor removed.
4. The shots and files keep their ids. The analysis results go, because a group can hold kept shots too.
5. It refuses, with `RollNotReturnableError` and nothing changed, a roll that is not `closed`, one with nothing at `set_aside` and one with a file at `deleted`. `check_returnable(roll_id)` raises the same and changes nothing. A name that a roll has or had raises `DuplicateRollError`.
6. `brought_back_as(name)` returns the live roll that holds what came from the roll `name`, or `None`. The command reads it to finish a run that stopped. `brought_back_from(roll_id)` answers the other way round, with the old roll's name.
7. The store touches no file on disk, and the schema did not change.

## 12. Files not in Immich

[ADR-0014](adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md): immich-go can exit 0 with a file left out of the upload. The catalogue keeps that fact with the file, in `files.not_in_immich`. Upload decides which files those are ([promote-upload.md](promote-upload.md) §7.1).

1. `record_upload(roll_id, not_in_immich, actor=..., action=..., detail=...)` records a roll's upload in one transaction: it sets `not_in_immich` on each file named, logs one event named `action` for the roll, then moves the roll from `approved` to `uploaded` and logs that. It returns the `Roll`. `not_in_immich` maps a file id to what immich-go's log said about the file.
2. The event's detail is the caller's `detail` plus `not_in_immich`: one `{"file_id", "path", "reason"}` entry per file named, by file id. An empty mapping records an upload that left nothing out.
3. It raises `IllegalRollMoveError` and changes nothing when the roll is not `approved`. An upload is recorded once: a roll already `uploaded` is refused too.
4. A file of another roll, a file at any stage but `uploaded`, an empty or blank reason, and an `action` that is empty or one of the store's own names, are faults in the caller and raise `ValueError`. An unknown file raises `UnknownFileError`. Each leaves the catalogue as it was.
5. Nothing else writes the column. The trigger `files_not_in_immich_kept` aborts any update that changes or clears a value once it is set, so a file stays not in Immich through `archived`. The archive and the close leave the column alone.
6. A row written before migration 0005 has null there and reads as in Immich. So does every file that was never uploaded.
7. `FileRecord.not_in_immich` carries the value, `None` for a file Immich holds. The review API lists the files of a roll that have one ([api.md](api.md) §4.2.2).
8. The value outlives the roll: retiring it copies the value to `retired_files.not_in_immich` ([ADR-0049](adr/0049-a-retired-file-keeps-whether-immich-took-it.md), §11.5). A file retired before migration 0014 has none, and its `RetiredFile.immich_recorded` is false.

## 13. The login's password

[ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md): once the review app's password is changed, in the app or with `image-roll reset-password`, the catalogue holds its hash. The login reads it ([api.md](api.md) §1.2). The store keeps the hash as text and never reads it: hashing and checking a password belong to `image_roll.web`.

### 13.1 `account`

At most one row: the app has one user.

| Column | Meaning |
| --- | --- |
| `id` | always 1. A second row is refused |
| `username` | the user name the password was set for, `IMAGE_ROLL_LOGIN_USER` at the time. Never empty |
| `password_hash` | the scrypt hash in the form `image-roll hash-password` prints (`scrypt:<n>:<r>:<p>:<salt>:<key>`). The schema refuses text that does not start with `scrypt:` |
| `changed_at` | UTC time the password was set |
| `changed_by` | what set it: `web` for the Profile page, `reset-password` for the command. Never empty |

### 13.2 Methods

1. `stored_password()` returns the row as a `StoredPassword` (user name, hash, `changed_at`, `changed_by`), or `None` when no password was changed. Its `repr` leaves the hash out.
2. `store_password(username, password_hash, actor=...)` writes the row, replacing the one there, and logs one `password_changed` event in the same transaction. It returns the `StoredPassword`. An empty user name or actor, and a hash that does not start with `scrypt:`, are faults in the caller and raise `ValueError` with nothing written.
3. `forget_password(actor=...)` removes the row and logs one `password_forgotten` event in the same transaction, and returns the row it removed. With no row it writes nothing and returns `None`.
4. Neither event's detail holds the hash: only the user name. The event log holds no password and no hash.
5. Retiring or removing a roll leaves the row alone.

## 14. The reviewer's preferences

[ADR-0030](adr/0030-reviewer-preferences-live-in-the-catalogue.md): a choice the reviewer makes in the app's Settings belongs to the reviewer's account, not to a browser, so the catalogue holds it and every browser reads the same value. The review API serves it ([api.md](api.md) §4.18).

### 14.1 `preferences`

One row per preference the reviewer has set. The app has one user (§13), so no column names one.

| Column | Meaning |
| --- | --- |
| `name` | the preference, for example `depth_colours`. The primary key. Never empty |
| `value` | its value, as text |
| `changed_at` | UTC time it was set |
| `changed_by` | what set it: `web` for the app. Never empty |

The schema checks no name and no value. `image_roll.catalogue.preferences` names each preference, the values it takes and its default, so a new preference or a new value is a change there and needs no migration.

| Preference | Values | Default | What it sets |
| --- | --- | --- | --- |
| `depth_colours` | `hues`, `ramp` | `hues` | how the composition overlay shades the depth bands: three hues, or one ramp from pale to deep (D36, #81) |

### 14.2 Methods

1. `preferences()` returns every known preference by name: its stored value, or its default when it has none. A row whose name is no longer known, or whose value its preference no longer takes, is ignored and the preference reads as its default.
2. `set_preferences(changes, actor=...)` sets each preference `changes` names, all or none, and returns every preference as `preferences()` does. It checks every change first: an empty mapping, a name that is not a preference and a value the preference does not take raise `InvalidPreferenceError` (a `CatalogueError`) with nothing written. Its message names the preference and the values it takes.
3. One transaction writes each row and one `preference_changed` event per preference whose value changes. Whether it changes is decided on the stored row: the value its row holds, or its default when it has no row, is no change, with no row written and no event. A row holding a value this release does not take (one a later release wrote, read back as the default by item 1) is rewritten when the default is set, and the event's `old` is the text the row held, so a rollback and a later upgrade never bring the old choice back.
4. An empty actor is a fault in the caller and raises `ValueError`.
5. Retiring or removing a roll leaves the rows alone.

## 15. The look of a preset

[ADR-0039](adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md), [ADR-0041](adr/0041-a-preset-has-a-tone-curve-after-its-sliders.md) and [ADR-0042](adr/0042-a-preset-has-a-black-and-a-white-point.md): the reviewer sets how a preset looks with three sliders, a tone curve and a black and a white point, the same for all of its photos. They stand on top of what the preset check matched ([presets.md](presets.md) §7.6), so nothing of the check is in the catalogue. The review API serves them ([api.md](api.md) §4.19).

### 15.1 `preset_sliders`

One row per preset with a slider off 0. A preset with no row has all three at 0.

| Column | Meaning |
| --- | --- |
| `preset` | the name of the preset's folder in `presets/lightroom-exports/`, as the check shows it: composed characters (NFC), and a mark in place of each character that no text can hold. The primary key. Never empty |
| `shadows`, `midtone_contrast`, `highlights` | whole numbers from -100 to 100. The schema checks each, and refuses a row with all three at 0 |
| `changed_at` | UTC time they were saved |
| `changed_by` | what saved them: `web` for the app. Never empty |

### 15.2 `preset_curves`

One row per preset with a curve. A preset with no row has a straight line.

| Column | Meaning |
| --- | --- |
| `preset` | as in `preset_sliders`. The primary key |
| `darkest`, `lightest` | what black and white become, a tone from 0 to 255, or null where they stay. The schema refuses `darkest` over `lightest` |
| `points` | a JSON list of up to 5 pairs, a tone in and a tone out: `[[72, 74], [180, 190]]`. The schema checks that it is a list of 5 at most. `look.py` checks the tones and their order, which no `CHECK` can compare |
| `changed_at`, `changed_by` | as in `preset_sliders` |

The schema refuses a row with no level and no point.

### 15.3 `preset_points`

One row per preset with a black or a white point. A preset with no row has both off.

| Column | Meaning |
| --- | --- |
| `preset` | as in `preset_sliders`. The primary key |
| `black_point`, `white_point` | how far each photo's own darkest tones go to black and its lightest to white, whole numbers from 0, which is off, to 100. The schema checks each, and refuses a row with both at 0 |
| `changed_at`, `changed_by` | as in `preset_sliders` |

Where a photo's tones end is in no table: the browser reads it from the picture.

### 15.4 Methods

1. `preset_looks()` returns the `Look` of every adjusted preset, by name: its sliders, its curve and its points. A stored curve that no request could have saved, which only another tool can write, counts as none and leaves a warning in the log. The other presets, the sliders and the points are read as ever.
2. `set_preset_look(preset, look, actor=...)` sets all of it for one preset and returns it. A part that changes nothing has no row, and a part that did not change keeps its row as it was. `look.py` names the parts, their ranges and their order. `checked()` makes a `Look` of what a request holds, or raises `InvalidLookError`.
3. One transaction writes the three rows and one `preset_sliders_changed` event. The look the preset has already is no change: no row and no event. A curve that cannot be read is replaced by any save, and `detail` of the event keeps its text as `unreadable_curve`.
4. An empty preset name or an empty actor is a fault in the caller and raises `ValueError`.
5. **A row stays when its preset is in no check.** A folder that comes back under its name has its look again. A folder with a new name is a new preset, with none. Two folders whose names differ only in hidden characters have the same name here, so they share their look.
6. Retiring or removing a roll leaves the rows alone.

## 16. The edit of a photo

[ADR-0046](adr/0046-an-edit-is-one-document-in-the-catalogue.md): a shot has at most one edit, and the catalogue holds it as one document. It belongs to the SHA-256 of the shot's RAW, or of its JPG or HEIC when it has no RAW ([ADR-0043](adr/0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md)). The app shows the photo with it ([edit.md](edit.md) §2). A full render does not use it yet (#14). The review API serves it ([api.md](api.md) §4.20).

### 16.1 `edits`

One row per edited original. A photo with no row has no edit.

| Column | Meaning |
| --- | --- |
| `sha256` | the checksum of the original the edit belongs to: 64 characters. The primary key. No foreign key: the row outlives the file, the shot and the roll |
| `document` | the edit, a JSON object with every field of §16.2. The schema checks that it is an object |
| `changed_at` | UTC time it was saved |
| `changed_by` | what saved it: `web` for the app. Never empty |

### 16.2 The document

`edit.py` names the fields and checks them. Numbers are whole except in `crop`.

| Field | Takes | Nothing changed |
| --- | --- | --- |
| `preset` | the name of a preset's folder, as in `preset_sliders` (§15.1), or null. Only for a shot with a RAW | null |
| `exposure` | tenths of a stop, -50 to 50 | 0 |
| `contrast`, `shadows`, `highlights` | -100 to 100 | 0 |
| `darkest`, `lightest` | a tone from 0 to 255, or null | null |
| `points` | up to 5 pairs, by the rules of a preset's curve (§15.2), which the same code checks | `[]` |
| `black_point`, `white_point` | 0 to 100, or null for the preset's own | null |
| `turn` | quarter turns clockwise, 0 to 3. The file is turned first, and the rest of the shape is of the photo as it is seen then ([edit.md](edit.md) §1.9) | 0 |
| `straighten` | tenths of a degree, -150 to 150. Positive is clockwise | 0 |
| `vertical`, `horizontal` | -100 to 100 | 0 |
| `crop` | null, or `left`, `top`, `width` and `height` as shares of the turned and straightened frame. Each goes from 0 to 1 with 6 decimals at most. The width and the height are over 0, and the crop ends inside the frame | null |
| `ratio` | `free`, `original`, `3:2`, `4:3`, `1:1` or `16:9` | `original` |
| `ratio_turned` | true when the sides of the ratio are swapped, as for a portrait crop of a landscape photo. With `free`, when the crop's own sides are swapped | false |
| `beyond_camera` | true when a hand drew the crop past the edge of the camera's own picture, which only the RAW has room for. Never true without a crop | false |

1. `turn`, `straighten`, `vertical`, `horizontal`, `crop`, `ratio`, `ratio_turned` and `beyond_camera` are the **shape**. The others but `preset` are the **tones**.
2. **No crop is not a crop of the whole frame.** Null is the camera's own edge. Where the camera cropped its JPG, a crop of 0, 0, 1, 1 is the whole RAW, which is larger. It is stored as it is, and it is an edit. On a shot with one file it shows the same as null, so there it counts as no edit ([edit.md](edit.md) §1.1 item 4).
3. The check does not compare the crop with the ratio, because that takes the size of the frame.
4. **Which file an edit reads:** the RAW when it has a preset or changes a tone, otherwise the JPG or HEIC. A shot with one of the two uses what it has. When a shot has two files of a kind, the first catalogued counts. `Originals.read_by()` in `edit.py` says which.
5. A stored document that lacks a field changes nothing in it. So a later field needs no change of the rows, but it does need a migration, so that an older release refuses the catalogue.

### 16.3 Methods

1. `edit_of(shot_id)` returns the shot's `Edit`, or `None`. It answers in every state of the roll. `edits_of_roll(roll_id)` returns the edits of the roll's photos by the checksum each belongs to, for the contact sheet.
2. `set_edit(shot_id, edit, made_on=..., actor=..., action=..., detail=...)` saves the edit, or removes it when `edit` is `None` or changes nothing. It returns whether anything changed. The shot's decision and stars stay as they are.
3. **When.** Only while the roll is `ingested` or `analysed`, else `RollNotReviewableError`. A video, and a shot with no RAW, JPG or HEIC, raises `NoEditPossibleError`. A preset for a shot with no RAW raises `InvalidEditError`. `presets` names the presets that the photo can have, which only the caller knows. Another one raises `InvalidEditError` too, unless the stored edit has it already. That is asked last, after the roll's state and the version.
4. **`made_on`** is the version of the edit that the change was made on, or `None` for no edit. `version_of(edit)` gives it: the first 16 digits of a SHA-256 of the document. A `turn` of 0 is left out of it (`named_by`), so an edit from before that field keeps its version. When another version is stored, `EditConflictError` is raised and nothing changes. An edit that is stored already is no change, whatever `made_on` says, so a save that is sent twice succeeds twice.
5. **The log.** One transaction writes the row, one `edit_changed` event, and one event named `action` whose detail is `detail` plus `shot_id`, `old` and `new`. The last two are documents, or null for no edit. With no change nothing is logged, unless `always_record=True` asks for the `action` event, as in `set_decisions` (§4).
6. **What keeps an edit.** Closing, retiring and removing a roll leave the row alone, and so does the deletion of its original. The same photo in a new roll has its edit again. The event log of a retired or removed roll goes, so an undo does not reach back past it.
7. A document that this release does not take, which only another tool can write, raises `UnreadableEditError` on a read and on a save. Nothing replaces it. `edits_of_roll` has it as `None`, so the contact sheet still opens.
8. `editable(shot_id)` returns the files that an edit of the shot can read, and raises what `set_edit` raises for the roll's state and for a shot without a photo. It is for work that comes before a save.
9. `edited_raws()` returns the RAW file of every shot under review whose edit reads it, the newest edit first. The server prepares those ahead of time ([render.md](render.md) §10.6).

## 17. The finished photos

What each finished photo is made from, and how far it is ([ADR-0048](adr/0048-a-finished-photo-is-frozen-at-approval.md)). The states and what moves a photo between them are in [promote-upload.md](promote-upload.md) §17.

### 17.1 `finished_photos`

One row for each kept shot whose edit changes it, written in the transaction that approves the roll. It names its roll and shot by text and refers to no other row, so it outlives both.

| Column | Holds |
| --- | --- |
| `id` | the photo's number, and the name of its file in the cache |
| `roll`, `shot`, `name` | the roll's name, the shot's key, and the name the photo gets in Immich. One row for each `roll` and `shot` |
| `frozen` | JSON: the edit, the look, the LUT's rule, the recipe, the originals with their checksums, where the two files lie, the stars, the capture time and its offset, the camera |
| `lut_sha256` | the LUT in `finished_luts`, or null |
| `state` | `waiting`, `made`, `in_immich` or `failed` |
| `fault`, `why` | the kind of the failure and its sentence. Set exactly while `state` is `failed` |
| `starts`, `tries`, `next_try_at` | how often its making started without an outcome, how often it failed in a row, and when it is tried again by itself |
| `sha1`, `sha1s` | the SHA-1 of the made file, and those of the originals, by their SHA-256 |
| `asset_id` | its id in Immich |
| `approved_at`, `changed_at` | when it was frozen, and when its state last changed |

A `CHECK` keeps each state with the columns that belong to it. Two triggers refuse the removal of a row, and any change to one that is `in_immich`.

**A damaged row** is read on its own: where `frozen` can't be read, or one field of it is not of its kind, the photo has `damaged` set and no originals, and fails as `no_picture` when its turn comes. A damaged time or `sha1s` is left out. The other photos and the roll's page go on.

### 17.2 `finished_luts`

`sha256` and `packed`, the `.cube` file's bytes behind zlib: about 0.5 MB each. A LUT that many photos use is there once. No code removes one.

### 17.3 Methods

1. `approve_roll(roll_id, photos, actor=)` approves a roll and writes the photos that `photos` returns inside the same transaction. Promote uses it, by way of `image_roll.finished.freeze.approve`.
2. `finished_photos(roll, states=)`, `finished_photo(id)` and `finished_lut(sha256)` read. `due_photos(now, made=)` gives those to make, or to send, now. A photo of a roll that is not closed is never due. Those that never failed come first, then the one that is due the longest.
3. `photo_made`, `photo_in_immich`, `photo_failed`, `photo_file_gone`, `retry_photos` and `refreeze_photo` change the state. Each writes the event `finished_photo_changed` with it. The event names the roll in its detail, for the roll can retire. A photo that is not where the change starts from raises `PhotoMovedOnError`. `photo_failed(…, its_own=False)` is for a failure that any other photo would have met: `tries` stays, `next_try_at` is now, and the same failure again writes no event.
4. `photo_started` and `note_sha1s` change no state and write no event.
