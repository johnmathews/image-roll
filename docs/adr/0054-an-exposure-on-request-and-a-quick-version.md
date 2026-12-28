# An exposure on request, and a quick version until the RAW is ready

**Status:** accepted (2026-12-28). Adds to [ADR-0040](0040-no-local-step-and-no-automatic-black-and-white-points.md) (no automatic points or curves) and [ADR-0043](0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md) (tones read the RAW).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The owner wants a good exposure for an obviously dark photo with one key, at once. An exposure is a tone, so it reads the RAW, which takes the server about a minute to prepare. Only kept photos were prepared ahead of time.

## 2. Decision

1. **A person asks, and gets a number.** The server works out an exposure from the photo's light and saves it as the edit's own. It sets nothing else, lightens or darkens, and leaves a fine photo alone. An undo takes it back.
2. **Up to 8% of the photo may turn plain white.**
3. **The figure comes from the JPG's or HEIC's preview,** so it needs no RAW. On six photos the RAW's own picture asked for at most 0.2 stops more or less.
4. **A quick version stands in** while the RAW is not ready: the same tones on that preview. The app marks it, and the exact picture takes its place. With a preset there is none, because a LUT is fitted to renders.
5. **Edited photos are prepared before kept ones,** by the same work and rules.

ADR-0040 stands. It rules out what image-roll sets by itself. Here a person asks, and can change the number.

## 3. Alternatives

A trial on 892 photos of one roll, 61 of them dark. The owner chose from pictures.

| Alternative | Result |
| --- | --- |
| **at most 8% turns white** | **lightens the photos the owner meant** |
| at most 1.5% turns white | helps 10 of the 61 |
| at most 1.5%, with lifted shadows | looks flat |

Without a quick version, the key would show nothing for a minute.

## 4. Consequences

1. Lamps and skies can lose detail.
2. The quick version has the camera's look and the exact one the RAW's, so the colours shift a little at the swap.
3. A photo whose RAW can't be prepared keeps its quick version. Opening it in Edit gives the reason.
4. The limits come from one roll. Others may need others.
