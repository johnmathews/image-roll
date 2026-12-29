# Each group on its own row, and a red cross on a rejected photo

The contact sheet got a photo size, a row for each group, a Kept only view and a red cross on each photo that was viewed and not kept. The mockups are `261229-rows-and-picks` and `261229-suggested-border`. The decisions are [ADR-0055](../docs/adr/0055-an-undone-action-can-come-back.md), [ADR-0056](../docs/adr/0056-a-shot-is-viewed-or-not.md) and calls 176 to 198 in [brand-design.md](../docs/brand-design.md) §10. [frontend.md](../docs/frontend.md) §5 says how it works now.

1. **A wrong cross is the worst fault here, because the owner may trust it.** A shot gets one only when the reviewer moves on from it, takes it out with X or keeps it and clears the keep. Focus alone, a reload and Approve roll give none, and a jump marks no shot it passes over. `screens.spec.ts` has a test for each case on the sheet, in the shot view and in the large view. The browser tests compare every cross with the API.
2. **Marks wait about a second and travel together, but never past a decision.** A decision, an undo or a redo first sends the marks that wait. Without that the server records a wrong earlier value, and the undo then leaves a cross that nobody gave.
3. **A batch that fails can lose a cross and never adds one.** One unknown shot in a batch makes the server refuse the whole batch.
4. **Two faults showed only in the screenshots.** Kept only hid nothing, and the phone showed the desktop's controls. Both rules were in the component layer of `main.css`, where a Tailwind utility on the same element wins. All unit tests passed, because jsdom applies no layout.
5. **The key bar needed 16px more than its keys.** The empty live region for the G keys kept the gap before it. Measuring the bar against its card found it.
6. **Keys are words off a Mac.** The key signs come from the system's font there, too pale to read. The arrows have the same source and stay (call 196).
7. **A photo alone in its group is not "Suggested".** There is nothing to choose from. The lines about a suggestion that moves leave such groups out too.
8. **The review found two faults that the tests had missed.** "Keep suggested photos" read the saved suggestions while the sheet drew those of the sliders, so it kept other photos than the blue ones. And a decision waits for the marks before it, so a page that closed within that moment lost a keep that already showed. The page hiding now lets it go, with `keepalive`.
9. **A held key marks only the shot it starts from.** A held L passes some 26 photos a second. The owner decided that those stay Not viewed.
10. **GitHub's Linux caught two tests written for a Mac.** One expected ⇧A where the palette now says "Shift A". One gave the key bar 2px of room, and Linux rounds the width of each letter.
11. **A roll of 920 photos in 288 groups stays quick.** The table gives the median of a made-up roll at 1920x1080 on the development Mac.

| Action | Before | After |
| --- | --- | --- |
| Open the sheet | 252 ms | 277 ms |
| L | 14 ms | 10 ms |
| P | 19 ms | 17 ms |
| A slider's preview | 53 ms | 56 ms |
| Photo size | none | 68 ms |
| One group per row | none | 95 ms |
| Kept only | none | 91 ms |
