# Presets as LUTs

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-28 for §3 item 8 ([tests](../tests/lut/)), 2026-12-26 for §7.6 items 6 to 10 ([tests](../tests/edit/)), and 2026-12-25 for the rest of §7. §2 by a first round of exports ([journal](../journal/261225-first-real-presets.md)). §3 item 4, §4 and §7 on that day by [tests](../tests/presets/) and by measuring John's five presets. The rest on 2026-12-23 ([tests](../tests/lut/), and the figures in §3, §5 and §6 measured on a Mac). **Supersedes:** none. **Covers:** `src/image_roll/lut/`, but for the fit and the comparison ([matching.md](matching.md)), `src/image_roll/presets/`, and `src/image_roll/edit/`.

> Purpose
>
> How a Lightroom preset becomes a LUT that image-roll can apply, what to export from Lightroom
> for that, what a LUT cannot hold, and how the server checks the result for the app's Presets
> page (§7). §2 is for the person at Lightroom. The rest is for an engineer.

## 1. What the tools do

A LUT is a table that says which colour each colour becomes. The steps:

1. `image-roll lut chart <folder>` writes a picture that holds 262,144 evenly spaced colours, `image-roll-chart.tif`.
2. Lightroom exports that chart and 15 photos, once with no preset and once with each preset (§2).
3. `image-roll lut fit` fits one LUT per preset, from image-roll's renders of the photos to the exports. It starts from the preset's chart, and judges each LUT on photos it has not seen ([matching.md](matching.md)).
4. With the LUT it learns a rule that changes each photo's exposure and contrast first ([matching.md](matching.md) §4.3). The rule is in the record beside the `.cube` file. So for a preset that image-roll fitted, **the `.cube` file alone is not the whole preset**, and another program that loads it gives another picture.
5. `image_roll.lut.apply.apply_lut` applies a LUT to a picture (§6), and `image_roll.lut.own_change` the change before it.

`image-roll presets check` renders, fits and judges on the server, in one run (§7).

The `lut` commands need no photos dataset, so they run on the computer Lightroom is on. They read exports and never change one.

## 2. What to export from Lightroom

For Lightroom Classic. Three to five presets are enough for a first round.

The labels are the ones in Lightroom Classic 16.1 and, where Adobe's help pages name them, the ones there. A first round went through these steps on 2026-12-24 and 2026-12-25. **(?)** marks a label or a detail that round did not record.

**An ended subscription is enough.** Lightroom Classic 16.1 then locks **Develop**, but **Quick Develop** and **Export** still work, and these steps need nothing else.

**Before you start, make two folders** beside each other:

```text
lightroom/           the chart, and copies of 15 RAW photos
lightroom-exports/   empty
```

1. Write the chart: `uv run image-roll lut chart ~/lightroom`. It is named `image-roll-chart.tif`.
2. Copy the photos below into `lightroom`. Copy only the RAW files (`.RAF`), not the JPGs beside them: a JPG with the same name would be exported under that name too.
3. Check the free space: about 240 MB per exported photo, so 3.6 GB per folder of 15. With four presets that is five folders, or 18 GB.

**The 15 photos**, all from the X100VI:

- As different as possible: skin, sky, leaves, low light, lamp light, strong colours. Fifteen scenes are better than three scenes five times.
- From **five scenes at least**, taken more than five minutes apart. With fewer the check refuses, because each photo is judged by a LUT that saw nothing of its scene ([matching.md](matching.md) §2).
- At least three with skin and three with sky, each in another scene. A colour that only one scene shows cannot be learnt from the others.
- With whatever exposure compensation they were taken with ([matching.md](matching.md) §7).
- In the **dynamic range mode you shoot in**, the same for all 15. If nearly all your photos are DR400, use DR400.
- At **ISO 1600 or lower**. Noise makes the comparison worse from about ISO 6400.

**A. Import**

1. Choose **File > Import Photos and Video...**, pick the folder `lightroom` on the left, and click **Add** at the top.
2. On the right, under **Apply During Import**, set **Develop Settings** to **None (?)**.
3. Under **File Handling**, untick **Don't Import Suspected Duplicates**. The copies are the same photos as the ones Lightroom already has, so it would leave them out.
4. Click **Import**.

**B. Add the helper preset, once**

It turns off what a LUT cannot hold: texture, clarity, dehaze, sharpening, noise reduction, vignetting and grain. It turns lens correction on.

1. Download [image-roll neutral.xmp](lightroom/image-roll%20neutral.xmp).
2. Put it in Lightroom's folder of presets. On a Mac: `~/Library/Application Support/Adobe/CameraRaw/Settings/`.
3. Quit Lightroom and open it again. The preset is under **User Presets** as `image-roll neutral`.

