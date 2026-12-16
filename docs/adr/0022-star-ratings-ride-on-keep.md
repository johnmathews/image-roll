# Star ratings ride on keep and reach Immich as sidecars

**Status:** accepted (2026-12-16).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The README promised that decisions are also written as XMP ratings, and nothing stood behind it (#7). John chose stars on keepers (2026-12-16): a kept shot can carry 1 to 5 stars. Immich reads `xmp:Rating` from a sidecar that immich-go v0.32.0 sends with an asset. immich-go pairs a file with `<file>.<ext>.xmp` first and `<stem>.xmp` second, and sends one sidecar per file. Originals are never written, and a camera's own sidecar is a catalogued file whose checksum the outbox, the archive and the close check.

## 2. Decision

1. A shot holds a rating of 1 to 5, or none (`shots.rating`). Only a shot marked keep holds one: the schema refuses any other, clearing a keep clears the stars, and stars change only while the roll is under review. `Catalogue.set_decisions` changes them, logs `rating_changed` and records the old and new rating in the action that undo reads, in one transaction.
2. After the approval freezes the ratings, promote writes `<file>.<ext>.xmp`, holding only `xmp:Rating`, beside each RAW, rendered and video file of a rated kept shot, in the staging copy. A Live Photo's video gets none: Immich hides it. Nothing is written beside an original.
3. A shot that holds a catalogued `.xmp` of its own gets no generated sidecar. Writing ours would replace the camera's in Immich, and merging into it would change a catalogued file. The shot reaches Immich without stars, and promote's message names it.
4. Generated sidecars are not catalogued. The upload sends them, the checksum check never asks about them, and the archive deletes each from `30_done/<roll>/` when its bytes are exactly what promote writes. `library/` holds originals only. The stars live in the catalogue until the roll is retired, and in Immich.
5. Migration 0007 adds the column. One-way: older code refuses a catalogue at version 7.

## 3. Consequences

1. Stars changed in Immich after the upload stay in Immich. image-roll never reads them back.
2. A shot with a camera sidecar needs its stars set in Immich by hand.
3. A library rebuilt into Immich from `library/` comes in without stars.
4. No real Immich has read a generated sidecar yet ([promote-upload.md](../promote-upload.md) §11).
