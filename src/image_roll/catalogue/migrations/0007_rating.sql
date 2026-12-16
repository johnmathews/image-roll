-- 0007: stars on keepers (ADR-0022).
--
-- A kept shot can hold 1 to 5 stars. Null means none. Only a shot whose decision is
-- keep may hold any, so clearing a keep has to clear the stars in the same statement:
-- the CHECK refuses a row that would keep stars without its keep. No shot has stars
-- before this migration, and a stored 'reject' from before ADR-0013 stays as it is.
--
-- ADD COLUMN keeps every row in place and needs no copy of the table. SQLite tests
-- the new CHECK on every row that exists, and null passes it.
--
-- One-way: a catalogue at version 7 is refused by older code.

ALTER TABLE shots ADD COLUMN rating INTEGER
    CHECK (rating IS NULL OR (rating BETWEEN 1 AND 5 AND decision = 'keep'));