**Or make it by hand**, which needs **Develop**:

1. Open one of the RAW photos in **Develop**.
2. Set these to 0: **Texture**, **Clarity**, **Dehaze**, Sharpening **Amount**, Noise Reduction **Luminance** and **Color**, Post-Crop Vignetting **Amount**, Grain **Amount**.
3. In **Lens Corrections**, tick **Enable Profile Corrections**. **(?)** It should do nothing to the chart, which has no lens.
4. In the **Presets** panel, click **+**, then **Create Preset...**
5. Click **Check None**. Then tick only the settings from steps 2 and 3. **(?)** The tick boxes may be grouped or named a little differently.
6. Name it `image-roll neutral` and click **Create**.

**C. Export the 15 photos with no preset**

1. In **Library**, click the folder `lightroom` in the **Folders** panel on the left **(?)**.
2. Switch to **Grid view** (press **G** **(?)**), and select the chart and all 15 photos: 16 pictures. In Loupe view, Quick Develop changes only the photo on screen **(?)**.
3. Choose **Photo > Develop Settings > Reset**.
4. In **Quick Develop**, choose **Saved Preset > User Presets > image-roll neutral**.
5. Choose **File > Export...** and set:

| Panel | Setting |
| --- | --- |
| at the top | **Export To: Hard Drive** |
| Export Location | **Export To: Specific folder**, the folder `lightroom-exports` |
| Export Location | tick **Put in Subfolder** and type `no-preset` |
| Export Location | **Existing Files: Ask what to do** |
| File Naming | **Rename To** not ticked: the files keep their names |
| File Settings | **Image Format: TIFF**, **Compression: None**, **Color Space: sRGB**, **Bit Depth: 16 bits/component** |
| File Settings | **HDR Output** and **Save Transparency** not ticked |
| Image Sizing | **Resize to Fit** not ticked |
| Output Sharpening | **Sharpen For** not ticked |
| Metadata | **Include: All Metadata** **(?)**. The files then say which camera, time and settings they are from (§3 item 5) |
| Watermarking | **Watermark** not ticked |

6. Click **Export**.

**D. Export with each preset**

For each preset, export **the chart and all 15 photos** again:

1. In **Library**, in Grid view as in part C, select the chart and all 15 photos: 16 pictures.
2. Choose **Photo > Develop Settings > Reset**.
3. In **Quick Develop**, choose the preset under **Saved Preset**.
4. Then choose `image-roll neutral` there too. The order matters: it has to come after the preset.
5. Choose **File > Export...** and change one thing: type the preset's name in **Put in Subfolder**. Use `-` for a `/` or a `:` in the name.
6. Click **Export**.

**E. Check the result**

```text
lightroom/           image-roll-chart.tif and the 15 RAW copies
lightroom-exports/
  no-preset/         image-roll-chart.tif and the 15 photos: 16 files
  Warm evening/      image-roll-chart.tif and the 15 photos: 16 files
  Soft mono/         image-roll-chart.tif and the 15 photos: 16 files
```

1. Count the files: 16 in every folder. A photo whose export is missing counts as one that does not pass.
2. A folder's name is the preset, and a file's name is the photo. That is how the tools tell them apart, so do not crop, rotate, rename or edit anything.
3. Keep `lightroom` as it is: fitting needs the same RAW files, with the same names.
4. Next: copy both folders to the server and run the check there (§7). To run the steps one by one on this computer instead, see [matching.md](matching.md) §1, where `<raws>` is `lightroom` and `<exports>` is `lightroom-exports`.

**If Lightroom asks what to do about a file that exists:**

- **Overwrite**, when you are exporting that preset again on purpose
- cancel, when you are not: the subfolder's name is probably still the last preset's

A file whose name ends in `-2.tif`, such as `image-roll-chart-2.tif`, means the subfolder already held one. Empty the subfolder and export again.

**What a preset loses on the way**

- Not converted at all: **Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction**.
- Converted only roughly: **Highlights, Shadows, Whites, Blacks and Auto**, which depend on what is in the photo, and masks. image-roll follows the part of it that changes a whole photo's exposure and contrast ([matching.md](matching.md) §4.3). It does not follow what they do to one place in a photo: a trial of that gained too little (§4.4 there). The check names them in a remark (§3 item 5), and the photos judge.
- Not seen by the chart, but learnt from the photos: a preset's camera **Profile** and its white balance in Kelvin, which apply to RAW photos only.

## 3. The chart

