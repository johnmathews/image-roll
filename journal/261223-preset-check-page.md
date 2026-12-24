# The Presets page (W9)

2026-12-23 and 2026-12-24. The app can show how well image-roll copies each Lightroom preset (#94). John picked option C of the mockup [261223-preset-comparison](../brand/design-system/mockups/261223-preset-comparison/README.md), "Same place": one photo, large, that F switches to Lightroom's version in place. The recommendation had been A, a list of presets.

`image-roll presets check` does all of the work on the server ([docs/presets.md](../docs/presets.md) §7), and the page reads what it wrote ([docs/frontend.md](../docs/frontend.md) §16). No Lightroom export exists yet, so all of this has run on made-up photos only.

## 1. Decisions

1. **Results are files, named by a hash of what they were made from** ([ADR-0035](../docs/adr/0035-the-preset-check-keeps-files-not-rows.md)). That gives three things at once: a stopped run goes on, an open page never sees half a result, and a changed export is judged again.
2. **The folders on the server have the names of the export steps:** `lightroom`, `lightroom-exports`, and `exposure-test`, which is ignored. The person copies them as they are.
3. **JPEG at quality 98 with full colour.** Quality 95 lost up to 0.73 for the median, which is a lot beside a pass mark of 2. Quality 100 gained little at three to four times the size.
4. **The page judges nothing.** The scores and the map come from the 16-bit comparison of `image-roll lut report`, which now hands its pictures on as well.
5. **It polls only while a check runs.** An idle page that asked every few seconds would keep the NAS disks awake.
6. **"No preset" lists the photos held out of the fit only.** The others taught the LUT, so they say nothing about it.

## 2. What went wrong on the way

1. The row of the page that is open had its marker and not its fill, on Profile and Settings too: one class on every row won over the fill.
2. The made-up failing photo was off everywhere, so its map had no area that was right. It now changes warm colours only.
3. macOS writes a `._` file beside each file on some disks. `image-roll render --from` took `._DSCF0074.RAF` for a photo. It passes over hidden files now.
4. Esc did nothing on the new page, while it goes back from Profile and Settings. An end-to-end test that uses no mouse found it.

## 3. How the tests were tested

A script broke 21 guards of the check and its API, and 9 rules of the page, one at a time. Six of the first and three of the second went unnoticed and got sharper tests. One change of the page made no difference to what it does, so no test can see it.

This entry said that the most important guard was found this way: a changed export losing its old verdict when a run stops early. That was half of it. The test changed an export of the preset itself. The review changed photos the matching LUT is fitted to, stopped the run, and both presets still read "Passes" (§5 item 1). Breaking guards tests only the guards somebody thought of.

## 4. Open

1. The first run with real exports: how close the presets come, how long it takes on the guest, and whether 2200 MB is enough for the fit ([docs/runbook.md](../docs/runbook.md) §8).
2. Whether the recipe keeps undoing exposure compensation ([docs/matching.md](../docs/matching.md) §7).

## 5. After the review

An independent review on 2026-12-24 found two things of medium weight and six small ones. The lead added one.

1. **A verdict now hangs on every photo it comes from.** A stored verdict counts only while the RAW copies, the exports with no preset and the set of photos exported with a preset are the same too. All of that is known before the first render, so an old verdict goes at the start of a run and not after the fit.
2. **A preset without photos** left the page blank, with no way to another preset, and the command exited 0. The preset now carries its reason, and the page keeps its picker.
3. **Two presets could share a result** when their files had one name, size and time. The preset is part of the key now.
4. **A stopped run said for a minute that it still ran.** The signal ends the process before its clean-up, so the stop itself now removes `running.json`, after it wrote the reason.
5. **Nothing moves "Next photo" on a phone.** The legend and the slider went under it. Measuring found two more movers: the line "New results." went away with the next photo, and a long preset name wrapped by the length of the verdict beside it.
6. **The end-to-end tests copy 17 MB for each demo, not 64.** The made-up exports and renders stay with the demo command only.
7. **The demo still tests each photo against the others.** That step was thought to be slow. It takes 1.7 of the 17 seconds, so an option to leave it out is not worth its place in two functions.
