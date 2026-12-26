# The browser draws an edit

The Edit view (#14) shows each change at once, so the browser has to make the same picture as the server does for the finished photo. This is what lies under the view ([api.md](../docs/api.md) §4.21, [frontend.md](../docs/frontend.md)).

1. **The server sends numbers, not pictures.** A page gets the reduced RAW in 16 bits, what was measured on it, each preset's LUT as half floats, and where the RAW lies beside the camera's JPG.
2. **The graphics card does the rest.** The reviewer wrote the order of the steps a second time and compared it with the server on some 9,700 random edits: the median difference is 0.8 of 65,535.
3. **What the reviews found:**
   - one read error of the NAS while a preview was read left a photo without a place until its roll closed. A place that could not be told is measured again when the preview has changed, and a disk that fails for a moment is no damage;
   - an edit with a preset whose LUT is missing gave the plain photo without a word. It is refused now, because the finished photo comes from the same function;
   - without WebGL2 the small pictures said "empty" and not "failed".
4. **A test that failed 1 run in 14 was no fault of the app.** The stand-in for darktable waited on a named pipe, and under load macOS leaves such a wait asleep: 24 of 2,100 tries. It waits on files now, and 102 runs passed.
5. **The tests filled the Mac's disk.** One full run left 23 GB, and pytest keeps the last three runs of every session that shares the machine: 125 GB in one night, and two builders had to stop. The files of a test that passed now go at once. The same run needs 6 GB at its peak.
6. **Not measured yet:** a real JPG against its own RAW on the guest, and Safari, Firefox and a phone.
