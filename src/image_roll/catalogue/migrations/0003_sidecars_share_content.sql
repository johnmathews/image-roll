-- 0003: a sidecar may hold the same bytes as another file.
--
-- Two photos marked the same way get byte-identical sidecars, and each shot keeps
-- its own (README rule 4). Every other kind of file is still catalogued once: the
-- unique index on the checksum now leaves sidecars out. The kind name mirrors
-- FileKind.SIDECAR in models.py (tests/catalogue/test_db.py fails when they drift).
--
-- SQLite cannot drop a column's UNIQUE constraint, so the table is made again and
-- its rows are copied across with their ids. db.py runs a migration with foreign
-- keys off and checks every reference before the commit, so the rows in events and
-- analysis_shots that point at a file still point at the same file.

CREATE TABLE files_new (
    id                 INTEGER PRIMARY KEY,
    roll_id            INTEGER NOT NULL REFERENCES rolls (id),
    shot_id            INTEGER NOT NULL REFERENCES shots (id),
    rel_path           TEXT NOT NULL,
    size               INTEGER NOT NULL CHECK (size >= 0),
    sha256             TEXT NOT NULL,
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

CREATE INDEX files_shot ON files (shot_id);
CREATE INDEX files_sha256 ON files (sha256);
CREATE UNIQUE INDEX files_content_once ON files (sha256) WHERE kind <> 'sidecar';
