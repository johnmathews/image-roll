# Every upload is tagged with its roll

**Status:** accepted (2026-12-14).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Until now every upload went to a test Immich. On 2026-12-14 John chose to send the first full-size roll to his real Immich, "as long as we can reset and clear up after", and picked a tag per roll for that. immich-go 0.32.0 takes `--tag`. On the test Immich 3.4.2, with this roll's files:

1. A RAF+JPG pair and a video: all three new assets got the tag, and the pair stacked. Immich listed a parent tag with the roll's tag as its child.
2. The same files again with the same tag: "server has duplicate" for each, and the tags stayed.
3. A file the server held, sent with another tag: no new tag.
4. The three assets in Immich's trash, then the upload again: "server has duplicate", exit 0, and the assets stayed in the trash. After the trash was emptied, the upload added them again.

## 2. Decision

1. Every immich-go upload carries `--tag=image-roll/<roll>`, where `<roll>` is the roll's name. There is no setting to turn it off.
2. The `/` makes the tag hierarchical: a parent tag `image-roll` with one child per roll.
3. A roll is cleared out of Immich by deleting the assets that carry its tag ([runbook.md](../runbook.md) §7.8).

## 3. Consequences

1. A roll's assets can be found in Immich by its tag, for as long as nobody removes the tag there.
2. Clearing by tag removes only what the upload added. An asset Immich held before the upload keeps its place and gets no tag, though immich-go may update its metadata.
3. Clearing a roll out of Immich does not touch `library/`, the catalogue or the roll's state. The keepers stay in `library/`.
4. A dry run passes the tag too.
5. A roll sent again while its assets are in Immich's trash counts as uploaded, and the assets stay in the trash. Empty the trash first.
5. Rolls uploaded before this decision carry no tag.
