# Analysis

**Status:** active. **Last updated:** 2026-12-16. **Last verified:** 2026-12-16 ([tests](../tests/analysis/), on generated images and clips, with no real camera file analysed). **Supersedes:** none. **Covers:** `src/image_roll/analysis/`.

> Purpose
>
> What `image-roll analyse` does to a roll, what it stores and how the review API reads it, for an
> engineer or agent changing the analysis or building on its results. The tables are in
> [catalogue.md](catalogue.md) §10. Model-based signals (faces, embeddings, saliency) are a later
> plan. This version builds the frame they plug into.

## 1. What a run does

`analyse_roll(settings, catalogue, roll_name)` in `run.py` works through one roll in one process, one image at a time. No worker processes exist, because rawpy can deadlock in a forked worker.

1. Refuse a roll that is past review (`approved`, `uploaded`, `nothing_kept` or `closed`), and a roll whose inbox folder is missing. For a roll that is `uploaded`, `nothing_kept` or `closed` the hint says where its files went: the close empties the inbox folder ([promote-upload.md](promote-upload.md) §14).
2. Read the tuning file (§5). A malformed file stops the run before any image is opened.
3. For each shot that is not a video, make or reuse its two cached proxies (§2), then open the cached preview once and measure it: a difference hash, a digest of the preview file, and one reading per signal (§4).
4. For each shot of shape `video`, make or reuse its poster (§2.5). A video is never measured, grouped with photos, scored, ranked or suggested (README decision 12).
5. Group the photo shots (§3) and rank each group (§5). Each video gets a group of its own after them (§2.5).
6. Replace the roll's previous results in one transaction, move the roll from `ingested` to `analysed`, and log one `roll_analysed` event with the counts.

`image-roll analyse` reports its progress per roll the way ingest does ([ingest.md](ingest.md) §9): a record of kind `analysis` named for the roll, in phase `analysing` with shots done and total in `files_done` and `files_total`, then `finished` or `failed`. `--pending` with no roll waiting writes one finished record with no roll, so the app can tell that the card script has passed its unmount. `--rerank` writes none.

Analysis opens files under `00_inbox/<roll>/` for reading only. It writes to the preview cache, the tuning file and its own three tables. It never sets a decision: `shots.decision` belongs to the reviewer.

A shot that yields no image still gets a row, with no score and a `no_preview_reason` in plain words. One unreadable file never stops the roll. Analysing a roll again recomputes everything and replaces the stored results.

## 2. Previews and the cache

### 2.1 Which file a shot is seen through

`ensure_proxies` in `preview.py` tries the shot's files in this order and stops at the first that decodes. The order uses `FileRecord.kind` only. No camera make, model or extension list is involved.

1. Each file of kind `rendered`, in the catalogue's file order, which starts with the shot's primary file. Pillow reads it, with `pillow_heif` for HEIC and HEIF. A Live Photo is seen through its still.
2. Each file of kind `raw`: the embedded preview when its longest edge is at least 640 px, otherwise a half-size rawpy render, otherwise a smaller embedded preview when the render fails.
3. Only when the shot has no rendered and no RAW file, each file of kind `video`: one frame read through PyAV (§2.5). A Live Photo has a still, so its clip is never read.
4. Nothing decodes: the shot is recorded as no preview, with the reason for each file tried. A shot with no rendered, RAW or video file is recorded the same way.

RAW decoding sits behind the `RawDecoder` protocol (`embedded_preview(path)`, `render(path)`). `RawpyDecoder` is the real one. Tests pass a fake to drive each branch.

### 2.2 The two proxies

| Size (`ProxySize`) | Longest edge | JPEG quality |
| --- | --- | --- |
| `thumb` | 640 px | 80 |
| `preview` | 2048 px | 85 |

Both have EXIF orientation applied, are 8-bit RGB, keep the source's ICC profile, and are never larger than the source. A video's poster has the stream's rotation applied instead, and no profile. They carry no other metadata, so two files with the same pixels give identical proxies.

### 2.3 Cache key and reuse

A proxy lives at `10_cull/previews/v1/<roll name>/<sha256 of the source file>.<size>.jpg`.

1. The key is the checksum of the file the proxy was made from, as the catalogue records it. An inbox file never changes, so an entry never goes stale.
2. A run reuses an entry when both sizes exist for the candidate file. It then does not open the original at all.
3. `v1` is `CACHE_VERSION`. A change to how proxies are made raises it, which retires every older entry.
4. Each file is written under a temporary name and renamed into place, so a reader never sees half a JPEG.
5. A cached preview that no longer decodes is rebuilt from the original once.
6. Deleting `10_cull/previews/` is safe. The next `analyse` rebuilds it.

