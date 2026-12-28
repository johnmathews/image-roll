# An auto exposure, and a quick version until the RAW is ready

The server's half of the key A: one press gives a photo that is obviously too dark or too bright a good exposure ([ADR-0054](../docs/adr/0054-an-exposure-on-request-and-a-quick-version.md)). The keys and the words on screen are another change.

1. **The rule** is `image_roll.edit.exposure`, on numbers alone. Its limits come from a trial on 892 photos of one roll, where the owner picked one of three rules from pictures.
2. **An all-black photo gets the full 3 stops,** and an all-white one 1.9 down. The rule has no special case for them, and an undo takes either back.
3. **The quick version** is the picture code as it was, given the JPG's preview for an edit that reads the RAW. Its key says that it is the quick one, so no page can keep it for the exact one.
4. **A photo that was given up keeps its quick version with no `problem`.** `raw_not_ready` promises the plain picture, and a quick one is closer to what the person asked for. A page is told not to ask again, and Edit gives the reason.
5. **A tile was sent away for nothing.** A thumbnail that will not be there in 2.5 seconds is refused at once, by what the last pictures took. After a few slow exact ones a quick one was refused too, so the two are timed apart.
6. **Saving an edit starts the command only while the RAW is still to be prepared.** Every save in the Edit view is one of a photo that is ready.
7. **Measured** on a Mac that was busy with other work, on a made-up 2048 px preview: the press answers in 40 to 90 ms, and the large quick picture follows 35 to 350 ms later, mostly about 100. So no small size has to come first. Straightening adds about 0.6 s. The server is about four times slower, and nothing here has run on it.
