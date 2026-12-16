# The medium-severity run closes

> Purpose: how the run tracked in #64 ended, the decisions taken on the way out, and what it leaves open.

## 1. What shipped

1. **Batch A** (#66): the checksum check against Immich (#34), serve's refusal on an open address (#22), the docs gate (#10), and #3's checks written down.
2. **Batch E** (#67): the Edit view's mockup picks and ADR-0023 and ADR-0024 (#14). The build itself is left for a later run, so #14 stays open.
3. **Batch C** (#69): video posters (#8) and star ratings that reach Immich (#7).
4. **Batch D** (#74): sharpness ranks on its roll's scale (#9, ADR-0025), and #45 closed on a profile of the card copy.

## 2. Decisions on the way out

1. **#45.** A reader thread gained nothing, and the remaining cost is per file. John judged the copy speed fine and chose not to risk the copy code. The planned faster copy was dropped ([card-copy profile](261216-card-copy-profile.md)).
2. **#9.** John chose to ship the roll's scale. The first real roll's keepers were a demo selection, so whether picks got better waits for a roll culled for real.
3. **PyAV's licence.** PyAV's wheel bundles an FFmpeg built with x264 and x265, which are GPL, and the published container image ships it. The repo has no licence file. John chose to leave both as they are.

## 3. Left open

1. #14: build the Edit view.
2. #65, #68, #71: follow-ups filed during the build.
3. #72: the docs gate does not compare a doc's `Last verified` date with commits to its `Covers:` paths.
4. #73: the copy's read-back over NFS may read the guest's cache rather than the dataset. Unverified.