1. It is a HALD of level 8: 512 by 512 pixels, one per node of a 64 x 64 x 64 table, red moving fastest, then green, then blue. It is an uncompressed 16-bit TIFF of 1.6 MB with an sRGB profile made by LittleCMS.
2. **Why level 8.** The table's step size limits the accuracy. The error (CIEDE2000, mean and 95th percentile over 400,000 random colours) for a film look and for a hard case, one stop brighter with saturation pushed until it clips:

| Level | Nodes a side | Chart, pixels a side | Film look | Hard case |
| --- | --- | --- | --- | --- |
| 5 | 25 | 125 | 0.012, 0.021 | 0.099, 0.478 |
| 6 | 36 | 216 | 0.006, 0.010 | 0.052, 0.270 |
| **8** | **64** | **512** | **0.002, 0.003** | **0.018, 0.091** |
| 10 | 100 | 1000 | 0.001, 0.001 | 0.008, 0.035 |
| 12 | 144 | 1728 | 0.000, 0.001 | 0.004, 0.015 |

   A difference shows from about 1. Level 8 is far below that, and a larger chart gains nothing visible for a `.cube` file 4 to 11 times the size. The largest single error in the hard case is 1.2, where a colour starts to clip.
3. **What is refused**, with what to do about it: a chart that is not 512 by 512 pixels, not 16 bits, not RGB, without a profile, in another colour space than sRGB, or cut short. The profile is judged by what it does to colours, not by its name.
4. **What its content shows.** A distorted chart can have the right form and wrong colours. A preset with local tone settings leaves the same trace as some distortions, so the chart with a preset is held to less than the one without:

| Check | Limit | With a preset | With no preset |
| --- | --- | --- | --- |
| **Bend anywhere.** Grain and a quarter turn break up the whole table | 1.0 | refused | refused |
| **Rows.** The first and the last row of each block of eight lie beside a hard edge. Pixels that move or mix pull them across it | 0.2 | refused, or left out (item 8) | refused |
| **Turned over.** Steps side by side and steps down get lighter in opposite directions: a mirror image, or upside down | | refused | refused |
| **Dark where the chart is light**, along all three axes: half a turn. A true negative looks the same, and the message says so | | refused | refused |
| **Bend at the seams.** Eight steps of green lie side by side and the ninth starts a new row, which no look knows. The trace is a bend at every eighth step of green and nowhere else | 0.4 | a remark, and the photos judge | refused |

   **Why the last one only remarks.** John's five real presets score 1.40 to 3.26 on it. The settings behind that are Highlights, Shadows, Whites and Blacks, and in four of them **Remove Chromatic Aberration**. A vignette scores 0.6 to 1.2 and a crop by a pixel 3.9 to 4.8, so no limit tells the two apart. The rows do for most distortions: the five real charts score 0.014 to 0.179, 226 real tables (§5) 0.007 at most, and harsh made-up looks 0.098 at most.

   What became of ten charts with a preset, five made-up looks and the five real ones, after each distortion:

| Distortion | Refused | A remark | Nothing said |
| --- | --- | --- | --- |
| none | 0 | 5, the real ones | 5 |
| cropped by 1 pixel or more on all sides, or at the top | 10 | 0 | 0 |
| cropped by half a pixel on all sides | 3 | 7 | 0 |
| cropped by 1 pixel at the bottom | 8 | 2 | 0 |
| cropped on the left by 20 pixels, by 4, by 1 | 10, 2, 0 | 0, 8, 10 | 0 |
| tilted by 0.5 degrees, by 0.1 | 10, 4 | 0, 6 | 0 |
| mirrored, upside down, a quarter or half a turn | 10 | 0 | 0 |
| blurred, or halved and enlarged back | 10 | 0 | 0 |
| sharpened by 0.4 or by 0.1 | 0 | 10 | 0 |
| vignette of 20%, of 10%, of 3% | 2, 0, 0 | 8, 10, 5 | 0, 0, 5 |
| grain of 1%, of 0.5% | 10, 2 | 0, 3 | 0, 5 |

   **The table is of 2026-12-25, from before item 8.** Since then a chart that only the rows refuse is left out instead, when its file names a tone setting. On 2026-12-28, of John's ten charts with a crop by 1 pixel on all sides 5 were refused and 5 left out. With one at the top all 10 were left out, and after a blur 9, with a remark on the tenth.

   One honest look is refused: a cut to pure black or pure white with nothing between (2.0 anywhere). A very hard black and white curve passes.
5. **What its file says.** Lightroom writes the develop settings into an export, and the tools read those of the chart:

