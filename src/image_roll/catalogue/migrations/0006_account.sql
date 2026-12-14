-- 0006: the login's password, once it is changed (ADR-0016).
--
-- The review app's password is changed on its Profile page or with
-- `image-roll reset-password`. The catalogue then holds the new hash, in the string
-- form `image-roll hash-password` prints, with the user name it was set for, when it
-- was set and by what. While that user name is the login's (IMAGE_ROLL_LOGIN_USER),
-- this hash logs in and the settings file's does not. With no row the settings
-- file's hash logs in, as it did before this migration.
--
-- At most one row: the app has one user. The store replaces it, and removes it for
-- `reset-password --forget`.
--
-- A new table, empty: no row of another table changes.
--
-- One-way: a catalogue at version 6 is refused by older code.

CREATE TABLE account (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    username      TEXT NOT NULL CHECK (trim(username) <> ''),
    password_hash TEXT NOT NULL CHECK (password_hash GLOB 'scrypt:*'),
    changed_at    TEXT NOT NULL,
    changed_by    TEXT NOT NULL CHECK (trim(changed_by) <> '')
) STRICT;
