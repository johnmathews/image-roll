# Decisions after the first build: keepers only, a login, latest stable

**Date:** 2026-12-12.

The first build left thirteen questions for the owner ([261212-first-build.md](261212-first-build.md) section 6). He answered them on 2026-12-12, an evaluation of the build followed, and three more answers settled what it raised. This entry records each decision and the reason given. The decisions are written into the README, `CLAUDE.md` and ADRs 0010 to 0012. Most of them are not built yet.

## 1. Keep only the keepers

1. **The decision.** A roll is reviewed once. The keepers go to Immich, and a second copy of each kept original is kept in `library/YYYY/MM/DD/` by capture date. The rejects are set aside in `_rejected/<roll>/` and deleted 14 days later. ([ADR-0010](../docs/adr/0010-keep-only-the-keepers.md))
2. **Why.** Human attention is scarce. A review should happen once, done properly, so there is no second pass. Everything kept that is not a keeper is clutter to sift through later.
3. **What it replaces.** The first build kept every original in the inbox for good (ADR-0004, proposed). That was the careful reading of two rules that pulled apart, held until the owner decided.
4. **The second copy.** The question was put twice. "A date-structured tree" meant nothing to the owner, and the plain version did: after a kept photo is safely in Immich, should image-roll also keep a second copy of the original in year, month and day folders on the NAS? Yes, for now. Immich does not read that tree.
5. **No Restore in the app.** An approved roll shows the `_rejected/<roll>/` path and the deletion date. A wrong reject is rescued by hand within the 14 days.
6. **Set-aside follows the recorded upload, not Approve.** This came from the evaluation, not from the owner. Promote rebuilds the outbox from the inbox after a crash, so the inbox has to stay whole until the upload is done.
7. **The one rule for deletion.** A file is deleted only when it is a verified duplicate of a `library/` copy, or it is rejected, its roll's upload is recorded and 14 days have passed.

The evaluation found that the build assumed nothing is ever deleted, and that five parts of it would lose photographs if a deleter were added as it stood. Those are fixed before the deleter is written.

## 2. The app has its own login

1. **The decision.** A login built into the app: one user, a signed session cookie, a scrypt password hash, credentials in the environment file. ([ADR-0011](../docs/adr/0011-the-app-has-its-own-login.md))
2. **Why.** The options were the private network alone, the proxy's login, or the app's own. The recommendation was one of the first two. The owner chose the third. It matters more now that Approve leads to deletion.

## 3. Follow the latest stable

1. **The decision.** Immich, immich-go and every library stay on the latest stable release. A new major version of Immich is adopted only after a test upload passes on a test instance. ([ADR-0012](../docs/adr/0012-follow-the-latest-stable.md))
2. **Why the exception.** On the day, the latest stable releases were Immich v3.4.2 and immich-go v0.32.0, and Immich v4 was a release candidate that immich-go predates. A recorded upload now starts the clock on deleting rejects, so an upload that wrongly reports success costs more.
3. The runbook's "stay on Immich 3.4.x" line is replaced.

## 4. Where it runs

1. The card reader plugs into the Proxmox host and is passed through to the one guest that runs everything. A VM comes first, because a container may not receive card-insert events. That is still untested.
2. The photos are on an NFS dataset on the NAS, with the originals on a mirrored pool.
3. The catalogue is on the guest's local disk, because SQLite is not safe on a network filesystem. That puts it outside the dataset's snapshots, so the runbook now has a daily backup step.

## 5. How the project ships

1. By pull request. The repository stays public so CI costs nothing.
2. The aim is speed: CI is to be made parallel, and units built on local branches are grouped into one pull request per batch, to keep the CI queue short.
3. The lead agent merges a pull request when the required checks pass. The owner said so in as many words. No human review is required.
4. `CLAUDE.md` now has a `## Shipping` section that says this. The one environment, the homelab guest, does not exist yet.

## 6. Smaller calls

1. **Approve** keeps its two presses for now. One press may come later.
2. **Edit** is shown as a disabled control that says it is coming. A first edit view is a later piece of work.
3. **A video counts as a shot.**
4. **"Soft" stays** as the reason on a blurry shot. Where the analysis can tell blurry from soft, it says "Blurry".
5. **The palette's batch commands stay**: "Keep picks" and "Reject suggested rejects".
6. **A pointer opens a shot** with a tap on the focused shot. It starts as a mockup.
7. **The iPhone route is deferred**, and nothing may rule a route out. `image-roll ingest <folder>` takes an exported folder until then.

## 7. What is built and what is not

Decided and not yet built on the day of this entry: `library/`, closing a roll, `_rejected/`, the 14-day sweep, the login, the disabled Edit control, "Blurry", tap to open. The docs that describe what the code does ([promote-upload.md](../docs/promote-upload.md), [ingest.md](../docs/ingest.md)) are unchanged and still correct for today's code. Each change that builds one of these updates its own doc.

Nothing has yet run on real hardware. Do not format a card on image-roll's word until the runbook's section 8 checks pass.
