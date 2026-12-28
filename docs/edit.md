# Editing one photo

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-28 for §1.1, §1.8, §1.9, §2 and §3 ([tests](../tests/web/test_edited.py)), 2026-12-26 for the rest ([tests](../tests/edit/), and the measurements in §1.6 and §1.7). **Supersedes:** none. **Covers:** `shape.py`, `reshape.py`, `place.py`, `exposure.py` and the cuts in `finish.py` in `src/image_roll/edit/`, `edited.py`, `picture.py`, `maker.py` and `auto_exposure.py` in `src/image_roll/web/`, `frontend/src/lib/shape.ts` and `crop.ts`.

> Purpose
>
> How an edit changes a photo. §1 is its shape: quarter turns, crop, straightening and perspective. The tones
> are in [presets.md](presets.md) §7.6. §2 is the picture with its edit that the contact sheet,
> the search, the shot view and the large view show. §3 is the exposure that the server works out. This document is for an engineer who draws the shape in
> the browser, makes the picture on the server or changes the maths.

## 1. The shape

The server cuts the pictures of §2 with it, and the Edit view ([frontend.md](frontend.md) §18) draws with it.

### 1.1 The fields

| Field | Values | Default |
| --- | --- | --- |
| `turn` | quarter turns clockwise, 0 to 3. The file is turned first (§1.9) | 0 |
| `straighten` | tenths of a degree, -150 to 150. Positive is clockwise | 0 |
| `vertical` | -100 to 100. Positive makes the top wider | 0 |
| `horizontal` | -100 to 100. Positive makes the right side taller | 0 |
| `crop` | null, or `left`, `top`, `width`, `height` in shares of the frame (§1.2), 0 to 1 | null |
| `ratio` | `free`, `original`, `3:2`, `4:3`, `1:1`, `16:9` | `original` |
| `ratio_turned` | true when the ratio lies the other way from the photo. In `free`, when the crop's own sides are swapped | false |
| `beyond_camera` | true when a hand drew the crop beyond the camera's own picture, on the RAW (§1.4) | false |

1. **`crop` is the crop as a hand drew it.** The crop on screen can be smaller (§1.4), and can have another ratio (§1.5).
2. **A null crop is the camera's whole picture,** in the ratio. On a RAW that holds more than its JPG, a crop of 0, 0, 1, 1 is larger, so the two must not be exchanged. `beyond_camera` is always false with it, and Python refuses true.
3. **A ratio lies as the photo does.** `3:2` on an upright photo is 2:3 until its sides are swapped. `original` is the camera's picture.
4. **With one file, a crop of 0, 0, 1, 1 alone is no edit.** It shows what a null crop does. The app no longer stores it, but it can be there from before 2026-12-26. That document stays as it is, and Edit opens it. The photo has no mark, no picture with its edit and no finished photo. `changes_the_photo` in `src/image_roll/finished/freeze.py` is the one rule for the server, and `tidy` in `frontend/src/lib/edit.ts` is the same for the browser. Beside a JPG or HEIC the crop of a whole RAW is an edit.

### 1.2 The frame

Everything holds for the photo **as it is seen**, upright, with y down. A file whose EXIF says that the camera was turned is turned first, and its size is the size after that. The browser does this by itself, `ImageOps.exif_transpose` does it on the server, and darktable does it for a render. A `turn` of the edit comes on top of that. **The frame, a place and every size given to `cut` are those before the edit's turn.** The rest of §1 holds for the photo as it is seen after it.

The **frame** is the picture of the shot's RAW, or of its only file ([ADR-0045](adr/0045-one-shape-in-the-raws-frame.md)). The camera's JPG or HEIC lies in the middle of it, as large as it fits. A file's **place** is the rectangle it takes in the frame:

| File | Place |
| --- | --- |
| the only file | the whole frame |
| the JPG or HEIC beside a RAW | `frame.camera` |
| the RAW | what §1.7 measured |

```python
frame = frame_of(raw_size, jpg_size)
on_the_jpg = cut(shape, jpg_size, frame, frame.camera)
on_the_raw = cut(shape, raw_size, frame, place)
picture = reshaped(finished_render, on_the_raw)
```

**Before the RAW is ready** a person can crop the JPG already. `edit.frame` in the API ([api.md](api.md) §4.20) says what to measure in, and the server's pictures take the same (`frame_of_shot`):

1. Once the RAW's reduced picture is there, only its size counts.
2. Until then, and again after the close, it is the size in the catalogue, turned by the RAW's EXIF orientation. exiftool gives it as `Composite:ImageSize`.
3. Without a size, the JPG is its own frame.

