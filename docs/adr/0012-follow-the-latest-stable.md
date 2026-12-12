# Follow the latest stable, test a major Immich first

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The first build pinned what it was written against and the runbook said to stay on Immich 3.4.x, because immich-go v0.32.0 predates Immich v4 and the pairing is untested. John's policy is the opposite: keep Immich, immich-go and every library on the latest stable release.

On the day of this decision the latest stable releases are Immich v3.4.2 and immich-go v0.32.0. Immich v4 exists only as a release candidate.

The upload step trusts immich-go's exit code and log ([ADR-0006](0006-an-upload-succeeds-only-with-a-clean-log.md)). Under [ADR-0010](0010-keep-only-the-keepers.md) a recorded upload starts the 14 days after which rejects are deleted, so an upload that reports success wrongly costs more than it did.

## 2. Decision

1. image-roll follows the latest stable release of Immich, immich-go, exiftool, its Python and npm packages, its base images and its CI actions.
2. Pre-releases are not adopted.
3. A new major version of Immich is adopted only after a test upload passes on a test instance: a roll with a RAW and JPEG pair, a single file, a Live Photo and a video arrives complete and stacked.
4. Pins stay. A pin is moved forward by a reviewed change, never left floating.

## 3. Consequences

1. The "stay on Immich 3.4.x" line in the runbook is replaced by this rule.
2. Something has to notice when a pin falls behind: an update bot for packages, and a scheduled check for the pinned tools.
3. A major Immich release means work before the upgrade: a test instance, a test roll and a look at the result in Immich.
4. immich-go may lag a new Immich major. Until the test upload passes, the production Immich stays on the previous major, and that is the one allowed exception to rule 1.
5. Minor and patch releases are adopted without the test instance. The upload's clean-log check is the guard there.
