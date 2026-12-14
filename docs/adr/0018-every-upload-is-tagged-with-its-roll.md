# Every upload is tagged with its roll

**Status:** accepted (2026-12-14).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Until now every upload went to a test Immich. On 2026-12-14 John chose to send the first full-size roll to his real Immich, "as long as we can reset and clear up after", and picked a tag per roll for that. immich-go 0.32.0 takes `--tag`. On the test Immich 3.4.2, a new asset got the tag, and an asset the server already held ("server has duplicate") did not: immich-go logged "metadata updated" for it and created no tag.

## 2. Decision

1. Every immich-go upload carries `--tag=image-roll/<roll>`, where `<roll>` is the roll's name. There is no setting to turn it off.
2. The tag is hierarchical: Immich shows a parent tag `image-roll` with one child per roll.
3. A roll is cleared out of Immich by deleting the assets that carry its tag ([runbook.md](../runbook.md) §7.8).

## 3. Consequences

1. A roll's assets can be found in Immich by its tag, for as long as nobody removes the tag there.
2. Clearing by tag removes only what the upload added. An asset Immich held before the upload keeps its place and gets no tag, though immich-go may update its metadata.
3. Clearing a roll out of Immich does not touch `library/`, the catalogue or the roll's state. The keepers stay in `library/`.
4. A dry run passes the tag too.
5. Rolls uploaded before this decision carry no tag.
