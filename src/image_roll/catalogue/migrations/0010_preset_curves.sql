-- 0010: the curve that defines a preset's look, beside its sliders (ADR-0041).
--
-- A curve is the level of the darkest and of the lightest tone, each a tone from 0 to 255 or
-- none, and up to 5 points between them, each a tone in and a tone out.
--
-- One row per preset with a curve, by the name of its folder, as in preset_sliders. A preset
-- with no row has a straight line, and a row that says nothing is refused. The points are one
-- JSON list of pairs, [[72, 74], [180, 190]]: they are read and written together and never
-- asked for one by one. Their order is checked in look.py, for a CHECK can't compare them.
--
-- A new table, empty. No row of another table changes: sliders saved before stay as they are.
--
-- One-way: a catalogue at version 10 is refused by older code.

CREATE TABLE preset_curves (
    preset     TEXT PRIMARY KEY CHECK (trim(preset) <> ''),
    darkest    INTEGER CHECK (darkest BETWEEN 0 AND 255),
    lightest   INTEGER CHECK (lightest BETWEEN 0 AND 255),
    points     TEXT NOT NULL
               CHECK (json_valid(points) AND json_type(points) = 'array'
                      AND json_array_length(points) <= 5),
    changed_at TEXT NOT NULL,
    changed_by TEXT NOT NULL CHECK (trim(changed_by) <> ''),
    CHECK (darkest <= lightest),
    CHECK (darkest IS NOT NULL OR lightest IS NOT NULL OR json_array_length(points) > 0)
) STRICT;