### 2.4 The path of a shot's proxy

```python
from image_roll.analysis.preview import ProxySize, proxy_path

path = proxy_path(settings, catalogue, shot_id, ProxySize.THUMBNAIL)  # Path | None
```

`proxy_path` returns `None` when the shot has no analysis row, has no preview, or its cache file is missing. A video of a roll analysed before videos had posters has no row until the roll is analysed again. The path always lies inside `settings.previews`.

### 2.5 Video posters

A video's poster is one frame of it, made and cached like a photo's proxies.

1. `read_video_frame` in `preview.py` opens the video with PyAV ([ADR-0021](adr/0021-video-frames-come-from-pyav.md)) and decodes its first video stream from the start. It keeps the first frame at or after 1 second (`POSTER_SECONDS`), or the first frame when the container says the clip is shorter. A clip that ends before 1 second with no length in its header gives its last frame, and so does a clip whose decoding breaks before 1 second, once at least one frame came out.
2. The frame is turned by the stream's display rotation, in quarter turns, so a phone's portrait clip, stored as a turned landscape frame, stands upright. A mirror flag is ignored.
3. The two proxies are written at the sizes of §2.2, under the video file's checksum (§2.3). A cached pair is reused without opening the video.
4. A video PyAV cannot open or decode, or one that holds no video stream, keeps "No preview". The reason names the file and FFmpeg's words, for example `clip.MOV could not be read: Invalid data found when processing input.`, never the file's path on the server, and is logged as a warning on the `image_roll.analysis` logger. The roll goes on.

**Where the result lives.** A video gets an `analysis_shots` row like a photo: `source_file_id` is the video file when a poster was made, else `no_preview_reason` says why. It has no signal readings, hash or digest, and no score, rank or suggestion. So `proxy_path`, the preview endpoint, the API's `has_preview` and `thumb_url`, and the close's removal of previews (keyed by checksum) work for a video unchanged. The table gives every row a group, so each video sits alone in a `single` group placed after the photos' groups. `rank_group` gives a shot with no readings no score, `rerank_roll` leaves those groups out, and the review API lists videos under `not_scored`, never in `groups`.

A poster path with no row was the other choice. It would have left the reason a video has no poster nowhere to live, and every reader of `has_preview` would have had to look at the disk.

## 3. Grouping

`group_shots` in `grouping.py` is a pure function over shots in the catalogue's order (capture time, then key, shots without a time last). Every analysed photo shot lands in exactly one group. Videos are not grouped: each has a group of its own (§2.5).

1. **Bursts.** Consecutive shots whose capture times lie at most `burst_gap_seconds` apart share a group. The gap is measured between neighbours, so a long burst stays whole. A shot without a capture time starts as a group of its own.
2. **Near-duplicates.** Two shots anywhere in the roll whose difference hashes differ in at most `similar_distance` bits have their groups merged. The hash is 64 bits: the frame in greyscale at 9 by 8 pixels, one bit per horizontal neighbour pair. Merging is transitive.

| Kind (`GroupKind`) | Meaning |
| --- | --- |
| `single` | one shot |
| `burst` | several shots joined by capture time alone |
| `similar` | at least one near-duplicate merge joined shots that time alone kept apart |

Photo groups are ordered by their earliest shot, and the videos' groups follow them in capture order. Inside a group each shot has a `position` in capture order. Both orders are stable across runs and re-ranks.

## 4. Signals

A signal measures one thing about a decoded proxy. `Signal` in `signals.py` is a protocol with a `name`, a `default_weight` and `measure(frame) -> Reading`. A `Reading` holds the raw `value`, a `score` from 0 to 1 where 1 is best, and short reasons in plain words. `Frame` wraps the preview reduced to at most 1024 px, as an RGB image (`frame.image`) and as a greyscale array (`frame.grey`).

| Signal | Raw value | Score | Reasons |
| --- | --- | --- | --- |
| `sharpness` | variance of the 4-neighbour Laplacian of the greyscale frame | `value / (value + 100)` | "Soft" below a score of 0.15, which §5 trims to the band above the blur floor |
| `exposure` | fraction of pixels at 250 or above, plus the fraction at 5 or below | `1 - value / 0.5`, floored at 0 | "Highlights clipped" at 5% or more bright pixels. "Shadows crushed" at 25% or more dark pixels |

