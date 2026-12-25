-- 0011: the black and the white point of a preset, beside its sliders and its curve (ADR-0042).
--
-- Each says how far of the way the darkest or the lightest tones of each photo go to black or to
-- white, from 0 to 100. The tones themselves come from the photo and are not kept.
--
-- One row per preset with a point, by the name of its folder, as in preset_sliders. A preset with
-- no row has both at 0, and a row with both at 0 is refused.
--
-- A new table, empty. No row of another table changes: sliders and curves saved before stay as
-- they are.
--
-- One-way: a catalogue at version 11 is refused by older code.

CREATE TABLE preset_points (
    preset      TEXT PRIMARY KEY CHECK (trim(preset) <> ''),
    black_point INTEGER NOT NULL CHECK (black_point BETWEEN 0 AND 100),
    white_point INTEGER NOT NULL CHECK (white_point BETWEEN 0 AND 100),
    changed_at  TEXT NOT NULL,
    changed_by  TEXT NOT NULL CHECK (trim(changed_by) <> ''),
    CHECK (black_point > 0 OR white_point > 0)
) STRICT;
