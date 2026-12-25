# Three sliders define how a preset looks (W15)

2026-12-25. A preset now has three sliders of its own, Shadows, Midtone contrast and Highlights, in a view of their own (#94). The picture that was picked is [261225-preset-sliders](../brand/design-system/mockups/261225-preset-sliders/README.md), option B.

## 1. What was decided

1. **The sliders are a choice of look on top of the match.** The check never reads them, so scores, Passes and Fails stay ([ADR-0039](../docs/adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md)). The page says so in both places where it could mislead.
2. **They are kept in the catalogue**, by the preset's folder name, in a new table (migration 0009). A new check doesn't touch them. An upgrade needs `image-roll init` ([runbook.md](../docs/runbook.md) §3.1).
3. **The browser draws the curve** as an SVG filter on the finished picture. No picture is rendered again while a slider moves, and the renders of kept photos don't use the sliders yet.

## 2. What came up in the build

1. **Fifteen pairs in full size are about 45 MB.** The server now also serves both versions at 960px, about 4.6 MB for the same thirty pictures. It makes them on request in about 30 ms each and stores nothing. The review found that they were decoded whole: the decoder was asked for a square, which a picture of 2000 by 1333 never halves to. Asked for the right shape, and two at a time, 30 take 22 MB of memory in place of 409 to 478.
2. **The filter also works in WebKit.** A small test page there drew the filter, and drew the new values as soon as they changed. The app itself was tested in Chromium only.
3. **The curve can't fall anywhere in the sliders' range.** The least rise of one of its 64 steps is 0.0046, at the worst corner. The guard against falling stays for a later change of the formula.
4. **A poll that left before a save could put the old sliders back.** Its answer is now dropped.
5. **Screenshots with empty photos were the script's fault.** It waited for a quiet network, which was already quiet. It now waits for the pictures.
6. **What the review found in the sliders' draft.** A slider moved after "Save sliders" and before the answer was lost on leaving, and a second tab could save old values over newer ones. A draft now knows the values it started from, each preset has its own save, and a reload keeps what was not saved.
7. **The open photo is followed by its name.** The address holds a number, and a newer check can have another photo there.

## 3. Open

1. The view has not run on the server, nor on a real phone.
2. The rendered photos of a roll don't use the sliders. That needs the same curve in Python.
