-- 0005: not in Immich (ADR-0014).
--
-- A kept file that immich-go left out of a clean upload is not in Immich. The
-- upload records it, in the transaction that records the upload itself, as the
-- reason immich-go's log gave. Null means the file is in Immich, or has not been
-- uploaded yet: every row written before this migration reads as in Immich.
--
-- ADD COLUMN keeps every row in place and needs no copy of the table. SQLite tests
-- the new CHECK on every row that exists, and null passes it.
--
-- One-way: a catalogue at version 5 is refused by older code.

ALTER TABLE files ADD COLUMN not_in_immich TEXT
    CHECK (
        not_in_immich IS NULL
        OR (stage IN ('uploaded', 'archived') AND trim(not_in_immich) <> '')
    );

-- Recorded once, from the log of the run, and kept: no later step changes or clears it.
CREATE TRIGGER files_not_in_immich_kept BEFORE UPDATE OF not_in_immich ON files
WHEN OLD.not_in_immich IS NOT NULL AND NEW.not_in_immich IS NOT OLD.not_in_immich
BEGIN
    SELECT RAISE(ABORT, 'a file recorded as not in Immich stays so');
END;
