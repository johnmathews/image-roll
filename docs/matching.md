# The matching LUT and the closeness report

**Status:** active. **Last updated:** 2026-12-25. **Last verified:** 2026-12-25 for §7, on 17 Lightroom exports; 2026-12-23 for the rest ([tests](../tests/lut/), and the figures below, measured on public sample photos with the camera's own JPG in Lightroom's place). The first real presets do not pass with this method, and it is about to change ([journal](../journal/261225-first-real-presets.md)). **Supersedes:** none. **Covers:** `fit.py`, `pair.py`, `matching.py`, `validate.py` and `words.py` in `src/image_roll/lut/`.

> Purpose
>
> How image-roll learns to turn its render of a RAW file into Lightroom's, and how it measures
> the result. §1 and §2 are for whoever runs it. §5 says what a figure means and what a pass
> can hide. The rest is for an engineer.

## 1. The commands

Export from Lightroom as [presets.md](presets.md) §2 says. Then:

```bash
image-roll render --from <raws>
image-roll lut fit <raws> <renders> <exports> --out <luts>
image-roll lut convert <exports> --out <presets>
image-roll lut report <raws> <renders> <exports> --match <luts>/<camera>.<recipe>.cube --presets <presets> --out report.json
```

| Folder | What is in it |
| --- | --- |
| `<raws>` | the same copies of the RAW files that Lightroom exported, and no other RAW files. The chart may lie there |
| `<renders>` | image-roll's renders of them. `render --from` writes them to `renders-v1/outside/` in the preview cache ([render.md](render.md) §2) |
| `<exports>` | `lightroom-exports`, with one folder per preset and `no-preset` |

1. `lut` commands only read these folders, and refuse an `--out` inside one, by a link either. They need no dataset, only all three folders on one computer.
2. `fit` keeps a third of the photos out of the fit. `report` judges on those only.
3. `fit` exits 1 when a photo could not be used, or when a file among the presets' exports matches no RAW file. It names them, and fits the LUT to the rest.
4. `report` exits 1 when something could not be judged, also when the preset fails already. A preset that fails with every photo judged is a result, and exits 0.
5. A file that is there is replaced only with `--replace`. `report` never writes over a LUT's record.
6. Fifteen pairs of 40 megapixels, on two cores of a container limited to 700 MB: `fit` took 4 minutes and peaked at 597 MB, `report` under a minute and 500 MB. One full-size picture is in memory at a time.

## 2. What a matching LUT holds for

One camera, by the make and model in the EXIF, and one render recipe with its engine version ([ADR-0034](adr/0034-a-matching-lut-is-judged-on-photos-it-has-not-seen.md)).

1. **Two files** belong together: `<make>-<model>.<recipe>.cube` and the record beside it, `<the same>.cube.json`. The record holds:
   - the camera, the recipe and the engine's version
   - the SHA-256 of the `.cube` file
   - the photos of the fit and the photos held out, by name, checksum and capture time, and which of them had an export with a preset
   - which colours the photos of the fit showed
2. **What is refused:** a render by another recipe, a photo from another camera, photos of two cameras in one fit, one RAW file under two names, and a LUT without its own record.
3. **How a photo's files are found.** The render by the SHA-256 of the RAW file and the recipe. The export by the RAW file's name, without its extension. The preset by the name of the export's folder. Hidden files, whose names start with a dot, are skipped.
4. **What is refused among the exports:** a second export of one photo, such as `DSCF0074-2.tif`, and an export whose EXIF names another camera or capture time.
5. **What is named, and not used:** a TIFF among the exports that matches no RAW file, such as `DSCF0074-Edit.tif` or one outside the presets' folders, and a photo exported in another format.
6. **Which photos are held out.** The rule looks at no picture and no result, and the fit never opens an export it holds out:
   - every photo that was exported with a preset too
   - then the photos with the lowest SHA-256 of the RAW file, until a third is reached

## 3. How two pictures are laid on one another

Two programs do not put a photo's pixels in the same places: the crop and the lens table differ.

