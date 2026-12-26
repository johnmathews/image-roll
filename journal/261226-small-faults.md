# Small faults, before the test on a real roll

One batch for the small faults of [#116](https://github.com/johnmathews/image-roll/issues/116) and five older Low ones: #28, #30, #33, #36 and #37. No migration and no new package.

1. **The ready count asks less and says less.** One long run of keeps used to ask the server after each keep. By day it now asks a few seconds after the last keep and at least about every 10 seconds. At night an open page asks once, and again only after a keep, because each question can wake disks that sleep until 09:00. "More from 09:00" is left out when nothing more will come. The night case needed a change on both sides: the server now always says when the quiet hours end.
2. **On a phone the photos moved 20 px each time the count came or went.** The count now has the last line of the counts, kept free while the roll is in review. Space between "kept" and "undecided" would have cut the counts in two. A long reason still takes a second line, and the photos then move 15 px.
3. **"Edited" had two meanings.** An edit that is stored but changes nothing was marked as edited in one place and not in another. One function now decides, and the approval uses the same one.
4. **The card band promised a removal that nothing does.** Only the card script unmounts a card. For a card mounted by hand the band now says the time left. The server says which card it is, because the browser would have had to guess from a path.
5. **The stray `umount` line (#37) came from the unit and not the script.** systemd runs `ExecStopPost` after a good run too. The backstop stays, and is skipped only when the mount folder is gone: a folder that is mounted on can't be removed.
6. **#36 took two rounds.** The review found that the files Immich did not take were still not named while the archive or the close kept failing, which is the case the issue is about. The error now names them, with where each file is. A later run says that they "were not in Immich when the upload was recorded", because the record can't know what a person uploaded since.
7. **`IMG_O0901.aae`,** with the letter O, joins `IMG_0901`. One export is all the evidence there is for that name.
8. **Docs that said "has not run on the guest"** were wrong after the trial of the same morning. They are corrected.
9. **Not tried:** the changed card unit on the guest, the band with a real card mounted by hand, and the time of a first count on a roll with hundreds of kept photos.
