# The small faults that the review of the marks found

Step S18 of issue 116: small faults that the review of [the rows and marks](261229-rows-and-marks.md) had left. [frontend.md](../docs/frontend.md) §5.2, §6 and §6.4 say how it works now.

1. **Keeps were lost when the page closed, and more than one at a time.** The page sends its decisions one after another. On a slow server, three presses of P and a closed tab saved one keep. A page that hides now sends all of them at once.
2. **Order still counts for some.** An undo takes back the newest action on the server, so a keep that overtook it would be the one taken back. No decision overtakes an undo, a redo, an approval or another change of its own shot.
3. **Two photos can change places in another window.** Comparing the number of kept photos would miss that. The answer to the marks names which of its shots are kept, and the page reads the roll again when that is news.
4. **The first browser test of the lost keeps proved nothing.** It passed without the fix. Playwright ends a request that it routes as the page goes, and the page then sends the next one. With three keeps, and the catalogue held by another program, the test fails without the fix.
5. **An argument that did nothing had no test.** The shot view told its tag that the photo had failed to load, in a branch that is not drawn then. It is gone.