1. Both pictures are averaged to about 1,920 pixels on the long side (4 by 4 pixels of a 40-megapixel photo).
2. The shift is measured in patches of 128 by 128, on contrast, so another look does not matter.
3. One smooth movement is fitted to the patches: a shift, a stretch and the bend of a lens. The bend may have another centre than the middle of the picture (see below).
4. The export is moved by it. Both are then averaged by 2 again. **Colours are compared at about 1,000 pixels on the long side**, where one pixel is the average of 8 by 8 pixels of a 40-megapixel photo.
5. The outer 1% of the long side is left out along every border.
6. Both pictures are averaged by the render's step, so a pixel more or less in the export changes nothing.

**A pair is refused** when:

- the sizes differ by more than 1.5%, or one picture is on its side
- fewer than 65% of the patches look alike: another photo, a mirror image or half a turn
- the patches are still off by more than 0.6 pixels after the movement, or it is larger than 3%
- the photo shows too little detail to measure by

Measured, in pixels of the full-size photo, where the limit of 0.6 is 2.4 pixels at 40 megapixels:

| Pairs | Largest movement | Still off after it | Patches alike |
| --- | --- | --- | --- |
| 16 real renders, each with its own camera JPG | 0.5 to 13.2 | 0.1 to 0.9 | 75 to 100% |
| 4 renders with a neighbouring photo that shows the same thing | | 6.4 to 9.8 | |
| 12 renders with another photo of the series | | | 0 to 7% |
| 14 X100VI renders at 23 mm, each with 6 Lightroom exports | 0.7 to 2.8 | 0.1 to 0.3 | 95 to 100% |
| 1 X100VI render at 19 mm (wide conversion lens), with 6 Lightroom exports | 16.0 | 0.6 | 100% |
| 260 pairs of a render and the Lightroom export of another photo, 60 of them from one scene | | | 0%, or one is on its side |

The tool accepted every right pair and refused every wrong one. The first three rows were measured before the bend could have another centre, and not again since.

**A bend about another centre.** With the wide conversion lens, Lightroom takes the bend out about a point 1.1% of the width and 0.7% of the height off the middle. The point is in the export's own lens data (`PerspectiveModelImageXCenter` and `YCenter`). darktable bends about the middle, and its render lies within 0.6 pixels of the camera's JPG.

- Without this term, places in that photo were 2.7 pixels off and the tool refused it. The lens data alone, with no bend fitted, explains more than half of that.
- The term adds two numbers to the movement, how far the centre lies across and down. A bend that grows faster toward the corners does not help: 2.5 pixels are left.
- It is used only when it leaves less, so no pair lies worse than before.
- It is pulled toward zero about as hard as one patch pulls the other way. Patches in one corner then make up no bend elsewhere.

**It is looked for only when the photo as a whole lies within 2 averaged pixels**, 8 at 40 megapixels. Turning the camera a little between two photos bends the picture in nearly the same way, and moves all of it about ten times as far. No real wrong pair here tests this, because their patches do not look alike. Modelled ones do, with the camera turned by 16 to 25 averaged pixels: 3 to 5% are accepted without the term, 98% with it, and no more than without it once the limit of 2 applies. The 19 mm photo lies within 0.6 averaged pixels.

**What it can miss:** a photo with the wide conversion lens whose export also lies more than 2 averaged pixels aside is refused, as before.

## 4. The fit

The LUT is a table of 33 by 33 by 33 colours. It follows the photos, and is otherwise as smooth and as near to doing nothing as it can be.

1. **Left out as evidence**, and counted per photo:
   - a colour that differs from one beside it by more than 0.08, where a small shift would lie
   - a colour that is clipped in the render
   - an average of clipped and unclipped pixels in the export
2. **A colour that is clipped in the export** counts as "at least this bright". It pulls only when the LUT is on the wrong side of it.
3. **Every photo counts by its colours**, not by its pixels, so a large sky does not outvote a face. Evidence that disagrees with the rest loses its pull.
4. **Colours no photo showed.** A change halves within 0.1 to 0.25 of the last evidence, on a scale from 0 to 1. From about 0.3 to 0.55 on it is near zero, and in some directions swings to the other side by up to a third.
5. **Photos that disagree.** `fit` fits the others without each photo in turn, and names a photo that is off by more than 4 from what they say. Eight ordinary photos were at 1.1 to 3.4. Two whose exposure the camera and darktable read differently were at 9 and 18. Take such a photo out and fit again.
6. **How well a known answer is found.** A made-up film look on the real photos' colours, judged on scenes the fit had not seen: median 0.07, 95th percentile 0.7 at most (CIEDE2000). The tests repeat this through noise, a 2-pixel shift and another lens correction.
7. **How much smoothness.** Strengths from 0.3 to 30 changed the mean of nine scenes' medians only from 2.11 to 2.32, so the number is not a sensitive one.

