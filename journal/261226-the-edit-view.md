# The Edit view

A reader can now open a photo with ⇧E, give it a preset, tones, a curve and a crop, and save them ([frontend.md](../docs/frontend.md) §18, #14). "Edit is coming" is gone.

1. **Nothing in the design was open but two states.** The card said nothing of a save that another tab had made first, and nothing of a photo that the browser can't draw. Both are in the card now, with their words.
2. **What the tests and the screenshots found:**
   - a slider's step once took 224 ms. The presets' pictures were being redrawn behind another tab. They are drawn only on their own tab now, and the longest step of the last measurement was 8.5 ms;
   - on a phone a press on another tab left the focus on that tab, so ⏎ did not save. The panel changes its height during the press, and the browser then gives the click to an element round both tabs. No unit test could show this, because jsdom has no layout;
   - while the RAW is prepared all sliders are off, and axe then found a panel that a keyboard can't scroll. The panel itself takes Tab for that time;
   - the first "light" screenshots were dark, and so were the axe tests that said "light". The app keeps its own theme and ignores the system's, so a test has to set `data-theme`. Run again in the real light theme, axe found nothing.
3. **Edited pictures needed a queue.** The server can hold a request for a picture that it has not made. A browser has six connections, so a sheet of edited photos could have kept a decision waiting. The page asks for two at a time.
4. **The demo prepares RAW files** by itself, each after 4 seconds, and can let one fail. The end-to-end tests go through that path, with drawn pictures in place of darktable's.
5. **Not tried:** a RAW from a real camera, a real phone, and the time of a step on one.
