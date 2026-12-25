# Rendering RAW files

**Status:** active. **Last updated:** 2026-12-25. **Last verified:** 2026-12-25 ([tests](../tests/render/) on a stand-in for darktable, and real renders with darktable 5.8.0 in a Linux container, §9), 2026-12-23 on the guest, with the recipe before §3.1. A real roll, with its cache on the dataset, has not been rendered yet. **Supersedes:** none. **Covers:** `src/image_roll/render/`, `src/image_roll/heavy_work.py`, `deploy/bin/image-roll-render`.

> Purpose
>
> How a RAW file becomes a 16-bit TIFF: the command, the recipe, where the renders go and what
> each failure leaves. For the operator (§1, §2, §7) and for an engineer about to change it.
> [runbook.md](runbook.md) §3.2 installs the engine, and §6.1 runs a render on the server.

## 1. The command

```bash
image-roll render <roll>                       # every RAW file whose shot was not set aside
image-roll render <roll> <name> <name> ...     # only these shots or files
image-roll render --from <folder> [<name> ...] # RAW files outside the rolls
```

1. **A name** is a shot's key, a file's path in the roll, or the last part of either, with or without its extension: `DSCF0074`, `DSCF0074.RAF`. A name that matches no RAW file stops the command before anything is rendered.
2. **A roll** can be at any stage from ingest until it is retired. A kept file is read from the inbox or from `library/`, wherever it is now. A file marked not kept at approval, set aside or deleted gets no render, and the last line counts the ones left out.
3. **A folder** is only read. The command takes the RAW files directly in it, not those in its subfolders and not hidden files. Give a full path. A folder in `00_inbox/` or `_rejected/` is refused: name the roll instead. So is the scratch folder (§2 item 5), under any name or link: nothing is safe there. The keepers of a retired roll are in `library/`, which `--from` accepts.
4. **The output** is one line per file as it is done, with the path of its TIFF, then a summary.
5. **The exit code** is 1 when any file got no render. The other files are rendered all the same.
6. **On the server,** use `sudo image-roll-render` with the same arguments ([runbook.md](runbook.md) §6.1). It sets the memory limit and takes the network away. Nothing starts a render by itself: no timer, no unit and no button in the app.

## 2. Where the renders go

```
10_cull/previews/renders-v1/<roll>/<sha256 of the original>.<recipe identity>.tif
10_cull/previews/renders-v1/outside/<sha256 of the original>.<recipe identity>.tif     (--from)
```

1. **On the photos dataset,** in the cache the previews use ([analysis.md](analysis.md) §2.3). Not on the server's own disk.
2. **Size.** A 40-megapixel photo gives about 205 MB, so 100 RAW files give about 20 GB, and a roll of 900 about 185 GB. Render the shots that are needed rather than a whole roll.
3. **Time.** About 30 s on the guest for a 40-megapixel photo: about 50 minutes for 100.
4. **Room.** Before each file the command needs 1 GB free where the renders go, and 1 GB plus twice the size of the RAW file where the scratch folder is (item 5), because exiftool writes a second copy beside the first (§3.1). Without it the run stops, says which disk, and keeps what is done.
5. **The scratch folder** is `render-scratch/` beside the catalogue (`Settings.render_scratch`), so on local disk on a server that moved the catalogue there. Each file gets a work folder of its own in it, `render-<8 characters>/`, with a copy of the RAW file and darktable's own files. exiftool's temporary file is in it too. The clean-up removes only folders with such a name, at the end of each file and at the start of the next run. It follows no link and leaves anything else that is there.
6. **Clean-up.** The cache's clean-up covers renders ([analysis.md](analysis.md) §2.3 item 8):
   - the close removes the renders of shots that were not kept;
   - `remove-roll` removes all of the roll's;
   - the sweep removes all of the roll's when it retires the roll ([promote-upload.md](promote-upload.md) §15.1).
7. **Nothing cleans `outside/`.** Those files belong to no roll. Delete the folder by hand when it is done with.
8. **Every render can be deleted.** The original and the recipe make it again. When a recipe changes, the renders of the old one stay until item 6 or a person removes them.

## 3. The recipe