The store keeps each reading per shot (value, score and reasons), so ranking needs no image.

Sharpness covers the whole frame. Measuring it inside the subject needs a saliency model, which is a later plan.

## 5. Scoring and the tuning file

`Settings.weights_file` (`10_cull/weights.json`) holds everything a person tunes. `load_tuning` writes the file with the defaults when it is missing.

```json
{
  "weights": {"sharpness": 0.8, "exposure": 0.2},
  "blur_floor": 0.05,
  "burst_gap_seconds": 2.0,
  "similar_distance": 8
}
```

| Key | Meaning | Takes effect |
| --- | --- | --- |
| `weights` | one number of 0 or more per signal. A signal left out keeps its default | on `--rerank` and `analyse` |
| `blur_floor` | a sharpness score from 0 to 1 (default 0.05). A frame below it is "Blurry" and a suggested skip | on `--rerank` and `analyse` |
| `burst_gap_seconds` | the largest gap between neighbours in a burst, 0 or more | on `analyse` |
| `similar_distance` | the largest hash distance that merges two shots, a whole number from 0 to 64 | on `analyse` |

An unknown key, an unknown signal name or a value outside its range raises `TuningFileError`, which names the file, the key and the fix. `save_tuning` validates and writes the file atomically.

`rank_group` in `scoring.py` is a pure function over one group.

1. A shot's score is `100 × Σ(weight × signal score) / Σ(weight)`, rounded to two places. With every weight at 0 each score is 0.
2. Shots rank by score, best first. Capture order breaks a tie. A shot with no preview has no score and no rank.
3. A frame whose sharpness score is below `blur_floor` is a suggested skip with the reason "Blurry".
4. A frame whose preview file is byte-identical to a better-ranked frame in its group is a suggested skip with the reason "Exact duplicate".
5. The best-ranked frame that is no suggested skip is the suggested pick. A group of one normal frame has that frame as its pick. A group where every frame is a suggested skip or has no preview has no pick.

### 5.1 Blurry and Soft

One sharpness score gives one word. John picked the plain words "Blurry" and "Soft", set like any other reason.

| Sharpness score | The tile reads |
| --- | --- |
| below `blur_floor` (default 0.05) | "Blurry" |
| from `blur_floor` up to, but not including, 0.15 (`Sharpness.SOFT_BELOW`) | "Soft" |
| 0.15 or more | neither |

1. A score exactly at `blur_floor` is "Soft". A score exactly at 0.15 has neither.
2. The decision has one home. `rank_group` says "Blurry" with the tuned floor. `displayed_reasons` in `scoring.py` then drops the signal's "Soft" for that shot, and the review API sends the result. The two cannot disagree, because "Soft" is only dropped when the ranking said "Blurry".
3. Because the floor is tuned, the boundary moves with it. A floor above 0.15 leaves no "Soft" band: below the floor is "Blurry", above it neither.
4. The sharpness signal stores "Soft" for every score under 0.15, whatever the floor, so a re-rank alone moves the boundary. `displayed_reasons` does the rest at read time.
5. A "Blurry" shot is still a suggested skip. Only the word changed. The old reason was the past participle of "blur".
6. Existing rows. Analysis rows made before this change keep the old word in `analysis_shots.suggestion_reason` until the roll is analysed again or re-ranked (`analyse --rerank` rewrites it). Until then such a shot shows the old two-word reading. The stored signal reasons need no change. No migration was written.

## 6. What a suggestion is

1. `suggestion` is `pick`, `reject` or `none`, stored in `analysis_shots` with a `suggestion_reason`. The stored value `reject` keeps its name ([ADR-0013](adr/0013-keep-or-nothing.md)). The API sends it as `skip` and the app shows "Suggested skip". A suggestion is a hint and never sets a decision: a suggested skip is not kept only because the reviewer did not mark it keep.
2. A suggestion is the starting point the contact sheet shows. The reviewer's answer is `shots.decision`, which only `Catalogue.set_decision` changes. After `analyse`, every decision is exactly what it was before.
3. Exposure never produces a suggested skip. It only moves a frame up or down the ranking.
4. Promote reads decisions. It never reads suggestions.

## 7. Re-ranking

`rerank_roll(settings, catalogue, roll_name)` reads the stored readings and the tuning file, runs `rank_group` on every group of photos and rewrites rank, score and suggestion. A video's group is left alone. It opens no image, leaves groups and positions alone, and logs one `roll_reranked` event.

