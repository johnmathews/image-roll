# Kept photos, ahead of time

Opening Edit meant half a minute of waiting. The server now prepares the RAW file of each kept photo before anyone opens it (#14, [render.md](../docs/render.md) §10.6).

1. **No list.** What is left to do is what the catalogue says is kept, less what the cache holds. A keep only touches one wake file, so 900 keeps leave one file. Approving or removing a roll needs no cleaning beyond the notes of photos that failed.
2. **No ADR.** There is no migration and no new unit, and the switch turns it off. ADR-0044 expected a rank in each request; reading the catalogue needed none.
3. **The photo under way is stopped** when someone opens another one, when an analysis starts and when the quiet hours begin. With a stand-in render of 8 seconds that cut the wait from 7.4 to 1.1 seconds.
4. **The full render goes.** 900 of them are 185 GB, and only the reduced picture of 17 MB is needed for Edit. The price is a second render when the place of the photo has to be measured again.
5. **100 GB stays free** for the next card. That figure is a choice, not a measurement, and the free room on the server was not looked up. With less than that nothing is prepared.
6. **The upload's timer starts it too.** No keep is pressed at 09:00, and that timer runs then.
7. **The code came before its tests.** To make up for it, 32 deliberate breaks were run, among them each part taken out. A test failed or hung on every one.
8. **What the review found:**
   - a render made by hand after a kill was deleted, because an old note was believed. The renders of this work now have a folder of their own;
   - a note was written back after its roll had gone;
   - `image-roll render` and `presets check` were refused while a backlog was worked off. They now stop the kept photo, as an analysis does. So does an ingest, which nothing had looked for;
   - an unknown `*.wake`, or a link that leads nowhere, started the service without end. It is set aside now;
   - five breaks that no test noticed. Each has a test now, and 26 breaks of the new code were all noticed, two of them after a better test.
9. **Not run yet:** the real darktable, a real systemd, the guest, and a dataset over NFS.
