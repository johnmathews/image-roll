# The screens for finished photos

The app now says what becomes of the edits (#14, W30): by Approve roll, while the finished photos are made, and when one fails. John picked option A of the mockup for all three. The design is in calls 148 to 154 of `docs/brand-design.md`, and how it is built in `docs/frontend.md` §12.1.

1. **The line before the first press names a photo that goes without its edits.** The mockup drew that in the second step alone. "4 of them are edited. Each gets a finished photo" would have been false for one of the four.
2. **A disk that can't be read is no "goes without its edits".** The server refuses the approval then. The line says so.
3. **`edited` means that an edit is stored,** and the server freezes only those that change the photo. One case differed: a crop dragged out to the whole photo, on a shot with one file. The app no longer stores that. One saved before today still counts until it is saved again.
4. **A question to the server wakes the disks,** for the catalogue lies on the dataset. The page asks nothing while `waits_until` is set. The API now also sets it when only a failed photo waits for its next try (see the review below).
5. **The band for card copies still asks every 15 seconds,** at night too. That was there before and is not changed here.
6. **Damaged presets had no words in the Edit view.** With every LUT damaged it said that the presets were made for another camera. It can tell the two apart only once the RAW file is ready.
7. **The demo makes no finished photo.** Its RAW files are stand-ins. `image-roll demo-finished` approves, uploads and closes for real, and writes the states of the photos itself.

## The review of the same day

An independent review found eight faults, and all are fixed.

1. **Undo after a save that changed nothing took back an earlier keep.** A crop dragged back to the whole photo counted as a change, the server recorded no action, and the toast offered Undo all the same. Such a crop is no change now, and Undo is offered only for an action of the save's own.
2. **"The originals are in Immich and in the library"** stood beside a roll that was only approved. The sentence now follows the roll's state.
3. **Failed photos alone were never asked about again,** though the server tries them by itself. The page now asks a minute after the next try, and slowly from then on.
4. **Most rules of the polling had no test.** A reviewer broke 19 things and 18 went unseen. Each has a test now that was seen red.
5. **"With its next run" was said at 01:00,** when nothing runs before 09:00. `waits_until` now covers a photo that is tried again by itself, and the sentence names that time.
6. **A disk that came back refused the next press of Approve roll.** The line had promised those photos their edits all along, so nothing new was to be read. Another fault in place of `disk` still refuses.
7. **A browser clock ahead of the server's asked 180 times an hour** in the quiet hours. Now it asks four times.
8. **"In Immich" compared file paths with shot keys,** which differ when two shots share a name. The roll does not say whose file was left out, so the words stand only when none was.
