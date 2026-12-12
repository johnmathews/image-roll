-- 0004: retention. Keep only the keepers (ADR-0010, ADR-0003 section 4).
--
-- Three file stages follow 'uploaded' and 'rejected': 'archived' (a keeper in
-- library/), 'set_aside' (a reject in _rejected/) and 'deleted'. Two roll states
-- follow 'approved' and 'uploaded': 'nothing_kept' (every shot rejected, confirmed)
-- and 'closed'. A finished roll leaves the live tables for retired_rolls and
-- retired_files, and so does a roll that is removed while it is under review
-- (ADR-0003 section 5). The lists mirror the enums in models.py
-- (tests/catalogue/test_db.py fails when they drift).
--
-- SQLite changes a CHECK only by making the table again, so rolls and files are
-- made again and their rows are copied across with their ids. db.py runs this file
-- in one transaction with foreign keys off and checks every reference before the
-- commit: a run that stops part-way changes nothing.
--
-- The file can also be run on a catalogue that holds some of its own leftovers (a
-- stray rolls_new or files_new, some of its triggers), which only a run of these
-- statements by hand can leave. It never reads a stray table. When rolls or files
-- itself is missing, the copy below fails and the whole run is rolled back.
--
-- One-way: a catalogue at version 4 is refused by older code.

-- Triggers first: a trigger that names a table stops that table's rename.
DROP TRIGGER IF EXISTS events_no_delete;
DROP TRIGGER IF EXISTS rolls_no_delete;
DROP TRIGGER IF EXISTS rolls_not_retired;
DROP TRIGGER IF EXISTS files_no_delete;
DROP TRIGGER IF EXISTS retired_rolls_only_finished;
DROP TRIGGER IF EXISTS retired_rolls_only_under_review;
DROP TRIGGER IF EXISTS retired_rolls_no_update;
DROP TRIGGER IF EXISTS retired_rolls_no_delete;
DROP TRIGGER IF EXISTS retired_files_match;
DROP TRIGGER IF EXISTS retired_files_no_update;
DROP TRIGGER IF EXISTS retired_files_no_delete;

-- rolls: two more states, and ids that are never given twice. A retired roll's id
-- stays in retired_rolls, and the exception in events_no_delete is keyed by it.
DROP TABLE IF EXISTS rolls_new;

CREATE TABLE rolls_new (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    source     TEXT NOT NULL,
    state      TEXT NOT NULL CHECK (
        state IN ('ingested', 'analysed', 'approved', 'uploaded', 'nothing_kept', 'closed')
    ),
    created_at TEXT NOT NULL
) STRICT;

INSERT INTO rolls_new (id, name, source, state, created_at)
SELECT id, name, source, state, created_at
FROM rolls;

DROP TABLE rolls;
ALTER TABLE rolls_new RENAME TO rolls;

-- files: three more stages, and the place or the time each one carries. The CHECKs
-- tie each column to the stage, so no row says 'set_aside' without a time.
-- set_aside_at decides a deletion and is compared as text, so its shape is fixed:
-- UTC with microseconds, as the store writes every time.
DROP TABLE IF EXISTS files_new;

CREATE TABLE files_new (
    id                 INTEGER PRIMARY KEY,
    roll_id            INTEGER NOT NULL REFERENCES rolls (id),
    shot_id            INTEGER NOT NULL REFERENCES shots (id),
    rel_path           TEXT NOT NULL,
    size               INTEGER NOT NULL CHECK (size >= 0),
    sha256             TEXT NOT NULL,
    kind               TEXT NOT NULL,
    format             TEXT NOT NULL,
    stage              TEXT NOT NULL CHECK (
        stage IN ('inbox', 'rejected', 'promoted', 'uploaded', 'archived', 'set_aside', 'deleted')
    ),
    capture_time       TEXT,
    utc_offset_minutes INTEGER,
    make               TEXT,
    model              TEXT,
    width              INTEGER,
    height             INTEGER,
    duration_seconds   REAL,
    codec              TEXT,
    content_identifier TEXT,
    extra              TEXT NOT NULL DEFAULT '{}',
    library_path       TEXT,
    archived_at        TEXT,
    set_aside_at       TEXT,
    deleted_at         TEXT,
    UNIQUE (roll_id, rel_path),
    CHECK ((stage = 'archived') = (library_path IS NOT NULL)),
    CHECK ((stage = 'archived') = (archived_at IS NOT NULL)),
    CHECK ((stage IN ('set_aside', 'deleted')) = (set_aside_at IS NOT NULL)),
    CHECK ((stage = 'deleted') = (deleted_at IS NOT NULL)),
    CHECK (
        set_aside_at IS NULL
        OR set_aside_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]+00:00'
    )
) STRICT;