`recipe.xmp` ships with the package. It holds the twelve steps darktable takes, in darktable's own order. `auto_presets_applied="1"` in the file stops darktable from adding steps of its own ([ADR-0033](adr/0033-one-recipe-that-reads-each-file.md)).

| Step | Does | Settings |
| --- | --- | --- |
| `rawprepare` | black and white level, crop to the picture | from the file |
| `temperature` | white balance | from the file |
| `highlights` | clipped highlights | darktable's default |
| `demosaic` | sensor pattern to pixels | from the file |
| `flip` | orientation | from the file's EXIF |
| `lens` | distortion, colour fringes and dark corners | from the correction data in the file, else from the Lensfun database by EXIF make, model and lens |
| `exposure` | brightness | from the file, without the camera's exposure compensation (§3.1) |
| `colorin` | camera colour to working colour | from the file |
| `channelmixerrgb` | adapts the white balance to daylight | from the file |
| `sigmoid` | the tone curve | fixed in the recipe |
| `colorout`, `gamma` | working colour to sRGB | fixed in the recipe |

1. **A step with no settings of its own** has an empty `params` in the file. darktable then works its settings out from the photo at hand. So the recipe names no camera and no format.
2. **The look is neutral.** It is the starting point for a LUT, not a finished picture: darker and flatter than the camera's own JPG.
3. **The output** is a 16-bit TIFF, three channels, sRGB with its profile inside, packed without loss.
4. **`resourcelevel=mini`** is pinned. darktable's other levels follow the machine's memory and cut the picture into other tiles, which moves about 0.002% of the pixels. With lens correction the default level also takes 200 MB more.
5. **The identity** is `darktable-<version>-<16 hex characters>`: a hash of the XMP file, every option that decides a pixel, the tags set to 0 (§3.1), and darktable's version. Any change to one of them makes another render beside the old one ([ADR-0031](adr/0031-renders-and-edits-belong-to-the-original.md)).
6. **To compare two renders, compare pixels.** The same photo rendered twice has the same pixels, but the files differ in two bytes, the date in the colour profile.

### 3.1 The camera's exposure compensation stays in the picture

Lightroom keeps the exposure compensation set on the camera. darktable's exposure step undoes it ([matching.md](matching.md) §7). So exiftool sets the compensation to 0 in the scratch copy, and darktable has nothing to undo ([ADR-0036](adr/0036-the-recipe-keeps-the-cameras-exposure-compensation.md)).

1. **The original is never written.** The tag changes in the copy, after the copy's checksum was right. The render is still named for the original's checksum.
2. **Two tags** are set, `ExifIFD:ExposureCompensation` and `IFD0:ExposureCompensation`. darktable 5.8.0 reads the first and, where a file lacks it, the second. The recipe lists them (`zeroed_tags`), so they are part of the identity.
3. **A copy that has neither tag, or has them at 0,** is not written.
4. **After the write the tags are read back.** A copy that does not say 0 gets no render (§7).
5. **The dynamic-range mode is untouched.** darktable still brightens a photo whose file says that the camera held exposure back for it.
6. **Why the exposure step has no fixed settings:** darktable adds the `BaselineExposure` of a DNG to them, and uses others for a monochrome sensor.
7. **The cost** is about a second and 70 MB of memory a file (§9). exiftool has ended when darktable starts.

## 4. One file, step by step

| Step | What happens | A kill right after it leaves |
| --- | --- | --- |
| 1 | Look for a render under the file's checksum and the recipe. One whose header and length are right ends the work on this file (§5) | nothing new |
| 2 | Find the original and check the room (§2 item 4) | nothing new |
| 3 | Copy the original to the scratch folder and checksum the bytes on the way. Another checksum than expected stops this file | a copy in the scratch folder |
| 4 | Take the exposure compensation out of the copy (§3.1) | two copies in the scratch folder |
| 5 | Run `darktable-cli` on the copy. It writes to a temporary name, `.<sha256>.….part.tif`, in the render's own folder | a temporary file |
| 6 | Read the TIFF back (§5) and flush it to disk | a temporary file |
| 7 | Rename it to its own name | the finished render |

