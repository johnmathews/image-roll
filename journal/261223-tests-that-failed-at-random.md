# The tests that failed at random

> Purpose: why ten tests failed, or were blamed, on unchanged code ([#38](https://github.com/johnmathews/image-roll/issues/38), [#39](https://github.com/johnmathews/image-roll/issues/39), [#46](https://github.com/johnmathews/image-roll/issues/46), [#71](https://github.com/johnmathews/image-roll/issues/71)), how each was made to fail on demand, and what changed.

## 1. The rule

Each failure was seen before it was fixed, with a delay put in or with processor load. No test was skipped, retried or given a longer wait.

## 2. The browser tests

| Test | Cause | Fix |
| --- | --- | --- |
| `shortcut-sheet` "? Shortcuts is in the shortcut bar" | It said G then P goes nowhere. It opens Profile, and the test passed only when it read the count before the page changed | It asserts Profile, then goes back and reads that nothing is kept. The page's clock is stopped, so G cannot run out between two keys |
| `shortcut-sheet` "? opens the sheet" | Another test, in `sheet.spec.ts`, kept two shots on the server the worker's tests share and ended before its undo was sent | That test has a server of its own, and the `demo` fixture fails any test that sends a change |
| `shortcut-sheet` "⇧A with a change that wasn't saved" | It waited for any alert. The toast "Kept ..." is one, and shows before the refusal | It waits for the error banner |
| `keep-or-nothing` "X clears a keep" | It waited for the server to say undecided, which is also true before the keep arrives | It waits for both requests first |
| `overlay` "a key pressed while the next shot's overlay loads" | Chromium applies a page's first route a few ms after `page.route` returns. Six of 140 requests, sent 5 to 8 ms after it, went past | The fixtures add a route before any page loads: 0 of 140 |
| `opening` "Next shot reaches every shot" | The overlay's row comes late and pushes Next shot down 72px, so the tap lands on Depth | The test waits for the row. **The app still does this to a thumb (§5)** |

`decisions.spec.ts` "a refused keep is not lost" failed once during this work for the overlay test's reason. The fixture covers it too.

## 3. The Python tests

1. **The card script** had two causes. The wait looked for "image-roll analyse" in the log, and the `systemd-run` stub writes those words before it starts the analysis, so the signal could come too early. And on macOS a `sleep` forked while its group is signalled misses the signal and holds the output open for its 30 s. The long step is now one process, started by `exec`, that writes a file once it runs. The harness waits for that file.
2. **The open sqlite connection** was never in `tests/ingest/test_progress.py`, as #39 says. `tests/catalogue/test_migration_0004.py` opened it. Python reports a leak in whichever test runs when garbage is collected. Collecting after every test found the one that opened it.

## 4. The time limits

1. **The markdown parser** had 50 ms per answer. The test now compares the processor time of an answer with that of one a 16th as long: about 16 times for a linear parser, over 100 for the two quadratic ones tried. Under load the real parser passed 40 of 40 and each quadratic one failed 20 of 20. Two earlier versions did not hold: time on the clock failed the real parser 4 times in 20, and an 8-fold step passed a quadratic one 5 times in 20.
2. **The test card** had 1 s on the clock. The limit is now 1 s of processor time, the least of three. It takes about 0.03 s, and a card with camera-sized pictures takes 19 s.

## 5. Left open

1. **Next shot moves under the thumb.** On a phone, a tap on Next shot just as the overlay arrives turns on Depth and stays on the same shot. The row's place is a design decision (docs/frontend.md §5 item 17), so a fix needs a mockup.
2. **Making a leak fail the suite** costs no time, but three places that never close an HTTP error response trip it: `src/image_roll/analysis/models.py`, `src/image_roll/ingest/notify.py` and `tests/demo/test_upload.py`. Until they are closed it would fail at random.
3. Other tests press G and then a place with G's real 1.5 seconds running. None has been seen to fail.
