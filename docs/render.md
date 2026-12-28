# Rendering RAW files

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-28 for §10.6 and 2026-12-26 for §10.3 ([tests](../tests/render/)), 2026-12-25 for the rest (tests on a stand-in for darktable, and real renders with darktable 5.8.0 in a Linux container, §9), 2026-12-23 and 2026-12-25 on the guest. 2026-12-26 on the guest for the queue's requests (§10.2) with its units, darktable 5.8.0 and four real photos. Of the kept photos of §10.6, one ran on the guest (2026-12-26, [runbook.md](runbook.md) §8). **Supersedes:** none. **Covers:** `src/image_roll/render/`, `src/image_roll/heavy_work.py`, `deploy/bin/image-roll-render`, `deploy/systemd/image-roll-render-queue.*`.

> Purpose
>
> How a RAW file becomes a 16-bit TIFF: the command, the recipe, where the renders go and what
> each failure leaves, and how the app asks for one (§10). For the operator (§1, §2, §7) and for an engineer about to change it.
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
6. **On the server,** use `sudo image-roll-render` with the same arguments ([runbook.md](runbook.md) §6.1). It sets the memory limit and takes the network away. Nothing starts this command by itself. What the app asks for goes through the queue (§10).

## 2. Where the renders go

```
10_cull/previews/renders-v1/<roll>/<sha256 of the original>.<recipe identity>.tif
10_cull/previews/renders-v1/outside/<sha256 of the original>.<recipe identity>.tif     (--from)
10_cull/previews/reduced-raws-v1/<roll>/<sha256 of the original>.<recipe identity>.rgb16     (§10.3)
```

1. **On the photos dataset,** in the cache the previews use ([analysis.md](analysis.md) §2.3). Not on the server's own disk.
2. **Size.** A 40-megapixel photo gives about 205 MB, so 100 RAW files give about 20 GB, and a roll of 900 about 185 GB. Render the shots that are needed rather than a whole roll.
3. **Time.** About 30 s on the guest for a 40-megapixel photo: about 50 minutes for 100. The queue (§10) also makes the reduced picture and measures its place: 40 to 50 s a photo there, and 96 s for the first one after an install (2026-12-26, four X100VI photos).
4. **Room.** Before each file the command needs 1 GB free where the renders go, and 1 GB plus twice the size of the RAW file where the scratch folder is (item 5), because exiftool writes a second copy beside the first (§3.1). Without it the run stops, says which disk, and keeps what is done.
5. **The scratch folder** is `render-scratch/` beside the catalogue (`Settings.render_scratch`), so on local disk on a server that moved the catalogue there. Each file gets a work folder of its own in it, `render-<8 characters>/`, with a copy of the RAW file and darktable's own files. exiftool's temporary file is in it too. The clean-up removes only folders with such a name, at the end of each file and at the start of the next run. It follows no link and leaves anything else that is there.
6. **Clean-up.** The cache's clean-up covers renders ([analysis.md](analysis.md) §2.3 item 8):
   - the close removes the renders of shots that were not kept, and every reduced picture, every picture made from one ([edit.md](edit.md) §2.2) and every request (§10) of the roll;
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
2. A render that a person started neither waits nor is waited for, but for a kept photo that nobody opened (item 6). The one that comes second stops with a message that says what is running:
   - **a render while an analysis or another render runs,** or while an analysis waits, renders nothing. Run it again later. Beside the app's queue the message says so, and how to stop the queue;
   - **an analysis while a render runs** changes nothing. After a card ingest the roll stays `ingested`, and the app's card band shows the message. Run `sudo image-roll-analyse --pending` when the render has ended.
