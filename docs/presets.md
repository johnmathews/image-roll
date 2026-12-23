# Presets as LUTs

**Status:** active. **Last updated:** 2026-12-23. **Last verified:** 2026-12-23 ([tests](../tests/lut/), and the figures in §3, §5 and §6 measured on a Mac. No chart has been through Lightroom yet). **Supersedes:** none. **Covers:** `src/image_roll/lut/`, but for the matching LUT ([matching.md](matching.md)).

> Purpose
>
> How a Lightroom preset becomes a LUT that image-roll can apply, what to export from Lightroom
> for that, and what a LUT cannot hold. §2 is for the person at Lightroom. The rest is for an
> engineer.

## 1. What the tools do

A LUT is a table that says which colour each colour becomes. The steps:

1. `image-roll lut chart <folder>` writes a picture that holds 262,144 evenly spaced colours, `image-roll-chart.tif`.
2. Lightroom exports that chart once with no preset and once with each preset (§2).
3. `image-roll lut convert <exports> --out <folder>` reads the exports and writes one `.cube` file per preset (§4).
4. `image_roll.lut.apply.apply_lut` applies a LUT to a picture (§6).

The photos exported beside the charts are for the matching LUT and for judging the result: [matching.md](matching.md).

The commands need no photos dataset, so they run on the computer Lightroom is on. They read exports and never change one.

## 2. What to export from Lightroom

For Lightroom Classic. Three to five presets are enough for a first round.

The labels are the ones in Lightroom Classic 16.1 and, where Adobe's help pages name them, the ones there. Nobody has followed these steps from start to end yet. **(?)** marks what could not be confirmed.

**You need**

- the file `image-roll-chart.tif`
- copies of about 15 RAW photos from the X100VI (see below)
- an empty folder named `lightroom-exports`, with about 250 MB free per exported photo

**Which 15 photos**

- As different as possible: skin, sky, leaves, low light, lamp light, strong colours. Fifteen scenes are better than three scenes five times.
- At least three with skin and three with sky. The two photos you export with presets only judge the result, so other photos have to teach image-roll those colours.
- Taken at **0 EV**, with no exposure compensation, and with dynamic range **DR100** ([matching.md](matching.md) §7 says why).
- At **ISO 1600 or lower**. Noise makes the comparison worse from about ISO 6400.
- Not cropped or edited in the camera.

**A. Import**

1. Put the chart and the 15 copies in one new folder.
2. Choose **File > Import Photos and Video...**, pick that folder on the left, and click **Add** at the top.
3. On the right, under **Apply During Import**, set **Develop Settings** to **None (?)**.
4. Click **Import**.

**B. Make a helper preset, once**

It turns off what a LUT cannot hold.

1. Open one of the RAW photos in **Develop**.
2. Set these to 0: **Texture**, **Clarity**, **Dehaze**, Sharpening **Amount**, Noise Reduction **Luminance** and **Color**, Post-Crop Vignetting **Amount**, Grain **Amount**.
3. In **Lens Corrections**, tick **Enable Profile Corrections**. **(?)** It should do nothing to the chart, which has no lens.
4. In the **Presets** panel, click **+**, then **Create Preset...**
5. Click **Check None**. Then tick only the settings from steps 2 and 3. **(?)** The tick boxes may be grouped or named a little differently.
6. Name it `image-roll neutral` and click **Create**.

**C. Export with no preset**

1. In **Library**, switch to **Grid view** (press **G** **(?)**), and select the chart and all 15 photos there. In Loupe view, Quick Develop changes only the photo on screen **(?)**.
2. Choose **Photo > Develop Settings > Reset**.
3. In **Quick Develop**, choose **Saved Preset > User Presets > image-roll neutral**.
4. Choose **File > Export...** and set:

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
| Watermarking | **Watermark** not ticked |

5. Click **Export**.

**D. Export with each preset**

Pick two of the 15 photos, one with skin and one with sky, and use the same two every time. For each preset:

1. In **Library**, switch to **Grid view** as in part C, and select the chart and the two photos there.
2. Choose **Photo > Develop Settings > Reset**.
3. In **Quick Develop**, choose the preset under **Saved Preset**.
4. Then choose `image-roll neutral` there too.
5. Choose **File > Export...** and change one thing: type the preset's name in **Put in Subfolder**.
6. Click **Export**.

**The result**

```text
lightroom-exports/
  no-preset/      image-roll-chart.tif and the 15 photos
  Warm evening/   image-roll-chart.tif and the 2 photos
  Soft mono/      image-roll-chart.tif and the 2 photos
```

The folder's name is the preset and the file's name is the photo. That is how the tools tell them apart, so do not crop, rotate or rename anything. **Keep the folder with the 15 RAW copies:** fitting needs the same files, with the same names. Next: [matching.md](matching.md) §1.

If Lightroom asks what to do about a file that exists:

- **Overwrite**, when you are exporting that preset again on purpose
- cancel, when you are not: the subfolder's name is probably still the last preset's

A chart named `image-roll-chart-2.tif` means the subfolder already held one. Empty the subfolder and export again.

**What a preset loses on the way**