| The chart's file names | What becomes of it |
| --- | --- |
| a crop, Transform or a manual Distortion | refused by its name, with a preset and without |
| Texture, Clarity, Dehaze, Sharpening, Noise Reduction, Vignetting or Grain | a remark with its name: `image-roll neutral` did not come after the preset |
| Highlights, Shadows, Whites or Blacks, nothing of the two rows above, and only the rows are over their limit | the preset does without its chart (item 8) |
| Highlights, Shadows, Whites, Blacks or Remove Chromatic Aberration, and it bends at the seams | a remark with their names. Each photo's own change follows a part of what they do ([matching.md](matching.md) §4.3), and the photos judge |
| none of these, and it bends at the seams | a remark that no setting explains it: look at Output Sharpening and Watermark in the export |
| no settings that were applied, for instance because it was exported without all metadata | the general remark, when it bends at the seams |

   John's ten charts name settings of the third and fourth row only. No chart that was cropped in Lightroom has been tried yet. So a file that names no crop is no proof that there was none. It gets the checks of item 4 in full, and what they refuse is used in no LUT. Only the preset may go on without its chart, when its file names a tone setting too (item 8).
6. **Two limits of the checks in item 4**, which its scores cannot remove:
   - **A bad chart can get by with a remark.** The chart of John's preset "cool", cropped by 1 pixel at the bottom and enlarged back, does when its file names no crop. The LUT for use was then off by 0.3 (CIEDE2000, median) on the photos' colours and by 2.5 at the 95th percentile, though it was fitted to all photos.
   - **An honest preset can go over the limit.** Of John's ten presets eight score 0.007 to 0.179 on the rows, and two with very strong tone settings 0.38 and 0.42, without any fault. The limit of 0.2 stays, because a crop by a pixel scores 0.21 or more. Item 8 has what becomes of the two.
7. **What nothing is said about:** a very slight vignette or grain that the file does not name, and a picture that gets darker from top to bottom alone. In the chart that is a change of blue, and a preset may make one. In the chart without a preset such faults show as a change (§4) when they are large enough to see. In the chart with one, the photos have to show them.
8. **A preset can do without its chart** ([ADR-0052](adr/0052-a-preset-can-do-without-its-chart.md)). That is so when only the rows are over their limit, and the file names Highlights, Shadows, Whites or Blacks and no setting that moves or mixes pixels:
   - The fit starts from no change, as it does for `no-preset`, so nothing of the chart gets into the LUT. The photos judge it by the same limits.
   - A remark says so on the Presets page and in the LUT's record. It names what else to look for, because a slight crop, output sharpening or a watermark leaves the same trace and the file names none of them.
   - **A colour that no photo shows is a guess**, and may stay close to the photo without the preset.

## 4. The chart exported with no preset

`lut fit` and `presets check` read the chart in each folder of exports. A folder without one is not judged, and named. A folder with a numbered chart beside the chart, such as `image-roll-chart-2.tif`, is refused, because the numbered one is probably newer. In `no-preset` that refuses every preset, since each is compared with that chart. A refused preset loses the verdict it had.

1. `no-preset` is compared with the original. Its own LUT does not use the chart, so it is judged in any case.
2. When the chart came back unchanged, nothing is said.
3. When Lightroom changed it, by more than 1 at most or 0.2 on average (CIEDE2000), the run says by how much and judges no preset. Three ways on:
   - reset the chart in Lightroom and export every chart again, which is best
   - `--correct` takes the change out of each preset's chart, which is then what the preset alone does
   - `--as-is` leaves the change in
4. **How `--correct` checks itself.** It finds, for each node of the table, the chart colour that Lightroom turned into it. The steps adjust to how steep the change is, so a change of two stops or a hard contrast curve is undone too. Then:
   - The nodes are sent forward through the change. The remark on the preset has the share that is visibly off (more than 1) and the worst error. More than 1% is refused: one layer of nodes on one side of the table is 1.6%, so below that only a part of the rim is affected, such as the darkest colours under lifted blacks. The message separates colours the change clipped or faded away, which are lost, from colours for which no way back was found.
   - The result is applied to the untouched chart and compared with the preset's chart. The remark has the largest error. When more than 0.1% of the colours are visibly off, the preset is not judged. That happens when the change clipped colours that the preset still tells apart.
5. A preset that changes no colour of the chart gets a remark: it was probably not applied.

`.cube` files of other programs are read with `image_roll.lut.cube.read_cube`: 3D tables of 2 to 256 steps that take colours from 0 to 1. A malformed file, a one-dimensional LUT and another input range are refused. So is a file whose last line has no line end: a number cut in two is still a number, so nothing else shows that a file was cut short. All 71 `.cube` files found on one Mac (28 different ones, from several programs) end their last line. A 256-step file takes about 200 MB to read.

