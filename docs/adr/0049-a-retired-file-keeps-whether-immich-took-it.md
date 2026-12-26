# A retired file keeps whether Immich took it

**Status:** accepted (2026-12-26). Replaces §3 item 4 of [ADR-0014](0014-a-file-immich-go-leaves-out-is-not-in-immich.md); the rest of ADR-0014 stands.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0014 records a kept file that Immich did not take, with the reason, in the file's row. Retiring a roll deletes that row, and `retired_files` had no place for the fact. Afterwards nothing said which of the roll's files are in `library/` alone. A roll with nothing set aside is retired in the sweep that closes it, so the fact could be gone within a day ([#35](https://github.com/johnmathews/image-roll/issues/35)).

## 2. Decision

1. A retired file keeps the reason its live row had, in `retired_files.not_in_immich`.
2. A second column, `immich_recorded`, says that the row was written with that knowledge. It is null in every row retired before the migration, which reads as "not known", never as "in Immich".
3. The schema holds it: the trigger that compares a retired file with its live row compares the reason too, and refuses a new row without `immich_recorded`.
4. Old rows are not filled in. No event of their roll is left to read it from.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| the list in the `roll_retired` event | no trigger can compare it with the file rows, and a file's facts are in two places |
| the reason alone, with no second column | null would mean "in Immich" in a new row and "not known" in an old one |
| a text such as `not known` in the old rows | the retired rows are never updated, and a reader could take it for a reason |
| the second column on `retired_rolls` | a file's row would not say by itself what its null means |

## 4. Consequences

1. `Catalogue.retired_copies` answers for a file by its checksum. No screen or command shows it yet.
2. A file that was deleted or removed was never uploaded. Its reason is null, as in the live table.
3. Migration 0014 is one-way.
