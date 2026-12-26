# The app asks for a RAW

The Edit view (#14) needs the render of a RAW before it can show a preset. This is the server's half ([ADR-0044](../docs/adr/0044-the-app-asks-for-renders-through-a-queue-of-files.md), [render.md](../docs/render.md) §10).

1. **A queue of files, no table.** The web app may not start a unit, and systemd can watch a folder. A kill at each of eight steps loses no request.
2. **The queue gives way.** A card's analysis waits for the photo in hand. It was refused before.
3. **Plain 16-bit numbers for the browser.** All 65,536 values came back unchanged from WebGL2 in Chromium and WebKit. Gzip saved 1 to 12%, so the picture goes as it is.
4. **Memory was the surprise.** The worker kept 900 MB after it had reduced one picture, and darktable needs 1.9 of the 2.2 GB. The reducing now has a process of its own. The review then measured 2.05 GB for 102 megapixels: reduced strip by strip it takes 0.90 GB, with the same numbers.
5. **What the review found:**
   - `RequiresMountsFor` with a mount that fails would have made the path unit start the service 200 times in 2 seconds and then give up. With `WantsMountsFor` the command runs, sees that the dataset is missing, and fails. systemd 257's source says that the path unit leaves a service alone while it waits for its restart, so that is one try in 30 seconds, and each asks for the mount again;
   - stopping the service alone does nothing: the path unit starts it again. Both have to stop;
   - several tests passed with the code broken. Each of those has a test that fails now;
   - eight kinds of failure are enough of the first fourteen.
6. **Not run yet:** the units under a real systemd, and the whole of it on the guest.
