# Rendering RAW files

**Status:** active. **Last updated:** 2026-12-23. **Last verified:** 2026-12-23 ([tests](../tests/render/) on a stand-in for darktable, and real renders with darktable 5.8.0 in a Linux container on a Mac, §9). `image-roll render` has not run on the guest yet. **Supersedes:** none. **Covers:** `src/image_roll/render/`, `src/image_roll/heavy_work.py`, `deploy/bin/image-roll-render`.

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
3. **A folder** is only read. The command takes the RAW files directly in it and not those in its subfolders. Give a full path. A folder in `00_inbox/` or `_rejected/` is refused: name the roll instead. The keepers of a retired roll are in `library/`, which `--from` accepts.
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
3. **Time.** 22 to 26 s for a 40-megapixel photo: about 40 minutes for 100.
4. **Room.** Before each file the command needs 1 GB free where the renders go, and 1 GB plus the size of the RAW file where the scratch folder is (item 5). Without it the run stops, says which disk, and keeps what is done.
5. **The scratch folder** is `render-scratch/` beside the catalogue (`Settings.render_scratch`), so on local disk on a server that moved the catalogue there. It holds a copy of one RAW file and darktable's own files. The run removes it at the end, and the next run empties what a killed one left.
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
| `exposure` | brightness | darktable's default for the workflow |
| `colorin` | camera colour to working colour | from the file |
| `channelmixerrgb` | adapts the white balance to daylight | from the file |
| `sigmoid` | the tone curve | fixed in the recipe |
| `colorout`, `gamma` | working colour to sRGB | fixed in the recipe |

1. **A step with no settings of its own** has an empty `params` in the file. darktable then works its settings out from the photo at hand. So the recipe names no camera and no format.
2. **The look is neutral.** It is the starting point for a LUT, not a finished picture: darker and flatter than the camera's own JPG.
3. **The output** is a 16-bit TIFF, three channels, sRGB with its profile inside, packed without loss.
4. **`resourcelevel=mini`** is pinned. darktable's other levels follow the machine's memory and cut the picture into other tiles, which moves about 0.002% of the pixels. With lens correction the default level also takes 200 MB more.
5. **The identity** is `darktable-<version>-<16 hex characters>`: a hash of the XMP file, every option that decides a pixel, and darktable's version. Any change to one of them makes another render beside the old one ([ADR-0031](adr/0031-renders-and-edits-belong-to-the-original.md)).
6. **To compare two renders, compare pixels.** The same photo rendered twice has the same pixels, but the files differ in two bytes, the date in the colour profile.

## 4. One file, step by step

| Step | What happens | A kill right after it leaves |
| --- | --- | --- |
| 1 | Look for a render under the file's checksum and the recipe. A readable one ends the work on this file | nothing new |
| 2 | Find the original and check the room (§2 item 4) | nothing new |
| 3 | Copy the original to the scratch folder and checksum the bytes on the way. Another checksum than expected stops this file | a copy in the scratch folder |
| 4 | Run `darktable-cli` on the copy. It writes to a temporary name, `.<sha256>.….part.tif`, in the render's own folder | a temporary file |
| 5 | Read the TIFF back (§5) and flush it to disk | a temporary file |
| 6 | Rename it to its own name | the finished render |

1. **darktable never sees an original.** It gets the copy, so whatever it might write beside a photo lands in the scratch folder.
2. **A stopped run is resumed by running the same command again.** Finished files are skipped. The file that was being rendered starts again, and its temporary file is replaced.
3. **darktable's own files** (settings, cache, home, temporary files, log) are in the scratch folder and new for each photo. Its library is in memory and it never uses a graphics card. It gets none of the caller's environment but `PATH`.
4. **Two files with the same bytes** in one roll or folder share one render.
5. **If the roll is closed or retired while a file renders,** the new render is removed again when the file has lost its place.

## 5. What counts as a render

darktable's exit code and its log do not say whether a picture is good. The command reads the file back. All of this must hold:

1. It opens as a TIFF with 16 bits a channel, three channels, and an sRGB profile, judged by what the profile does and not by its name.
2. Every strip of the picture is there and unpacks with its checksum right.
3. It has at least half as many pixels as the RAW file says it has. When the RAW file does not say, at least one million.

The log line `corrupt: rawspeed` is no failure. Lossy Fujifilm files give it, and darktable then uses its second reader.

## 6. Never beside an analysis

The server has the memory for a render or an analysis, not for both.

1. One lock file, `.heavy-work.lock` beside the catalogue, keeps them apart (`image_roll.heavy_work`). An analysis holds it shared, so two analyses can still run together. A render holds it alone.
2. Nobody waits. The one that comes second stops with a message that says what is running:
   - **a render while an analysis or another render runs** renders nothing. Run it again later;
   - **an analysis while a render runs** changes nothing. After a card ingest the roll stays `ingested`, and the app's card band shows the message. Run `sudo image-roll-analyse --pending` when the render has ended.
3. `image-roll analyse --rerank` takes no lock: it opens no photo and no model.
4. darktable inherits the lock. When the command is killed and darktable is not, the lock lasts until darktable ends.

## 7. When something fails

| Message | Meaning | Do |
| --- | --- | --- |
| darktable is not installed, does not run, or is another version | nothing was rendered | [runbook.md](runbook.md) §3.2 |
| an analysis, or another render, is running | nothing was rendered | run it again later |
| the disk has … free, and a render needs … | the run stopped, and finished files stay | free some room, run it again |
| its content is no longer what its checksum says | the file on disk differs from the catalogue. It was not touched | look at the original: its disk or its copy is damaged |
| darktable wrote no picture | it cannot read this file. The end of its log follows | §8 |
| darktable was ended by signal 9 | most likely it ran out of memory | run it again for that file, and check the limit in `image-roll-render` |
| darktable was stopped after 600 seconds | it hung | run it again for that file |

Progress is recorded as for an ingest ([ingest.md](ingest.md) §9): kind `render`, phase `rendering`, and the files still to render. The app has no view of it yet.

## 8. Limits

1. **iPhone ProRAW from an iPhone 12 Pro does not render.** darktable 5.8.0 cannot read that file: it writes nothing and exits 1. The command reports it and goes on. An older iPhone's plain DNG rendered well.
2. **A camera or lens darktable does not know** gets no lens correction. Nothing in the output says so.
3. **`--from` reads each RAW file twice,** once for its checksum and once for the copy.
4. **No LUT is applied.** That comes later in Phase 3 ([presets.md](presets.md) §6).

## 9. What was checked with the real engine

On 2026-12-23, with the official aarch64 AppImage of darktable 5.8.0 in a Debian 13 container, limited to 2 cores and 2200 MB:

| File | Result | Time |
| --- | --- | --- |
| X100VI, uncompressed, lossless and lossy RAF | whole, upright, natural colours, no colour cast, cloud detail kept | 26 s each through the command |
| Nikon D3500 NEF | good | 10 s |
| iPhone XS DNG | good | 6 s |
| iPhone 12 Pro ProRAW | no picture (§8 item 1) | |

1. darktable's own peak was 1.86 GB with this recipe. The Python process beside it takes about 0.1 GB.
2. The guest's test (22 s, [journal](../journal/261223-one-render-fits-on-the-guest.md)) used darktable's default steps, not this recipe. Still to run there: this recipe, on the x86_64 build, through `image-roll-render`.
3. One test runs the real engine on a small synthetic DNG and is marked `requires_darktable` ([development.md](development.md) §2). It skips where darktable is absent, in CI too.