1. **darktable never sees an original.** It gets the copy, so whatever it might write beside a photo lands in the scratch folder.
2. **A stopped run is resumed by running the same command again.** Finished files are skipped. The file that was being rendered starts again, and its temporary file is replaced.
3. **darktable's own files** (settings, cache, home, temporary files, log) are in the scratch folder and new for each photo. Its library is in memory and it never uses a graphics card. It gets none of the caller's environment but `PATH`.
4. **Two files with the same bytes** in one roll or folder share one render.
5. **Stopping** with Ctrl-C, SIGTERM or a session that ends (SIGHUP) ends darktable before the command ends. When the command is killed outright (SIGKILL), Linux ends darktable with it, through `setpriv`. On a system without `setpriv`, such as a Mac, darktable finishes its photo alone (§6 item 4).
6. **When nobody can read the output any more,** the command stops after the file it is on, with exit code 1.
7. **If the roll is closed or retired while a file renders,** the new render is removed again when the file has lost its place.

## 5. What counts as a render

darktable's exit code and its log do not say whether a picture is good. The command reads the file back. All of this must hold:

1. It opens as a TIFF with 16 bits a channel, three channels, and an sRGB profile, judged by what the profile does and not by its name.
2. Every strip of the picture is there and unpacks with its checksum right.
3. It has at least half as many pixels as the RAW file says it has. When the RAW file does not say, at least one million.

**A rerun looks at less.** It reads the header of each finished render and compares the file's length with it. That finds a file that is cut short, and not damage in the middle, because reading 205 MB a file on every rerun costs too much. To make a damaged render again, delete its TIFF and run the command. The size in pixels is judged only when the render is made.

The log line `corrupt: rawspeed` is no failure. Lossy Fujifilm files give it, and darktable then uses its second reader.

## 6. Never beside an analysis

The server has the memory for a render or an analysis, not for both.

1. One lock file, `.heavy-work.lock` beside the catalogue, keeps them apart (`image_roll.heavy_work`). An analysis holds it shared, so two analyses can still run together. A render holds it alone.
2. Nobody waits. The one that comes second stops with a message that says what is running:
   - **a render while an analysis or another render runs** renders nothing. Run it again later;
   - **an analysis while a render runs** changes nothing. After a card ingest the roll stays `ingested`, and the app's card band shows the message. Run `sudo image-roll-analyse --pending` when the render has ended.
3. `image-roll analyse --rerank` takes no lock: it opens no photo and no model.
4. darktable and exiftool inherit the lock. If darktable outlives its command (§4 item 5), the lock lasts until darktable ends. Find it with `pgrep -l darktable-cli` and end it with `kill <its number>`.
5. **The lock file never needs care.** It stays where it is. One that root made is given to the owner of the folder. When this user cannot open it, the message names its owner and the command that fixes it.
6. **Decided for this phase:** a card that goes in during a render is copied, its analysis is refused, and a person runs it afterwards. Only people start renders now. This is to be looked at again before anything starts renders by itself, which the Edit view needs ([ADR-0043](adr/0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md) §4).

## 7. When something fails

| Message | Meaning | Do |
| --- | --- | --- |
| darktable is not installed, does not run, or is another version | nothing was rendered | [runbook.md](runbook.md) §3.2 |
| exiftool does not run | nothing was rendered | install or upgrade it ([runbook.md](runbook.md) §3) |
| an analysis, or another render, is running | nothing was rendered | run it again later |
| the disk has … free, and a render needs … | the run stopped, and finished files stay | free some room, run it again |
| its content is no longer what its checksum says | the file on disk differs from the catalogue. It was not touched | look at the original: its disk or its copy is damaged |
| nobody can read its output any more | the session or the program that read the output has ended | run it again: it goes on where it was |
| the lock file could not be opened, or locked | nothing was started | the hint has the command. A lock needs a catalogue on local disk |
| exiftool could not take the camera's exposure compensation out of the copy | exiftool cannot read or write this file, and darktable would undo the compensation without a word. The other files go on | upgrade exiftool and run it again for that file. When that does not help, the file cannot be rendered |
| darktable wrote no picture | it cannot read this file. The end of its log follows | §8 |
| darktable was ended by signal 9 | most likely it ran out of memory | run it again for that file, and check the limit in `image-roll-render` |
| darktable was stopped after 600 seconds | it hung | run it again for that file |

