-- 0001: rolls, shots, files and the event log.
--
-- An applied migration is never edited: a schema change is a new numbered file.
-- A migration holds no BEGIN, COMMIT or ROLLBACK. db.py wraps each file in one
-- transaction together with its PRAGMA user_version bump.
--
-- The CHECK lists mirror the enums in models.py. A new enum member needs a
-- migration that widens the list (tests/catalogue/test_db.py fails until then).

CREATE TABLE rolls (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    source     TEXT NOT NULL,
    state      TEXT NOT NULL CHECK (state IN ('ingested', 'analysed', 'approved', 'uploaded')),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE shots (
    id           INTEGER PRIMARY KEY,
    roll_id      INTEGER NOT NULL REFERENCES rolls (id),
    key          TEXT NOT NULL,
    shape        TEXT NOT NULL,
    decision     TEXT NOT NULL CHECK (decision IN ('undecided', 'keep', 'reject')),
    capture_time TEXT,
    make         TEXT,
    model        TEXT,
    UNIQUE (roll_id, key)
) STRICT;

CREATE TABLE files (
    id                 INTEGER PRIMARY KEY,
    roll_id            INTEGER NOT NULL REFERENCES rolls (id),
    shot_id            INTEGER NOT NULL REFERENCES shots (id),
    rel_path           TEXT NOT NULL,
    size               INTEGER NOT NULL CHECK (size >= 0),
    sha256             TEXT NOT NULL UNIQUE,
    kind               TEXT NOT NULL,
    format             TEXT NOT NULL,
    stage              TEXT NOT NULL CHECK (stage IN ('inbox', 'rejected', 'promoted', 'uploaded')),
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
    UNIQUE (roll_id, rel_path)
) STRICT;

CREATE INDEX files_shot ON files (shot_id);

CREATE TABLE events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    at      TEXT NOT NULL,
    actor   TEXT NOT NULL,
    action  TEXT NOT NULL,
    roll_id INTEGER REFERENCES rolls (id),
    shot_id INTEGER REFERENCES shots (id),
    file_id INTEGER REFERENCES files (id),
    old     TEXT,
    new     TEXT,
    detail  TEXT NOT NULL DEFAULT '{}'
) STRICT;

CREATE INDEX events_roll ON events (roll_id);
CREATE INDEX events_shot ON events (shot_id);
CREATE INDEX events_file ON events (file_id);

-- The log is append-only (ADR-0003): no code path may rewrite history.
CREATE TRIGGER events_no_update BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'events are append-only: an event is never updated');
END;

CREATE TRIGGER events_no_delete BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'events are append-only: an event is never deleted');
END;