## 5. Read a creative profile's table

```bash
uv run image-roll lut profile <file.xmp> --out ~/luts
```

A creative profile, the kind in Lightroom's Profile Browser, can hold a colour table of its own (`crs:RGBTable`). An ordinary preset holds slider values only, and needs the chart.

1. **What is verified: the bytes.** The form is read from Adobe's DNG SDK. A table's name is the MD5 of its content, and every table is checked against it. All 313 different RGB tables found installed beside Lightroom Classic 16.1 on one Mac decoded to their own name. That proves the bytes were unpacked as they were packed. It does not prove what they mean: the order of the axes, the colour spaces and the curves are read from the SDK, and no MD5 can confirm them.
2. **What is not verified** either is where Lightroom applies the table in its own processing, and so whether the LUT gives Lightroom's result. The command says so. To check one, export the chart with the profile and compare.
3. A table in Adobe RGB (gamma 2.2) or ProPhoto RGB (gamma 1.8) is converted to a 64-step sRGB LUT. Over the 225 different installed tables in those spaces that the reader accepts, that conversion costs 0.017 on average (CIEDE2000) and 7 at the worst single colour.
4. Refused, with the chart as the way on: a table in another file, used at a strength other than 1 (by the profile, or by the preset that holds the profile), in a colour space no installed profile uses, or marked by its maker as never to be embedded in other files.
5. Settings beside the table that change colour, such as a tone curve, are not in the LUT. The command names them.
6. The file is treated as hostile: 16 MB at most, no document type and so no entities, and a table unpacks into no more than the largest table takes.

`IMAGE_ROLL_TEST_PROFILES_DIR=<folder> uv run pytest tests/lut/test_profile.py` runs the reader over a folder of real profiles. Adobe's files are not in the repository, because they are Adobe's.

## 6. Apply a LUT

`apply_lut(image, lut)` takes a 16-bit sRGB picture and returns a new one.

1. **Interpolation** is tetrahedral. It matches colour-science 0.4.7 to a mean CIEDE2000 of 0.0006, on random and on smooth pictures, and an identity LUT changes no value.
2. **End to end**, a known film look sent through chart, LUT, `.cube` file and picture differs from the look applied directly by 0.002 on average and 0.3 at most.
3. **Cost** for 7728 by 5152 pixels (40 megapixels) and a 64-step LUT, on John's Mac: 2.7 seconds on one core, and 311 MB more memory, 239 MB of it the result. The guest has not been measured.
4. A result outside 0 to 1 is clamped.

## 7. Check the presets on the server

One command does all of the work on the server, and the app's **Presets** page shows the result: each preset with its verdict, and Lightroom's version of each photo beside image-roll's.

### 7.1 Copy the folders

Copy the two folders of §2 as they are into `<root>/presets/`, where `<root>` is `IMAGE_ROLL_PHOTOS_ROOT`:

```text
<root>/presets/
  lightroom/           read: the RAW copies
  lightroom-exports/   read: the exports
```

1. Nothing in image-roll makes these folders or writes to them. A run stops before it starts when a folder it writes to and one of these lead into one another, links followed.
2. The chart in `lightroom/`, hidden files and JPGs beside the RAW files are passed over.
3. A folder `exposure-test/` from the first round may still lie there. It is ignored, and may be deleted.

### 7.2 Run it

```bash
sudo image-roll-check-presets        # on the server, with its memory limit (runbook.md §6.2)
image-roll presets check             # elsewhere
```

1. The run renders the RAW copies ([render.md](render.md)). Then, one folder of exports at a time, it fits the LUTs and judges the photos ([matching.md](matching.md) §2). It reads the render engine from the same setting as `image-roll render`.
2. **It uses again what is done.** Renders, LUTs and results are found by what they were made from: the RAW files' checksums, the recipe, the exports' and the charts' size and time, and the limits. A run after a stop goes on where it was, and a run with nothing new ends within seconds.
3. **One changed export takes the verdicts of its whole preset**, because each photo is judged by a LUT that was fitted to the others. The other presets keep theirs. A changed set of RAW copies takes every verdict, and a changed or a second chart in `no-preset` that of every preset. They go at the start of the run, so the page never shows a verdict from other files.
4. It never runs beside an analysis or a render ([render.md](render.md) §6).
5. When Lightroom changed the chart it exported with no preset, no preset is judged until the run gets `--correct` or `--as-is` (§4 item 3).
6. It exits 1 when a photo could not be judged, or when a preset has none. A preset that fails is a result, and exits 0.