**Not measured:** whether the catalogue's size is the RAW's when the camera cut its JPG to 16:9 or 1:1. On an X100VI at 3:2 it is. If a camera gives the JPG's size there, a crop drawn before the RAW is ready moves when it comes. darktable could also cut by itself. No such file was at hand.

`frameOf` and `cut` in `shape.ts` are the same. `cut` gives the size of the result and its four corners in the file. It takes a frame and a place together or neither, so nobody leaves out a RAW's place by accident.

### 1.3 The straightening and the perspective

The maths works in a plane with the frame's centre at 0 and its corners at a distance of 1, so a slider means the same for each size, and for a lying and an upright photo.

1. **The straightening** turns the photo round the centre.
2. **The perspective** follows. `p = -0.4 horizontal / 100` and `q = 0.4 vertical / 100` give the depth of a point, `1 + p x + q y`. The point is stretched along the direction (p, q) by `sqrt(1 + 1.62² (p² + q²))` and divided by its depth. That is what aiming the camera elsewhere does, with a lens of 35 mm on full frame. It and the two sliders together reach any direction, so a wall comes out with square corners.
3. **The fit** makes the picture smaller, until the middles of the frame's four sides are inside it again. A crop can then reach the top of a tall building.

**The strength.** 100 is a camera aimed 33° off, and both sliders at 100 are 43°. No point can reach the horizon, whatever the photo's proportions. This is what stays of a 3:2 photo without a crop:

| Shape | Of the photo's area | Of its pixels |
| --- | --- | --- |
| Straighten 1° | 95% | 95% |
| Straighten 3° | 86% | 86% |
| Vertical 50 | 77% | 76% |
| Vertical 100 | 56% | 56% |
| Horizontal 100 | 46% | 51% |
| Vertical and Horizontal 100 | 65% | 52% |

### 1.4 No empty corners

`shown` gives the nearest crop to the asked one that lies inside the photo. Place and size are weighed together: a small crop moves, a large one shrinks, and the proportions stay.

1. **It comes back by itself.** The document keeps the asked crop, so turning the photo back gives the old size.
2. **It never jumps.** One step of a slider moved no edge by more than 3% of the frame, in 300 random shapes.
3. **It is the largest crop there is** for a photo that is only turned. With perspective it is within 1% of the largest for the photo's own ratio. For another ratio a larger one can lie at the photo's side, and `shown` stays near the middle.
4. **The result is whole pixels, inside the crop.** Edges are rounded inwards. Then 1:1 gets equal sides, and another ratio the nearest whole size that is no larger. An edge less than 0.0000015 of the frame off a whole pixel is on it, because the document has 6 decimals. A crop under a pixel gives one pixel.

**The JPG and the RAW mirror one another.** `beyond_camera` says which picture a crop has room in:

| `beyond_camera` | On the JPG | On the RAW |
| --- | --- | --- |
| false | inside the JPG's picture, turned with it | the same part |
| true | a free crop is cut at the JPG's edge. One in a ratio moves in and gets smaller, so it can show a strip that the RAW's crop leaves out. One with less than half of a side on the JPG moves in | inside the RAW's picture |

A crop beyond the JPG returns when the RAW does. A shot with one file has nothing beyond, so there the field stays false.

### 1.5 What a hand does to a crop

`crop.ts` has these. Each takes a shape and gives a new one. Only the browser needs them. `moved` and `dragged` take the shape from when the hand began, and the whole way since.

A hand has the room of the file it works on, and the crop on screen follows it at its own speed, at each turn, outwards and inwards. What happens to `beyond_camera`:

| What a person does | The field after it |
| --- | --- |
| moves or drags on the RAW | true when a corner lies outside the turned JPG, and false when all four are inside |
| moves or drags on the JPG | false. The crop on screen becomes the drawn one, so a part beyond the JPG is given up |
| chooses a ratio or `free`, or swaps | as it was. It says how much room the new ratio has |
| removes the crop, or resets | false |

| Function | Does |
| --- | --- |
| `moved` | moves the crop. At an edge it slides along |
| `dragged` | drags one of eight handles. In a ratio a corner holds the opposite corner, and a side holds the middle of the opposite side. No side gets under 8% of the frame |
| `withRatio` | changes the ratio, and leaves `crop` as it was drawn. `free` takes the crop with its ratio as the drawn one |
| `swapped` | swaps portrait and landscape: it turns `ratio_turned` over. Does nothing for 1:1 |
| `cssMatrix`, in `shape.ts` | the CSS transform that lays the uncropped file on its frame |