Progress is recorded as for an ingest ([ingest.md](ingest.md) §9): kind `render`, phase `rendering`, and the files still to render. The app has no view of it yet.

## 8. Limits

1. **iPhone ProRAW from an iPhone 12 Pro does not render.** darktable 5.8.0 cannot read that file: it writes nothing and exits 1. The command reports it and goes on. An older iPhone's plain DNG rendered well.
2. **A camera or lens darktable does not know** gets no lens correction. Nothing in the output says so.
3. **`--from` reads each RAW file twice,** once for its checksum and once for the copy.
4. **A RAW file exiftool cannot write** gets no render when it has exposure compensation (§3.1). None of the nine kinds in §9 is one.
5. **No LUT is applied.** That comes later in Phase 3 ([presets.md](presets.md) §6).

## 9. What was checked with the real engine

**On the guest,** on 2026-12-23, with the x86_64 AppImage on local disk, through `image-roll-render` with only its paths changed:

| Check | Result |
| --- | --- |
| Three X100VI samples | 30 to 32 s each, 94 s together. Upright, whole, natural colours |
| The review app meanwhile | 182 health checks, none failed, the slowest 19 ms |
| The unit | 2200 MB and no swap, a network of its own, the service user |
| A rerun | skipped all three. The RAW files were unchanged |
| SIGTERM after 12 s | no process and no unit left. The next run gave the same pixels |
| A limit of 1300 MB | "darktable was ended by signal 9, most likely because it ran out of memory", exit 1, no file left |
| The dataset with no network | a unit read a RAW file and wrote 50 MB to the cache folder |

**On another processor,** on 2026-12-25: one photo rendered on the guest (x86_64) and in a container on a Mac (arm64) differs by at most 1 step of 65,535, and 99.5% of the values are equal. So figures measured on one hold for the other.

**Installed, on a real roll,** on 2026-12-23, with the cache on the dataset:

| Check | Result |
| --- | --- |
| Two X100VI photos in lamp light, ISO 1000 and 2500 | 31 and 32 s, 213 and 217 MB. Upright and whole |
| Beside the camera's JPG | less contrast and a pinker cast in the wood. At full size the noise is about the same, with slightly more colour in it |
| An analysis started meanwhile | refused with the message of §7 |
| A stop after 14 s | no process and no unit left. The next run made the render |
| The originals and `library/` | unchanged |
| The review app meanwhile | 158 health checks, none failed, the slowest 13 ms |

Not measured on the guest: a render beside a card ingest with this recipe.

**In a container,** on the same day, with the official aarch64 AppImage in Debian 13, limited to 2 cores and 2200 MB:

| File | Result | Time |
| --- | --- | --- |
| X100VI, uncompressed, lossless and lossy RAF | whole, upright, natural colours, no colour cast, cloud detail kept | 26 s each through the command |
| Nikon D3500 NEF | good | 10 s |
| iPhone XS DNG | good | 6 s |
| iPhone 12 Pro ProRAW | no picture (§8 item 1) | |

**The exposure compensation step (§3.1), in the same kind of container,** on 2026-12-25. Each file was rendered three times: as before, with darktable's own switch turned off by hand, and with this step.

| Files | Result |
| --- | --- |
| 16 public samples with a compensation from -1.3 to +1.3 EV: RAF (uncompressed, lossless and lossy), NEF, DNG, CR2, CR3, ARW, RW2, ORF, PEF | this step gives the same pixels as the switch, and others than before |
| A synthetic DNG with a `BaselineExposure` of +1 | darktable adds it. Fixed settings came out 1.03 stops darker |
| exiftool on RAW files of 88 and 98 MB | under a second, and at most 68 MB of memory |

Not run on the guest yet.

1. darktable's own peak was 1.86 GB with this recipe. The Python process beside it takes about 0.1 GB.
2. The first test on the guest (22 s, [journal](../journal/261223-one-render-fits-on-the-guest.md)) used darktable's default steps, without lens correction. This recipe takes about 30 s there.
3. Two tests run the real engine on small synthetic DNGs and are marked `requires_darktable` ([development.md](development.md) §2). They skip where darktable is absent, in CI too.
