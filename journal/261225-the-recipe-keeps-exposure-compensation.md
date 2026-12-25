# The recipe keeps exposure compensation, and the wide lens lines up (W11, W12)

2026-12-25. Two causes of the misses in [the first real presets](261225-first-real-presets.md) are gone (#94).

## 1. Exposure compensation

1. **The plan was wrong.** It said to give darktable's exposure step fixed settings with the undo turned off. darktable's source shows that this step also adds the base exposure a DNG carries, and has other values for a monochrome sensor. Fixed settings made a made-up DNG 1.03 stops too dark, with no word about it.
2. **Now the tag goes, and the step stays.** exiftool sets the compensation to 0 in the scratch copy ([ADR-0036](../docs/adr/0036-the-recipe-keeps-the-cameras-exposure-compensation.md)). Sixteen public files of nine RAW formats came out with the same pixels as with darktable's own switch.
3. **The result:** Lightroom is 0.10 to 0.41 stops brighter at +0.33 EV, where it was 0.55 to 0.76. At 0 EV nothing changed, 0.23 to 0.39 ([matching.md](../docs/matching.md) §7).
4. **exiftool now writes, in the scratch copy only.** The open flaw in Debian's version (CVE-2026-151084) is in copying tags from one file to another, and this step only sets a fixed value.

## 2. The photo that did not line up

1. It was taken as a portrait, and that was not the cause. It is the only one of the 15 taken with the wide conversion lens.
2. Lightroom corrects that lens about a point beside the middle of the picture, and names the point in its export. darktable corrects about the middle.
3. The movement that lays two pictures on one another can now bend about another centre ([matching.md](../docs/matching.md) §3). The limit of 0.6 stayed, and all 260 wrong pairs tried are still refused.
4. That term alone would also have accepted most photos taken after turning the camera slightly. So it is tried only when the photo as a whole has barely moved.

## 3. On the way

Several agents worked in one checkout. Two render tests then hung, because another agent's half-written module kept the command from starting while they waited for it. In a clean checkout they passed in 8 seconds. A unit is now tested in a checkout of its own before it is committed.

## 4. Open

1. No preset has been measured on the new renders. The limits come first.
2. Neither change has run on the server yet.
