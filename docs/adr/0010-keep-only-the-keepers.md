# Keep only the keepers

**Status:** accepted (2026-12-12). Supersedes [ADR-0004](0004-rejected-files-stay-in-the-inbox.md). Amended by [ADR-0013](0013-keep-or-nothing.md) (2026-12-12): a "reject" is now every shot not marked keep, and "rejected" in section 2.5 reads "not kept". Section 2.7 amended by [ADR-0051](0051-a-closed-roll-comes-back-as-a-new-roll.md) (2026-12-27): a command brings a closed roll back.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

ADR-0004 kept every original in the inbox until John decided on retention. He has decided: a roll is reviewed once, the keepers are kept and the rejects go. At the time of writing no code sets a file aside or deletes one.

## 2. Decision

1. **Keepers.** After a roll's upload is recorded, each kept original moves to `library/YYYY/MM/DD/`, by the shot's capture date in local time. Immich holds one copy and `library/` holds the second.
2. **The inbox roll is temporary.** Closing a roll verifies each keeper's `library/` copy against its catalogued checksum, then removes the keeper's inbox copy. What remains is the rejects, and the folder is renamed to `_rejected/<roll>/`.
3. **Rejects** are deleted 14 days after they are set aside.
4. **Setting aside follows the recorded upload, never Approve.** Promote's crash recovery rebuilds the outbox from the inbox, so the inbox stays whole until the upload is recorded. The 14 days count from the set-aside.
5. **A file is deleted only when** it is a verified duplicate of a `library/` copy, or it is rejected, its roll's upload is recorded and 14 days have passed. No other path deletes a file.
6. The deleter reads a file's stage, never the shot's decision. A roll promoted with "keep everything" sets nothing aside.
7. The app has no Restore. An approved roll shows the `_rejected/<roll>/` path and the deletion date.

## 3. Consequences

1. "Originals are sacred" now means: a card is never written to, an inbox roll is read-only until it is closed, and a keeper's original is never deleted while it is the only copy.
2. A wrong reject is rescued by hand from `_rejected/<roll>/` within 14 days. After that, only a dataset snapshot holds it.
3. The catalogue needs stages for archived, set aside and deleted, the time of each set-aside, and a record of every deleted file, so a card inserted again is not imported twice. ADR-0008 needs amending for that.
4. Every set-aside and every deletion goes through `Catalogue` and is logged, as ADR-0003 requires.
5. Approve now leads to deletion, so the app needs a login (ADR-0011).
6. Immich does not read `library/`.
