# Fitting a preset's LUT and judging it

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-28 for §2 item 1 and §4.1 item 4 ([tests](../tests/lut/), and two of John's presets), and 2026-12-25 for the rest ([tests](../tests/lut/)), with §2 and §4 measured on 75 pairs of John's photos and Lightroom exports, and §7 on 17. The figures in §5.1 to §5.4 are from 2026-12-23, from public sample photos with the camera's own JPG in Lightroom's place. **Supersedes:** none. **Covers:** `fit.py`, `own_change.py`, `pair.py`, `pairs.py`, `groups.py`, `folder.py`, `exports.py`, `matching.py`, `validate.py` and `words.py` in `src/image_roll/lut/`.

> Purpose
>
> How image-roll learns to turn its render of a RAW file into what Lightroom makes of it with a
> preset, and how it measures the result. §1 and §2 are for whoever runs it. §5 says what a
> figure means and what a pass can hide. The rest is for an engineer.

## 1. The command

Export from Lightroom as [presets.md](presets.md) §2 says. Then:

```bash
image-roll render --from <raws>
image-roll lut fit <raws> <renders> <exports> --out <luts>
```

| Folder | What is in it |
| --- | --- |
| `<raws>` | the same copies of the RAW files that Lightroom exported, and no other RAW files. The chart may lie there |
| `<renders>` | image-roll's renders of them. `render --from` writes them to `renders-v1/outside/` in the preview cache ([render.md](render.md) §2) |
| `<exports>` | `lightroom-exports`, with one folder per preset and `no-preset` |
| `<luts>` | for the results: a LUT and its record per folder, and `report.json` (§6) |

1. `fit` handles every folder in one go. It fits, judges and writes the LUT of each preset, and the one of `no-preset`.
2. It only reads the first three folders, and refuses an `--out` inside one, by a link either. It needs no dataset, only the folders on one computer.
3. It exits 1 when something could not be judged, and names it. A preset that fails is a result, and exits 0.
4. A file that is there is replaced only with `--replace`.
5. `--correct` and `--as-is` say what to do when Lightroom changed the chart it exported with no preset ([presets.md](presets.md) §4).
6. `image-roll presets check` does the same on the server, for the app ([presets.md](presets.md) §7).

**What it takes**, measured on six folders of 15 photos with John's exports of 40 megapixels: 36 fits and 90 comparisons, without the renders.

| Where | Time | Peak memory of the process |
| --- | --- | --- |
| John's Mac, with other work on it | 591 s | 1089 MB |
| John's Mac, also with other work, before each photo had its own change (§4.3) | 492 s | 1115 MB |
| Linux on it, with 2 cores, 2200 MB and no swap, as on the guest, also before | 596 s | 619 MB, and nothing was killed |

- **Time.** Most of it is reading and reducing: 5 s for a render with its export, and 3 s for each other export of that photo. A fit takes 1 to 3 s, learning its rule 2 to 3 s more, and a comparison 1.5 s.
- **Disk.** The reduced pictures take 45 MB a photo while the command runs, so 680 MB for 15 photos. Those of the exports go after each preset.
- **Same figures.** Before each photo had its own change, the Mac, Linux and `presets check` gave the same two figures for all 90 photos.
- **On the guest,** whose cores are slower, a preset check took 4 to 5 minutes a folder of 15 photos, before each photo had its own change, and just under 4 with it ([runbook.md](runbook.md) §8). Both gave the same figures as the Mac for all 90 photos.

## 2. One LUT per preset, judged by the other photos

A LUT holds for one preset, one camera, by the make and model in the EXIF, and one render recipe with its engine version ([ADR-0037](adr/0037-one-lut-per-preset-judged-by-the-other-photos.md)).

1. **Where it starts.** With a preset, from the preset's chart. The fit then corrects what the chart gives, so a colour that no photo shows follows the chart. With no preset, from no change. So does a preset whose chart was spoilt by its own strong tone settings ([presets.md](presets.md) §3 item 8).
2. **Two files** belong together: `<preset>.<make>-<model>.<recipe>.cube` and the record beside it, with `.json` after the whole name. The record holds:
   - the preset, the camera, the recipe and the engine's version
   - the SHA-256 of the `.cube` file
   - the photos of the fit by group, each by name, checksum and capture time, and the photos left out
   - which colours the photos showed, and the remarks on the chart
   - the rule for each photo's own change before the LUT (§4.3), or that there is none
3. **What is refused:** a render by another recipe, a photo from another camera, photos of two cameras in one fit, one RAW file under two names, a LUT without its own record or with one of an earlier form, and a record that does not say whether there is a rule.
4. **The `.cube` file alone is not the whole preset** when there is a rule. A program that loads only the file leaves out the first step. The file says so in a comment at its head, and `fit` says so when it is done.

**Which photos judge.** A LUT says nothing about how good it is on a photo it was fitted to, or on another photo of the same scene. The rule looks at no picture and no result:

1. Photos taken within five minutes of one another are one scene. It is a chain: three photos four minutes apart are one.
2. The scenes are dealt into **five groups**, the one with the most photos first, and among equals the one with the lowest SHA-256. Each goes to the group with the fewest photos so far.
3. A group is judged by a LUT and a rule (§4.3) that were both learned from the other four. The code that compares refuses a LUT that saw the photo, or one taken within five minutes of it.
4. The LUT that is written is fitted to **all** photos. No photo is left to judge that one. Its figures are those of the five.
5. The groups are the same for every preset, also when an export is missing.

**At least five scenes** are needed, because each group needs one of its own. With fewer, a photo would be judged by a LUT that saw its scene, or by none. This also holds for the exports of one preset that can be used. Every photo must say when it was taken.

**How a photo's files are found:**

1. The render by the SHA-256 of the RAW file and the recipe. The export by the RAW file's name, without its extension. The preset by the name of the export's folder. Hidden files, whose names start with a dot, are skipped.
2. **Refused among the exports:** a second export of one photo, such as `DSCF0074-2.tif`, and an export whose EXIF names another camera or capture time.
3. **Named, and counted as not passing:** a picture in a preset's folder that matches no RAW file, such as `DSCF0074-Edit.tif` or a JPG, and a photo exported in another format. A chart is no photo, whatever its number.
4. **Named only:** a picture outside the presets' folders.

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

The correction is a table of 33 by 33 by 33 colours. It follows the photos, and is otherwise as smooth and as near to doing nothing as it can be. With a preset, chart and correction become one table with the chart's 64 steps a side.

1. **Left out as evidence**, and counted per photo:
   - a colour that differs from one beside it by more than 0.08, where a small shift would lie
   - a colour that is clipped in the render
   - an average of clipped and unclipped pixels in the export
2. **A colour that is clipped in the export** counts as "at least this bright". It pulls only when the LUT is on the wrong side of it.
3. **Every photo counts by its colours**, not by its pixels, so a large sky does not outvote a face. Evidence that disagrees with the rest loses its pull.
4. **Colours no photo showed.** A correction halves within 0.1 to 0.25 of the last evidence, on a scale from 0 to 1. From about 0.3 to 0.55 on it is near zero, and in some directions swings to the other side by up to a third.
5. **How well a known answer is found.** A made-up film look on the real photos' colours, judged on scenes the fit had not seen: median 0.07, 95th percentile 0.7 at most (CIEDE2000). The tests repeat this through noise, a 2-pixel shift and another lens correction.
6. **How much smoothness.** Strengths from 0.3 to 30 changed the mean of nine scenes' medians only from 2.11 to 2.32, so the number is not a sensitive one.
7. **How exactly it is solved.** Ten times as exact takes twice as long, and moves the photos' own colours by 0.004 on average and 0.2 at most (CIEDE2000).

### 4.1 Why the chart comes first

Three ways, on 15 photos with each of John's first five presets, in the five groups of §2. The renders are of the recipe before [ADR-0036](adr/0036-the-recipe-keeps-the-cameras-exposure-compensation.md), with their exposure corrected by calculation. The figure is how many times the mark of then, 2 and 5, a photo is at: the larger of median / 2 and 95th percentile / 5. The rule was written down before the first figure: the lower mean over all 75 pairs wins.

| Preset | The chart alone | The chart, then a correction | One change in the render's own colours, held to the chart |
| --- | --- | --- | --- |
| black and white, toned | 1.26 | 0.90 | **0.64** |
| colour, squeaky | 2.54 | **1.00** | 1.12 |
| colour, creamy | 2.21 | **0.92** | 1.04 |
| colour, cool | 2.55 | **1.05** | 1.26 |
| black and white, strong | 1.43 | **1.42** | 1.43 |
| **all 75 pairs** | 2.00 | **1.06** | 1.10 |
| photos that pass at 2 and 5 | 10 | 40 | 38 |

1. **The third way** keeps colours apart that the chart makes one grey. That helped one black and white preset much and the other hardly.
2. **The three colour presets are relatives**, and they decide the mean.
3. At 2 and 5, with 4 and 10 for a bad fail, none of the five presets passes on these renders.
4. **Without the chart** the photos' own colours come out as well. On 2026-12-28 two presets with very strong tone settings were fitted both ways: 1 and 8 of 15 photos did not pass with the chart, and 1 and 7 without. What is lost is the colours that no photo shows: the first preset's LUT changes very vivid colours by 3.8 (CIEDE2000, median) without the chart and by 9.7 with it ([ADR-0052](adr/0052-a-preset-can-do-without-its-chart.md)).

### 4.2 John's first five presets on the present recipe

Measured on 2026-12-25 on John's Mac, on 15 photos each, after the limits of §5 were set, and with each photo's own change (§4.3). The figures are the middle one of the 15 photos.

| Folder | Median | 95th percentile | Photos that fail, of 15 | Verdict |
| --- | --- | --- | --- | --- |
| `no-preset` | 1.1 | 3.1 | 0 | passes |
| black and white, toned | 1.4 | 3.7 | 0 | passes |
| colour, creamy | 1.5 | 4.0 | 0 | passes |
| colour, squeaky | 1.4 | 4.1 | 1 | passes |
| colour, cool | 1.7 | 4.7 | 0 | passes |
| black and white, strong | 1.1 | 6.1 | 2 | passes |

1. **The strong one passes with little to spare.** Its two photos that fail are at 8.5 and 8.8 in their worst spots, where 8 is allowed. Three others are at 7.0 to 7.6. One more photo may fail, and two more would fail the preset.
2. **Every preset carries the remark** that its settings depend on what lies round a colour ([presets.md](presets.md) §3 item 5).

### 4.3 Each photo's own change

A LUT does the same to every photo. Lightroom's Highlights and Shadows do not: how much they do to a colour depends on the photo it is in. Most of what that leaves is a change of the whole photo's exposure and contrast. So each photo gets such a change before the LUT ([ADR-0038](adr/0038-each-photo-gets-its-own-change-before-the-lut.md)).

1. **The change** is exposure in stops, in linear light, and then contrast, as a factor about an encoded value of 0.45. It does the same to each channel.
2. **What tells how large it is:** two figures of the render, so a photo to come needs no export. The first is the brightness that a quarter of the photo is over, in stops. The second is the standard deviation of the brightness, in stops too.
3. **A full picture and its reduced form give the same figures**, because both are averaged to about 1,000 pixels first. On 17 real renders the two lay within 0.00001 stops, and the tests allow 0.001.
4. **How the rule is learned.** Four rounds, each with these steps:
   - fit a LUT with the changes that the rule makes so far
   - look up, for each photo, the change that brings that LUT's result closest to the export
   - fit the rule to those changes, held back toward doing nothing

   The LUT that is kept, or that judges, is then fitted once more with the rule's changes made. What all photos need alike is left to the LUT.
5. **The bounds.** A change stays within 0.6 stops either way and a contrast of 0.7 to 1.4. The best changes for the 75 pairs of a photo and a preset went from -0.40 to +0.56 stops and from 0.83 to 1.38. The bounds hold these, and are as wide both ways. The search itself goes further, to 0.9 stops and from 0.48 to 1.67, so that it never takes its own edge for what a photo needs. A photo unlike all of the fit gets a change at a bound at most.
6. **Six scenes.** Three numbers stand behind the exposure: what each figure adds, and what all photos need alike, which goes into the LUT. The same holds for the contrast. Each fit needs twice as many scenes as that. When one of the five fits has fewer, the folder gets no rule at all, and its photos go to the LUT as they are. `fit` and `presets check` say so, with the number of scenes and of photos without an export that can be used. A check that reuses all results of a folder doesn't say it again. A rule in the kept LUT alone would be one that no photo judged.
7. **Learning is done on less.** The rounds use tables of 17 steps in place of 33, and 1,000 places a photo in place of 4,000. A fold then learns in 2.9 s in place of 12.4 s. Over 90 comparisons that moved no median by more than 0.16, no 95th percentile by more than 0.19, and no photo to the other side of a limit. Tables of 9 steps moved a median by 0.35, so they are not used.

**What it does to John's 15 photos**, each judged by the other groups. The mean says how many times the limits of §5 a photo is at: the larger of median / 3 and 95th percentile / 8.

| Folder | Photos that fail, without and with | Highest median | Highest 95th percentile | Mean |
| --- | --- | --- | --- | --- |
| `no-preset` | 0, 0 | 2.1, 2.0 | 4.3, 4.3 | 0.43, 0.43 |
| black and white, toned | 0, 0 | 2.6, 3.0 | 8.0, 7.5 | 0.57, **0.60** |
| colour, creamy | 0, 0 | 2.6, 2.2 | 5.5, 4.3 | 0.56, 0.53 |
| colour, squeaky | 1, 1 | 3.8, 3.3 | 7.1, 6.3 | 0.62, 0.60 |
| colour, cool | 0, 0 | 2.9, 2.4 | 6.0, 5.7 | 0.65, 0.62 |
| black and white, strong | **4, 2** | 4.3, 2.8 | 13.5, 8.8 | 0.88, 0.79 |

- **How large the changes were:** from -0.33 to +0.38 stops and from 0.84 to 1.19 in contrast, so no photo reached a bound. With no preset they were 0.04 stops at most.
- **Not every photo gains.** With the strong preset one photo went from 0.9 and 4.5 to 2.7 and 8.5, and so from a pass to a fail. The rule made it 0.33 stops darker, which is too much. The toned one is a little worse on average.
- **What is left** is what a preset does to one place in a photo and not to another. No change of a whole photo can follow that.

**On other groups.** The method was chosen with the scenes dealt into five groups in three other ways. With the final code, 16 of those 225 pairs fail without a change, 11 with a rule on the first figure alone and 4 with a rule on both. The means are 0.67, 0.62 and 0.63, so the second figure helps the photos that are furthest off and costs the others a little. The strong preset fails 1 photo each time with the rule, and 4 without.

### 4.4 What was tried and left out

On 2026-12-25 two larger changes were tried in place of §4.3's, or beside it: a local step, and other forms of the change of the whole photo. Neither is built ([ADR-0040](adr/0040-no-local-step-and-no-automatic-black-and-white-points.md)).

**How they were judged.** The same 15 photos and five presets, dealt into groups in three ways, so 225 pairs. Each pair was judged by a LUT and a rule that saw nothing of its group. "Known" is the mean on the photos that the fit did see. The trial had its own code, which gives 3 failures for the present method where the final code of §4.3 gives 4.

| Change before the LUT | Fail | Mean | Known | Worst photo |
| --- | --- | --- | --- | --- |
| none | 15 | 0.670 | 0.616 | 1.72 |
| **exposure and contrast, two figures (in use)** | **3** | 0.632 | 0.569 | 1.09 |
| the same, told from five percentiles | 9 | 0.638 | 0.546 | 1.20 |
| black and white points, two figures | 3 | 0.630 | 0.568 | 1.19 |
| black and white points, told from the 2nd and 98th percentiles | 22 | 0.702 | 0.593 | 1.97 |
| a curve of 3 points, two figures | 0 | 0.627 | 0.565 | 1.00 |
| a curve of 5 points, told from five percentiles | 4 | 0.628 | 0.537 | 1.11 |
| exposure and contrast, and a local step | 3 | 0.623 | 0.558 | 1.11 |

**Black and white points set by the app.**

1. **The ends of a photo do not tell where its points belong.** Told from the darkest and lightest 2%, they fail seven times as often as the present rule. For the strong preset that is worse than no change at all: 19 failures against 12.
2. **Told from the two figures in use, they do as well as exposure and contrast**, and no better.
3. **More figures of a photo learn the photos by heart.** Five percentiles bring the known photos closer (0.546 against 0.569) and fail three times as often on the others. With 9 scenes there is no room for more.
4. **The 3-point curve fails least and is not proven.** Its fewer failures are one photo with the strong preset, which stood just over the limit: its 95th percentile goes from between 8.3 and 8.7 to between 7.4 and 8.1. The mean gets better for all five presets, but by 0.003 only, with a standard error of 0.003 between scenes. That was measured on five other ways to deal the groups.

**A local step.** It makes dark areas and light areas lighter or darker, by the brightness of the area around a pixel, taken with an edge-keeping filter. The preset's own Shadows and Highlights set which way and how much.

1. **Little of what is left follows the brightness of the area.** With the best table a photo could have by itself, the strong preset still has a 95th percentile of 3.21 on average. Knowing the area's brightness brings that to 2.82, and a mirrored picture of the areas, which should tell nothing, to 3.06. So about 0.25 is real there. A looser filter, or several sizes of area together, bring it to 0.55 at most. What causes the rest is not known.
2. **It moves differences more than it removes them.** Over all five presets, two gain on average (0.78 to 0.72 and 0.59 to 0.57) and three lose a little (0.01 to 0.02). For the strong preset the 95th percentile goes from 6.22 to 5.70 on average, and the median from 1.37 to 1.45.
   - Of its two photos over the limits, one gets clearly better in every way to deal the groups (7.8 to 6.4 in most).
   - The other gets worse in most of them (8.5 to 8.9).
   - With the groups in use both pass, with 7.2 and 7.9. The other groupings do not bear that out: 3 pairs fail with the step and 3 without.
3. **The strength matters.** At one and a half times the preset's own settings 10 pairs fail, and at twice 79.
4. **No halos were seen** in three crops at full size: a sign, the edge of a shadow, and hair against dark trees. On a made-up edge the largest error was 0.13 stops with the setting used. A looser one, which keeps edges less, gave up to 0.37.
5. **It costs memory and simplicity.** One photo of 40 MP takes 2.2 s and 966 MB, against 392 MB before the step. A preset would no longer be a table and a rule: the fit, the check, the previews and the render would all need the picture's layout.

**What could change this.** The groups were dealt anew, but always from the same 15 photos and 9 scenes, and only one form of local step was tried. Exports of more scenes would be a real test. The strong preset by itself is where a local step is most worth another look.

## 5. What is measured

**What is compared:** the render with its own change and then the LUT on it, beside Lightroom's export. Both pictures are reduced to about 1,920 pixels on the long side when they are read, the change and the LUT are applied, and then both are laid on one another and averaged by 2 again, as in §3.

**What is left out:**

- the outer 1% of the long side along each border, which is about 5% of a photo
- pixels inside that frame that the export does not have, once it is laid on the render. A photo that lacks more than 1% this way is not judged. Real pairs lack none, because they move by less than the frame is wide.

Everything else counts: edges, clipped places and colours the fit never saw. `judged` in the report file says which share of the photo that was.

**The limits** are in one place, `PASS_MARK`, `BADLY` and `ONE_IN` in `validate.py`. They are in CIEDE2000. A figure is rounded once, to the one decimal that is shown, and that decimal is judged. A difference shows from about 1.

| Limit | Median | 95th percentile |
| --- | --- | --- |
| a photo **passes** at or under both | 3 | 8 |
| a photo **fails badly** over either | 6 | 16 |

Every stored result names the limits it was judged by. A change of one makes the older results unreadable, and the next check judges again.

**The verdict on a preset:**

1. It **passes** when at most **one photo in five** does not pass, rounded down, and none fails badly. Of 15 photos 3 may fail, of 14 only 2.
2. A photo that cannot be compared, or whose export is missing, counts as one that does not pass. So does a file in the folder that belongs to no photo.
3. While photos are still to be judged there is no verdict, unless they can no longer change it.
4. When no photo at all was compared there is no verdict either, and the reason stands in its place.

**Per photo** the report gives the two figures, the photo's own change (§4.3), the two figures before the fit (with the chart alone, or with no LUT for `no-preset`, and without the change), the kinds of colour with the direction each is off, and the worst place.

**Why a photo fails** is told apart:

| The report says | It means |
| --- | --- |
| a LUT could do better, more photos would help | the fit had not seen these colours |
| the other photos show these colours and ask for something else | the preset treats a colour by what lies round it, or this photo was exposed or developed in another way |
| broad areas pass | noise or fine detail |
| no LUT could make this photo pass | dark corners, a local change |

**What the reductions do to the figures:**

- **The size that is compared flatters a little.** The same good pair at averages of 4, 8, 16 and 32 pixels a side: 1.96 and 5.06, **1.52 and 4.22**, 1.29 and 3.80, 1.17 and 3.60. Smaller averages would mostly measure noise and the two programs' sharpness.
- **Applying the change and the LUT after the first reduction** matters little for most photos and more for a few. Measured on 2026-12-25 on all 90 pairs, with the kept LUTs and rules, beside applying both to all 40 megapixels:
  - **The median** moved by 0.06 or less for most, and came out too low by 0.30 at most.
  - **The 95th percentile** moved by 0.06 in the middle case. It came out too low by more than 0.3 on 14 of the 90 pairs, by more than 1 on 4, and by 2.6 at most: 3.7 in place of 6.3.
  - **No photo changed sides** at the limits above. All of the largest gaps are with the colour presets, on the same few photos. Why those is not known.
  - **Each photo's own change is not the cause.** With the LUTs from before it, the largest gap was 2.8. An earlier measurement, on renders of the older recipe, found 0.38 at most.
  - **It costs** 0.2 to 1 second a photo in place of 5 to 10.
  - **Heavy noise can flatter the score**, because the reduction averages it away before the LUT sees it. With made-up noise and a hard curve the median came out too low by up to 0.19 at 2% noise a pixel, and by up to 0.38 at 5%. A score near the pass mark on a very noisy photo is worth a look by eye.

### 5.1 What damage gives

The figures are of 2026-12-23. The verdicts are those of the limits above. Measured on two photos with a good match, at 1.1 and 2.9 and at 0.8 and 3.2:

| Damage | Figures | Verdict |
| --- | --- | --- |
| no LUT at all | 4.3 and 6.3, 4.6 and 6.3 | fails |
| a LUT for another look | 2.9 and 10.1, 5.2 and 9.8 | fails |
| 0.3 stops darker | 4.1 and 5.3, 4.4 and 5.3 | fails |
| the reds, 13% of the photo, half as colourful | 95th percentile 8.5 | fails |
| the blues, 9% of the photo, turned into another colour | 95th percentile 12.8 | fails |
| a tenth of the photo 0.7 stops darker | 95th percentile 9.5 and 5.9 | fails on one photo, and passes with a warning on the other |
| corners 1 stop darker | not written down | failed at the limits of then, 2 and 5. Not judged at those of now |

### 5.2 What passes and a person would see

A 95th percentile cannot see what covers less than 5% of a photo. A face can be smaller than that.

1. **"Look at it".** A photo that passes is still marked `look` when a place a sixteenth of the long side wide, or a kind of colour on 1% of the photo or more, is off by more than 5.
2. **Passes, and is marked:** a square of 2% or 4.5% of the photo 0.7 stops darker, and oranges and skin on 1.3% of the photo in a wrong colour.
3. **A mild look can be missing altogether.** On a drawn scene, a soft film look that was not applied at all gives 2.7 and 4.9. That passes, and is marked. The limits follow John's eye, which found such differences close enough.
4. **Passes, and is not marked:**
   - oranges and skin on 1.3% of the photo half as colourful (off by 4.8)
   - blues on 9% of the photo half as colourful (off by 4.3)
   - greens on 0.7% of the photo turned into another colour
   - the whole photo 0.1 stops darker, or slightly bluer
5. So a pass is a reason to look at the pictures beside each other, not a reason to skip that.

### 5.3 Noise

The recipe has no noise reduction, and the exports have it off. Measured with simulated sensor noise on an X100VI photo, developed by darktable and by LibRaw:

| ISO | A good match, noise in both | The LUT fitted to the noisy pair, judged on the clean photo |
| --- | --- | --- |
| base | 1.5 and 4.2 | 1.5 |
| 1600 | 1.9 and 4.3 | 1.5 |
| 6400 | 2.5 and 5.6 | 1.6 |
| 12800 | 3.1 and 6.9 | 2.2 |

1. **The fit** is hardly bent up to ISO 6400, and visibly at 12800.
2. **The figures** are: from about ISO 12800 a good match can fail on noise alone, and at 6400 little room is left. The averages of 8 by 8 pixels do not remove enough of it.
3. The verdict stays strict, and the reasons say "broad areas pass".
4. So use photos at ISO 1600 or lower.

### 5.4 How little a few photos prove

1. A figure holds for the scenes it was measured on. John's 15 photos show 9 scenes.
2. **The rule for each photo's own change** (§4.3) stands on even less: four slopes from 9 scenes of one camera. That it was chosen on these photos makes its figures look better than they would on others. More scenes, above all dark and very contrasty ones, are what would show its worth.
3. A pass says that four in five photos like these come close. It allows a photo that is visibly off, and the page shows which.
4. The three public X100VI samples show one scene. Fitted to two and judged on the third, they gave 1.1 and 2.5 against the camera's JPG. That is why no scene may be on both sides.
5. Nine scenes from several Fujifilm cameras, each judged by a LUT fitted to the other eight, against the cameras' JPGs: medians from 1.1 to 5.2, 95th percentiles from 2.3 to 17. The camera's JPG is not Lightroom. Its processing also changes a photo locally, which a LUT cannot follow.

## 6. The report file

| Field | Holds |
| --- | --- |
| `format` | 3 |
| `limits` | `typical` and `worst` of a pass, the same under `badly`, and `one_in` |
| `frame_left_out` | the border left out, as a share of the long side |
| `camera`, `recipe`, `engine_version` | what the LUTs hold for |
| `groups` | the photos' names, by group |
| `presets[]` | `preset` (`null` for `no-preset`), `verdict` (`passes`, `fails` or `null`), `count`, `not_passing`, `may_fail`, `remarks`, `photos`, and `unjudged`: each photo or file without figures by `name`, and the `reason` |
| `presets[].photos[]` | `name`, `sha256`, `passes`, `badly`, `look`, `reasons`, and the fields below |
| `score`, `chart_alone` | `median` and `p95` on one decimal, with the LUT, and before the fit |
| `change` | the photo's own change before the LUT, on two decimals: `stops`, and `contrast` as a factor. 0 and 1 are no change |
| `best_lut` | the same if every colour had the best answer one LUT can give in this photo, after its own change |
| `broad` | the same for averages eight times as wide, where noise is gone |
| `judged` | the share of the photo that was compared (§5) |
| `covered` | the share of the photo whose colours, after its own change, the fit had seen |
| `kinds[]` | `name`, `share`, `median` and `direction`, such as "darker and bluer" |
| `worst_spot` | its middle, `across` and `down`, and its `side`, as shares of the photo, and its `mean` difference |
| `not_judged` | files that are in no preset's folder |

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
