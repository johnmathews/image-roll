-- 0014: a retired file and Immich (ADR-0049).
--
-- files.not_in_immich says which kept files Immich does not hold, and why (0005). Its row goes
-- when the roll is retired, so the retired row takes the value along.
--
-- not_in_immich      as the file's own row had it: the reason, or null for a file that Immich
--                    holds and for one that was never uploaded.
-- immich_recorded    1 in every row written from now on. Null in a row from before this migration:
--                    it was written without the value, so its null says nothing about Immich.
--
-- ADD COLUMN keeps every row in place and updates none, so the triggers that make the retired
-- tables a lasting record stay on. Both columns are null in every row that is there.
--
-- One-way: a catalogue at version 14 is refused by older code.

ALTER TABLE retired_files ADD COLUMN immich_recorded INTEGER CHECK (immich_recorded = 1);

ALTER TABLE retired_files ADD COLUMN not_in_immich TEXT
    CHECK (
        not_in_immich IS NULL
        OR (fate = 'archived' AND immich_recorded IS 1 AND trim(not_in_immich) <> '')
    );

-- The trigger of 0004, with the last two comparisons added: a retirement that leaves the value
-- out, changes it or doesn't say that it was recorded is refused.
DROP TRIGGER retired_files_match;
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
          AND files.not_in_immich IS NEW.not_in_immich
          AND NEW.immich_recorded IS 1
    )
BEGIN
    SELECT RAISE(ABORT, 'a retired file is the copy of a file row that is archived or deleted, or of an inbox file row of a removed roll');
END;
