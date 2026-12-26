-- 0012: the edit of a photo (ADR-0046).
--
-- One row per edited original, by the SHA-256 of the original: the shot's RAW, or its JPG or
-- HEIC when it has no RAW (ADR-0043). The edit is one JSON document, read and written whole.
-- Which fields it has and what each takes is checked in edit.py.
--
-- The checksum is no foreign key, on purpose: an edit can't be made again, so it outlives the
-- file, the shot and the roll (ADR-0031). The same photo in a later roll has its edit again.
--
-- A new table, empty. No row of another table changes.
--
-- One-way: a catalogue at version 12 is refused by older code.

CREATE TABLE edits (
    sha256     TEXT PRIMARY KEY NOT NULL CHECK (length(sha256) = 64),
    document   TEXT NOT NULL
               CHECK (json_valid(document) AND json_type(document) = 'object'),
    changed_at TEXT NOT NULL,
    changed_by TEXT NOT NULL CHECK (trim(changed_by) <> '')
) STRICT;