**A ratio is worked out from the drawn crop each time,** by `wanted`, in the browser and on the server. The crop gets the ratio with the same area and centre. Where that has no room it moves in, and then gets smaller. There is room up to the JPG's edge, or up to the frame's where `beyond_camera` is true.

What a person sees:

1. **Swapping twice gives back what was there.** A crop of a whole 3:2 photo is 44% of it upright, and all of it again after the second swap.
2. **So does a walk through the ratios,** 1:1 included.
3. **A hand ends that.** After a move or a drag, and after `free`, the crop on screen is the drawn one. A swap then starts from that size.

### 1.6 The picture on the server

`reshaped` makes the full picture, 16 bits a channel.

1. **A crop and quarter turns copy pixels.** Nothing is mixed.
2. **Straightening or a perspective** mixes each pixel from 6 by 6 others with a Lanczos kernel. Where the result is smaller than the photo the kernel gets wider, so that fine patterns fade and make no false ones.
3. **The kernel rings** a little beside a hard edge, and is cut at black and white.

The contrast that a pattern keeps when the photo is straightened by 3.3°:

| Pixels a wave | Lanczos | Mixing 2 by 2 |
| --- | --- | --- |
| 10 | 100% | 97% |
| 5 | 101% | 88% |
| 3.3 | 99% | 74% |
| 2.5 | 82% | 57% |

Where the result is 1.31 times smaller, a pattern of 0.48 waves a pixel is too fine for it. 12% of it stays, as a false pattern.

A picture of 7728 by 5152 pixels, on an Apple laptop with 2 threads:

| Shape | Time | Memory beyond the interpreter, with the input |
| --- | --- | --- |
| a crop alone | under 0.1 s | 464 MB at most |
| a quarter turn | 0.4 s | not measured |
| Straighten 0.1° | 8.4 s | 553 MB |
| Vertical 100 | 6.5 s | 466 MB |

On the guest it ran in the trial of 2026-12-26 ([runbook.md](runbook.md) §8), on one straightened portrait. This step alone was not timed there.

### 1.7 Where the RAW lies beside the JPG

`find_place` measures it from the two pictures, and `raw_in` gives the RAW's place in the frame.

1. **A camera crops and zooms about the middle.** So the search is for the size alone: 168 sizes, from a zoom of 5 to a picture 6% larger than the RAW. No make, model or zoom step is named.
2. **It works on a small picture,** 320 pixels on the long side, where the RAW's noise averages out. Contrast is evened out, and a part with no more in it than noise counts for little, so an empty sky says nothing.
3. **One movement of the whole picture is then measured,** at the same size: a shift, a size and a bend. A second measuring at 640 pixels gained less than a pixel of 7,728 on the real pairs, so there is none. A soft photo has too little detail in each part, and enough in all of them together.
4. **The result is a rectangle.** `off` says how far a point can still lie off, because two lens corrections bend a picture differently.

**It refuses,** with `PlaceError`:

| What it finds | The limit |
| --- | --- |
| two photos that differ, or too little detail to tell | a correlation under 0.5 |
| a picture beside the middle, as the next photo of a series is | 0.8% of a side |
| a picture that shows more than the RAW | 2% past an edge |
| two that bend differently | a point 0.4% of the long side off |

**Without a place the whole RAW is the frame,** on the server as in the Edit view (call 146 in [brand-design.md](brand-design.md)). The owner decided it on 2026-12-26. On the server `cut_of_raw` in `finish.py` is the one place that says so.

**A wrong place is never used.** It would show another part of the scene, and the sizes don't tell a zoom made in the camera. The render queue measures it on the RAW's reduced picture and the shot's preview ([render.md](render.md) §10.3 item 7), and the API gives the place, or the reason that there is none ([api.md](api.md) §4.21). A photo with no crop that is not straightened needs no place.

**It can't tell** two photos of a still scene where the camera moved by less than 0.8%, or two repeats of a pattern that lie as close.

Measured:

| Pairs | Edges, in pixels of 7,728 |
| --- | --- |
| 28 made-up ones: whole, 16:9 and a zoom of 2, with much sky, soft, dark, in fog, with noise | at most 1.2 off |
| 1 made-up one with a zoom of 1.4 and next to nothing in focus | 8 off |
| 1 with a zoom of 2 and next to nothing in focus, and 1 with only empty sky in the zoom | refused |
| 45 of two photos, and 15 of the next frame moved by 1%, 3% and 12% | all refused |
| 2 real ones from an X100VI, developed by Lightroom, and 10 with a crop or a zoom of 1.4 to 3 cut from their JPGs | at most 1.8 off |

