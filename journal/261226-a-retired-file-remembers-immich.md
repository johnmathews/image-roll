# A retired file remembers whether Immich took it

Retiring a roll dropped the record of the files that Immich did not take ([#35](https://github.com/johnmathews/image-roll/issues/35)). It stays now: catalogue schema 14, [ADR-0049](../docs/adr/0049-a-retired-file-keeps-whether-immich-took-it.md).

1. **An old row has to say "not known".** Rows retired before this can't tell whether Immich had the file, and a null in the new column would have read as "in Immich". A second column says that a row was written with the knowledge. It is null in the old rows, so the migration updates none of them, and the triggers against updates stay on throughout.
2. **The trigger is what holds it.** A retired row must be the exact copy of its live row, and the reason is now part of that. With the two new comparisons taken out, five tests fail.
3. **Tried on a copy of the real catalogue:** 8 ms, no row lost, 1,844 old rows not known. Then a rehearsal on the same copy: one keeper marked as left out, the 14 days passed, the roll retired. The keeper's reason was in its retired row.
4. **No hurry, as it turned out.** No file in the real catalogue is marked as not in Immich, so the first retirement would have lost nothing.
5. **Not built:** a screen that shows it. The query is in [catalogue.md](../docs/catalogue.md) §11.5.
