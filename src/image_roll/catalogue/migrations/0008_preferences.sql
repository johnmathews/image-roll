-- 0008: the reviewer's preferences (ADR-0030).
--
-- A choice the reviewer makes in the app's Settings, such as the colours of the depth
-- overlay, belongs to the reviewer and follows them to every browser, so the catalogue
-- holds it. One row per preference the reviewer has set, with its value, when it was set
-- and by what. A preference with no row has its default.
--
-- The app has one user (see 0006), so the table has no user column. Which names exist and
-- which values each takes is kept in Python (`image_roll.catalogue.preferences`), not in a
-- CHECK here, so a new preference or a new value needs no migration.
--
-- A new table, empty: no row of another table changes.
--
-- One-way: a catalogue at version 8 is refused by older code.

CREATE TABLE preferences (
    name       TEXT PRIMARY KEY CHECK (trim(name) <> ''),
    value      TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    changed_by TEXT NOT NULL CHECK (trim(changed_by) <> '')
) STRICT;
