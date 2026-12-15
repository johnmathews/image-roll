# The first real roll into the real Immich

> Purpose: how the first full card went from cull to the real Immich on 2026-12-14 and 2026-12-15, why it ran twice, and what each run measured.

## 1. The test run, 2026-12-14

1. John chose the real Immich over the test instance, on one condition: everything sent must be easy to clear out again. Every upload now carries the tag `image-roll/<roll>` ([ADR-0018](../docs/adr/0018-every-upload-is-tagged-with-its-roll.md)), and the guest reads the real server's address and key from a settings file the homelab's configuration writes.
2. John then made the first run a test: "we will need to do this roll again." He approved 10 shots. Approval to closed took 1 min 39 s, and all 20 files matched Immich by SHA-1, tagged and stacked.
3. The approval froze the review app for about 20 s. Promote recorded each shot's stage changes in its own transaction, 936 commits on a disk where each costs about 20 ms ([#56](https://github.com/johnmathews/image-roll/issues/56)). The fix records them in one transaction ([261215-promote-one-transaction.md](261215-promote-one-transaction.md)).

## 2. The reset

1. Immich: the assets found both by SHA-1 and by the roll's tag were deleted for good and the tag removed. A check of all 1844 checksums found none left, live or in the trash. An asset in the trash still counts as present to immich-go, so the trash has to be empty before a resend (runbook §7.8).
2. The card: mounted read-only, every file matched the catalogue's SHA-256 before anything on the dataset was deleted.
3. The catalogue: the backup from before the approval was restored, the roll removed with `remove-roll`, and with John's OK its `library/` and `_rejected/` copies deleted. A roll's name is never reused, so the card came back as `2026-05-04_x100vi_02`.

## 3. The real run, 2026-12-15

1. 16 kept RAW+JPG shots of 936. Approval to closed took 2 min 12 s.
2. Promote took 0.9 s, with all 1844 stage changes written in 61 ms. The review app answered in under 10 ms during the upload. #56 is closed on this measurement.
3. All 32 files are byte-identical in Immich by SHA-1, carry the roll's tag, and form 16 stacks with the JPG as cover. 1812 files are set aside; the sweep deletes them from 2026-12-29.
4. No video was kept, so video upload is still untried on real files.