3. `image-roll analyse --rerank` takes no lock: it opens no photo and no model.
4. darktable and exiftool inherit the lock. If darktable outlives its command (§4 item 5), the lock lasts until darktable ends. Find it with `pgrep -l darktable-cli` and end it with `kill <its number>`.
5. **The lock file never needs care.** It stays where it is. One that root made is given to the owner of the folder. When this user cannot open it, the message names its owner and the command that fixes it.
6. **The app's queue gives way** ([ADR-0044](adr/0044-the-app-asks-for-renders-through-a-queue-of-files.md)):
   - an analysis that comes while the queue is on a photo waits for that photo, and then runs. The queue starts no other photo while an analysis waits or runs, and goes on by itself afterwards;
   - the wait ends after 15 minutes. darktable is stopped after 10, so a longer wait means that something hangs. The analysis then stops with a message, and the roll stays `ingested` as in item 2;
   - the queue waits for as long as it takes, for an analysis and for a render that a person started;
   - neither an analysis nor a render that a person starts waits for a kept photo that nobody opened. The queue stops that one within about a second, or once its reduced picture is made (§10.6). `image-roll render`, `presets check` and `lut` then start by themselves. When somebody opens the photo in Edit at that moment, it goes on, and the render waits for it, 90 seconds at most.
7. Four more lock files beside the catalogue make that work: `.analysis-waiting.lock` and `.render-waiting.lock`, which an analysis and a person's render hold from the moment they ask, `.queue-turn.lock`, which says that the render under way is the queue's, and `.ahead-turn.lock`, which says that nobody waits for it.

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

Progress is recorded as for an ingest ([ingest.md](ingest.md) §9): kind `render`, phase `rendering`, and the files still to render. The app has no view of it. The queue records none: the app asks for the state of a photo (§10.4).

## 8. Limits

1. **iPhone ProRAW from an iPhone 12 Pro does not render.** darktable 5.8.0 cannot read that file: it writes nothing and exits 1. The command reports it and goes on. An older iPhone's plain DNG rendered well.
2. **A camera or lens darktable does not know** gets no lens correction. Nothing in the output says so.
3. **`--from` reads each RAW file twice,** once for its checksum and once for the copy.
4. **A RAW file exiftool cannot write** gets no render when it has exposure compensation (§3.1). None of the nine kinds in §9 is one.
5. **No LUT is applied.** The Edit view and the finished photos do that ([edit.md](edit.md), [promote-upload.md](promote-upload.md) §17).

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

On the guest one photo with exposure compensation was rendered on 2026-12-25: 27 s in all, and the original was unchanged. exiftool alone was not timed there.

1. darktable's own peak was 1.86 GB with this recipe. The Python process beside it takes about 0.1 GB.
2. The first test on the guest (22 s, [journal](../journal/261223-one-render-fits-on-the-guest.md)) used darktable's default steps, without lens correction. This recipe takes about 30 s there.
3. Two tests run the real engine on small synthetic DNGs and are marked `requires_darktable` ([development.md](development.md) §2). They skip where darktable is absent, in CI too.

## 10. The queue behind the app's Edit view

Opening Edit asks the server for the shot's RAW ([api.md](api.md) §4.21). The web app cannot render: it has no memory for it and may start no unit. It writes a request, and a unit of its own prepares the photo.

```
the app ──request──▶ render-queue/ ──path unit──▶ image-roll render-queue ──▶ the render (§2) ──▶ the reduced picture (§10.3)
```

### 10.1 The requests

1. **One file each,** in `render-queue/` beside the catalogue, so on the server's own disk: `<sha256 of the RAW>.<roll>.request`. An empty folder is an empty queue. Nothing else records it, the catalogue included.
2. **The photo asked for last comes first.** Asking again for one that waits moves it to the front and leaves one request. Asking for one that is ready does nothing.
3. **A request stays until it is answered.** A restart or a kill at any step loses none: the next run starts on it again, and what was finished before is not made twice. A photo whose run was killed three times is given up, also when someone asked again meanwhile, so that it cannot keep the others out.
4. **A failed one** becomes `….failed`, with the kind of failure in it. It stays until someone asks again or the roll goes.
5. **Damage.** What a request is for is in its name, so one with damaged content still counts. For a file or folder that ends in `.request` and is none, the command fails with its path once the other photos are done: delete it.
6. **The edited and kept photos** that the server prepares ahead of time have no request (§10.6).

