# The small faults that the review of the marks found

Step S18 of issue 116: small faults that the review of [the rows and marks](261229-rows-and-marks.md) had left. [frontend.md](../docs/frontend.md) §5.2, §6 and §6.4 say how it works now.

1. **Keeps were lost when the page closed, and more than one at a time.** The page sends its decisions one after another. On a slow server, three presses of P and a closed tab saved one keep. A page that closes now sends all of them at once.
2. **The first fix did that at every tab switch too, and the review stopped it.** Requests sent together reach the server in any order, and undo takes back the server's newest action. After a switch to another tab ⌘Z could so take back another keep than the last one. It happened twice in seven tries on the demo. `pagehide` in place of `visibilitychange` leaves the queue alone while the page lives.
3. **Order still counts for some at a close.** An undo takes back the newest action on the server, so a keep that overtook it would be the one taken back. No decision overtakes an undo, a redo, an approval or another change of its own shot.
4. **Two photos can change places in another window.** Comparing the number of kept photos would miss that. The answer to the marks names which of its shots are kept, and the page reads the roll again when that is news.
5. **The first browser test of the lost keeps proved nothing.** It passed without the fix. Playwright ends a request that it routes as the page goes, and the page then sends the next one. With three keeps, and the catalogue held by another program, the test fails without the fix.
6. **An argument that did nothing had no test.** The shot view told its tag that the photo had failed to load, in a branch that is not drawn then. It is gone.
7. **A low window.** At 200% zoom the header and the key bar left 53px for the photos. John picked B of the mockup `261229-low-window`: the header scrolls away with the photos and the key bar goes, under 560px of height.
8. **L on the last photo.** It stayed Not viewed after a walk through the whole roll. John said yes to a cross there. A key that is held down still gives none.
9. **The sheet lost its place when the browser zoomed.** Each zoom step gives the photos other rows, and under 560px another box scrolls. The second review found the focused photo 2,900px down, where P still kept it. The sheet now brings it back into view, unless the reader had scrolled away from it.
