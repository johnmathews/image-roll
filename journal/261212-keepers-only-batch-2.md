# Batch 2: keepers only, end to end

> Purpose: what the second batch of the "keepers only" run built, the calls made on the way, and what is left for the hardware batch.

**Date:** 2026-12-12

## 1. What was built

1. **Retention (ADR-0010).** Migration 0004, `image-roll archive` (keepers copied to `library/YYYY/MM/DD/`), `image-roll close` (library copies read back, keepers' inbox copies removed, the rest renamed to `_rejected/<roll>/`), `image-roll sweep` with a daily systemd timer (set-aside files deleted 14 days after the upload, rolls retired), and `image-roll remove-roll` for a roll still under review.
2. **A re-inserted card** imports nothing once its roll is closed, after the deletion and after the roll is retired.
3. **The login screen** (mockup pick 3a), with a countdown that shows the server's own seconds.
4. **Safe Approve** (picks 1a and 2c): decision keys do nothing during the confirm step, a refused decision stays pinned and switches Approve off, and the confirm line gives the counts and the deletion delay.
5. **Opening a shot** (pick 4c): a tap on the focused shot opens it, the phone has Open shot, Previous and Next, and header controls take a 44 px press.
6. **Edit shown as coming** (pick 5a), `aria-disabled`.
7. **"Blurry" and "Soft"** as the two words for an unsharp shot (pick 6a).
8. **Keep or nothing (ADR-0013).** The reader has two states, undecided and keep. Only shots marked keep go to Immich and `library/`. Every other shot is set aside at the close and deleted after 14 days.
9. **Node 26**, the long-term-support line.

## 2. Calls worth remembering

1. **Keep or nothing came late and reversed a founding rule** (an undecided shot was kept). John decided it on 2026-12-12 after seeing the three-state Approve screen. A roll approved under the earlier rule finishes under that rule: the approving event records which rule applied.
2. **`P` keeps and `U` clears the keep.** One toggle key was rejected: an accidental second press would un-keep a shot that is then deleted.
3. **The login throttle refuses during a hold** where it used to sleep. The client learns the wait, a held request ties up no worker, and a login sent early is refused unchecked, the right password included.
4. **The sweep records a missing file as gone only when the roll's set-aside folder exists.** An unmounted dataset would otherwise have every due file recorded as deleted.
5. **Close verifies before it removes.** One bad `library/` copy stops the close with the inbox roll whole.
6. **Issue #4 was a real defect.** Before the fix, a refused keep's warning vanished at the next key press and the roll could be approved without that shot.

## 3. Limits known at merge

1. A clock that runs ahead deletes early. The runbook requires time sync and the timer waits for it.
2. The login throttle is one count for the whole server.
3. TypeScript 7 waits for typescript-eslint to support it.
4. Hard links, flushes and permission changes on the NFS dataset are unverified until the hardware batch.
5. Nothing has run against a real Immich server or a real card.

## 4. Next

The hardware batch: permissions on the dataset, immich-go against the latest Immich on a test instance, the runbook's section 8 checks with a real card, and real sample files through ingest and analysis.