The real JPGs are the ones inside the RAW files, 4,416 pixels wide. A zoom made by the camera itself, the recipe's darktable 5.8 and another camera have not been measured. It took about 2 s, and 410 MB beside two pictures of 7728 by 5152 pixels.

### 1.8 One set of cases

`tests/fixtures/shape-cases.json` holds 70 shapes with their sizes and corners. `shapeCases.spec.ts` makes it from the TypeScript and fails when it differs. `test_shape.py` holds the Python to it, within 0.01 pixels. After a wanted change of both, in `frontend/`:

```bash
npx vitest run src/__tests__/shapeCases.spec.ts --update
```

### 1.9 Quarter turns

[ADR-0053](adr/0053-a-turn-comes-before-the-rest-of-the-shape.md). `turned(shape, quarters)`, in `shape.py` and `shape.ts`, gives the shape whose picture is the same one turned clockwise. For one quarter:

| Field | After it |
| --- | --- |
| `turn` | one more, and 0 after 3 |
| `crop` | `left` is 1 - `top` - `height`, `top` is the old `left`, and the width and the height change places |
| `horizontal` | the old `vertical` |
| `vertical` | the old `horizontal`, with the other sign |
| the others | as they were |

1. **Four quarters give the same document,** and so the same version.
2. **`cut` works the picture out without the turn, and turns the result.** So the turned picture has the same pixels. In 450 pictures of random shapes not one tone differed. The tests allow 40 of 65,535, which the last digits of a place can make in the kernel.
3. **A file that somebody turned before gives the same picture** with the rest of the shape, but for a pixel at an edge.
4. **A person's hand works on the photo as it is seen.** `room`, `shown`, `wanted`, `withRatio`, `cssMatrix` and all of `crop.ts` take the frame and the place after the turn: `turnedFrame` and `turnedRect`, or `turnedLying` in `edit.ts` for both.
5. **A square photo lies on its side,** and stands after an odd number of quarters. So 3:2 turns with it.
6. **The finished photo is saved upright,** with an orientation of 1, so no viewer turns it again.
7. **"Reset crop" leaves the turn,** and the count of what is not saved has it as one change.

## 2. The photo with its edit, in the app

A shot with a saved edit is shown with it on the contact sheet, in a search, in the shot view and in the large view. The addresses and what a page is told are in [api.md](api.md) §4.5.1.

### 2.1 What it is made from

Files of the preview cache, and never an original:

| The edit reads ([catalogue.md](catalogue.md) §16.2 item 4) | Source | Steps |
| --- | --- | --- |
| the RAW | its reduced picture and the file beside it ([render.md](render.md) §10.3) | `edited`, then the shape |
| the JPG or HEIC | its 2048 px preview, turned into sRGB | `edited` where it has tones, then the shape |
| the RAW, which is not ready, and has no preset | the preview of the JPG or HEIC, or the RAW's own when it is alone | the same: the **quick version** |

The quick version shows an edit at once ([ADR-0054](adr/0054-an-exposure-on-request-and-a-quick-version.md)). It has the camera's look where the exact picture has the RAW's, so the colours differ a little. With a preset there is none: its LUT is fitted to renders, and the plain photo stays until the RAW is ready.

The black and white points start from the ends of the reduced picture, as in the browser. In the cases that hold the browser's drawing ([presets.md](presets.md) §7.6 item 9) the picture is at most 2 of 65,535 from the expected one, before it becomes a JPEG. A turned photo is a little sharper than on screen (§1.6).

### 2.2 The files

```
10_cull/previews/edited-v1/<roll>/<sha256 the edit belongs to>.<key>.thumb.jpg
10_cull/previews/edited-v1/<roll>/<sha256 the edit belongs to>.<key>.preview.jpg
```

1. **The key** is a hash of all the picture depends on: the document, the source file's time and size, what was measured with the RAW, the look, the LUT and the photo's own change. The address has it too, so an old picture is never shown for a new edit. A quick version has a key of its own, so it is never taken for the exact picture.
2. **Size.** With the sizes and JPEG qualities of the plain previews they take as much room as those: 270 to 380 KB a photo in the measurements of §2.4, on made-up pictures. The reduced RAW beside them has 16.8 MB.
3. **What removes them:** a new picture of the photo, the removal of the edit, the close, `remove-roll`, and the sweep when it retires the roll. One that was being made meanwhile is checked again once it is written, and goes too. What a killed server left half written goes with the photo's next picture.

