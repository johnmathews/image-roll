# A tag per roll, before the first roll to the real Immich

> Purpose: why every upload now tags its assets `image-roll/<roll>`, and what was checked first.

## 1. Why

Roll `2026-05-04_x100vi_01` (936 shots) is the first card John sends to his real Immich. Until now every upload went to the test Immich. John agreed, "as long as we can reset and clear up after", and picked a tag per roll so that a roll can be cleared out of Immich by its tag ([ADR-0018](../docs/adr/0018-every-upload-is-tagged-with-its-roll.md), runbook §7.8).

## 2. What was checked first

1. The real Immich and the test Immich both run 3.4.2, the version where upload, stacks and checksums passed on 2026-12-13. The guest reaches the real one.
2. immich-go 0.32.0 on the test Immich, with files copied from the roll: one JPG sent twice with a different `--tag` each time got only the first tag. A RAF+JPG pair and a video all got the tag and the pair stacked; Immich showed the parent and child tags. The same tag again changed nothing. So clearing by tag removes only what an upload added. The probe assets and tags were deleted after.
3. Found on the way, after the review asked for it: an upload while the assets sit in Immich's trash reports "server has duplicate", exits 0 and leaves them there. Under [ADR-0014](../docs/adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md) such a file counts as in Immich. Runbook §7.8 says to empty the trash before sending a roll again.

## 3. Choices

1. No setting: every roll is tagged. A tag in Immich costs nothing and also lets a roll be found later.
2. The tag hangs under a parent `image-roll`, so Immich lists the rolls together.
3. The runbook now says the API key belongs to the user whose library receives the photos, and needs the tag permissions too. Only a key with all permissions has been tried.
