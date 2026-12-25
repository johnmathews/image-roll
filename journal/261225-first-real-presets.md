# The first real presets (W8)

2026-12-24 and 2026-12-25. The release with the Presets page went on the guest, and John exported five presets from Lightroom (#94). The figures say what has to change before a preset can pass.

## 1. The install on the guest

1. 6cb8f0c is installed since 2026-12-24, 09:08 CET. No migration (the catalogue stays at schema 8), and only image-roll itself changed. The catalogue was backed up first.
2. Checked after it: health ok, both timers listed, the Presets page and its empty state, and "Next shot" at the same place on 12 demo shots at 390 pixels wide.
3. A preset check with made-up exports took 483 s there ([runbook](../docs/runbook.md) §8). A first run was refused, because the made-up exports named another camera. The message said so.
4. All test files are removed from the guest.

## 2. The exports

1. **An ended Adobe subscription does not stop this.** Quick Develop and Export still work in Lightroom Classic 16.1. Only the helper preset needed Develop, so it is now a [file](../docs/lightroom/image-roll%20neutral.xmp) to put in place.
2. **The rule "DR100 only" was wrong for this photographer:** nearly all of the photos are DR400. The rule is now one mode for all, the one the photographer uses ([presets.md](../docs/presets.md) §2).
3. 15 photos, all with no preset and with each of five presets, and two photos at +1 EV for the exposure test. They are family photos and stay out of this repository.
4. Lightroom returned the chart unchanged: the largest difference is 143 of 65535.

## 3. What was measured

**Exposure compensation is settled.** Lightroom keeps it, darktable's default undoes it ([matching.md](../docs/matching.md) §7).

**The method as built does not work for these presets**, for three reasons:

1. The tool refused both charts that were tried first, because those presets move Highlights, Shadows, Whites and Blacks far. Lightroom applies these by what surrounds a pixel, and a chart has no surroundings.
2. Most of the presets set another camera profile than the exports without a preset have. The matching LUT and the chart's LUT, one after the other, miss that step.
3. With every photo exported with every preset, `choose_held_out` leaves none to fit with.

**What did best:** the chart's LUT first, then one LUT per preset, fitted from the render to that preset's exports. The photos alone leave a colour they never showed as it was, and one of them then had colour in a black and white picture. The chart fills that in.

Each photo was judged by a fit that had not seen it (five groups), with the exposure compensation put back by calculation. CIEDE2000 for the middle one of 14 photos:

| Preset | Median | 95th percentile | Photos that pass 2 and 5 |
| --- | --- | --- | --- |
| black and white 1 | 1.1 | 3.7 | 11 |
| black and white 2 | 1.4 | 6.0 | 5 |
| colour 1 | 2.0 | 5.5 | 4 |
| colour 2 | 2.4 | 6.1 | 1 |
| colour 3 | 2.6 | 6.7 | 0 |

The 15th photo, a portrait, does not line up: it is still 2.7 pixels off after the best movement.

## 4. What John decided

1. The recipe follows Lightroom on exposure compensation.
2. One in five photos of a preset may fail, and none of them badly. A photo that cannot be compared counts as failing. The page shows which ones failed. This replaces "one failing photo fails the preset".
3. By eye, all three colour presets are close enough, and the darker shadows of black and white 2 do not bother them. So the pass mark is stricter than John's eye. New limits are open, and are to be decided before the new recipe's figures are in: limits chosen after the result prove nothing.

## 5. Next

1. The recipe without the undo, and new renders.
2. The fit per preset in the tool, with the chart first and the photos in groups.
3. The portrait that does not line up.
