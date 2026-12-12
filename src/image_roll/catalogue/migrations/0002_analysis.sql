-- 0002: what analysis stores. Groups of shots, one result per analysed shot,
-- and one reading per signal per shot.
--
-- These rows are suggestions for the reviewer. The decision stays in
-- shots.decision. Analysis replaces a roll's rows as a whole, so nothing here
-- is append-only and none of it is logged per row.
--
-- The CHECK lists mirror the enums in analysis_models.py
-- (tests/catalogue/test_store_analysis.py fails when they drift).

CREATE TABLE analysis_groups (
    id       INTEGER PRIMARY KEY,
    roll_id  INTEGER NOT NULL REFERENCES rolls (id),
    position INTEGER NOT NULL CHECK (position >= 0),
    kind     TEXT NOT NULL CHECK (kind IN ('burst', 'similar', 'single')),
    UNIQUE (roll_id, position)
) STRICT;

-- A shot with no row was not analysed: a video, or a roll not analysed yet.
-- A row with a null source_file_id is a shot that gave no preview.
CREATE TABLE analysis_shots (
    shot_id           INTEGER PRIMARY KEY REFERENCES shots (id),
    roll_id           INTEGER NOT NULL REFERENCES rolls (id),
    group_id          INTEGER NOT NULL REFERENCES analysis_groups (id),
    position          INTEGER NOT NULL CHECK (position >= 0),
    source_file_id    INTEGER REFERENCES files (id),
    no_preview_reason TEXT,
    dhash             TEXT,
    proxy_digest      TEXT,
    rank              INTEGER CHECK (rank >= 1),
    score             REAL CHECK (score BETWEEN 0 AND 100),
    suggestion        TEXT NOT NULL CHECK (suggestion IN ('none', 'pick', 'reject')),
    suggestion_reason TEXT,
    analysed_at       TEXT NOT NULL,
    UNIQUE (group_id, position)
) STRICT;

CREATE INDEX analysis_shots_roll ON analysis_shots (roll_id);

CREATE TABLE analysis_signals (
    shot_id INTEGER NOT NULL REFERENCES analysis_shots (shot_id),
    name    TEXT NOT NULL,
    value   REAL NOT NULL,
    score   REAL NOT NULL CHECK (score BETWEEN 0 AND 1),
    reasons TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (shot_id, name)
) STRICT;