### 10.2 The command

`image-roll render-queue` prepares every photo in the queue, those asked for meanwhile included. Then it makes the finished photos of closed rolls that are due ([promote-upload.md](promote-upload.md) §17), then prepares the edited and the kept photos (§10.6), and ends.

1. **`image-roll-render-queue.path`** starts it as soon as a request appears, and again when one is left after a crash or a restart of the server. No timer does. It runs at any hour, because a person waits for it. The finished, the edited and the kept photos do not: in the quiet hours the command starts none.
2. **The limits** are those of `image-roll-render` ([runbook.md](runbook.md) §6.1), written in `image-roll-render-queue.service`.
3. **Each photo has a turn of its own,** so an analysis gets in between two photos (§6 item 6).
4. **Only what is still wanted.** Before each photo the command looks whether the shot is there and its roll under review. A request for a removed or an approved roll is dropped without a word in the app. It looks again when the photo is ready, and removes the reduced picture of a roll that went meanwhile.
5. **The exit code** is 0 when photos failed too: the app says why. A run that dies or fails as a whole starts again after 30 seconds.
6. **Without the photos dataset** the run fails, keeps every request and counts no try. Each start asks systemd for the mount again, and the first one that finds the dataset goes on with the queue. Meanwhile the app shows the reason `disk`.

7. **The finished photos** have no file each here. Which are due is in the catalogue, and `finished.wake` in the same folder only says that there are some. The upload's service writes it, and so do `image-roll finish --retry` and "Try again" in the app. A photo that someone asks for goes before the next finished one. The command removes the wake when nothing is due, so a kill leaves it and systemd starts the command again. The wake holds the time of the first one, and after two minutes with nobody at work the app says that the server has not started. Their renders are in `renders-v1/finished/`, each until its photo is made.

### 10.3 The reduced picture

A browser cannot work on 200 MB. Right after the render the command makes a picture of 2048 px on the long side, as the app's JPG previews are, with 16 bits a channel, sRGB, before any LUT.

| Bytes | Hold |
| --- | --- |
| 0 to 7 | `imgroll1` |
| 8 to 11, 12 to 15 | the width and the height, each a whole number of 32 bits, low byte first |
| from 16 | red, green and blue of each pixel, 16 bits each, low byte first, row by row from the top left. No padding |

1. **Why plain numbers.** A browser gives a page 8 bits of a 16-bit PNG, and a half-float format holds 11. WebGL2 takes these numbers as they are, as a texture of whole numbers:

   ```js
   gl.pixelStorei(gl.UNPACK_ALIGNMENT, 2)
   gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB16UI, width, height, 0, gl.RGB_INTEGER, gl.UNSIGNED_SHORT, new Uint16Array(buffer, 16))
   ```

   The shader reads it with a `usampler2D` and `texelFetch` and divides by 65535. WebGL2 does not blend between the pixels of such a texture, so a page that shows it at another size does that itself, after the look.
2. **Checked** on 2026-12-26 in headless Chromium and WebKit on a Mac: all 65,536 values came back from the graphics card unchanged. Not checked on a phone or in Firefox.
3. **Size.** 16.8 MB for a 3:2 photo. Packing it with gzip saved 1 to 12% on three photos, so it is sent as it is.
4. **Time and memory,** on a Mac: 2.8 s and 0.53 GB for 40 megapixels, 4.4 s and 1.03 GB for 102. The figures of item 6 are 0.6 and 1.2 s of that, and the place of item 7 is 1.4 s. Most of it is the render itself, read whole. It is reduced strip by strip, with the same numbers as in one go. It runs in a process of its own, which gives the memory back before darktable starts on the next photo.
5. **A render without one,** made by hand or before this existed, gets its reduced picture without a new render and without darktable. A render that turns out to be damaged is made again, once.
6. **What only the full render tells** is in a small file beside the picture, `….json`: the two figures that a preset's rule goes by ([matching.md](matching.md) §4.3). Those of the reduced picture differ a little: on a noisy test picture that moved values of the finished one by up to 53 of 65,535. The file is written first, so a picture that is there has it. A photo without it, or with a damaged one, is not ready: the next request makes both again from the render, or renders again when that has gone.
7. **Where the RAW lies in the shot's frame** is in that file too ([edit.md](edit.md) §1.7). It is measured on the reduced picture against the shot's cached preview, so no original is opened. A shot with a RAW alone has the whole frame. When nobody can tell, the file holds the reason, the photo is ready all the same, and the log line of the photo says it. It also holds the size and the time of the preview. Without a place, a preview that is another one now, or there at last, is measured on the next request. When the disk fails under the preview, the request fails and nothing is kept, so the next one tries again.