**What it takes:** about 30 s a photo on the guest for the renders. The rest, before each photo had its own change, took 80 to 130 s a folder of 15 photos on a Mac held to the guest's 2 cores and 2200 MB ([matching.md](matching.md) §1). The guest needed 35 minutes for a first check of 15 photos with 5 presets and no preset: 9 for the renders, and then 4 to 5 a folder. That was before the change as well. With it, and with the renders there, a check took 23 minutes. On the Mac the change makes the fits and comparisons take about a fifth longer ([matching.md](matching.md) §1).

### 7.3 The verdicts

**A preset passes** when at most one in five of its photos does not pass, rounded down, and none fails badly ([matching.md](matching.md) §5). Of 15 photos, 3 may fail. A photo that cannot be judged or whose export is missing counts as one that does not pass.

| State | Of a photo | Of a preset |
| --- | --- | --- |
| Passes | at most 3 for the typical score and 8 for the worst spots, on the one decimal shown | by the rule above, also with a photo or two that fail |
| Fails | over one of them. It fails **badly** over 6 or 16 | more photos do not pass than may, or one fails badly |
| Rendering, Not finished | not reached yet: while the check runs, and after it stopped | the photos still to come can change the verdict |
| Export missing | this folder has no export of the RAW copy | never: a folder without any export is "Not judged" |
| Chart missing | | the folder has no chart, so no photo was judged |
| Not judged | something stood in the way, with the reason: the RAW copy did not render, the export shows another photo, lacks part of it or is no TIFF, or no RAW copy has its name | its chart was refused, its folder is empty or missing, no photo could be judged, or fewer than five scenes are left |

1. **A preset can fail before the check has finished:** as soon as one photo fails badly, or more do not pass than may.
2. **"No preset"** is judged like the others, on all photos. Its LUT starts from no change in place of a chart.
3. **A preset without a verdict says why** as soon as none of its photos waits any more, "Chart missing" included.
4. **What counts:** every RAW copy, and every photo in the folder that has no RAW copy, a JPG or a PNG too. It cannot be compared, so it counts as one that does not pass. A chart never counts.
5. **A remark** stands with a preset when its chart was exported with a setting that no LUT can hold (§3 item 5), when it was matched without its chart (§3 item 8), or when the chart needed `--correct` or `--as-is`. It does not change the verdict.
6. `image-roll lut fit` ([matching.md](matching.md) §1) judges by the same code. Its report file has more, such as what would help.

### 7.4 What the pictures can show

The page shows the two pictures that were compared, already laid on one another, at twice the size that is judged: about 2,000 pixels on the long side. They carry an sRGB profile, so every browser shows the same colours.

A web page holds 8 bits a colour, and a JPEG loses a little more. The difference between a stored picture and the 16-bit one that was judged (CIEDE2000, median and 99th percentile, at the size that is judged):

| Stored as | Difference |
| --- | --- |
| 8 bits, no JPEG | 0.10, 0.33 |
| **JPEG at quality 98**, a smooth picture | 0.34, 1.10 |
| **JPEG at quality 98**, a picture with noise of 0.4% and of 1.2% | 0.37, 1.31 and 0.45, 1.64 |
| JPEG at quality 95 | 0.36 to 0.73 for the median |
| JPEG at quality 100 | 0.26 to 0.31 for the median, at 3 to 4 times the file size |

1. A difference shows from about 1, so the pictures are safe to judge by eye. Zoomed in to single pixels the loss is larger: 0.43 to 1.17 for the median.
2. **The scores and the map come from the 16-bit pictures**, never from the JPEGs.
3. The map marks where a score is over 3 and where it is over 8, the limits of a pass (§7.3). The outer 1% of a photo is not judged ([matching.md](matching.md) §5), and has no mark.
4. **Each photo has a small picture too,** image-roll's version at 252 by 168 pixels at most, for the page's row of photos. It is a JPEG at quality 90, of 10 to 14 kB for the demo's photos. Judge no colour by it.

### 7.5 What it writes

Everything is in `<root>/10_cull/preset-check/`, and all of it can be made again. Delete the folder to start over.

| Path | Holds |
| --- | --- |
| `check.json` | the presets, their photos, and each photo's state |
| `running.json` | what a running check does. It is written again every 10 seconds and goes when the check ends or is stopped. After a crash it counts as stopped after 60 seconds |
| `results/<key>.*` | the figures, both pictures, the small one and the two masks of the map |
| `luts/<key>/` | the LUT of one preset, fitted to all its photos, and its record with the rule for each photo's own change. Copy both, or a photo's own change is lost |
| `reduced/` | the pictures reduced to what is compared, while a run needs them: 45 MB a photo, for one preset at a time. A finished run leaves it empty |