INSERT INTO files_new (
    id, roll_id, shot_id, rel_path, size, sha256, kind, format, stage, capture_time,
    utc_offset_minutes, make, model, width, height, duration_seconds, codec,
    content_identifier, extra
)
SELECT
    id, roll_id, shot_id, rel_path, size, sha256, kind, format, stage, capture_time,
    utc_offset_minutes, make, model, width, height, duration_seconds, codec,
    content_identifier, extra
FROM files;

DROP TABLE files;
ALTER TABLE files_new RENAME TO files;

CREATE INDEX IF NOT EXISTS files_shot ON files (shot_id);
CREATE INDEX IF NOT EXISTS files_sha256 ON files (sha256);
CREATE UNIQUE INDEX IF NOT EXISTS files_content_once ON files (sha256) WHERE kind <> 'sidecar';

-- What is left of a roll once its rows are gone. The outcome says why it left:
-- 'finished' (closed, every file archived or deleted) or 'removed' (backed out
-- while under review, every file left in the inbox).
CREATE TABLE IF NOT EXISTS retired_rolls (
    id                 INTEGER PRIMARY KEY,  -- the id the roll had in rolls
    name               TEXT NOT NULL UNIQUE,
    source             TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    approved_at        TEXT,
    upload_recorded_at TEXT,
    closed_at          TEXT,
    retired_at         TEXT NOT NULL,
    shots              INTEGER NOT NULL CHECK (shots >= 0),
    files_archived     INTEGER NOT NULL CHECK (files_archived >= 0),
    files_deleted      INTEGER NOT NULL CHECK (files_deleted >= 0),
    events             INTEGER NOT NULL CHECK (events >= 0),
    files_removed      INTEGER NOT NULL DEFAULT 0 CHECK (files_removed >= 0),
    outcome            TEXT NOT NULL DEFAULT 'finished' CHECK (outcome IN ('finished', 'removed')),
    CHECK (outcome = 'removed' OR files_removed = 0),
    CHECK (outcome = 'finished' OR (files_archived = 0 AND files_deleted = 0))
) STRICT;

-- What became of each of its files. Ingest reads this by checksum when a card is
-- inserted again, so a file image-roll has finished with is not imported twice.
-- A file with fate 'removed' was left where it was when its roll was removed:
-- nothing was decided about it, and ingest imports its content again.
CREATE TABLE IF NOT EXISTS retired_files (
    id              INTEGER PRIMARY KEY,
    retired_roll_id INTEGER NOT NULL REFERENCES retired_rolls (id),
    rel_path        TEXT NOT NULL,
    size            INTEGER NOT NULL CHECK (size >= 0),
    sha256          TEXT NOT NULL,
    kind            TEXT NOT NULL,
    format          TEXT NOT NULL,
    fate            TEXT NOT NULL CHECK (fate IN ('archived', 'deleted', 'removed')),
    library_path    TEXT,
    set_aside_at    TEXT,
    fate_at         TEXT NOT NULL,
    UNIQUE (retired_roll_id, rel_path),
    CHECK ((fate = 'archived') = (library_path IS NOT NULL)),
    CHECK ((fate = 'deleted') = (set_aside_at IS NOT NULL))
) STRICT;

CREATE INDEX IF NOT EXISTS retired_files_sha256 ON retired_files (sha256);

-- The log stays append-only (ADR-0003). An event goes in one case: its roll has a
-- row in retired_rolls. The two triggers below accept that row only for a closed
-- roll whose files are all archived or deleted (outcome 'finished'), or for a
-- roll under review whose files are all in the inbox (outcome 'removed'). There
-- is no switch to turn on, so none can be left on. After a retirement commits,
-- no event of that roll is left and its id is never used again, so nothing
-- matches the exception.
CREATE TRIGGER events_no_delete BEFORE DELETE ON events
WHEN OLD.roll_id IS NULL
    OR NOT EXISTS (SELECT 1 FROM retired_rolls WHERE retired_rolls.id = OLD.roll_id)
BEGIN
    SELECT RAISE(ABORT, 'events are append-only: an event is never deleted while its roll is in the catalogue');
END;

CREATE TRIGGER retired_rolls_only_finished BEFORE INSERT ON retired_rolls
WHEN NEW.outcome <> 'removed'
    AND (
        NOT EXISTS (
            SELECT 1 FROM rolls
            WHERE rolls.id = NEW.id AND rolls.name = NEW.name AND rolls.state = 'closed'
        )
        OR EXISTS (
            SELECT 1 FROM files
            WHERE files.roll_id = NEW.id AND files.stage NOT IN ('archived', 'deleted')
        )
    )
BEGIN
    SELECT RAISE(ABORT, 'a roll is retired only when it is closed and every file of it is archived or deleted');
END;

