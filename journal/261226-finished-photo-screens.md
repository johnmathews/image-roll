# The screens for finished photos

The app now says what becomes of the edits (#14, W30): by Approve roll, while the finished photos are made, and when one fails. John picked option A of the mockup for all three. The design is in calls 148 to 154 of `docs/brand-design.md`, and how it is built in `docs/frontend.md` §12.1.

1. **The line before the first press names a photo that goes without its edits.** The mockup drew that in the second step alone. "4 of them are edited. Each gets a finished photo" would have been false for one of the four.
2. **A disk that can't be read is no "goes without its edits".** The server refuses the approval then. The line says so.
3. **`edited` means that an edit is stored,** and the server freezes only those that change the photo. One case differed: a crop dragged out to the whole photo, on a shot with one file. The app no longer stores that. One saved before today still counts until it is saved again.
4. **A question to the server wakes the disks,** for the catalogue lies on the dataset. The page asks nothing while `waits_until` is set. The API gives that time only while a photo waits, so with failed photos alone the page can't know the quiet hours. It asks nothing by itself then, and once when the reader comes back to the tab.
5. **The band for card copies still asks every 15 seconds,** at night too. That was there before and is not changed here.
6. **Damaged presets had no words in the Edit view.** With every LUT damaged it said that the presets were made for another camera. It can tell the two apart only once the RAW file is ready.
7. **The demo makes no finished photo.** Its RAW files are stand-ins. `image-roll demo-finished` approves, uploads and closes for real, and writes the states of the photos itself.