1. Every file is written beside its place and renamed, and a result's figures go last. A page that is open during a run sees the last whole result. A LUT and its record are both on the disk before either gets its name, the record first. A run that is killed leaves the old pair, the new pair, or a record that names a damaged LUT, which the next run makes anew.
2. A finished run removes results that neither it nor the run before it names, and LUTs that it does not name. It removes only files with a name of its own form, and never follows a link. A LUT's folder is renamed first, so half of one never counts as damaged.
3. The renders are in `<root>/10_cull/previews/renders-v1/outside/`, about 205 MB each. Nothing cleans that folder.
4. **A result counts only when it is whole,** with all five of its pictures. One from a version without the small picture lacks it, so the next run judges that photo once more: until then its preset has no verdict. The renders and the LUTs for use are kept. What it costs is the fits and the comparisons (§7.2). Results from before the limits of 2026-12-25, or from before each photo's own change ([matching.md](matching.md) §4.3), are not used either. An upgrade past all of these judges once more, and until then the page shows no verdict of the older kind.
5. A folder `matching/` is from a version before 2026-12-25. Nothing reads it, and it may be deleted.

### 7.6 The sliders, the curve and the black and white points

A preset that passes can still look a little off to the eye, for example with shadows that are too dark. "Define preset" on the Presets page sets that, with three sliders ([ADR-0039](adr/0039-a-presets-sliders-are-a-choice-on-top-of-the-match.md)), a tone curve ([ADR-0041](adr/0041-a-preset-has-a-tone-curve-after-its-sliders.md)) and a black and a white point ([ADR-0042](adr/0042-a-preset-has-a-black-and-a-white-point.md)).

| Slider | To the right | To the left |
| --- | --- | --- |
| Shadows | the dark parts get lighter | darker |
| Midtone contrast | the middle greys spread further apart | closer together |
| Highlights | the bright parts get lighter | darker |

The curve is for the one tone that no slider reaches. It has up to 5 points, each a tone in and a tone out from 0 to 255, and the levels of the darkest and the lightest tone. It acts after the sliders and never makes a brighter tone darker than a dark one.

**The black point and the white point** go from 0, which is off, to 100. The higher the black point, the nearer each photo's darkest tones come to black, and at 100 they reach it. The white point does the same for the lightest tones and white. They act before the sliders.

1. **They start from each photo's own tones:** its darkest and its lightest 0.1% of pixels. So a foggy photo changes more than a clear one, and at 100 it gains much contrast. Look at every photo before saving a high value.
2. **For a faded black,** set the black point to 100 and the curve's darkest tone to, say, 30. Each photo's darkest tones then land on 30.
3. **"Show clipping"** shows in a grey picture what has lost detail. A pixel is white there when any of its red, green and blue ends at the highest tone the look can give, because that colour has no detail left. It is black only when all three end at the lowest: a red jacket has no blue, and it is not black. The line "Clipped" under the curve counts the same pixels.
4. **The browser reads a photo's tones** from its reduced picture (960px). On 75 pictures exported from Lightroom the darkest 0.1% of that picture was 1.6 tones of 255 from the full picture's on average and 9 at most. For the lightest it was 0.6 and 6. The largest differences were in a preset with a faded black. The figures for image-roll's own renders are not measured.
5. **A photo that can't be read** gets no black or white point. The Define view and the Presets page say how many there are, and the photo is not marked "adjusted" when a point is its only change.
6. **A photo of one single tone,** such as a grey card with no noise, jumps at the last step. With one point at 100 and the other at 99 its tones spread as far as they go. With both at 100 nothing lies between its two ends, and it stays as it was.