-- A roll is removed only before anything of it has left the inbox: nothing was
-- promoted, uploaded, archived, set aside or deleted, so its rows are the record
-- of no file's whereabouts.
CREATE TRIGGER retired_rolls_only_under_review BEFORE INSERT ON retired_rolls
WHEN NEW.outcome = 'removed'
    AND (
        NOT EXISTS (
            SELECT 1 FROM rolls
            WHERE rolls.id = NEW.id AND rolls.name = NEW.name
              AND rolls.state IN ('ingested', 'analysed')
        )
        OR EXISTS (
            SELECT 1 FROM files
            WHERE files.roll_id = NEW.id AND files.stage <> 'inbox'
        )
    )
BEGIN
    SELECT RAISE(ABORT, 'a roll is removed only while it is under review and every file of it is in the inbox');
END;

-- A retired file is a copy of a file's row, never an invention. A finished roll's
-- file says 'archived' or 'deleted' as its row does, with that row's time. A
-- removed roll's file says 'removed', for a row in the inbox, with the time of
-- the removal. Neither fate is accepted in the other kind of roll.
CREATE TRIGGER retired_files_match BEFORE INSERT ON retired_files
WHEN NOT EXISTS (
        SELECT 1 FROM files
        WHERE files.roll_id = NEW.retired_roll_id
          AND files.rel_path = NEW.rel_path
          AND files.size = NEW.size
          AND files.sha256 = NEW.sha256
          AND files.kind = NEW.kind
          AND files.format = NEW.format
          AND files.library_path IS NEW.library_path
          AND files.set_aside_at IS NEW.set_aside_at
          AND (
              (
                  NEW.fate IN ('archived', 'deleted')
                  AND files.stage = NEW.fate
                  AND coalesce(files.deleted_at, files.archived_at) = NEW.fate_at
                  AND EXISTS (
                      SELECT 1 FROM retired_rolls
                      WHERE retired_rolls.id = NEW.retired_roll_id
                        AND retired_rolls.outcome = 'finished'
                  )
              )
              OR (
                  NEW.fate = 'removed'
                  AND files.stage = 'inbox'
                  AND EXISTS (
                      SELECT 1 FROM retired_rolls
                      WHERE retired_rolls.id = NEW.retired_roll_id
                        AND retired_rolls.outcome = 'removed'
                        AND retired_rolls.retired_at = NEW.fate_at
                  )
              )
          )
    )
BEGIN
    SELECT RAISE(ABORT, 'a retired file is the copy of a file row that is archived or deleted, or of an inbox file row of a removed roll');
END;

-- No silent loss: a file row or a roll row goes only once its retired row is written.
CREATE TRIGGER files_no_delete BEFORE DELETE ON files
WHEN NOT EXISTS (
        SELECT 1 FROM retired_files
        WHERE retired_files.retired_roll_id = OLD.roll_id
          AND retired_files.rel_path = OLD.rel_path
          AND retired_files.sha256 = OLD.sha256
    )
BEGIN
    SELECT RAISE(ABORT, 'a file row is removed only when its roll is retired');
END;

CREATE TRIGGER rolls_no_delete BEFORE DELETE ON rolls
WHEN NOT EXISTS (
        SELECT 1 FROM retired_rolls
        WHERE retired_rolls.id = OLD.id AND retired_rolls.name = OLD.name
    )
BEGIN
    SELECT RAISE(ABORT, 'a roll row is removed only when the roll is retired');
END;

-- A retired roll's id and name are never used again.
CREATE TRIGGER rolls_not_retired AFTER INSERT ON rolls
WHEN EXISTS (
        SELECT 1 FROM retired_rolls
        WHERE retired_rolls.id = NEW.id OR retired_rolls.name = NEW.name
    )
BEGIN
    SELECT RAISE(ABORT, 'a retired roll''s id and name are never used again');
END;

-- The retired tables are the lasting record: rows are added, never changed or removed.
CREATE TRIGGER retired_rolls_no_update BEFORE UPDATE ON retired_rolls
BEGIN
    SELECT RAISE(ABORT, 'retired rolls are a lasting record: a row is never updated');
END;

CREATE TRIGGER retired_rolls_no_delete BEFORE DELETE ON retired_rolls
BEGIN
    SELECT RAISE(ABORT, 'retired rolls are a lasting record: a row is never deleted');
END;

CREATE TRIGGER retired_files_no_update BEFORE UPDATE ON retired_files
BEGIN
    SELECT RAISE(ABORT, 'retired files are a lasting record: a row is never updated');
END;

CREATE TRIGGER retired_files_no_delete BEFORE DELETE ON retired_files
BEGIN
    SELECT RAISE(ABORT, 'retired files are a lasting record: a row is never deleted');
END;