## 5. What the report measures

**What is compared:** the render with the matching LUT, and then the preset's LUT, beside Lightroom's export. The LUTs are applied to every pixel of the full-size render. Then both pictures are reduced and laid on one another as in §3.

**What is left out:**

- the outer 1% of the long side along each border, which is about 5% of a photo
- pixels inside that frame that the export does not have, once it is laid on the render. A photo that lacks more than 1% this way is not judged. Real pairs lack none, because they move by less than the frame is wide.

Everything else counts: edges, clipped places and colours the fit never saw. `judged` in the report file says which share of the photo that was.

**The pass mark**, `PASS_MARK` in `validate.py`: a median of 2 or less and a 95th percentile of 5 or less, in CIEDE2000, on the one decimal that is shown. A difference shows from about 1.

1. **Per preset** the verdict is one of:
   - `fails`: one photo is over the pass mark
   - `undecided`: no photo fails, and one could not be judged
   - `passes`: every photo known to belong to it was judged and meets it
2. **Which photos belong to a preset:** those that any preset has an export of now, or had when the LUT was fitted. One that is missing, or a file that matches no photo, leaves the verdict open.
3. **What the report cannot know:** that a photo was never exported with any preset. So it names the photos a pass rests on, and says when that is only one.
4. **Per photo** the report gives the two figures, the same without the matching LUT, the kinds of colour with the direction each is off, and the worst place.
5. **Why a photo fails** is told apart:

| The report says | It means |
| --- | --- |
| a LUT could do better, more photos would help | the fit had not seen these colours |
| the photos of the fit ask for something else | look at the photos `fit` named |
| it is the preset's own LUT that is off | the photo passes with no preset: export the preset's chart again and convert it |
| broad areas pass | noise or fine detail |
| no LUT could make this photo pass | dark corners, a local change |

**The reduction flatters a little.** The same good pair at averages of 4, 8, 16 and 32 pixels a side: 1.96 and 5.06, **1.52 and 4.22**, 1.29 and 3.80, 1.17 and 3.60. Smaller averages would mostly measure noise and the two programs' sharpness.

### 5.1 What must fail, and does

Measured on two held-out photos with a good match, at 1.1 and 2.9 and at 0.8 and 3.2:

| Damage | Figures | Verdict |
| --- | --- | --- |
| the matching LUT left out | 4.3 and 6.3, 4.6 and 6.3 | fails |
| a LUT for another look | 2.9 and 10.1, 5.2 and 9.8 | fails |
| 0.3 stops darker | 4.1 and 5.3, 4.4 and 5.3 | fails |
| the reds, 13% of the photo, half as colourful | 95th percentile 8.5 | fails |
| the blues, 9% of the photo, turned into another colour | 95th percentile 12.8 | fails |
| a tenth of the photo 0.7 stops darker | 95th percentile 9.5 and 5.9 | fails |
| corners 1 stop darker | | fails |

### 5.2 What passes and a person would see

A 95th percentile cannot see what covers less than 5% of a photo. A face can be smaller than that.

1. **"Look at it".** A photo that passes is still marked `look` when a place a sixteenth of the long side wide, or a kind of colour on 1% of the photo or more, is off by more than 5.
2. **Passes, and is marked:** a square of 2% or 4.5% of the photo 0.7 stops darker, and oranges and skin on 1.3% of the photo in a wrong colour.
3. **Passes, and is not marked:**
   - oranges and skin on 1.3% of the photo half as colourful (off by 4.8)
   - blues on 9% of the photo half as colourful (off by 4.3)
   - greens on 0.7% of the photo turned into another colour
   - the whole photo 0.1 stops darker, or slightly bluer
4. So a pass is a reason to look at the pictures beside each other, not a reason to skip that.

### 5.3 Noise

The recipe has no noise reduction, and the exports have it off. Measured with simulated sensor noise on an X100VI photo, developed by darktable and by LibRaw:

