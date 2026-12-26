-- 0013: the finished photos (ADR-0048).
--
-- One row for each photo with an edit that an approved roll keeps, written in the transaction that
-- approves the roll. It holds all that the photo is made from, and it is the queue of the two
-- halves that make it and send it to Immich. Which states and faults there are, and what frozen
-- holds, is in finished.py.
--
-- The roll and the shot are names and no foreign keys, on purpose: a photo that waits outlives
-- the retirement of its roll. An id is never used twice, because it names the photo's file.
--
-- finished_luts has each LUT that a photo was approved with, once, by the SHA-256 of its .cube
-- file: a preset can be fitted anew a minute later. The bytes are that file, zlib-compressed.
--
-- Two new tables, empty. No row of another table changes. A roll that was approved before this
-- migration gets no finished photo.
--
-- One-way: a catalogue at version 13 is refused by older code.

CREATE TABLE finished_luts (
    sha256 TEXT PRIMARY KEY NOT NULL CHECK (length(sha256) = 64),
    packed BLOB NOT NULL CHECK (length(packed) > 0)
) STRICT;

CREATE TABLE finished_photos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    roll        TEXT NOT NULL CHECK (trim(roll) <> ''),
    shot        TEXT NOT NULL CHECK (trim(shot) <> ''),
    name        TEXT NOT NULL CHECK (trim(name) <> '' AND instr(name, '/') = 0),
    frozen      TEXT NOT NULL CHECK (json_valid(frozen) AND json_type(frozen) = 'object'),
    lut_sha256  TEXT REFERENCES finished_luts (sha256),
    state       TEXT NOT NULL CHECK (state IN ('waiting', 'made', 'in_immich', 'failed')),
    fault       TEXT CHECK (trim(fault) <> ''),
    why         TEXT CHECK (trim(why) <> ''),
    -- How often its making was started since the last outcome, and how often it failed in a row.
    starts      INTEGER NOT NULL DEFAULT 0 CHECK (starts >= 0),
    tries       INTEGER NOT NULL DEFAULT 0 CHECK (tries >= 0),
    next_try_at TEXT,
    -- The file's, in hex, once it is whole on the disk. Immich knows an asset by it.
    sha1        TEXT CHECK (length(sha1) = 40),
    -- Those of the shot's originals, by their SHA-256, once they were read for it.
    sha1s       TEXT NOT NULL DEFAULT '{}'
                CHECK (json_valid(sha1s) AND json_type(sha1s) = 'object'),
    asset_id    TEXT CHECK (trim(asset_id) <> ''),
    approved_at TEXT NOT NULL,
    changed_at  TEXT NOT NULL,
    UNIQUE (roll, shot),
    CHECK ((state = 'failed') = (fault IS NOT NULL)),
    CHECK ((fault IS NULL) = (why IS NULL)),
    CHECK (next_try_at IS NULL OR state = 'failed'),
    CHECK (state NOT IN ('made', 'in_immich') OR sha1 IS NOT NULL),
    CHECK (state <> 'waiting' OR sha1 IS NULL),
    CHECK ((state = 'in_immich') = (asset_id IS NOT NULL))
) STRICT;

CREATE INDEX finished_photos_state ON finished_photos (state);

CREATE TRIGGER finished_photos_no_delete BEFORE DELETE ON finished_photos
BEGIN
    SELECT RAISE(ABORT, 'a finished photo is never forgotten');
END;

CREATE TRIGGER finished_photos_stay_in_immich BEFORE UPDATE ON finished_photos
WHEN OLD.state = 'in_immich'
BEGIN
    SELECT RAISE(ABORT, 'a finished photo in Immich stays so');
END;