- Not converted at all: **Clarity, Texture, Dehaze, Grain, vignetting, sharpening and noise reduction**.
- Converted only roughly: **Highlights, Shadows, Whites, Blacks and Auto**, which depend on what is in the photo, and masks.
- Not seen by the chart: a preset's camera **Profile** and its white balance in Kelvin, which apply to RAW photos only. The two photos per preset show how much that matters ([matching.md](matching.md) §5).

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
4. **What is refused by its content.** A distorted chart can have the right form and wrong colours. Three checks look for that, in the chart with a preset and without:
   - **Bend at the seams.** Eight steps of green lie side by side in the chart and the ninth starts a new row, which no look knows. A crop, a mirror image, blur, sharpening or a vignette leaves a bend at every eighth step of green and nowhere else. The limit is 0.4.
   - **Bend anywhere.** Grain and a quarter turn break up the whole table. The limit is 1.0.
   - **Dark where the chart is light**, along all three axes: half a turn. A preset that makes a true negative looks the same and is refused too. The message says so.

| Chart | Seams, limit 0.4 | Anywhere, limit 1.0 |
| --- | --- | --- |
| 225 real tables (§5) | at most 0.09 | at most 0.65 |
| Harsh made-up looks: posterising curve, split tones, black and white, hard clip, three stops brighter | at most 0.01 | at most 0.23 |
| Green alone clipped at a quarter and three quarters | 0.29 | 0.02 |
| Every channel cut to 0 or 1 | 0.00 | 0.68 |
| Black and white cut to pure black or pure white: a look, and refused | 0.38 | 2.0 |
| Cropped by 1 or 2 pixels and enlarged back | 3.9 to 4.8 | |
| Mirrored | 6.3 | |
| Blurred, 3 x 3 pixels | 3.8 to 4.0 | |
| Vignette of 20%, of 10% | 0.94 to 1.20, 0.60 to 1.16 | |
| Sharpened by 0.4, by 0.1 | 1.75 to 2.14, 0.57 to 0.64 | |
| Grain of 1% | | 1.2 |

   Each distortion was measured on five looks: none, film, black and white, two stops darker, and faded. The bend anywhere cannot do the work alone: 11 of the 225 real tables score 0.4 or more on it, above most of the distortions. One honest look is refused: a cut to pure black or pure white with nothing between. A very hard black and white curve passes (0.34).
5. **What still passes**, with the mean error it causes (CIEDE2000): a vignette of 3% (0.5 at most) and in some looks 5% (0.8), sharpening of 0.05 (0.2) and grain up to 0.8% (0.6). In the chart without a preset they show as a change (§4) when they are large enough to see.

## 4. Convert the exports

```bash
uv run image-roll lut chart ~/lightroom
uv run image-roll lut convert ~/lightroom-exports --out ~/luts
```

1. Each folder that holds `image-roll-chart.tif` becomes `<folder name>.cube`. A folder without one is skipped and named. A chart that is refused is named, the others are converted, and the exit code is 1. A folder with a numbered chart beside the chart, such as `image-roll-chart-2.tif`, is refused, because the numbered one is probably newer.
2. The chart in `no-preset` is compared with the original. When it came back unchanged, the run says so.
3. When Lightroom changed it, by more than 1 at most or 0.2 on average (CIEDE2000), the run says by how much and writes nothing. Three ways on:
   - reset the chart in Lightroom and export every chart again, which is best
   - `--correct` takes the change out of each LUT. The result turns Lightroom's picture without the preset into its picture with it.
   - `--as-is` leaves the change in
4. **How `--correct` checks itself.** It finds, for each node of the table, the chart colour that Lightroom turned into it. The steps adjust to how steep the change is, so a change of two stops or a hard contrast curve is undone too. Then:
   - The nodes are sent forward through the change. The run prints the share that is visibly off (more than 1) and the worst error. More than 1% is refused: one layer of nodes on one side of the table is 1.6%, so below that only a part of the rim is affected, such as the darkest colours under lifted blacks. The message separates colours the change clipped or faded away, which are lost, from colours for which no way back was found.
   - The finished LUT is applied to the untouched chart and compared with the preset's chart. The run prints the largest error. When more than 0.1% of the colours are visibly off, the LUT is not written. That happens when the change clipped colours that the preset still tells apart.
5. The run prints how much each preset changes colours, and points out one that changes nothing.
6. A `.cube` file already there is kept, unless `--replace` is given. A file is written in one step. Two sources that would write the same file are refused, also when only letter case differs.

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

## 7. Libraries and sources

1. **tifffile** (BSD-3-Clause) reads and writes the TIFFs, because Pillow holds no 16-bit colour picture. It is Python only and needs numpy alone.
2. **colour-science** (BSD-3-Clause) is the reference in the tests, and not installed with the app.
3. The formats and formulas come from Adobe's *Cube LUT Specification 1.0*, Adobe's DNG SDK and Sharma, Wu and Dalal (2005) for CIEDE2000. No GPL code was used.
4. The labels in §2 were checked on 2026-12-23 against the text inside Lightroom Classic 16.1 and search extracts of Adobe's pages on [exporting](https://helpx.adobe.com/lightroom-classic/desktop/export-photos/exporting-photos-basic-workflow.html), [importing](https://helpx.adobe.com/lightroom-classic/desktop/import-photos/photo-video-import-options.html), [presets](https://helpx.adobe.com/lightroom-classic/desktop/process-and-develop-photos/apply-presets.html) and [Quick Develop](https://helpx.adobe.com/lightroom-classic/help/using-quick-develop-panel.html). The pages themselves refuse automated reading.
