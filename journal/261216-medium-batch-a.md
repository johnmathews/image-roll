# Medium batch A: the Immich checksum check, serve's refusal and the docs gate

> Purpose: what batch A of the medium-severity run (#64) changed, why, and what is still unverified.

## 1. What changed

1. **#34, ADR-0019.** After a clean immich-go run, upload asks Immich's `bulk-upload-check` about every kept file but the sidecars, by SHA-1, 500 at a time. A file Immich lacks, or holds only in its trash, is recorded as not in Immich. A check that cannot run fails the upload, and a retry is safe. The app's note now says "The upload didn't put it in Immich", which holds whether immich-go left the file out or the check did not find it.
2. **#22, ADR-0020.** `serve` with no login on an address that is not loopback refuses to start unless `IMAGE_ROLL_LOCAL_PORT_ONLY=1`. John chose an environment variable that the image leaves unset. The image workflow sets it for its health check.
3. **#10.** `scripts/check_docs.py` checks every relative link and anchor, and each living doc's stamp: real past dates, at most 700 characters. The budget is the largest stamp on the day it was built (697), and it is never raised to pass a doc.
4. **#3.** Runbook §8 records the three checks still to run: RAF+HIF pairs, Immich v4 (release candidates only so far) and a video to the real Immich.

## 2. Decisions on the way

1. A file immich-go calls a duplicate counts as in Immich only when its bytes match. A "discarded server better" file is therefore not in Immich, although an equivalent is. Nothing is lost: the `library/` copy stays.
2. Freshness against a doc's `Covers:` paths was left out of the docs gate. Five docs would fail at once, CI checks out a shallow clone, and squash merges are dated on merge day. It is a follow-up.

## 3. Unverified

1. No real Immich has answered the checksum check yet. The first real upload after the deploy is the test: read its `upload_succeeded` event for `files_checked`.
2. That Immich marks a trashed asset `isTrashed: true` comes from its API spec, not from a run.
