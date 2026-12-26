# The server upgrades itself to what CI has tested, and only below root

**Status:** accepted (2026-12-26).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The server was upgraded by hand after every merge. It fell behind `main`, and it built the app itself, with other library versions than the tests ran with. What's Up Docker replaces the owner's other apps, which are containers. image-roll runs on the host, for the card reader and darktable.

## 2. Decision

1. **CI publishes install files** once every job of `ci.yml` has passed on `main`: the built package, the locked versions with their checksums, and `deploy/`.
2. **A timer on the server** looks for them every 15 minutes outside the quiet hours. The script installs a version beside the one in use, switches a link, and asks the app for an answer.
3. **A failure goes back** to the version before, and to the catalogue's backup when the catalogue changed. That version is not tried again by itself. Only the run that made the backup puts it back. A later run that finds an upgrade cut off finishes it or asks for a person, because people may have worked in the new version since.
4. **Nothing that root runs changes without a person.** A version whose `deploy/` differs waits, with a message.
5. **It waits** for a card, an upload, a sweep, an analysis, a render that a person started, and ten minutes after a change in the app. It also waits for any other process of the service user, and for a change that the app is still making. It stops the render queue, which starts its photo again.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| What's Up Docker with a dummy container | it fires once for a version, so waiting for a card needs a second mechanism |
| image-roll in containers | the card reader, udev and darktable need the host |
| `git pull` and a build on the server | builds with code and versions that CI did not test, as root |
| installing changed units too | a merged mistake would then run as root |

## 4. Consequences

1. A merge that passes the tests reaches the photos' server with nobody watching. The tests of the rules on originals ([CLAUDE.md](../../CLAUDE.md) §1) are what stands before it.
2. A release that needs a hand must change a file in `deploy/`. `deploy/by-hand.md` is there for one that has no other.
3. Each version takes some 320 MB on the server. Two are kept.
