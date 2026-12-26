# A finished photo is frozen at approval, made offline and sent after the originals

**Status:** proposed (2026-12-26). Nothing is built yet. Carries out [ADR-0023](0023-an-edit-stacks-on-its-original.md) and answers its §3.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Approving a roll gives each edited keeper one more photo in Immich. Making it takes most of the server's memory. Sending it takes the network. Presets change, rolls retire, and either half can be killed.

## 2. Decision

1. **The transaction that approves the roll freezes each photo:** the edit, the preset's look and rule, the LUT's bytes, the recipe, the stars and the checksums of the shot's originals. It is in the catalogue, tied to no roll, shot or file row.
2. **That row is also the queue.** Its states are in [promote-upload.md](../promote-upload.md) §17.
3. **The render queue's unit makes the photo** from `library/`, after the photos a person waits for, and never from midnight to 09:00. The upload's service wakes it.
4. **The upload's service sends it,** once the roll is closed. The file's SHA-1 is recorded before that, so a rerun recognises its own photo in Immich.
5. **One call makes the stack:** the finished photo first, then the originals Immich holds, then the cover of any other stack that one of them is in. Immich merges a stack only when its cover is named.
6. **The file's tags come from a fixed list.** Maker notes stay out: Immich would link a Live Photo's video by them.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| freeze the preset's name | a preset refitted a minute later changes the photo |
| the LUTs as files | the catalogue's backup lacks them |
| the upload's service makes it | it has the network and no memory limit |
| immich-go sends it | it cannot add to a stack that Immich has |

## 4. Consequences

1. Each LUT that an approval used adds about 0.5 MB to the catalogue, once.
2. A photo that waits while a release changes the recipe fails.
3. A stack that the owner made around an original is merged, under the finished photo.
4. The same photo, edited again in a later roll, gets a second one on top of the first.
5. The migration is one-way.