### 10.4 What the app can say

| State | Means |
| --- | --- |
| `not_asked` | nobody asked, or the answer was cleaned up |
| `waiting` | in the queue, behind another photo or a render that a person started |
| `waiting_for_analysis` | an analysis runs. Its progress comes along |
| `preparing` | the command is on it |
| `ready` | the reduced picture is there, with the file beside it (§10.3 item 6) |
| `failed` | with the reason (§10.5) |

A request that waits for 2 minutes while no command runs counts as failed too, with the reason `not_started`. So does one that waits while the photos dataset is missing, with the reason `disk`. Both stay in the queue, and are prepared when the command runs again.

### 10.5 Why one failed

The app shows a sentence for each kind, from `image_roll.render.reasons`. The journal has the details: `journalctl -u image-roll-render-queue`.

| Kind | Is |
| --- | --- |
| `program` | darktable or exiftool is missing, does not run, or is another version |
| `no_room` | a disk is too full |
| `disk` | a file or folder is missing or cannot be used: most often the dataset is not mounted |
| `changed` | the original's content is not what its checksum says |
| `memory` | darktable, or the process that reduces the picture, was ended for lack of memory |
| `no_picture` | darktable made no whole picture (§8) |
| `not_started` | no command started on it (§10.4) |
| `unknown` | anything else: darktable stopped after 10 minutes, exiftool could not write the copy (§3.1), or the command was killed three times on this photo |

### 10.6 The edited and kept photos, ahead of time

Once a shot is marked keep, the server prepares its RAW file without being asked, so Edit mostly opens at once. It does the same once an edit that reads the RAW is saved, so that the exact picture replaces the quick version ([edit.md](edit.md) §2.1). The tests are in [test_ahead.py](../tests/render/test_ahead.py), on the stand-in for darktable.

1. **Which photos.** Shots with a saved edit that reads the RAW, and shots marked keep with a RAW file, on a roll under review, whose reduced picture is not ready. The command reads them from the catalogue and the cache before each photo. A keep or an edit that is taken back in time is skipped, and there is no list that could be left behind.
2. **The order.** The edited photos first, the newest edit before the others, whatever their roll. Then the kept ones: the newest roll first, and in a roll the order of the sheet.
3. **What goes first:** an analysis, an ingest, a render that a person starts, a photo that someone opens in Edit, and the finished photos. All but the last also stop a photo of this work that is under way, and so does the start of the quiet hours. The command looks about once a second while darktable runs. The stopped photo starts again later, and that is no try. Once somebody opens the photo that is under way, nothing stops it any more: they would wait twice as long.
   - An ingest is seen by its progress record ([ingest.md](ingest.md) §9). One whose record stands still for a minute was killed, and holds nothing up.