### 2.3 When it is made

1. **Right after a save or an undo,** and else when a page first asks: after a new look of a preset, a new LUT, or a RAW that got ready.
2. **One at a time,** on one thread of the web app. The large size that somebody asked for comes first, then the thumbnails of the contact sheet, then those of a search, then the pictures nobody has asked for yet. Of each kind, what was asked for last comes first, so the tiles in view come before those that were scrolled past. After 60 seconds without a new request a picture goes behind them all. Both sizes are made together. A second edit of a photo takes the place of one that still waits.
3. **A request waits for 2.5 seconds at most,** and holds no worker thread meanwhile, so saves, decisions and the other pictures go on. One for a thumbnail that will not be there by then, by what the last pictures took, is told so at once. Quick versions are timed apart, because they take a tenth of the time. It would keep one of the browser's six connections in vain, and the page would come round later to the tiles that are there. The page asks again ([api.md](api.md) §4.5.1 item 6).
4. **Damage** is remembered until the file changes. The time and size of each source file are in the key, those of the JPG's preview beside a RAW included. The LUT's are compared apart, because the key has the checksum it should have.
5. **An error of a disk is never taken for damage.** It can pass, so the picture is tried again after a minute.
6. **No link is followed** to write, serve or remove a picture. The picture is then `not_made`, and the log names the link.

### 2.4 What was measured

On an Apple laptop, with a LUT of 33 nodes and a reduced RAW of 2048 by 1365 pixels. The guest is about four times slower. Nothing here has run on it.

| What | Result |
| --- | --- |
| one picture with tones | 0.4 s |
| one that is turned too | 1.0 to 1.3 s |
| a quick version, both sizes, from its save on (2026-12-28, beside other work) | about 0.1 s, 0.35 s at most |
| memory of a web app that had just started | from 89 to 324 MB, for a square photo from 88 to 344 MB |
| memory of one that had served a sheet of 900 shots | from 458 to 649 MB, with 100 requests waiting |
| the sheet of 900 shots: with no edit, with 100 | 44 ms, 56 ms |
| while 100 pictures wait: a plain thumbnail, a decision, a save | 3, 6 and 6 ms, 14 at most |
| the server stops while requests wait | after 2.1 s |

1. **A sheet with 100 edited photos and no picture made yet** is the slow case. It comes when the look of a preset changes that they have. It was measured with a client that asks as the Edit view's page does: two at a time, for the 25 tiles in view, and again after 3, 6, 10 and 15 seconds. The guest's pace is a stand-in, with 3.4 s of waiting added to each picture:

   | Each picture takes | First tile | 25 tiles | All 100 | A decision meanwhile, at most |
   | --- | --- | --- | --- | --- |
   | 0.8 s, on the laptop | 1 s | 20 s | 79 s | 7 ms |
   | 4.2 s, about the guest's pace | 6 s | 112 s | 443 s | 24 ms |

   The 443 s are from a run before thumbnails were refused at once. The plain photo stands in for each tile until then.
2. **Memory.** The web app has no limit of its own. A picture takes 190 to 255 MB. The largest figure above, 649 MB, beside a render that may take 2200 of the server's 4096 MB, leaves over 1200 MB for the rest, so there is no process of its own for it. Whether Linux gets all of it back after a picture was not measured.

## 3. The exposure that the server works out

`exposure_for` in `exposure.py` gives a photo that is obviously too dark or too bright an exposure, when a person asks for it ([api.md](api.md) §4.24, [ADR-0054](adr/0054-an-exposure-on-request-and-a-quick-version.md)). It reads the preview of the JPG or HEIC, or the RAW's own when it is alone, in sRGB and at 512 px, without the edit.

1. **How bright the photo is:** the mean of its light in stops, `log2(light + 2⁻⁹)`. Its darkest and lightest 5% count as the tones beside them.
2. **What it wants:** three quarters of the way to middle grey, 18% of the light.
3. **How far it goes up:** 3 stops at most, and only until 8% of the photo is plain white. A colour counts by its lightest channel.
4. **How far it goes down:** 2 stops at most.
5. **Under 0.35 stops either way** the photo is fine, and the answer is 0.

The limits come from a trial on 892 photos of one roll on 2026-12-28. A black photo gets 3 stops, and a white one goes down 1.9.
