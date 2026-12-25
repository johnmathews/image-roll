# Each photo's own change before the LUT (W14)

2026-12-25. The strong black and white preset failed on 4 of 15 photos (#94), and John saw the difference on three of them. An experiment showed that most of it was the whole photo's exposure and contrast, and that the photo's own tones tell how much.

## 1. What changed

1. **A photo's exposure and contrast change before the LUT** ([ADR-0038](../docs/adr/0038-each-photo-gets-its-own-change-before-the-lut.md)). A rule reads two figures of the render. It is learned with the LUT, inside each fold.
2. **The record beside the `.cube` holds the rule.** An older record is refused, and older results are judged again.
3. **A folder with too few scenes gets no rule.** The demo's six photos are such a case, so their verdicts stayed as they were.

## 2. What it gave

The strong preset went from 4 failing photos to 2, and passes. No verdict got worse. The table is in [matching.md](../docs/matching.md) §4.3.

## 3. Calls made on the way

1. The bounds (0.6 stops, contrast 0.7 to 1.4) and the six scenes were set before the first figure of the finished code.
2. Learning uses small tables. That costs 0.19 at most in a figure and a quarter of the time. The whole check takes 1.18 times as long as before.
3. `no-preset` was not in the experiment. It gets the same method: its changes come out at almost nothing, and its figures did not get worse.
4. The review found that the search for a photo's best contrast ended at 1.37, so "the widest was 1.37" said nothing. On a wide grid the widest is 1.38, within the bounds. The search now goes to 1.67. Three of 90 pairs moved, by 0.3 at most, and no verdict changed.
5. A folder that gets no rule says so, with the counts. Before, only the figures would have shown it.

## 4. Open

1. The strong preset passes with little to spare, and one photo that passed now fails.
2. The rule rests on 9 scenes of one camera.
3. Applying it to full pictures belongs to the Edit view (Phase 4).