4. **What starts it.** `ahead.wake` in `render-queue/`, a second file beside `finished.wake`, which the same line of the path unit matches. The app writes it when a keep is saved, and when an edit is saved or put back whose RAW file is still to be prepared. Each run of the upload's service writes it when a photo is left to prepare. The timer of that service runs every 15 minutes from 09:00, so it picks up what was kept or edited at night. The command removes the wake when nothing is left.
5. **Room.** No photo is started with less than 100 GB free where the rolls are, so that a card still fits, or less than 2 GB beside the catalogue. The log says so once, and `ahead.paused` in `render-queue/` keeps that. A keep or an edit starts nothing then. The upload's service looks every 15 minutes whether there is room again, and removes `ahead.paused` when no photo is left to prepare. A photo that someone opens is prepared as before.
6. **What stays.** The reduced picture, 17 MB, until its roll is closed or removed. The render of about 205 MB goes right away: 900 of them would take 185 GB. It is made in a folder of its own, `renders-v1/ahead/`, which every run empties at its end. A render in the roll's own folder is used and never removed, because a person may have made it. When the place of such a photo has to be measured again (§10.3 item 7), darktable runs again.
7. **The switch.** `IMAGE_ROLL_PREPARE_AHEAD=0` turns the work off ([runbook.md](runbook.md) §5.2).

**The note.** Before a photo is started, the command writes `<sha256 of the RAW>.<roll>.ahead` in `render-queue/`. It takes the note away when the photo is ready. The note holds how often the photo was started, for which recipe and on which file: its size and its times. With another recipe or file it counts for nothing. Approving, closing or removing the roll removes it, and it is not written again after that. Taking back the edit or the keep leaves it: the photo would fail again.

| What happens | What the work does |
| --- | --- |
| the photo fails: darktable makes no picture of it, its content changed, its original is missing, or memory runs out | gives the photo up until its file or the recipe changes. The Edit view can still ask for it |
| darktable or exiftool is missing, or a disk is too full | ends for this run and counts no try. The upload's service starts it again. `ahead.paused` keeps the reason. A missing program is forgotten once any RAW file gets ready, also one that someone opened |
| the disk or the catalogue fails for a moment | ends for this run. The next one starts with another photo, and tries this one last, three times in all |
| the command is killed, or the server restarts | the wake is still there, so the command starts again. The photo that was under way goes last, three times in all |
| the photos dataset is away | the run fails and starts again every 30 seconds, as for a request (§10.2 item 6) |

**What the app can say of this.** `GET /api/rolls/{name}/ready-to-edit` ([api.md](api.md) §4.23) counts a roll's kept photos that are ready and those that are given up, and says what holds up the rest: the quiet hours, too little room, a missing program, or a service that does not start. It goes by the same code as the command (`Ahead.count` and `Ahead.next`), and changes no note. In one thing it differs: the photo that the command is on now is not given up, also when its last try has begun. The state of one photo that nobody asked for (§10.4) is `not_asked` until it is `ready`.

The count stays one of the kept photos: an edited one that is not kept is not in it. For the edited ones, `GET /api/rolls/{name}/edited-pictures` ([api.md](api.md) §4.25) says which still show a quick version and when to ask again (`Ahead.look_again_in`).

The reduced pictures are on the photos dataset, and each count looks at them. So a page must not ask again and again in the quiet hours: that can keep the disks awake.

**Measured** on 2026-12-26 on a Mac, with a stand-in for darktable that uses next to no processor. The real darktable uses all of it, so on the server the figures can differ.

| What | Without | With |
| --- | --- | --- |
| 900 single keeps in a row, the switch off and on, the command running beside them | 6.8 s, median 7.5 ms, longest 24 ms | 7.1 s, median 7.7 ms, longest 23 ms |
| a photo opened 1 second into another's render of 8 seconds: until its own render starts, without and with the stop | 7.4 s | 1.1 s |
| `image-roll render` typed 1 second into a kept photo of 8 seconds: until its own render starts | refused | 1.6 s |

The stop is worth it: with 40 to 50 s a photo, waiting would cost up to that. A run over 100 keeps made all 100 in the order of the sheet, served a request in the middle next, and ended with no request, note or wake. One look at 900 keeps that are all ready takes 0.15 s, 0.05 s of it to see that no link leads out of the cache. One request for the count of 900 took 0.13 s with none ready, and 0.22 s with all ready or all given up. Neither was measured on the server, where the dataset is a network share.
