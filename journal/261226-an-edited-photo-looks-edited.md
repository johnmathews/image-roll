# An edited photo looks edited

The server now gives the contact sheet, the shot view and the large view a photo with its saved edit (#14, [edit.md](../docs/edit.md) §2, [api.md](../docs/api.md) §4.5.1).

1. **The address carries a key** of everything the picture depends on, so a page loads a new one by itself after a new look of a preset. The edit's version alone would not have shown that.
2. **Made after the save, one at a time.** A turned photo takes 1.0 to 1.3 s on a Mac, about four times that on the guest. Requests wait without a worker thread: a test with 60 of them fails when they hold one, because the server has 40.
3. **In the web app itself.** It grows by 190 to 255 MB while it makes a picture, which fits beside a render.
4. **The plain photo comes with a reason.** A page sees it in `problem` before it loads the picture. Damage that only shows while a picture is made is in a header first, which an `<img>` can't read.
5. **The frame was missing.** A crop is stored in shares of the RAW's frame, and a person can crop the JPG before the RAW is ready. `edit.frame` now says what to measure in. Nobody has looked yet at the catalogue's size of a RAW whose JPG the camera cut to 16:9.
6. **The slow case** is a new look for a preset that 100 turned photos have.
7. **What the review found:**
   - a request was held for 20 seconds, so with 100 tiles the browser's six connections were all taken and a decision waited 27 seconds. It is 2.5 now, and what was asked for last is made first;
   - holding each tile for 2.5 seconds was still wrong at the guest's pace: the first showed after 30 seconds, made after 4. A thumbnail that will not be there in time is refused at once now, and the first shows after 6;
   - one passing read error marked a photo as damaged until the server restarted. numpy hid it too: it takes an error of the disk for the end of the file;
   - with the folder of the edited pictures linked to that of the plain ones, a save deleted plain previews. No link is followed any more;
   - a thread that couldn't start stopped the queue for good.
