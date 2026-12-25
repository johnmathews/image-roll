-- 0009: the sliders that define a preset's look (ADR-0039).
--
-- Three sliders set how a preset looks, the same for all of its photos: shadows, midtone
-- contrast and highlights. They are the reviewer's choice on top of what the preset check
-- matched, so the catalogue holds them and the check's files do not.
--
-- One row per adjusted preset, by the name of its folder. A preset with no row has all three
-- at 0, and a row with all three at 0 would say the same twice, so there is none. No row
-- points at the check: a preset may be missing from one and come back.
--
-- A new table, empty: no row of another table changes.
--
-- One-way: a catalogue at version 9 is refused by older code.

CREATE TABLE preset_sliders (
    preset           TEXT PRIMARY KEY CHECK (trim(preset) <> ''),
    shadows          INTEGER NOT NULL CHECK (shadows BETWEEN -100 AND 100),
    midtone_contrast INTEGER NOT NULL CHECK (midtone_contrast BETWEEN -100 AND 100),
    highlights       INTEGER NOT NULL CHECK (highlights BETWEEN -100 AND 100),
    changed_at       TEXT NOT NULL,
    changed_by       TEXT NOT NULL CHECK (trim(changed_by) <> ''),
    CHECK (shadows <> 0 OR midtone_contrast <> 0 OR highlights <> 0)
) STRICT;