| ISO | A good match, noise in both | The LUT fitted to the noisy pair, judged on the clean photo |
| --- | --- | --- |
| base | 1.5 and 4.2 | 1.5 |
| 1600 | 1.9 and 4.3 | 1.5 |
| 6400 | 2.5 and 5.6 | 1.6 |
| 12800 | 3.1 and 6.9 | 2.2 |

1. **The fit** is hardly bent up to ISO 6400, and visibly at 12800.
2. **The figures** are: from about ISO 6400 a good match can fail on noise alone. The averages of 8 by 8 pixels do not remove enough of it.
3. The verdict stays strict, and the reasons say "broad areas pass".
4. So use photos at ISO 1600 or lower to fit and judge a matching LUT.

### 5.4 How little a few photos prove

1. A figure holds for the scenes it was measured on. The report says when a held-out photo was taken within five minutes of one in the fit.
2. The three public X100VI samples show one scene. Fitted to two and judged on the third, they give 1.1 and 2.5 against the camera's JPG. The fit had seen that scene, and 6% of the colour space.
3. Nine scenes from several Fujifilm cameras, each judged by a LUT fitted to the other eight, again against the cameras' JPGs: medians from 1.1 to 5.2, 95th percentiles from 2.3 to 17. The worst is a photo with exposure compensation (§7).
4. The camera's JPG is not Lightroom. Its processing also changes a photo locally, which a LUT cannot follow.

## 6. The report file

| Field | Holds |
| --- | --- |
| `format` | 1 |
| `camera`, `recipe`, `engine_version` | what the LUT holds for |
| `pass_mark`, `frame_left_out` | the limits and the border left out |
| `fitted`, `held_out`, `colours_covered` | the photos, and the share of the colour space the fit saw |
| `presets[]` | `preset` (`null` for the matching LUT alone), `verdict`, `reasons`, `photos`, and `unjudged`: each photo that could not be judged, and why |
| `presets[].photos[]` | `name`, `sha256`, `passes`, `look`, `reasons`, and the fields below |
| `score`, `without_matching` | `median` and `p95`, with the matching LUT and without it |
| `best_lut` | the same if every colour had the best answer one LUT can give in this photo |
| `broad` | the same for averages eight times as wide, where noise is gone |
| `judged` | the share of the photo that was compared (§5) |
| `covered` | the share of the photo whose colours the fit had seen |
| `kinds[]` | `name`, `share`, `median` and `direction`, such as "darker and bluer" |
| `worst_spot` | its middle, `across` and `down`, and its `side`, as shares of the photo, and its `mean` difference |
| `not_judged` | presets, folders and files that were left out as a whole, and why |

## 7. Exposure compensation and dynamic range

**A render keeps the exposure compensation set on the camera, as Lightroom does.** darktable would undo it, so the render stage takes it out of the copy darktable gets ([render.md](render.md) §3.1, [ADR-0036](adr/0036-the-recipe-keeps-the-cameras-exposure-compensation.md)).

How much brighter Lightroom's picture is than image-roll's render, in stops, measured on 2026-12-25 on 17 X100VI photos exported with no preset:

| Set on the camera | Photos | Recipe that undid it | Present recipe |
| --- | --- | --- | --- |
| 0 EV | 4 | 0.23 to 0.39 | the same |
| +0.33 EV | 11 | 0.55 to 0.76 | 0.10 to 0.41 |
| +1 EV, in colour | 1 | 1.56 | 0.17 |
| +1 EV, black and white with a red filter | 1 | 1.21 | -0.18 |

1. **The difference no longer grows with the setting,** so photos with different settings can go into one fit.
2. **What is left depends on the tones in the photo.** Lightroom is about 0.1 stops brighter in the shadows and 0.45 in the lighter middle tones. In each range of tones the colour photo at +1 EV lies within 0.06 stops of the middle photo at 0 EV. A LUT can hold such a difference.
3. The black and white photo says little: the camera's red filter changes its brightness.
4. **Not measured:** negative settings on this camera, and more than one colour photo at +1 EV.

**The dynamic-range mode** (DR200, DR400) is a similar case, and the recipe leaves it to darktable. darktable brightens such a photo when the file names the mode. All 17 photos above are DR400, and at 0 EV the two programs differ by a third of a stop, which a LUT can hold. A set that mixes modes has not been measured, so use one mode: the one the photos to be rendered have. One file that did not name its mode came out 1.2 stops darker than its JPG.