1. **One setting for all photos of the preset,** those that get it later among them. Each slider goes from -100 to 100, and 0 is no change. A curve with no level and no point is no change either, and neither is a black or white point at 0.
2. **They come after the match.** The check compares the preset without them. No score, verdict or difference map changes, and saving calls for no new check.
3. **They stay** through a new check, and through one without the preset ([catalogue.md](catalogue.md) §15). They belong to the folder's name: a renamed folder starts with none.
4. **What they do** together is one table of tones on the finished picture, and with a black or a white point one table for each photo. ADR-0039 has the formula of the sliders, ADR-0041 that of the curve and ADR-0042 that of the points. Each colour channel has it alone, so a strong setting also changes how strong a colour is.
5. **Where they show:** on every picture of image-roll's on the Presets page. The photos of a roll that have the preset in a saved edit show it too ([edit.md](edit.md) §2). A full render does not use it yet (#14).
6. **The server has the same formula** (`image_roll.edit.tones`), for pictures of 16 bits. There a value between two tones lies on the straight line between them. The browser's one is `frontend/src/lib/tone.ts`. Both are held to [tests/fixtures/look-cases.json](../tests/fixtures/look-cases.json): looks, the ends of a photo, and what chosen tones become. pytest and Vitest read that file, so a change to one formula alone that moves a tone fails a test. A new edge or limit in the formula needs a look, or a picture, that reaches it. After a wanted change, change both, then write the file again with `npm run look-cases` in `frontend/`.
7. **The whole way of a photo** is `finished()` in `image_roll.edit.finish`:
   - the photo's own change by the rule ([matching.md](matching.md) §4.3), together with a person's own exposure and contrast
   - the LUT
   - the look
   - a person's own curve

   A person's stops are added to the rule's, and their contrast multiplies the rule's. Both are made in one step. Made one after the other, what the first puts over white is lost to the second: with +0.6 stops from the rule and -0.6 from a person, a sixth of all tones came out as one. The bounds of the rule hold for the rule alone.
8. **Which ends the server takes.** `finished()` takes the photo's ends from its caller, and otherwise reads them from the full picture. The browser reads them from the reduced one, so with a black or a white point the two can differ by the tones in item 4 of the first list. To get what the screen showed, a caller gives the ends that the browser had.
9. **From an edit to a picture** is `edited()` in the same module. It takes the edit, and the look, the rule and the LUT of its preset, and gives the picture before the shape. An edit with a preset is refused without the preset's LUT and look, so no photo is finished without its preset:
   - Exposure is in tenths of a stop. Contrast `c` multiplies the rule's by `2^(c / 100)`, so from a half to twice.
   - The photo's shadows and highlights are added to the preset's, and the sum stops at -100 and 100.
   - The photo's black and white points take the place of the preset's, unless they are null.
   - The photo's curve is laid on the table that the preset's sliders and curve give, as ADR-0041 §2 item 5 lays a curve on the sliders. So without a level of its own it keeps the preset's faded black.

   [tests/fixtures/edit-drawing-cases.json](../tests/fixtures/edit-drawing-cases.json) holds the browser's drawing to this: pictures, LUTs, edits, and the result in 16 bits. The server rounds to 16 bits after the exposure and after the LUT. A drawing that does not round there comes within 3 of 65,535 in every case of the file. After a wanted change, write the file again with `uv run python -m scripts.edit_drawing_cases`.
10. **What the browser gets** for a photo is in [api.md](api.md) §4.21: the photo's own change, the look and the LUT of each preset. The LUT comes as half floats, which hold 11 bits. The server's finished picture uses the LUT's own numbers, so the two differ a little. Measured with a made-up LUT of 33 nodes on a million pixels, the largest difference in tones of 255:

   | Black and white point | The photo's tones, after the LUT | Difference at most |
   | --- | --- | --- |
   | off | any | 0.06 |
   | both 100 | from 87 to 200 | 0.14 |
   | both 100 | from 100 to 180 | 0.20 |
   | both 100 | from 150 to 190 | 0.40 |
   | both 100 | from 150 to 180 | 0.53 |
   | both 100 | from 200 to 216 | 1.0 |

   So it stays under half a tone while the photo's own ends lie 40 tones apart or more. A flatter photo with both points all the way goes past that, and its mean difference was 0.02.

## 8. Libraries and sources

1. **tifffile** (BSD-3-Clause) reads and writes the TIFFs, because Pillow holds no 16-bit colour picture. It is Python only and needs numpy alone.
2. **colour-science** (BSD-3-Clause) is the reference in the tests, and not installed with the app.
3. The formats and formulas come from Adobe's *Cube LUT Specification 1.0*, Adobe's DNG SDK and Sharma, Wu and Dalal (2005) for CIEDE2000. No GPL code was used.
4. The labels in §2 were checked on 2026-12-23 against the text inside Lightroom Classic 16.1 and search extracts of Adobe's pages on [exporting](https://helpx.adobe.com/lightroom-classic/desktop/export-photos/exporting-photos-basic-workflow.html), [importing](https://helpx.adobe.com/lightroom-classic/desktop/import-photos/photo-video-import-options.html), [presets](https://helpx.adobe.com/lightroom-classic/desktop/process-and-develop-photos/apply-presets.html) and [Quick Develop](https://helpx.adobe.com/lightroom-classic/help/using-quick-develop-panel.html). The pages themselves refuse automated reading.
