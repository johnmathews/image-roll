-- 0016: a shot is viewed or not (ADR-0056).
--
-- viewed    1 once the reviewer moved on from the shot or decided on it, else 0. For the review
--           screen alone: nothing that keeps, uploads or deletes a file reads it.
--
-- A kept shot was viewed. Of any other shot nobody knows, a stored 'reject' from before ADR-0013
-- included, so it stays 0. No decision and no event changes.
--
-- ADD COLUMN keeps every row in place and needs no copy of the table. A CHECK that a kept shot
-- is viewed can't come with it, for SQLite tests it on the rows that exist, before the UPDATE.
-- The store sees to that.
--
-- One-way: a catalogue at version 16 is refused by older code.

ALTER TABLE shots ADD COLUMN viewed INTEGER NOT NULL DEFAULT 0 CHECK (viewed IN (0, 1));

UPDATE shots SET viewed = 1 WHERE decision = 'keep';
