# Small leftovers

Known small faults, from the reviews of the last days (#14, #94). None changes how a screen looks.

1. **A newer LUT without its record.** Beside an older whole LUT of the same preset, nothing said so, and the older look was taken. The older one now counts as damaged, in the Edit view and at the approval. The first version called every older preset damaged, because a LUT without a record names no preset. But a check that has ended leaves one LUT for each preset. So the rule holds only for a LUT that is newer than the end of the last check.
2. **Two photos that Immich always chokes on get no pauses still.** From here they look the same as an Immich with a full disk: every photo that is due gets an HTTP 5xx. With pauses, the photos of a healthy Immich would wait for hours after it is well again. That guarantee is worth more than the uploads it costs, one photo for each run of the timer. A roll that goes in through immich-go could be the sign that Immich is well. That is not built.
3. **Unclosed answers.** Both clients of Immich had the same fault as the two places that were known. With `ResourceWarning` as an error, the whole suite also showed two numpy readers and one test fixture that left files open.
4. **One finished preset check for all pytest workers.** The lock alone saved processor time and no waiting: all workers came for the check at the same moment. One of its tests now goes first in the run, so the others do something else meanwhile. Measured once each on a Mac with 6 workers, the whole suite took 434 s before and 344 s after. Only 33 s of processor time went, so part of the rest is how the tests happened to be handed out. Not measured on GitHub.
5. **`wait_until_held`** had a limit of a minute already. It now fails at once when the command has ended, and shows what the command said.
6. **A slider put back during a slow save** is there after a reload. The draft in the tab also holds the look that was on its way. If the reload reads the old value because the save lands later still, the next read shows the saved value, as before.
7. **"Clipping hidden"** is heard at every press of C. The button empties the live region, as in the Edit view.
8. **Fixed before this work:** the three rare slider faults of W15 (pull request 105) and the flick on a zoomed photo (pull request 107). Each has a test.
