# Editing one photo

**Status:** active. **Last updated:** 2026-12-26. **Last verified:** 2026-12-26 ([tests](../tests/edit/), and the measurements in §1.6 and §1.7). **Supersedes:** none. **Covers:** `shape.py`, `reshape.py` and `place.py` in `src/image_roll/edit/`, `frontend/src/lib/shape.ts` and `crop.ts`.

> Purpose
>
> How an edit changes a photo. §1 is its shape: crop, straightening and perspective. The tones
> are in [presets.md](presets.md) §7.6. This document is for an engineer who draws the shape in
> the browser, makes the picture on the server or changes the maths.

## 1. The shape

Nothing calls this code yet. The Edit view and its API come later (#14).

### 1.1 The fields

| Field | Values | Default |
| --- | --- | --- |
| `straighten` | tenths of a degree, -150 to 150. Positive is clockwise | 0 |
| `vertical` | -100 to 100. Positive makes the top wider | 0 |
| `horizontal` | -100 to 100. Positive makes the right side taller | 0 |
| `crop` | null, or `left`, `top`, `width`, `height` in shares of the frame (§1.2), 0 to 1 | null |
| `ratio` | `free`, `original`, `3:2`, `4:3`, `1:1`, `16:9` | `original` |
| `ratio_turned` | true when the ratio lies the other way from the photo. In `free`, when the crop's own sides are swapped | false |
| `beyond_camera` | true when a hand drew the crop beyond the camera's own picture, on the RAW (§1.4) | false |

1. **`crop` is the crop as a hand drew it.** The crop on screen can be smaller (§1.4), and can have another ratio (§1.5).
2. **A null crop is the camera's whole picture,** in the ratio. On a RAW that holds more than its JPG, a crop of 0, 0, 1, 1 is larger, so the two must not be exchanged. `beyond_camera` is always false with it, and Python refuses true.
3. **A ratio lies as the photo does.** `3:2` on an upright photo is 2:3 until it is turned. `original` is the camera's picture.

### 1.2 The frame

Everything holds for the photo **as it is seen**, upright, with y down. A file whose EXIF says that the camera was turned is turned first, and its size is the size after that. The browser does this by itself, `ImageOps.exif_transpose` does it on the server, and darktable does it for a render.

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

`frameOf` and `cut` in `shape.ts` are the same. `cut` gives the size of the result and its four corners in the file. It takes a frame and a place together or neither, so nobody leaves out a RAW's place by accident.

### 1.3 The turn and the perspective

The maths works in a plane with the frame's centre at 0 and its corners at a distance of 1, so a slider means the same for each size, and for a lying and an upright photo.

1. **The turn** goes round the centre.
2. **The perspective** follows. `p = -0.4 horizontal / 100` and `q = 0.4 vertical / 100` give the depth of a point, `1 + p x + q y`. The point is stretched along the direction (p, q) by `sqrt(1 + 1.62² (p² + q²))` and divided by its depth. That is what aiming the camera elsewhere does, with a lens of 35 mm on full frame. The turn and the two sliders together reach any direction, so a wall comes out with square corners.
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

1. **No shape, or a crop alone, copies pixels.** Nothing is mixed.
2. **A turn or a perspective** mixes each pixel from 6 by 6 others with a Lanczos kernel. Where the result is smaller than the photo the kernel gets wider, so that fine patterns fade and make no false ones.
3. **The kernel rings** a little beside a hard edge, and is cut at black and white.

The contrast that a pattern keeps at a turn of 3.3°:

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
| a turn of 0.1° | 8.4 s | 553 MB |
| Vertical 100 | 6.5 s | 466 MB |

It has not run on the guest.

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

**A wrong place is never used.** It would show another part of the scene, and the sizes don't tell a zoom made in the camera. The render queue measures it on the RAW's reduced picture and the shot's preview ([render.md](render.md) §10.3 item 7), and the API gives the place, or the reason that there is none ([api.md](api.md) §4.21). What the app does after a refusal is open, and is decided with the Edit view (#14). A photo with no crop and no turn needs no place.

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

`tests/fixtures/shape-cases.json` holds 57 shapes with their sizes and corners. `shapeCases.spec.ts` makes it from the TypeScript and fails when it differs. `test_shape.py` holds the Python to it, within 0.01 pixels. After a wanted change of both, in `frontend/`:

```bash
npx vitest run src/__tests__/shapeCases.spec.ts --update
```