1. A roll still `ingested` has nothing to re-rank. The error says to run `analyse` first.
2. A roll that is past review is refused, as for `analyse`.
3. A caller that wants a ranking without storing it (a live slider, for one) calls `rank_group` with a `Tuning` of its own.

## 8. Commands

```
image-roll analyse <roll>            analyse one roll
image-roll analyse --pending         analyse every roll still 'ingested', oldest first
image-roll analyse <roll> --rerank   re-rank an analysed roll from stored readings
```

1. Each roll prints one line: photo shots analysed, groups of photos, photo shots with no preview, videos and how many of them have no poster, previews made and reused (posters included).
2. `--pending` carries on past a roll that fails, prints that roll's error and exits 1 at the end. With no roll waiting it says so and exits 0.
3. `--pending` and `--rerank` together are refused: a pending roll has no readings yet.

## 9. Reading the results

```python
groups = catalogue.list_analysis_groups(roll.id)  # list[AnalysisGroup], display order
result = catalogue.get_shot_analysis(shot_id)  # ShotAnalysis | None
```

`AnalysisGroup` has `kind`, `position`, `shots` in capture order and `pick`. `ShotAnalysis` has `rank`, `score` (0 to 100), `suggestion`, `suggestion_reason`, `reasons` (every signal's reasons), `signals`, `has_preview` and `no_preview_reason`. A video's `ShotAnalysis` has a preview or a reason and nothing else, and its group holds it alone (§2.5). The types are in `image_roll.catalogue.analysis_models`.

## 10. Adding a signal

1. Write a class in `signals.py` with a `name`, a `default_weight` and `measure(frame) -> Reading`. Keep `score` between 0 and 1, with 1 as best.
2. Add an instance to `DEFAULT_SIGNALS`. Its name becomes a legal key under `weights`, and an existing tuning file picks up the default weight.
3. Add tests on generated images that show the score moving in the right direction.
4. Run `analyse` again on rolls that need the new reading. `--rerank` alone only sees readings already stored.

A signal that needs more than the 1024 px frame, or a model file, needs a change to `Frame` first.

## 11. Errors

Each is an `ImageRollError` with a message and a hint. `AnalysisError` is their base.

| Error | Raised when |
| --- | --- |
| `RollNotAnalysableError` | the roll is past review: `approved`, `uploaded`, `nothing_kept` or `closed` |
| `RollNotAnalysedError` | `--rerank` names a roll that is still `ingested` |
| `RollFolderMissingError` | `00_inbox/<roll>/` is not a folder |
| `TuningFileError` | the tuning file is unreadable or holds an unusable value |
| `PreviewCacheError` | a proxy cannot be written to the cache |

## 12. What is unverified

1. **No real camera file has been analysed.** Every test image is generated with Pillow and numpy. The RAW tests use a small DNG written by hand in `tests/analysis/dng.py`, which LibRaw reads. No RAF, CR3, NEF, ARW or ProRAW file has been through this code.
2. **Embedded previews of real RAW files.** Whether a given camera's RAW carries a full-size embedded JPEG, and whether that JPEG carries its own EXIF orientation, is unchecked. A camera that stores the rotation only in the RAW would give a sideways proxy for a RAW-only shot.
3. **The thresholds.** The sharpness curve, the blur floor, the reason thresholds, the burst gap and the hash distance were chosen on generated images and a few desktop wallpapers. They need a pass on a real roll. A frame with shallow depth of field can score low on whole-frame sharpness while its subject is sharp.
4. **Speed on the homelab CPU.** No timing exists for a full-resolution roll.
5. **Other rendered formats.** JPEG, HEIC, 8-bit TIFF and 16-bit greyscale TIFF and PNG are tested, each from a file Pillow wrote. A 16-bit colour TIFF, AVIF and JPEG XL are untested, and a file Pillow cannot decode becomes a shot with no preview.
6. **Real video.** Posters are tested on clips PyAV writes (MPEG-4 Part 2 in MOV, MP4, Matroska and AVI), with each quarter-turn display rotation. No camera or phone clip has been through this code, neither an X100VI MOV nor an iPhone's. An HDR clip's frame becomes 8-bit RGB with no tone mapping and can look flat. Reaching the frame at 1 second decodes every frame before it, and its cost on the homelab CPU is untimed.
7. **Near-duplicates.** A difference hash catches frames that are almost the same picture. Two framings of one scene need embeddings, which are a later plan.
