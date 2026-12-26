# Analysis

**Status:** active. **Last updated:** 2026-12-26. **Last verified:** 2026-12-18 ([tests](../tests/analysis/), on generated images and clips, with no real camera file in the tests; closed eyes, subject sharpness and look-alikes also on a real roll's previews and, opt-in, on public-domain photos with the real models, §3.1, §4.2 and §4.3; §4.1's shared results on fakes only; composition, detection and depth, §4.4, §4.6 and §4.7, on generated masks and maps, the last two also opt-in; the aesthetic score, §4.5, on a stand-in graph, its input checked against the conversion's 20 scores outside the tests). **Supersedes:** none. **Covers:** `src/image_roll/analysis/`.

> Purpose
>
> What `image-roll analyse` does to a roll, what it stores and how the review API reads it, for an
> engineer or agent changing the analysis or building on its results. The tables are in
> [catalogue.md](catalogue.md) §10. Model signals run one model at a time (§4.1). Six are
> built: closed eyes (§4.2), subject sharpness (§4.3), composition (§4.4), which reads the
> subject's mask and needs no model of its own, detection (§4.6), which reads the mask
> against D-FINE-S's boxes, depth (§4.7), which splits MiDaS's map into layers and reads the
> mask too, and the aesthetic score (§4.5). A model pass of CLIP embeddings
> merges look-alike groups (§3.1). Their model files and how they are fetched and opened are
> in §11.

## 1. What a run does

`analyse_roll(settings, catalogue, roll_name)` in `run.py` works through one roll in one process, one image at a time. No worker processes exist, because rawpy can deadlock in a forked worker.

Before step 1 the run takes the shared side of a lock. While the app's queue renders a photo it waits for that photo, 15 minutes at most. While a render that a person started runs, and after those 15 minutes, it is refused, and the roll stays as it was ([render.md](render.md) §6).

1. Refuse a roll that is past review (`approved`, `uploaded`, `nothing_kept` or `closed`), and a roll whose inbox folder is missing. For a roll that is `uploaded`, `nothing_kept` or `closed` the hint says where its files went: the close empties the inbox folder ([promote-upload.md](promote-upload.md) §14).
2. Check the size of every model file the model signals and the look-alike pass need (§4.1). A file that is missing or the wrong size refuses the roll before any image is opened or the tuning file is written. A roll with no photo shot, only videos, is not checked: no pass would open a model for it.
3. Read the tuning file (§5). A malformed file stops the run before any image is opened.
4. **The cheap pass.** For each shot that is not a video, make or reuse its two cached proxies (§2), then open the cached preview once and measure it: a difference hash, a digest of the preview file, and one reading per cheap signal (§4).
5. For each shot of shape `video`, make or reuse its poster (§2.5). A video is never measured, grouped with photos, scored, ranked or suggested (README decision 12).
6. **The model passes.** Each model pass in turn loads its models, reads the cached preview of every photo shot that has one (composition reads only the mask, §4.4), and lets its models go before the next one loads (§4.1). A pass may give several readings, and may hand a small result for each shot, such as the subject's mask, to the passes after it, in memory for this run only. The look-alike pass comes last, the same way, and gives each of those shots an embedding (§3.1).
7. Group the photo shots (§3), merging look-alikes on their embeddings, build the roll's two sharpness scales from all of them, and rank each group on them (§5, §5.2). Before that, "Soft" is settled on the subject of each shot that has one (§4.3). Each video gets a group of its own after them (§2.5).
8. Replace the roll's previous results in one transaction, move the roll from `ingested` to `analysed`, and log one `roll_analysed` event with the counts and the seconds.

**The seconds.** The event's `detail.seconds`, and `RollSummary.seconds`, hold how long the run took, rounded to the millisecond: `cheap_pass` for steps 4 and 5, then each model pass under its name, then the look-alike pass under `look_alikes`, then `total` for the whole run. A model pass may not be named `cheap_pass` or `total`, no two readings or passes may share a name, and a pass may read only a shared result that a pass before it gives: the run refuses any of these with a `ValueError` before it opens anything (§4.1). A re-rank records no seconds. A run with no model signal records, for example:

```json
"seconds": {"cheap_pass": 812.4, "total": 815.9}
```

`image-roll analyse` reports its progress per roll the way ingest does ([ingest.md](ingest.md) §9): a record of kind `analysis` named for the roll, in phase `analysing` with shots done and total in `files_done` and `files_total`, then `finished` or `failed`. Each model pass then counts again from 0, over the photo shots that have a preview, so the app shows it moving and a long pass never reads as stalled. `--pending` with no roll waiting writes one finished record with no roll, so the app can tell that the card script has passed its unmount. `--rerank` writes none.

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
7. **The naming rule** has one owner, `image_roll.preview_cache`. A cached file lies under `10_cull/previews/<area>/<roll name>/`, where the area names a kind of file and its version (`v1` here, `renders-v1` for renders, [render.md](render.md) §2), and is named for the checksum of its source file. `cache_file` builds the path.
8. **The clean-up** follows the same rule. `drop_files` removes what was made from given files: every file whose name starts with one of the checksums and goes on with anything but a letter or a digit (`<sha256>.preview.jpg`, `<sha256>-<recipe>.tif`, a killed writer's `.<sha256>….tmp`), and everything in a folder so named, in every area and at any depth. The close calls it for the files not kept. `drop_roll` removes all of a roll's cached files, for `remove-roll` and for the sweep when it retires the roll. Neither follows a link, so neither can reach a file outside `10_cull/previews/`. Neither ever raises, because a cached file is no record of anything: what cannot be read or removed, and every link in the way, is skipped, the rest still goes, and the answer names each path skipped and why (`Dropped.left`). If `10_cull/previews` is itself a link, they remove nothing and say so.
9. The original is read from the roll's inbox folder. When it is not there, `locate_original` (`image_roll.originals`) reads the file's row and then looks: in the inbox, in `library/`, in `_rejected/`, or gone.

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

### 2.6 The overlay's data

The shot view's composition overlay (mockup `261218-composition-overlay`, A) draws three of the run's shared results (§4.1): the subject's mask (`subject_mask`, §4.3), the detector's boxes with their roles (`detections`, §4.6) and the depth bands (`depth_bands`, §4.7). John decided they live in the preview cache, beside the previews (#81, D24 (a)): they are derived, and rebuilt by the next `analyse`, so the catalogue needed no migration.

1. **Where.** `10_cull/previews/v1/<roll name>/<sha256 of the source file>.overlay.npz`, beside the shot's two proxies and under their key (`overlay_cache_path` in `preview.py`). `CACHE_VERSION` is unchanged, so no preview is retired.
2. **When.** In `_analyse` in `run.py`, after the signal passes and before the shared results go, for each photo shot that has a preview (`write_overlay`). A video, and a shot with no preview, get none.
3. **What.** One compressed NumPy archive of plain arrays, named as the shared results are (`OVERLAY_PARTS`): the mask as `uint8` 0 to 255, the boxes as `pack` packs them (float32 rows of 7), the bands as `uint8` 0 to 2. Each map is at most 64 cells on its longer edge. A part the run did not give, such as the bands of a map that was not a number, is simply absent. A file holds about 1 KB.
4. **Again.** Each `analyse` writes the file anew. A shot the run gave no part, as in a run with no model pass (the demo, the tests), has any older file removed, so the cache holds the last run's.
5. **Safe writes and reads.** The file is written under a temporary name and renamed into place, as a proxy is (§2.3). It is read with `allow_pickle=False`, so no stored object is ever loaded; each part's type and shape is checked, a bad part is left out, and a file that cannot be read is logged and read as no overlay (`read_overlay`). A file that cannot be written is a `PreviewCacheError`, as a preview's is.
6. **Safe to delete.** Deleting the file, or all of `10_cull/previews/`, loses nothing: the app then shows no overlay for the shot, and the next `analyse` writes it again. The close's removal of a rejected file's previews, and a roll's removal, remove it with them (§2.3 item 8).
7. **Why an archive.** The three parts are NumPy arrays already, and `np.savez_compressed` keeps them exact in one small file, written and renamed in one step, with no new dependency. A JSON file with PNG maps beside it would be three files to keep in step, or base64 in JSON. The tracing of outlines, lines and the bands' areas is the review API's (`web/overlay.py`, [api.md](api.md) §4.17), so the cache keeps the analysis's own data, and a change to how the overlay is drawn needs no new analysis.

The demo roll runs no model pass, so `image_roll.demo.overlay` writes each photo's overlay from the shapes its picture was drawn with, through the same `write_overlay` ([api.md](api.md) §2).

## 3. Grouping

`group_shots` in `grouping.py` is a pure function over shots in the catalogue's order (capture time, then key, shots without a time last). Every analysed photo shot lands in exactly one group. Videos are not grouped: each has a group of its own (§2.5).

1. **Bursts.** Consecutive shots whose capture times lie at most `burst_gap_seconds` apart share a group. The gap is measured between neighbours, so a long burst stays whole. A shot without a capture time starts as a group of its own.
2. **Near-duplicates.** Two shots anywhere in the roll whose difference hashes differ in at most `similar_distance` bits have their groups merged. The hash is 64 bits: the frame in greyscale at 9 by 8 pixels, one bit per horizontal neighbour pair. Merging is transitive.
3. **Look-alikes.** Two shots anywhere in the roll whose CLIP embeddings have a cosine similarity of `look_alike_similarity` or more have their groups merged (§3.1). Merging is transitive, so the groups of steps 1 and 2 that any such pair links, directly or through others, become one.

| Kind (`GroupKind`) | Meaning |
| --- | --- |
| `single` | one shot |
| `burst` | several shots joined by capture time alone |
| `similar` | at least one near-duplicate or look-alike merge joined shots that time alone kept apart |

A look-alike merge gives a group the kind `similar`, as a near-duplicate merge does. The catalogue's `analysis_groups.kind` allows `burst`, `similar` and `single` alone (a `CHECK` in migration 0002), and a kind of its own would need a migration, which this phase rules out (John's call D4 (a) on #76).

Photo groups are ordered by their earliest shot, and the videos' groups follow them in capture order. Inside a group each shot has a `position` in capture order: a merged group's shots interleave by capture time, whichever group each came from. Both orders are stable across runs and re-ranks.

### 3.1 Look-alikes

A difference hash catches frames that are almost the same picture. Two framings of one scene, taken minutes apart, are not, and today's steps leave them in two groups. `LookAlikes` in `look_alikes.py` is a model pass (§4.1) that gives each photo shot with a preview an embedding from CLIP ViT-B/32 (§11), and `group_shots` merges on it (John's call D8 on #76).

**The embedding.** The 2048 px preview (§2.2) is resized so its shorter edge is 224 px (bicubic), its centre 224 by 224 cropped, scaled to 0..1 and normalised by CLIP's mean and spread per channel (`clip_input`), each step in float32 as the measuring harness did it. The model's projected output, `image_embeds`, 512 numbers, is scaled to length 1. The cosine similarity of two shots is then the dot product of their embeddings, which `group_shots` takes in float64, as the harness did.

**The rule.** After steps 1 and 2, any pair of shots in different groups at or above the threshold joins the two groups, and a union-find makes the joins transitive. This is the rule the measuring report showed John (`_merges` in `scripts/measure_report.py`), ported. A shot with no preview, a video included, has no embedding and keeps the grouping of steps 1 and 2.

**The threshold.** `look_alike_similarity` in the tuning file (§5), default 0.951. On the roll `2026-05-04_x100vi_02` John marked CLIP's merges right 94 times in 98 over the thresholds shown, and at 0.951, the loosest measured, 43 of the 44 he marked among its 54 merges ([journal](../journal/261217-model-measurements.md) §3 item 1). The threshold takes effect on `analyse`, as `similar_distance` does: no embedding is stored (D4 (a)), so a re-rank does not regroup.

**Checked on the measured roll.** Over its 908 previews on the Mac the package's pass gave the same embeddings as the harness, element for element, and its grouping merged the roll's 356 groups into 262 at 0.951, with the same 54 merges as the report's rule. The pass took 69 s, 0.076 s a preview at 2 threads; on the guest CLIP's model alone timed 0.07 s a photo at 2 threads ([journal](../journal/261217-model-measurements.md) §2), about a minute for a roll of 900.

**Who runs it.** `DEFAULT_LOOK_ALIKES` in `model_passes.py` holds it, and `analyse_roll` runs it unless its `look_alikes` is `None`: every production run does, and needs `clip_b32_vision.onnx` (§11). The demo roll and the tests pass `look_alikes=None` beside `model_signals=()`, so their grouping is steps 1 and 2 as before (§4.1).

**Not measured.** The marks count wrong merges only. Look-alikes CLIP misses, frames that belong together and stay apart, were never counted, so whether 0.951 is too strict is unknown ([journal](../journal/261217-model-measurements.md) §6 item 3).

**Tests.** `tests/analysis/test_grouping.py` drives the rule with embeddings made to order, and `tests/analysis/test_look_alikes.py` checks `clip_input` against the harness's preprocessing and the merges against `_merges`. The tests marked `requires_models` run the real CLIP on the public-domain portrait `tests/fixtures/faces/open.jpg`: it and its mirror image, whose hashes differ in 12 bits, have a cosine of about 0.97 and share a `similar` group through `analyse_roll`, and a drawn scene stays alone.

## 4. Signals

A signal measures one thing about a decoded proxy. A cheap signal is measured in the run's single pass over the roll. `Signal` in `signals.py` is its protocol, with a `name`, a `default_weight` and `measure(frame) -> Reading`. A `Reading` holds the raw `value`, a `score` from 0 to 1 where 1 is best, and short reasons in plain words. `Frame` wraps the preview reduced to at most 1024 px, as an RGB image (`frame.image`) and as a greyscale array (`frame.grey`).

| Signal | Raw value | Score | Reasons |
| --- | --- | --- | --- |
| `sharpness` | variance of the 4-neighbour Laplacian of the greyscale frame | `value / (value + 100)`, the absolute score. Ranking counts sharpness on its roll's scale instead (§5.2) | "Soft" below an absolute score of 0.15, which §5 trims to the band above the blur floor. A shot with a subject says it of its subject instead (§4.3) |
| `exposure` | fraction of pixels at 250 or above, plus the fraction at 5 or below | `1 - value / 0.5`, floored at 0 | "Highlights clipped" at 5% or more bright pixels. "Shadows crushed" at 25% or more dark pixels |

The store keeps each reading per shot (value, score and reasons), so ranking needs no image.

A signal's stored score is absolute: the same frame gets the same score in any roll. Sharpness has a second, relative score that ranking uses and nothing stores, because it depends on the rest of the roll (§5.2). The absolute score keeps "Blurry" and "Soft" meaning the same thing in every roll.

Sharpness covers the whole frame. Subject sharpness, a model signal, measures it inside the frame's subject (§4.3).

### 4.1 Model signals

A signal that needs a model is a model signal: `ModelSignal` in `model_passes.py`. Like a cheap signal it has a `name` and a `default_weight`, so the tuning file weighs it the same way (both are `Weighted`, and `TUNED_SIGNALS` in `scoring.py` lists every name the file takes). It also has `files`, the model files it needs (§11), and `load(sessions)`. `load` gets one open session per file, in that order, and returns the function that measures one preview: the cached 2048 px preview (§2.2) in RGB, not the 1024 px frame. The function returns a `Reading`, or `None` when it has nothing to say about the shot, a frame with no face to judge for one. That shot then has no reading of the signal, and its score weighs its other signals.

A model pass that gives several readings, or hands a result on to the passes after it, is a signal pass (`SignalPass`, below). A model signal is the short form of one: `signal_pass` in `model_passes.py` turns it into a signal pass whose one reading has the signal's name and that reads and hands on nothing, and the run takes either.

How a run takes them:

1. **Checked first.** Before any image is opened, the run checks the passes' names and order (item 5 of the next list), then the size of every file that the model passes and the look-alike pass (§3.1) need, as opening a session does (§11 item 4). A file that is missing or the wrong size refuses the roll with `ModelFileError` (John's call D5 (a) on #76). The message names the roll, the folder and each such file, the hint is `image-roll models fetch`, and nothing is read or written. With no model pass configured, no model file is needed and the models folder is not read. Nor is it for a roll with no photo shot, only videos: no pass would open a model, so the roll is analysed with the files missing. A roll with at least one photo shot is checked even when none of its photos has a preview.
2. **After the cheap pass.** The cheap signals keep their single pass over the roll. The model passes start once every preview exists.
3. **One model pass at a time.** For each model pass in turn, the run opens its files through `open_session` (§11), measures every photo shot that has a preview, then drops the measuring function, which holds the sessions, and collects garbage. ONNX Runtime frees a session's memory once nothing refers to it, so one pass's models are gone before the next pass's open. Peak memory is then the largest single pass's, not their sum: U²-Net alone peaked at 987 MiB on the guest and CLIP at 699 MiB, on a guest of 3 GiB ([journal](../journal/261217-model-measurements.md) §2). The files of one pass load together: the three face models of closed eyes are one signal.
4. **A preview is read again by each pass that reads it.** Decoding a 2048 px JPEG costs little beside a model's run on it, and keeping a roll's previews decoded from one pass to the next would take gigabytes. A pass with no preview to read opens no model. A signal pass that declares it reads no preview (`reads_preview` false, below) gets none opened or decoded: the run hands its function an empty RGB image, 0 by 0 (`no_preview`), in each preview's place. It still measures only the shots that have a preview, so a shot with none gets no reading from it either. Composition reads the mask alone (§4.4), and skipping its decode saves about a minute a roll.
5. **Threads.** Each session runs on `IMAGE_ROLL_ANALYSIS_THREADS` intra-op threads (`Settings.analysis_threads`), 2 when it is unset: the guest has 2 vCPUs, and the models were measured on it at 2. A value that is not a whole number of 1 or more stops the command before it starts.
6. **Stored like any reading.** A model pass's readings are stored after the cheap signals', pass by pass in the order of `DEFAULT_MODEL_SIGNALS`, and one pass's in the order of its `readings`. They count toward the score with their tuned weight. A re-rank reads them from the catalogue and loads no model.
7. **A fault stops the run**, as a cheap signal's does: no result is stored and the roll keeps its earlier results.

**Several readings and shared results.** `SignalPass` in `model_passes.py` is the general form of a model pass, and every pass the run takes before the look-alike pass is one, or a model signal it turns into one:

| Member | What it is |
| --- | --- |
| `name` | the pass's name: the run records its seconds under it (§1) |
| `files` | the model files it needs, as for a model signal |
| `readings` | every reading it can give, each `Weighted`: a name and a default weight |
| `reads` | the names of the shared results it needs from the passes before it |
| `gives` | the names of the shared results it hands to the passes after it |
| `reads_preview` | whether its function looks at the preview. A pass that measures only shared results says `False`, and the run opens no preview for it (item 4 of the list above). A model signal reads it |
| `load(sessions)` | as for a model signal, but the function it returns takes the preview and the shot's shared results (`shared`), and returns the shot's readings by name |

1. **Readings.** The function returns a mapping of reading names to `Reading`s. A reading it leaves out has nothing to say about the shot, as `None` does for a model signal. A name that `readings` does not hold is a `ValueError`, which stops the run.
2. **Shared results.** A shared result is a small numpy array that a pass hands on for one shot, `shared[name] = array` for a name in its `gives`. A pass after it reads it with `shared.get(name)` for a name in its `reads`, and gets `None` when the giving pass gave nothing for that shot. Reading, testing for or handing on a name the pass does not declare, or deleting one, is a `ValueError`, and a pass that lists its shared results sees only those it reads. A shot with no preview has no shared result. The name is a constant in the module of the pass that gives it, such as `SUBJECT_MASK` in `subject.py` (§4.3), and a pass that reads it imports it from there.
3. **In memory for one run.** The run keeps each shot's shared results while its model passes run and lets them go when it ends. The catalogue stores none of them, so it needed no migration and a re-rank has none. The three the shot view's overlay draws, `subject_mask`, `detections` and `depth_bands`, are written to the preview cache first (§2.6).
4. **Bounded.** The run keeps a copy of each array that owns its memory and is marked read-only. So a view of a larger array cannot keep that array alive, and no pass changes another pass's result by accident: the flag stops an accidental write, not a pass that sets it back. An array over `SHARED_LIMIT`, 16 KiB for one shot (a 64 by 64 map of float32), or one that holds Python objects, is a `ValueError`. The subject's mask takes at most 4 KiB (§4.3), so a roll of 900 photos holds under 4 MB of masks. Depth's band map takes as much (§4.7), and each other shared result at most 16 KiB a shot.
5. **Names and order.** Before anything is opened, the run refuses with a `ValueError`: two passes of one name, or a pass named `cheap_pass` or `total`; two readings of one name, cheap or model; a pass named like a reading that is not its own; two passes that give one shared result; and a pass that reads a shared result no pass before it gives. The message names the pass and the result. The order is the code's, `DEFAULT_MODEL_SIGNALS`, and nothing a user sets changes it, so these are errors in the code, raised as `ValueError` like the names' check, not as `ImageRollError`.
6. **Tuning.** Each of a pass's `readings` is a weight in the tuning file (§5). A run reads the file with every reading of every pass it is given (`readings_of`). `TUNED_SIGNALS`, which the weights panel and `GET /api/tuning` list, is the cheap signals then `readings_of(DEFAULT_MODEL_SIGNALS)`: every reading of every default pass, under the reading's name, never the pass's. Composition (§4.4) so adds two weights, `placement` and `subject_size`, and no `composition`, detection (§4.6) one, `subject_prominence`, and no `detection`, and depth (§4.7) one, `depth`, under the pass's own name. A test fails when a default pass can give a reading `TUNED_SIGNALS` does not list.

Subject sharpness is a signal pass that hands on the subject's mask (§4.3). Closed eyes is a model signal. Composition is a signal pass of two readings that reads the mask and opens no model file (§4.4). Detection is a signal pass of one reading that reads the mask, opens D-FINE-S and hands on its boxes (§4.6). Depth is a signal pass of one reading that reads the mask, opens MiDaS and hands on its band map (§4.7). The aesthetic score is a model signal (§4.5).

**Who measures them.** `DEFAULT_MODEL_SIGNALS` holds subject sharpness (§4.3), closed eyes (§4.2), composition (§4.4), detection (§4.6), depth (§4.7) and the aesthetic score (§4.5), in that order, and `analyse_roll` measures them unless told otherwise, then runs the look-alike pass, `DEFAULT_LOOK_ALIKES` (§3.1). So does every production run: `image-roll analyse`, and the card script's `image-roll-analyse --pending` after each ingest. Those need the model files, fetched once at install (§11 item 2). Two callers pass `model_signals=()` and `look_alikes=None` explicitly and run no model, because no model file is there:

1. **The demo roll** (`image_roll.demo`, so `image-roll demo-roll`, `npm run demo`, the end-to-end tests and the API tests built on it). Its drawn pictures hold no face, so closed eyes would say nothing about them anyway, its shots rank on whole-frame sharpness as before, and its groups are made by time and hash alone.
2. **The tests.** Every test that calls `analyse_roll` passes `model_signals=()` and `look_alikes=None`, or fakes of its own, and the tests of `image-roll analyse` replace the command's `analyse_roll` with one that passes neither (the `no_model_signals` fixture). One test runs the command as it is and sees it refuse a roll for the missing model files. CI fetches no model file. The tests on the real models are opt-in (§3.1, §4.2, §4.3).

A run that measures fewer signals than the product still reads a tuning file that weighs them all: the names the file may hold are `TUNED_SIGNALS` plus every reading of any pass the run is given, so a demo run reads a file the app saved with `subject_sharpness`, `closed_eyes`, `placement`, `subject_size`, `subject_prominence`, `depth` and `aesthetic` in it.

### 4.2 Closed eyes

`ClosedEyes` in `eyes.py` is the model signal `closed_eyes`, default weight 0.1. It says when a face in the frame has its eyes shut. A suggestion is a hint, never a decision ([ADR-0013](adr/0013-keep-or-nothing.md)).

**What it reads.** The three face models of MediaPipe's Face Landmarker as ONNX (§11), loaded together: the detector, the landmarks model and the blendshapes model. `FaceLandmarker` in `faces.py` wires them as MediaPipe's own graph does. The short-range detector reads the whole 2048 px preview letterboxed to 128 px, at most 20 faces are kept, each face's turned crop goes to the landmarks model at 256 px, and 146 of its 478 landmarks go to the blendshapes model. A face is its landmarks' box in the preview's pixels, its two blink scores (`eyeBlinkLeft`, `eyeBlinkRight`, 0 open to 1 shut), and its head's angles from a weighted fit of the landmarks to MediaPipe's canonical face. A face's blink score is its more shut eye's.

**Which faces are judged.** A face is judged only when both hold:

| Rule | Constant in `eyes.py` | Value | Why |
| --- | --- | --- | --- |
| at least this wide, in the preview's pixels | `MIN_FACE_WIDTH` | 160 px | The smallest face the detector found on the measured roll was 182 px wide (0.089 of a 2048 px preview), and faces from there up gave readings that matched John's marks: the shut frame 736 has a face 197 px wide. Nothing smaller was measured, so nothing smaller is judged. On a 2048 px preview the short-range detector rarely finds a face that small, so the rule mostly guards a preview from a small source |
| head tipped down less than this, in degrees | `PITCH_CUTOFF` | 10° | A face looking down lowers its eyelids, and the blink score reads that as shut (John's call D14 (a) on #76). A face tipped up is judged |

**The reading.** With no face judged (none found, all too small, all looking down) the signal has no reading for the shot, and its score weighs its other signals. Otherwise:

1. The value is the highest blink score among the judged faces, and the score is 1 minus it, so open eyes score high.
2. A judged face whose blink score is 0.5 or more (`BLINK_THRESHOLD`) has its eyes shut. The reason is "Eyes closed" when one face is judged, and "Eyes closed (2 of 5 faces)" when several are, counting judged faces only. A shot search for `eyes closed`, `closed eyes` or `eyes` finds both forms ([api.md](api.md) §4.14).
3. Any such face makes the shot a suggested skip, with that reason (John's call D2 (a), §5 item 4).

**Why constants and not tuning-file keys.** A change to a rule would take effect without reading an image again only if the catalogue kept each face. It keeps one reading per signal and shot (`analysis_signals`, primary key shot and name), and a table of faces would need a migration, which John ruled out for this phase (D4 (a)). So the three rules are constants, and a change to one takes effect on the next `analyse`. The skip follows the stored reading's reason, so a re-rank keeps it as the last analysis decided. The weight is tuned like any other.

**The measured basis.** On the real roll `2026-05-04_x100vi_02` (908 photo shots, [journal](../journal/261217-model-measurements.md) §3 item 4) the package's `FaceLandmarker` found the same 126 faces in the same 93 frames as the harness that measured the models, with blink scores within 0.00001. Under these rules 84 frames have a reading, 9 frames have faces of which none is judged, and 6 frames are flagged: 4, 463, 466, 724, 726 and 736. John had marked 463, 466, 724 and 736 shut, and all four are flagged. Of the two he marked open, 431 (looking down 15°) is not flagged, and 726 (tipped up 22°, blink 0.52) still is. Frame 4 was never marked: MediaPipe Tasks gave its face a blink of 0.47, the ONNX models 0.59. The pitch rule drops 8 frames whose faces score 0.5 or more while looking down 10° or more.

**Tests.** `tests/analysis/face_fakes.py` stands in for the three models with faces made to order, so every branch above is tested without a model file. The tests marked `requires_models` run the real models on two public-domain photos in `tests/fixtures/faces/`, one face open and one shut, first through the signal alone and then through `analyse_roll`, where the shut one is a suggested skip with "Eyes closed". They run only when `IMAGE_ROLL_MODELS_DIR` names a folder that holds every file the default model passes need (all eight pinned files: the three face models, U²-Net, D-FINE-S, MiDaS, NIMA and CLIP), and skip otherwise, CI included:

```bash
IMAGE_ROLL_MODELS_DIR=/path/to/models uv run pytest -m requires_models
```

**A pass whose result is no reading.** `ModelSignal` is a `ModelPass` whose result is a reading. A pass whose result feeds grouping instead, the look-alike pass's embeddings (§3.1), is a `ModelPass` of its own result type, passed to `analyse_roll` as `look_alikes`. `run_model_pass` runs it the same way, one model at a time, after the signal passes and before grouping, which reads its result. It is no signal pass: it gives no reading, and hands nothing to another pass. Its file is checked with the model signals' before the run reads anything, its seconds are recorded under its name, and nothing of its result is stored.

### 4.3 Subject sharpness

`SubjectSharpness` in `subject.py` is the signal pass that gives the reading `subject_sharpness`, default weight 2.4. It measures the detail of the frame's subject, so a frame with a sharp subject before a soft background (shallow depth of field) no longer ranks as a soft frame. It is a signal of its own beside whole-frame sharpness, which stays as it was (John's call D3 (a) on #76).

**What it reads.** U²-Net (§11) finds the subject in the 2048 px preview, squashed to 320 by 320 and normalised as rembg does it: divided by the image's brightest value, then by ImageNet's mean and spread per channel. Its first output is stretched to 0..1 as rembg stretches it, laid on the 1024 px frame bilinearly and cut at 0.5 (`MASK_THRESHOLD`). The frame is the preview reduced as the cheap pass reduces it (`signals.frame_of`), and the value is the variance of the same 4-neighbour Laplacian as whole-frame sharpness (§4), over the subject's pixels only. So the two are the same kind of number, and the score is the same `value / (value + 100)`.

**No subject.** A mask covering less than 0.2% of the frame (`MIN_SUBJECT_AREA`) is no subject, and the signal has no reading for that shot: it ranks on its other signals (John's call D9 (a)). Masks of 0.2%, 0.5% and 0.7% were marked right on the measured roll. A floor of 1% would have left 156 of its 908 frames with no subject; 0.2% leaves 56.

**What it hands on.** `SubjectSharpness` is a signal pass (§4.1). It gives one reading, `subject_sharpness`, and hands on one shared result, `subject_mask` (`SUBJECT_MASK`), for every shot it measures, a mask under the floor included, so the passes after it can read the subject's size and place. Handing it on changes nothing of the reading.

1. It is the mask the reading reads: the frame's pixels above `MASK_THRESHOLD`, reduced to 64 px on its longer edge (`MASK_EDGE`) with the frame's aspect kept. A 1024 by 683 frame gives 64 by 43, and a frame of 64 px or less keeps its size.
2. Each cell holds the subject's share of the frame pixels it covers, averaged with Pillow's `BOX` filter, from 0 (none) to 255 (all), as `uint8`. So the mask's mean is the subject's share of the frame, and a reader cuts it where it needs.
3. It takes at most 4,096 bytes a shot, a quarter of `SHARED_LIMIT`.
4. The aspect is kept, not squashed to 64 by 64, so a reader measures placement and distance in the frame's own proportions, and lays the mask on the frame, a depth map or a detector's boxes by scaling alone.

**Blurry and Soft read the subject.** With a subject reading, both words read the subject's absolute score, not the whole frame's (D3 (a)):

1. "Blurry", the suggested skip, fires when the subject's absolute score is below `blur_floor`. A soft subject before a sharp background is "Blurry", and a sharp subject before a blurred background is not (§5 item 3).
2. "Soft" is the subject's, stored on its reading below an absolute score of 0.15. After the model passes, `soft_on_subject` drops "Soft" from the whole-frame reading of every shot that has a subject, so a shot says "Soft" once, the tile shows it from the subject, and search finds it the same way. The values and scores are untouched.
3. A shot with no subject reading keeps both words on the whole frame, as before. So does every shot of a run with no model signal, the demo roll's included.

**The scale.** Subject sharpness ranks on the roll's own scale, built from the roll's subject values the way whole-frame sharpness's is from its own (§5.2).

**The weights.** Whole-frame sharpness keeps 0.8, exposure 0.2 and closed eyes 0.1, so a frame with no subject, the demo roll and a tuning file written before this signal rank as before. Subject sharpness takes 2.4, three times the whole frame. The basis is one roll, `2026-05-04_x100vi_02` (139 groups of two or more). Its measuring report showed 62 groups where the frame with the sharpest subject (among masks of 1% or more) was not the pick; John marked 20 of them, and in all 20 that frame was the better pick ([journal](../journal/261217-model-measurements.md) §3 item 2). Each pair of weights below ranked the roll's groups with the signal's readings, against today's picks:

| Sharpness | Subject sharpness | Marked groups right (of 20) | Other picks that moved (of 119) | of them, to the sharpest subject of a group the report showed |
| --- | --- | --- | --- | --- |
| 0.8 | 0 | 1 | 0 | 0 |
| 0.8 | 0.8 | 12 | 29 | 18 |
| 0.8 | 1.6 | 14 | 37 | 27 |
| 0.8 | 2.0 | 15 | 40 | 29 |
| **0.8** | **2.4** | **16** | **40** | **29** |
| 0.8 | 3.2 | 16 | 41 | 31 |
| 0.8 | 4.8 | 16 | 44 | 34 |
| 0.2 | 0.6 | 16 | 38 | 28 |
| 0.1 | 0.8 | 17 | 42 | 32 |

1. 2.4 is the smallest subject weight that gets 16 of the 20 right with the whole frame at 0.8. A larger one moves more unmarked picks and gets no more right.
2. Of the 4 missed, 2 (groups 45 and 165) cannot be got with the 0.2% floor: the report chose the sharpest subject among masks of 1% or more, and in both a frame whose mask covers 0.4% to 0.7% has a sharper subject still. The other 2 (groups 8 and 253) are near-ties on the subject that the whole frame decides. Getting them needs the whole frame at an eighth of the subject's weight or less (17 of 20 at 0.2 and 1.6, 18 at 0.1 and 3.2), and then a frame with no subject ranks as much on exposure as on sharpness, or more.
3. Of the 40 other picks that move, 29 go to the frame with the sharpest subject in a group the report showed and John did not mark: the change he marked right 20 times out of 20. 2 move elsewhere in those groups. 9 move in groups the report did not show: 7 to the frame with the group's sharpest subject (3 of them with masks of 0.2% to 1%, which the report left out), 1 between subjects within 2% of each other, and 1, in group 336, to a frame with no subject over one whose mask covers 1.3% (§13 item 11).

**Why constants and not tuning-file keys.** The floor and the mask's threshold work on the mask, which the catalogue does not keep: it keeps one reading per signal and shot, and a migration was ruled out for this phase (D4 (a)). A change to either takes effect on the next `analyse`. The weight is tuned like any other.

**The measured basis.** Over the measured roll's 908 previews on the Mac, the signal gave the same readings as the harness that measured U²-Net ([journal](../journal/261217-model-measurements.md) §3): every mask's area within 0.001 percentage points, every subject's variance within 0.04%, and the same 56 frames under the floor. Subject variances ran from 40 to 8115, median 686, so no subject was "Blurry" or "Soft". The pass took 727 s, 0.8 s a preview at 2 threads.

**Tests.** `tests/analysis/subject_fakes.py` stands in for U²-Net with masks made to order, on generated scenes whose subject and background are each sharp or soft, so every branch above is tested without a model file. The tests marked `requires_models` run the real U²-Net on the public-domain portrait `tests/fixtures/faces/open.jpg`: the signal alone finds its subject and reads a blurred copy as softer, and `analyse_roll` picks the sharp copy over a blurred one.

### 4.4 Composition

`Composition` in `composition.py` is the signal pass `composition`. It gives two readings, `placement` (default weight 0.2) and `subject_size` (default weight 0), and opens no model file: it reads the subject's mask that subject sharpness hands on (`SUBJECT_MASK`, §4.3), so it runs after that pass in `DEFAULT_MODEL_SIGNALS`, and the run refuses another order (§4.1). Its `reads_preview` is `False`: the run opens no preview for it and hands it an empty image, and its seconds, recorded under `composition` like any pass's, are the mask's reading alone (§4.1).

**What it reads.** The pure functions of `composition.py` read the shared mask: 64 cells on its longer edge, the frame's aspect kept, each cell the subject's share of the pixels it covers from 0 to 255. Positions are fractions of the frame's width and height. They mirror the measuring harness's placement geometry (`mask_geometry` and `placement_verdict` in `scripts/measure_models.py`), with the thresholds John's marks of its verdicts set at gate G1 (#81, D28).

| Measure | Function | How |
| --- | --- | --- |
| the subject's share of the frame | `subject_share` | the mask's mean over 255 |
| its centre of mass, `(x, y)` | `centroid` | each cell weighed by its share of subject, at the cell's centre; none for an empty mask |
| distance to the nearest thirds point, and to the centre | `thirds_distance`, `centre_distance` | straight-line, in fractions of the frame |
| how much of each frame edge it covers | `edge_shares` | the mean share of the top and bottom rows and the left and right columns |
| how much of it is cut off | `cut_off_share` | the weighted share of the subject's border on the frame's edge. The subject is the cells at least half subject (`CELL_THRESHOLD`, 128), and its border those with a side neighbour outside it, outside the frame included. A border cell on the top, left or right edge counts 1, and one on the bottom edge alone 0.75 (`BOTTOM_EDGE_WEIGHT`) |

`geometry` gathers them, and `placement` gives the harness's word, in this order:

1. **no subject**: a subject under 1% of the frame (`MIN_PLACEMENT_AREA`), or an empty mask.
2. **cut off**: a weighted share of 0.28 or more of the subject's border on the frame's edge (`CUT_OFF`).
3. **centred**: the centroid within 0.06 of the centre (`CENTRE_NEAR`). It is checked before a third, so it keeps a tie.
4. **on a third**: the centroid within 0.09 of a thirds point (`THIRDS_NEAR`).
5. **elsewhere**: any other whole subject.

**Set at G1.** John marked 20 of the harness's verdicts on the measured roll, 11 of them right, and set the rules from them (D28 on #81):

1. Centred was right at 0.047 and 0.049 from the centre and wrong at 0.072 twice, so its reach is 0.06, down from the harness's 0.08. A third's widens to 0.09.
2. Cut off was right at a border share of 0.295 and 0.384 and wrong at 0.247 and 0.264, so the line is 0.28, up from 0.15.
3. A subject cropped by the bottom edge alone, a person cut at the waist or chest, is framing to John, not cut off. So a border cell on the bottom edge counts less. D28 suggested half to start, but at half both frames John marked cut off fell under 0.28 on the 64-cell mask, below a frame cropped at the top that he marked wrong, so no line could hold all four. Three quarters is the round weight nearest half that keeps both of his cut-off frames cut off and the wrong ones not.
4. A very small subject is no subject. John put the floor at about 1%. Frames he marked wrong as elsewhere had subjects of 0.8% and 3%, and one he marked right as centred had 0.5%, so no floor agrees with all three. The floor is 1%, John's figure: on the 64-cell mask it is about 27 cells, the least that gives a centroid and a border worth reading. That one centred frame is the mark it costs. Subject sharpness keeps its own floor of 0.2% (§4.3).

Rebuilt from the harness's saved masks the way `subject.py` reduces a mask, the marked frames' verdicts agree with John's marks 16 times in 20 under these rules, against 12 under the harness's rules on the same 64-cell masks. A mark of wrong says the word was wrong, not which word was right, so a verdict counts as agreeing when it keeps a word marked right or changes one marked wrong.

**The readings.** With no subject the pass gives no reading, and the shot ranks on its other signals, as subject sharpness does under its own floor (§4.3). So does a shot with no mask: one with no preview, which no pass looks at, and a video, which is never measured. Otherwise:

| Reading | Value | Score | Reason |
| --- | --- | --- | --- |
| `placement` | the centroid's distance to the nearer of a thirds point and the centre | 1 centred or on a third (`PLACED_SCORE`), 0.5 elsewhere (`ELSEWHERE_SCORE`), 0 cut off (`CUT_OFF_SCORE`) | "Subject cut off" when cut off (`REASON_CUT_OFF`) |
| `subject_size` | the subject's share of the frame | that share over 0.1 (`SIZE_FULL`), at most 1 | none |

**Search.** A shot search for `subject cut off` or `cut off` finds the reason ([api.md](api.md) §4.14). The reasons of detection (§4.6) and depth (§4.7) have their words too: `cluttered` or `clutter` for "Cluttered", `flat depth` or `flat` for "Flat depth", and `subject in a softer layer`, `softer layer` or `soft layer` for "Subject in a softer layer".

**Never a skip on its own.** "Subject cut off" lowers the score and shows on the tile. It never makes a shot a suggested skip: `scoring._reject_reason` reads neither reading, so a cut-off frame alone in its group is still its pick (§5, §6).

**Provisional.** Every threshold, score and both weights are module constants in one block at the top of `composition.py`, each with a comment saying where it came from. The thresholds were set from G1's 20 marks (#81, D28), and the next marks move them. The scores and the weights are a starting point the marks did not reach, as John marked verdicts, not scores: `placement` weighs 0.2, as exposure does, and `subject_size` weighs 0, so it is stored and has a slider but counts toward no score until the marks say how a subject's size should count. Like the other model signals' thresholds, they are constants and not tuning-file keys: the mask is not stored, so a change takes effect on the next `analyse`. The weights are tuned like any other.

**Tests.** `tests/analysis/test_composition.py` runs every function on generated masks, a centred, a thirds-placed, an elsewhere, a cut-off, a bottom-cropped, a too-small and an empty one, and runs the pass through `analyse_roll` behind subject sharpness on `subject_fakes.MaskSession`'s masks, with a shot with no preview and a video in the roll.

### 4.5 Aesthetic

`Aesthetic` in `aesthetic.py` is the model signal `aesthetic`, default weight 0.1. It reads how pleasing the whole frame looks, as NIMA scores it ([ADR-0029](adr/0029-nima-scores-the-aesthetics.md)). It is one input to ranking, never the verdict.

**What it reads.** NIMA (Inception-ResNet-v2, trained on AVA, §11) reads the 2048 px preview as torchvision prepared it for the conversion (`nima_input`):

1. The shorter side is resized to 299 px (`NIMA_EDGE`), bilinear, and the longer to `int(299 × longer / shorter)`.
2. The centre 299 by 299 is cropped. Its offset on each side is `round((resized - 299) / 2)`, rounded half to even as Python's `round` does.
3. The pixels are scaled by 1/255, then less 0.5 and over 0.5 per channel (`NIMA_MEAN`, `NIMA_STD`), as a 1 by 3 by 299 by 299 float32 array.

Its output `score` (`NIMA_OUTPUT`), shape [1], runs from 1 to 10, higher better: AVA's ten-bin mean, folded into the graph.

**The reading.** The value is NIMA's score as it is. The score maps it from 0 to 1 on the spread of John's real roll, `2026-05-04_x100vi_02`, measured on 2026-12-18 (908 shots, #81, G1): NIMA ran from 2.922 to 5.945 there, median 4.645.

| Constant in `aesthetic.py` | Value | What it is |
| --- | --- | --- |
| `AESTHETIC_LOW` | 4.006 | the roll's 5th percentile, which scores 0 |
| `AESTHETIC_HIGH` | 5.243 | the roll's 95th percentile, which scores 1 |
| `AESTHETIC_WEIGHT` | 0.1 | the default weight |

1. Between the two ends the score is a straight line, and beyond them it is clipped to 0 or 1 (`aesthetic_score`). It never falls as NIMA's score rises.
2. The reading carries no reason, so the tile shows no word for it.
3. A score that is not a finite number is a fault in the model: a `ValueError`, which stops the run (§4.1 item 7).
4. A shot with no preview and a video get no reading, as for every model signal, and rank on their other signals.

**The weight.** 0.1, as closed eyes, and half of exposure. At G1 NIMA agreed with 8 of the 10 pairs where John preferred one frame, the best of six candidates, but 10 pairs is a thin sample ([journal](../journal/261218-composition-measurements.md)). The weight is tuned like any other.

**Never a skip.** A low aesthetic score lowers a frame's score and so its rank, and nothing more: `scoring._reject_reason` does not read it, so a frame alone in its group is still its pick (§5, §6).

**Its place in the order.** It runs last of `DEFAULT_MODEL_SIGNALS`, after depth (§4.7). It reads and hands on no shared result, so any place is legal. Last keeps every earlier reading in its stored place and slider, and adds the new slider at the end. Each pass's sessions are freed before the next opens (§4.1 item 3), so the order moves no peak: NIMA peaked at 586 MiB on the guest, under U²-Net's 987 MiB, on a guest of 3 GiB. It takes 0.16 s a photo there at 2 threads, about 2.5 minutes for a roll of 908.

**The measured basis.** On the 20 public photos the conversion checked, each reduced to a 2048 px preview as the run makes one, the signal reproduces the conversion's scores within 0.00001 on the Mac. On the guest it ran inside `analyse` on 150 shots of a real roll (2026-12-18, [runbook.md](runbook.md) §3.1 item 11), where its scores were not compared with the conversion's.

**Tests.** `tests/analysis/test_aesthetic.py` checks the input against crops and normalisation computed by hand on generated images, and runs the signal on a tiny graph written by hand (`model_fakes.mean_model`), whose `score` is its input's mean plus an offset, under a real ONNX Runtime session: the reading equals the graph's output to 1e-4. It checks that the score is monotone and clipped, that the lowest score is no suggested skip, and, through `analyse_roll`, that a shot with no preview and a video get no reading while the run carries on.

### 4.6 Detection

`Detection` in `detection.py` is the signal pass `detection`. It gives one reading, `subject_prominence` (default weight 0.2), from D-FINE-S's boxes read against the subject's mask (`SUBJECT_MASK`, §4.3), so it runs after subject sharpness in `DEFAULT_MODEL_SIGNALS`, beside composition and before depth (§4.7) and the aesthetic score (§4.5), and the run refuses another order (§4.1). It opens `dfine_s.onnx` ([ADR-0027](adr/0027-d-fine-s-finds-the-supporting-subjects.md), §11) and hands each shot's boxes on as the shared result `detections`.

**What it reads.** D-FINE-S, trained on COCO's 80 classes, reads the 2048 px preview squashed to 640 by 640 and scaled to 0..1 (`dfine_input`, §11 item 7). `decode` reads its answer as the measuring harness's `decode_detr` reads it, and as Transformers' post-processing does:

1. The sigmoid of each of the 300 queries' 80 class logits.
2. The best 300 (query, class) pairs over all of them (`MAX_BOXES`), a tie kept in index order, each with its query's box. One query can so give boxes of two classes. The verdict counts boxes by their corners, so such a pair is one object, not two competing ones: a car scored as car and truck does not make a frame cluttered.
3. Each pair scoring 0.5 or more (`MIN_SCORE`) is a box. Its `[cx, cy, w, h]` are fractions of the input, which is the whole frame squashed, so they are fractions of the frame. Each corner is clipped to the frame.

**Each box's role.** `role_of` mirrors the harness's `box_relations`, on the subject's cells: those of the shared mask at least half subject (`CELL_THRESHOLD`, 128 of 255, as composition cuts it). Each cell stands at its centre. In this order:

| Role | When | Constant |
| --- | --- | --- |
| subject | the box is at least half subject cells, or holds at least half of them | `SUBJECT_OVERLAP`, 0.5 |
| supporting | its gap to the nearest subject cell is 0.1 of the mask's longer edge or less, 0 when they meet | `NEAR_SUBJECT`, 0.1 |
| competing | farther, and covering 5% of the frame or more | `LARGE_BOX`, 0.05 |
| minor | farther and smaller | |

With no mask, or no subject cell in it, no box has a role.

**The verdict.** `verdict` mirrors the harness's `detection_verdict`: "no subject" without a subject; "cluttered" with two competing boxes or more (`CLUTTERED_FROM`); "with competing" with one; "with supporting" with none competing and one supporting; else "lone subject", a subject with no box at all included. Minor boxes count toward no verdict.

**Validated at G1.** John marked D-FINE-S's verdicts on 20 frames of the measured roll right 16 times, the most of five detectors ([journal](../journal/261218-composition-measurements.md) §3, #81). The four constants above are the harness's as he marked them, unchanged. The harness read a mask of 320 px on its longer edge, and the pass reads the 64-cell shared mask: on 20 public photos with the real models the two gave the same verdict 18 times, and the 2 that differ, subjects under 1% of the frame, move between "with supporting" and "lone subject", which score the same. On the same 64-cell masks the pass gave the harness's roles on all 20.

**The reading.** With no subject the pass gives no reading, and the shot ranks on its other signals. So does a shot with no mask: one with no preview, which no pass looks at, and a video, which is never measured. Otherwise:

| Reading | Value | Score | Reason |
| --- | --- | --- | --- |
| `subject_prominence` | the number of competing boxes | 1 for a lone subject (`LONE_SCORE`) or one with supporting boxes (`SUPPORTED_SCORE`), 0.5 with one competing (`COMPETING_SCORE`), 0 cluttered (`CLUTTERED_SCORE`) | "Cluttered" when cluttered (`REASON_CLUTTERED`) |

**"Cluttered" reads competing boxes.** The reason fires at the harness's own "cluttered" verdict, two competing boxes or more, which John's G1 marks covered. One competing box is a second subject, "with competing", and lowers the score without the word. A count of minor boxes was the other choice, and G1 marked no line for it. On 20 public photos, 4 frames held 12 to 24 minor boxes, people and cars far off in street and crowd scenes, so any line would have rested on no mark. Minor boxes stay out of the verdict until marks set one.

**Never a skip on its own.** "Cluttered" lowers the score and shows on the tile. It never makes a shot a suggested skip: `scoring._reject_reason` does not read the reading, so a cluttered frame alone in its group is still its pick (§5, §6).

**Provisional.** The roles' constants and `CLUTTERED_FROM` are the harness's, validated at G1. The scores and the weight are a starting point the marks did not reach, as John marked verdicts, not scores: a subject with supporting boxes scores as a lone one, since a person with their dog is a subject with company, and the reading weighs 0.2, as exposure and placement do. Every one is a module constant at the top of `detection.py`, and, as for the other model signals, not a tuning-file key: the boxes are not stored, so a change takes effect on the next `analyse`. The weight is tuned like any other.

**The boxes for the overlay.** The shot view's overlay (W14, #81) draws each box with its role. `overlay(boxes, mask)` is the pure function that gives them: each a `Detected` of a `Box` (corners as fractions of the frame, score, COCO class and its name) and its role, or none without a subject, and `Detected.as_json()` the shape an API would send. The pass hands them on as the shared result `detections` (`DETECTIONS`), packed by `pack` into one float32 array of a row per box (corners, score, class, role), at most 300 rows of 7, 8,400 bytes, and `unpack` reads them back. A shared result lives for the run alone (§4.1), and the catalogue keeps readings only. John decided that the overlay's data lives in the preview cache, beside the shot's previews (#81, D24 (a)), so `_analyse` writes each photo's `detections` there after the signal passes (§2.6), and the review API serves them ([api.md](api.md) §4.17).

**Tests.** `tests/analysis/test_detection.py` checks the decoding on a case worked by hand, each role and verdict on generated masks and boxes, the reading's scores, "Cluttered" and that it is never a skip, the overlay's boxes and their packing, and the pass through `analyse_roll` behind subject sharpness on `subject_fakes.MaskSession`'s masks and made-up detector answers, with a shot with no preview and a video in the roll. One test runs a real ONNX Runtime session on a hand-written graph of the export's input and output names. The test marked `requires_models` runs the real D-FINE-S and U²-Net on `tests/fixtures/faces/open.jpg` and finds its person as the subject, a lone subject. With every default file fetched, the opt-in tests of closed eyes and subject sharpness run detection inside `analyse_roll` too.

### 4.7 Depth

`Depth` in `depth.py` is the signal pass `depth`. It gives one reading, `depth` (default weight 0.1), opens MiDaS v2.1 small (§11, [ADR-0028](adr/0028-midas-small-reads-the-depth.md)), reads the subject's mask (`SUBJECT_MASK`, §4.3) and hands on one shared result, `depth_bands` (`DEPTH_BANDS`). It comes after subject sharpness, between detection (§4.6) and the aesthetic score (§4.5) in `DEFAULT_MODEL_SIGNALS`, beside the other readings of the subject's place, and the run refuses an order that puts it before subject sharpness (§4.1). It reads the preview (`reads_preview`).

**What it reads.** `midas_input` squashes the 2048 px preview to 256 by 256 (bicubic), scales it to 0..1 and normalises it by ImageNet's mean and spread, with `MIDAS_EDGE`, `MIDAS_MEAN` and `MIDAS_STD` from `models.py` (§11 item 8). MiDaS's one output, a batch of one map, is relative inverse depth: larger is nearer, and a value means something only beside the other values of the same frame. `nearness_on_frame` lays the map back on the 1024 px frame the cheap pass reads (`signals.frame_of`), bilinearly, which undoes the squash. An answer holding a value that is not a finite number gives no reading.

**The bands.** `depth_bands` is the measuring harness's split (`depth_bands` in `scripts/measure_models.py`), the one John's marks were taken on at G1 (#81), ported with tests:

1. The values are stretched between their 2nd and 98th percentiles (`STRETCH_PERCENTILES`) and clipped to 0..1, as the depth is relative and has stray extremes.
2. A one-dimensional k-means with three centres, starting at 1/6, 1/2 and 5/6, moves by Lloyd's steps on a 256-bin histogram until no centre moves more than 1e-7, or for 200 steps.
3. Each pixel takes its nearest centre: foreground (0), middle (1) or background (2), nearest first. It is no split into thirds by quantile, so a band can be small, large or empty, and its share says so.
4. `separation` is Otsu's measure, the share of the values' variance between the bands: near 1 for clean layers. A map with no spread is all middle, with no separation.

| Measure | Function | How |
| --- | --- | --- |
| each band's detail | `band_sharpness` | the Laplacian variance of the band's inner pixels on the frame's grey, the measure of whole-frame and subject sharpness (§4, §4.3). A band of fewer than 64 pixels (`BAND_MIN_PIXELS`, the harness's floor) has none |
| the sharpest band | `sharpest_band` | the band with the most detail, the nearer on a tie |
| the subject's band | `subject_band` | the band holding most of the subject: each mask cell votes for the band at its centre, weighted by its share of subject, a tie going to the nearer band. The harness read the band under the centroid, which lies between two people standing apart. A mask under 0.2% of the frame (`subject.MIN_SUBJECT_AREA`) is no subject, as for subject sharpness |

**The reading.**

| Reading | Value | Score | Reasons |
| --- | --- | --- | --- |
| `depth` | the separation, from 0 to 1 | the mean of the layering and, when the subject's band is judged, the focus | "Flat depth" (`REASON_FLAT`); "Subject in a softer layer" (`REASON_SOFTER_LAYER`) |

1. **Flat.** A split is flat when its separation is under 0.84 (`FLAT_SEPARATION`) or one band holds 85% of the frame or more (`FLAT_SHARE`). A flat frame scores 0 and carries "Flat depth". Its subject's band is not judged: on a flat map the bands say little of where the focus lies.
2. **Layering.** Otherwise, the separation's place on a straight line from 0.84 (0) to 0.95 (1, `FULL_SEPARATION`), at most 1.
3. **Focus.** The subject's band is judged when the frame has a subject, the subject's band has a detail measure and the split is not flat. The focus is the subject band's variance over the sharpest band's, at most 1, so 1 when the subject sits in the sharpest band. A subject band with a quarter of the sharpest band's variance or less (`SHARPER_BY`, 4, pending John's D29 on #81) carries "Subject in a softer layer". A frame with no detail in any band has no softer layer.
4. **No subject.** A shot with no mask, or a mask under the floor, scores on its layering alone and gets no word on its subject's layer. A shot with no preview, and a video, is never measured, as for every pass (§4.4).

**Never a skip on its own.** Both reasons lower the score and show on the tile. Neither makes a shot a suggested skip: `scoring._reject_reason` reads neither, so a flat frame alone in its group is still its pick (§5, §6).

**Why these numbers.** John marked the harness's bands at G1, not scores or reasons, and every depth model agreed with about half of his 20 marked frames ([journal](../journal/261218-composition-measurements.md) §3). So each number is a starting point, a module constant with its basis beside it, chosen on generated maps and on the harness's saved readings of the measured roll's 908 frames:

1. The split stretches every map to 0..1, so separation reads the shape of the values, not their range. Pure Gaussian noise so stretched separates at 0.83, an even ramp at 0.89 and clean planes at 0.99 or more. 0.84 sits just above the noise. On the roll separation ran from 0.79 to 0.99, and 0.95 is about its 90th percentile.
2. On the roll the largest band held at most 89% of a frame, and 6 frames had one at 85% or more. With both rules, 43 frames (5%) are flat.
3. Laplacian variance goes with the square of fine contrast, so a quarter of the variance is half the fine detail. The subject's band was the sharpest on only 343 of the 908 frames: a band's own texture, skin against foliage, moves its detail as much as focus does. At a quarter the reason fires on 100 frames (11%), at half the variance on 262 (29%).
4. The weight is 0.1 (`DEPTH_WEIGHT`), half of placement's, as John chose a low weight: depth serves mostly as a reason line and an overlay layer, and he may revisit the model (#81, D27).

**What it hands on.** `band_map` reduces the frame's labels to 64 px on the longer edge (`subject.MASK_EDGE`) by nearest neighbour, as the harness drew its overlay, with the frame's aspect kept: `uint8` cells of 0, 1 or 2, at most 4 KiB a shot. It is the subject mask's size for the same frame (§4.3), so the two lie cell on cell, and `subject_band` reads it as it reads the frame's labels. Like every shared result it lasts the run alone (§4.1): no pass reads it, and the catalogue does not store it.

**How the overlay gets the bands.** The overlay draws the bands as traced lines (#81, G2) and, since 2026-12-19, as shaded areas in the reviewer's colour set (D36), both traced by the review API from the same band map, and John decided that its data lives in the preview cache, beside the previews (#81, D24 (a)). The run lets the shared results go when its passes end, so after the signal passes and before `shared` goes it writes each photo's `depth_bands`, and `subject_mask` for the mask layer, into the cache beside the shot's preview, under the preview's key (§2.6). Nothing else needs storing: a band's share is its count of cells over the map's, and `subject_band(bands, mask)` names the subject's band. A shot analysed before then has no overlay file, and the app shows no overlay for it.

**Why constants and not tuning-file keys.** The thresholds work on the map, which the catalogue does not keep, as for composition (§4.4): a change takes effect on the next `analyse`. The weight is tuned like any other.

**The measured basis.** On 20 public-domain photos on the Mac, with the real MiDaS laid on the frame as here, `depth_bands` gave the harness's labels and separation exactly on every one. MiDaS took 0.08 s a photo at 2 threads, and the whole pass 0.13 s with the frame, the split and the Laplacian; ADR-0028 has 0.07 s for the model on the guest. None of the 20 was flat or had its subject in a softer layer.

**Tests.** `tests/analysis/test_depth.py` checks the split against hand-computed cases, runs every other function on generated maps, and runs the pass on `NearnessSession`, a fake MiDaS answering planes made to order, on scenes whose planes are each sharp or soft: three layers with a sharp middle subject outscore a flat frame. It runs the pass through `analyse_roll` behind subject sharpness, with a shot with no preview and a video in the roll. The test marked `requires_models` runs the real U²-Net and MiDaS on `tests/fixtures/faces/open.jpg`, where the face lies in the nearest band.

## 5. Scoring and the tuning file

`Settings.weights_file` (`10_cull/weights.json`) holds everything a person tunes. `load_tuning` writes the file with the defaults when it is missing.

```json
{
  "weights": {"sharpness": 0.8, "exposure": 0.2, "subject_sharpness": 2.4, "closed_eyes": 0.1,
              "placement": 0.2, "subject_size": 0.0, "subject_prominence": 0.2,
              "depth": 0.1, "aesthetic": 0.1},
  "blur_floor": 0.05,
  "burst_gap_seconds": 2.0,
  "similar_distance": 8,
  "look_alike_similarity": 0.951
}
```

| Key | Meaning | Takes effect |
| --- | --- | --- |
| `weights` | one number of 0 or more per signal. A signal left out keeps its default, so a file written before subject sharpness weighs it 2.4. The two sharpness weights weigh roll-relative scores (§5.2) | on `--rerank` and `analyse` |
| `blur_floor` | an absolute sharpness score from 0 to 1 (default 0.05, a variance of about 5). A frame below it, read on its subject when it has one (§4.3), is "Blurry" and a suggested skip | on `--rerank` and `analyse` |
| `burst_gap_seconds` | the largest gap between neighbours in a burst, 0 or more | on `analyse` |
| `similar_distance` | the largest hash distance that merges two shots, a whole number from 0 to 64 | on `analyse` |
| `look_alike_similarity` | the smallest cosine similarity of two shots' CLIP embeddings that merges their groups, a number from 0 to 1 (default 0.951, §3.1). A file written before look-alikes takes the default | on `analyse` |

An unknown key, an unknown signal name or a value outside its range raises `TuningFileError`, which names the file, the key and the fix. `save_tuning` validates and writes the file atomically.

`rank_group(candidates, tuning, scales)` in `scoring.py` is a pure function over one group and its roll's sharpness scales (`RollScales`, §5.2).

1. A shot's score is `100 × Σ(weight × signal score) / Σ(weight)` over the signals it has a reading of, rounded to two places. Sharpness and subject sharpness count with their relative scores, each on its own roll scale, every other signal with its stored score. With every weight at 0 each score is 0.
2. Shots rank by score, best first. Capture order breaks a tie. A shot with no preview has no score and no rank.
3. A frame whose absolute sharpness score is below `blur_floor` is a suggested skip with the reason "Blurry". The score is the subject's when the frame has a subject reading, else the whole frame's (§4.3). The roll's scales play no part.
4. A frame with a judged face whose eyes are shut is a suggested skip with its closed-eyes reading's reason, "Eyes closed" or "Eyes closed (2 of 5 faces)" (§4.2). "Blurry" comes first when both hold.
5. A frame whose preview file is byte-identical to a better-ranked frame in its group is a suggested skip with the reason "Exact duplicate". No other reading makes a frame a suggested skip: "Subject cut off", "Cluttered", "Flat depth" and "Subject in a softer layer" only lower its score (§4.4, §4.6, §4.7), and so does a low aesthetic score (§4.5).
6. The best-ranked frame that is no suggested skip is the suggested pick. A group of one normal frame has that frame as its pick. A group where every frame is a suggested skip or has no preview has no pick.

### 5.1 Blurry and Soft

One absolute sharpness score gives one word. John picked the plain words "Blurry" and "Soft", set like any other reason. The score is the subject's when the frame has a subject reading, and the whole frame's otherwise (§4.3).

| Absolute sharpness score | The tile reads |
| --- | --- |
| below `blur_floor` (default 0.05) | "Blurry" |
| from `blur_floor` up to, but not including, 0.15 (`Sharpness.SOFT_BELOW`) | "Soft" |
| 0.15 or more | neither |

1. A score exactly at `blur_floor` is "Soft". A score exactly at 0.15 has neither.
2. The decision has one home. `rank_group` says "Blurry" with the tuned floor. `displayed_reasons` in `scoring.py` then drops the signal's "Soft" for that shot, and the review API sends the result. The two cannot disagree, because "Soft" is only dropped when the ranking said "Blurry".
3. Because the floor is tuned, the boundary moves with it. A floor above 0.15 leaves no "Soft" band: below the floor is "Blurry", above it neither.
4. The sharpness signal stores "Soft" for every score under 0.15, whatever the floor, so a re-rank alone moves the boundary. `displayed_reasons` does the rest at read time. With a subject, the subject's reading carries "Soft" instead and the whole frame's carries none (§4.3).
5. A "Blurry" shot is still a suggested skip. Only the word changed. The old reason was the past participle of "blur".
6. Existing rows. Analysis rows made before this change keep the old word in `analysis_shots.suggestion_reason` until the roll is analysed again or re-ranked (`analyse --rerank` rewrites it). Until then such a shot shows the old two-word reading. The stored signal reasons need no change. No migration was written.

### 5.2 The roll's sharpness scale

Ranking counts sharpness on a scale built from the roll's own spread ([ADR-0025](adr/0025-sharpness-ranks-on-its-rolls-scale.md)), so the frames of a burst rank on their real differences.

**Why.** The first real roll, `2026-05-04_x100vi_02` (936 shots, 356 groups), had variances from 41 to 6354 with a median of 600. On `v / (v + 100)` most frames scored between 0.78 and 0.95, where the curve is nearly flat. In the 77 groups of three or more, first and second place were a median 0.21 points apart out of 100. The blur floor never fired (lowest score 0.29), and John found no really blurred frame among the skipped frames of groups 118, 344 and 368.

**The scale.** `sharpness_scale(candidates, name)` in `scoring.py` reads `x = ln(1 + v)` for the readings named `name` (`sharpness` unless told otherwise) of every photo shot of the roll, not of one group, and returns a `SharpnessScale(low, high)`. `SharpnessScale.relative(v)` gives the relative score. `roll_scales(candidates)` builds the two a ranking needs, `RollScales(sharpness, subject)`: the whole frame's from every shot's sharpness, and the subject's from the subject-sharpness readings of the shots that have one (§4.3). A roll with no subject reading gets a subject scale centred on 0, which no shot reads.

1. `low` and `high` are the roll's 5th and 95th percentiles of `x` (`SPREAD_PERCENTILES`).
2. From `low` to `high` the score is a straight line from 0.15 to 0.85 (`TAIL` is 0.15). 10% more detail moves the score by the same amount anywhere on the line.
3. Below `low` and above `high` the score bends toward 0 and 1 along an exponential that starts with the line's slope. It never reaches either end, so the roll's softest and sharpest frames keep their order. They sit closer together than on the line.
4. A spread narrower than a factor of 4 in variance (`MIN_SPREAD`, `ln 4`) is widened to it about its middle. A roll of one shot, or of identical frames, scores them 0.5, and twice their variance scores 0.85. A roll with no sharpness reading gets a scale centred on a variance of 0.
5. Equal variances give equal scores, and capture order breaks the tie as before.

**Why this shape.** Percentiles rather than the minimum and maximum, so one blank or noisy frame does not squash every other. Log variance, because fine detail changes by ratio. A straight line between the percentiles, so a burst gets the same spread wherever it sits in the roll. A rank-based score was not used: it makes a frame's score a count of how many other frames lie between, which blows up near-ties in the dense middle of a roll and flattens real gaps at its ends. The parameters were chosen on a generated roll of 936 log-normal variances with the real roll's median and range: there 10% more detail moves a shot about 2 points out of 100 across the middle 90% of the roll, against 1.8 points near a variance of 150, 0.9 near 600 and 0.3 near 2400 on the absolute curve.

**What it does not change.**

1. "Blurry" and "Soft" read the absolute score (§5.1), so a roll blurred throughout still shows them. The blur floor of 0.05 is a variance of about 5 and "Soft" below 0.15 is about 18. The real roll's lowest variance, 41 (absolute score 0.29), is neither, which matches John's review.
2. Inside a group of frames with equal exposure the order is the same as on the absolute curve, because both scores rise with the variance. The exception is two frames the absolute curve rounded to the same score, which capture order used to break: on the demo roll the near-identical DEMO0029 now outranks DEMO0001 on 0.5% more variance. The scale changes how far apart scores sit, and how much sharpness weighs against exposure.
3. The tuning file keeps every key and its meaning.

**Where it is built.** `analyse` builds the scales from the readings it has just taken, and `analyse --rerank` and the tuning preview (`POST /api/tuning/preview`) from the raw values the catalogue stores (`analysis_signals.value`), so none opens an image. All three rank through `rank_roll` in `run.py`, the one place that builds the scales. A roll analysed before this change keeps its old scores until `analyse --rerank`. No migration is needed.

## 6. What a suggestion is

1. `suggestion` is `pick`, `reject` or `none`, stored in `analysis_shots` with a `suggestion_reason`. The stored value `reject` keeps its name ([ADR-0013](adr/0013-keep-or-nothing.md)). The API sends it as `skip` and the app shows "Suggested skip". A suggestion is a hint and never sets a decision: a suggested skip is not kept only because the reviewer did not mark it keep.
2. A suggestion is the starting point the contact sheet shows. The reviewer's answer is `shots.decision`, which only `Catalogue.set_decision` changes. After `analyse`, every decision is exactly what it was before.
3. Exposure, composition, detection and the aesthetic score never produce a suggested skip. They only move a frame up or down the ranking. Sharpness below the blur floor (the subject's when there is one), closed eyes and an exact duplicate do (§5).
4. Promote reads decisions. It never reads suggestions.

## 7. Re-ranking

`rerank_roll(settings, catalogue, roll_name)` reads the stored readings and the tuning file, ranks every group of photos on the roll's sharpness scales, built from the stored raw values of every photo shot (`rank_stored_roll`, §5.2), and rewrites rank, score and suggestion. A video's group is left alone. It opens no image, leaves groups, positions, readings and decisions alone, and logs one `roll_reranked` event. So a change to `burst_gap_seconds`, `similar_distance` or `look_alike_similarity` waits for the next `analyse`.

1. A roll still `ingested` has nothing to re-rank. The error says to run `analyse` first.
2. A roll that is past review is refused, as for `analyse`.
3. A caller that wants a ranking without storing it (a live slider, for one) calls `rank_stored_roll(catalogue, roll, tuning)` with a `Tuning` of its own. The re-rank stores what the same function gives, so the sliders' preview and the saved ranking cannot differ.
4. A roll analysed before the roll's sharpness scale (§5.2) gets it on its next re-rank.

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

A signal that needs a model is a model signal (§4.1):

1. Pin its files in `MODEL_FILES` (§11). A new model is a reviewed change to its pin ([ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)).
2. Write a class with a `name`, a `default_weight`, its `files` and `load(sessions)`. Keep the sessions in the function `load` returns and nowhere else, or they outlive the pass.
3. Add an instance to `DEFAULT_MODEL_SIGNALS` in `model_passes.py`. Every production analysis then needs its files. The demo roll and the tests already pass no model signal (§4.1), so CI needs none of them.
4. Test it with a real session on a small model where one exists, and the run's handling with the fakes in `tests/analysis/model_fakes.py`, which need no model file and no ONNX Runtime.

A model pass that gives several readings, or reads or hands on a shared result, is a signal pass (§4.1):

1. Pin its files as for a model signal.
2. Write a class with a `name`, its `files`, its `readings` (each a `Weighted`: a name and a default weight), the shared results it `reads` and `gives`, whether it `reads_preview`, and `load(sessions)`. A pass that measures only shared results sets `reads_preview = False`, and its function gets an empty image in place of the preview. The function `load` returns takes the preview and `shared`, and returns `{name: Reading}` for each reading it has for the shot.
3. To hand a result on, name it in `gives`, define the name as a constant in the pass's module, and set `shared[name] = array` in the function. Keep it small: reduce a map to 64 px on its longer edge, as the subject's mask is (§4.3). `SHARED_LIMIT` is 16 KiB a shot.
4. To read one, import its name from the module of the pass that gives it, name it in `reads`, take it with `shared.get(name)`, and place the pass after that one in `DEFAULT_MODEL_SIGNALS`. The run refuses another order before it opens anything.
5. Every reading of a default pass is in `TUNED_SIGNALS`, so the weights panel and the tuning file know it (§4.1 item 6 of the second list): `scoring.py` builds it from `readings_of(DEFAULT_MODEL_SIGNALS)`, so adding the pass to `DEFAULT_MODEL_SIGNALS` is enough.
6. Test the run's handling with `FakeSignalPass` in `tests/analysis/model_fakes.py`, and the pass's own function on arrays made to order.

## 11. Model files

The model signals run on ONNX Runtime, on the CPU ([ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)). `models.py` pins each file by address, size and SHA-256 in `MODEL_FILES`, with its licence. A model pass opens its files (§4.1): closed eyes opens the three face models (§4.2), subject sharpness opens U²-Net (§4.3), detection opens D-FINE-S (§4.6), the aesthetic score opens NIMA (§4.5), and the look-alike pass opens CLIP (§3.1). Composition opens none: it reads subject sharpness's mask (§4.4).

| File | Size | For | From |
| --- | --- | --- | --- |
| `clip_b32_vision.onnx` | 352 MB | look-alike groups: CLIP ViT-B/32's vision tower | Hugging Face, `Xenova/clip-vit-base-patch32` at a fixed commit |
| `u2net.onnx` | 176 MB | subject sharpness: U²-Net's mask of the subject | rembg's release `v0.0.0` |
| `mediapipe_face_detector.onnx`, `mediapipe_face_landmarks.onnx`, `mediapipe_face_blendshapes.onnx` | 6.4 MB together | closed eyes: MediaPipe's Face Landmarker as ONNX | image-roll's release `models-2026-12-17` |
| `dfine_s.onnx` | 42 MB | supporting subjects: D-FINE-S ([ADR-0027](adr/0027-d-fine-s-finds-the-supporting-subjects.md)) | Hugging Face, `onnx-community/dfine_s_coco-ONNX` at a fixed commit |
| `midas_v21_small.onnx` | 67 MB | depth: MiDaS v2.1 small ([ADR-0028](adr/0028-midas-small-reads-the-depth.md)) | the MiDaS release `v2_1` |
| `nima.onnx` | 217 MB | aesthetic score: NIMA ([ADR-0029](adr/0029-nima-scores-the-aesthetics.md)) | image-roll's release `models-2026-12-18` |

Detection reads D-FINE-S (§4.6), and depth MiDaS small (§4.7).

1. **Where they live.** `Settings.models_dir`: `IMAGE_ROLL_MODELS_DIR`, or `models/` beside the catalogue when it is unset, so on local disk when the catalogue is moved there. It is no pipeline folder: the fetch makes it.
2. **`image-roll models fetch`** downloads each file that is missing or wrong. It runs at install, never during analysis. A download goes to a temporary name in the same folder and takes the file's name only once its size and SHA-256 match. A file that fails its check is removed before the download, so a failed fetch leaves nothing at the file's name for a session to open. `--force` downloads every file again, and a present file stays until its new copy passes. Each file's fetch first removes the temporary files of that file that a killed fetch left: names of `mkstemp`'s shape for its prefix, `.<file name>.` then eight lower-case letters, digits or underscores, and nothing else. The command prints one line per file, `fetched` or `present`, and stops at the first failure. The error names the file, and for a wrong download the expected and the downloaded SHA-256. A link that breaks while the file comes down (a TLS error, a reset connection) is `Couldn't download <file> from <address>`, with the hint to check the network and fetch again; only an error writing the temporary file, renaming it or setting its mode is `Couldn't write <file> in <folder>`. Each read waits at most 60 seconds.
3. **`image-roll models check`** prints each file as `present`, `missing` or `wrong`. It checks the size first, then the SHA-256, and exits 1 unless every file is present.
4. **Opening a model.** `open_session(file, directory, threads=n)` is the one way to open one. It refuses a file that is missing or the wrong size with `ModelFileError` and the hint `image-roll models fetch`. A file of the right size that ONNX Runtime cannot parse, a damaged one, is refused with `ModelFileError` too, naming the file and what the runtime said, with the hint `image-roll models fetch --force`. Damaged means what ONNX Runtime 1.32 raised for files of a model's size that were cut short, zeroed or had bytes flipped: `InvalidProtobuf`, `InvalidGraph`, `InvalidArgument` while loading the model, or a name that is not UTF-8. Any other error, out of memory or an opset the runtime lacks (`Fail`), is not called damaged: the `ModelFileError` names the file and the runtime's version and quotes its message, and the hint says to check the machine's free memory and that the runtime is the version [ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md) pins. It reads the size only: hashing hundreds of MB at every open is too slow, so `check` is what hashes. The session uses the CPU provider alone, with `n` intra-op threads (analysis passes `IMAGE_ROLL_ANALYSIS_THREADS`, §4.1), one inter-op thread, sequential execution and no spinning, as the models were measured ([journal](../journal/261217-model-measurements.md) §2).
5. **Telemetry off.** ONNX Runtime sends usage telemetry to Microsoft by default. On the server, every analysis runs through `deploy/bin/image-roll-analyse` with no network as a second layer: a systemd unit that can open no IP connection and look up no name ([runbook.md](runbook.md) §6). The code's switch is the first: `open_session` sets `ORT_DISABLE_TELEMETRY=1` before the first `import onnxruntime` and calls `onnxruntime.disable_telemetry_events()`. Nothing else imports the runtime, so importing `models.py`, as the health check does, loads none. The analysis tests refuse every connection but one to their own server on 127.0.0.1 (`tests/analysis/conftest.py`).
6. **CLIP's input** comes from constants in `models.py`: `CLIP_EDGE` (shorter edge to 224 px, bicubic, then the centre 224 by 224), `CLIP_MEAN` and `CLIP_STD`, which `clip_input` in `look_alikes.py` applies with the export's rescale of 1/255 (§3.1). The export's `preprocessor_config.json` holds nothing else, so it is not fetched.
7. **D-FINE-S's input** comes from `DFINE_EDGE` in `models.py`: the whole preview squashed to 640 by 640 (bilinear) and scaled to 0..1, with no normalising, as `dfine_input` in `detection.py` applies it. The input is `pixel_values`, and the outputs `logits` and `pred_boxes` (§4.6, [ADR-0027](adr/0027-d-fine-s-finds-the-supporting-subjects.md)).
8. **MiDaS's input** comes from constants in `models.py`: `MIDAS_EDGE` (the whole frame squashed to 256 by 256, bicubic), `MIDAS_MEAN` and `MIDAS_STD`, which `midas_input` in `depth.py` applies after scaling to 0..1 (§4.7), as MiDaS's own `run_onnx.py` does.
9. `GET /api/health` lists the files that are missing or the wrong size in `models_not_ready` ([api.md](api.md) §4.1).

## 12. Errors

Each is an `ImageRollError` with a message and a hint. `AnalysisError` is their base.

| Error | Raised when |
| --- | --- |
| `RollNotAnalysableError` | the roll is past review: `approved`, `uploaded`, `nothing_kept` or `closed` |
| `BusyError` (`image_roll.heavy_work`) | a render is running |
| `RollNotAnalysedError` | `--rerank` names a roll that is still `ingested` |
| `RollFolderMissingError` | `00_inbox/<roll>/` is not a folder |
| `TuningFileError` | the tuning file is unreadable or holds an unusable value |
| `PreviewCacheError` | a proxy cannot be written to the cache |
| `ModelFileError` | a model file cannot be fetched or written, is missing or the wrong size when an analysis starts (§4.1) or a session opens it, or cannot be loaded by ONNX Runtime (§11 item 4) |

## 13. What is unverified

1. **No real camera file is in the tests.** Every test image is generated with Pillow and numpy. The RAW tests use a small DNG written by hand in `tests/analysis/dng.py`, which LibRaw reads. Outside the tests only one roll from an X100VI, `2026-05-04_x100vi_02`, has been analysed (§5.2), so no CR3, NEF, ARW or ProRAW file has been through this code.
2. **Embedded previews of real RAW files.** Whether a given camera's RAW carries a full-size embedded JPEG, and whether that JPEG carries its own EXIF orientation, is unchecked. A camera that stores the rotation only in the RAW would give a sideways proxy for a RAW-only shot.
3. **The thresholds.** The blur floor, the reason thresholds, the burst gap and the hash distance were chosen on generated images and a few desktop wallpapers. The first real roll, `2026-05-04_x100vi_02`, showed that the absolute sharpness curve left a burst's ranks a median 0.21 points apart, which led to the roll's scale (§5.2), and that nothing in it fell below the blur floor or "Soft". Its exposure score was 0.995 or more for 74% of frames (exactly 1.0 for 14%), so exposure separates few frames; that is unchanged. A frame with shallow depth of field can score low on whole-frame sharpness while its subject is sharp: subject sharpness (§4.3) now measures the subject, on one roll so far.
4. **The roll's sharpness scale.** Its percentiles, tails and narrowest spread were chosen on a generated roll shaped like the real one, not on the real roll's stored values. On a copy of that roll's catalogue the scale changed the pick in 6 of 139 groups of two or more shots, and widened the median gap between first and second place in groups of three or more from 0.21 to 0.46 points. Inside a group of equal exposure the order changes only where the old score rounded to a tie (§5.2). The roll's 16 keepers were a demo selection, not real choices, so they cannot say whether the picks got better: that needs a roll culled for real.
5. **Speed on the homelab CPU.** Making a real roll's previews from the dataset took 0.84 s a shot on the guest (908 shots of `2026-05-04_x100vi_02`). The candidate models for the next signals were timed there one by one ([journal](../journal/261217-model-measurements.md) §2); a whole `analyse` has been timed on 150 full-resolution shots of one (370 s, [runbook.md](runbook.md) §3.1 item 11), not on a whole roll of that size. The `roll_analysed` event's `seconds` (§1) will time it pass by pass.
6. **Other rendered formats.** JPEG, HEIC, 8-bit TIFF and 16-bit greyscale TIFF and PNG are tested, each from a file Pillow wrote. A 16-bit colour TIFF, AVIF and JPEG XL are untested, and a file Pillow cannot decode becomes a shot with no preview.
7. **Real video.** Posters are tested on clips PyAV writes (MPEG-4 Part 2 in MOV, MP4, Matroska and AVI), with each quarter-turn display rotation. No camera or phone clip has been through this code, neither an X100VI MOV nor an iPhone's. An HDR clip's frame becomes 8-bit RGB with no tone mapping and can look flat. Reaching the frame at 1 second decodes every frame before it, and its cost on the homelab CPU is untimed.
8. **Look-alikes.** The threshold, 0.951, rests on one roll, where John marked 43 of 44 merges right at it (§3.1). Missed look-alikes were not counted, so whether a looser threshold would merge more groups that belong together, and how many wrong ones it would bring, is unmeasured. A roll of another camera, or of subjects unlike that roll's, has not been through it.
9. **Closed eyes.** The pitch cut-off rests on 13 frames, 6 of them marked (§4.2), and is to be checked on John's next real roll. One open face tipped up 22° is still flagged. Faces under 182 px wide, faces turned far to the side and faces partly hidden were not measured.
10. **The model files on the guest.** `models fetch` has downloaded the five Phase 1 files from their real addresses on the Mac, and each opened in a session there. On the guest `analyse` has run with them on 150 shots of a real roll ([runbook.md](runbook.md) §3.1 item 9), and `models fetch` fetched the later three files there ([journal](../journal/261218-composition-deploy.md) §1). The face models ran through `ClosedEyes`, U²-Net through `SubjectSharpness` and CLIP through `LookAlikes` over the real roll's previews on the Mac, outside `analyse` (§3.1, §4.2, §4.3). Those checks of the verdicts did not go through `analyse`. On the guest U²-Net alone timed 0.78 s a photo at 2 threads ([journal](../journal/261217-model-measurements.md) §2), about 12 minutes for a roll of 908.
11. **Subject sharpness.** Its weights rest on 20 groups of one roll, all marked the same way, and 42 more groups the report showed were not marked. The 0.2% floor rests on three marked masks of 0.2% to 0.7%. A shot with no subject reading ranks on its other signals (D9 (a)), so in a group where some frames have a subject and some do not, the two are scored on different signals: on the measured roll 2 of its 7 such groups pick a frame with no subject (3 did before), group 336 among them, where it beats a frame whose mask covers 1.3%. Whether a subject's "Blurry" and "Soft" fire where John would say so is untested on a real roll: no subject on the measured roll was soft.
12. **Composition.** Its thresholds rest on 20 marked frames of one roll (§4.4), and two of them sit close to their line: one cut-off frame John marked right reads a weighted share just over 0.28, and the frame that widened a third's reach sits just inside 0.09. The bottom edge's weight of three quarters is not John's half, and wants his word. Its scores and weights are a starting point with no marks behind them. Inside `analyse` the pass has run on generated masks, and on the guest on real photos with no marks to check it by; the verdicts were checked on the measured roll's saved masks outside it. The cut-off share is traced on the 64-cell mask, not on the frame's pixels as the harness traces it, so a subject within a cell of the edge may read as touching it, and shares read a little higher than the harness's.
13. **The aesthetic score.** Its weight rests on 10 marked pairs of one roll, and its 0 to 1 mapping on that roll's spread (§4.5). A roll of another camera or subject may sit elsewhere on NIMA's scale, so most of its frames could score 0 or 1. The real model has run inside `analyse` on the guest, where no score of it was checked against a mark (§4.5).
14. **Detection.** Its roles rest on John's G1 marks of the harness's verdicts, 16 of 20 right, on one roll (§4.6). The pass has run inside `analyse` with the real model on the opt-in test's portrait and on the guest, where "Cluttered" fired on 3 of 150 real shots ([journal](../journal/261218-composition-deploy.md) §2); nobody has marked those. Outside `analyse` it ran on 20 public photos, none of which had a competing box. Its scores and weight have no marks behind them. Whether many minor boxes should count as clutter is John's to say. The pass's own time on the guest inside `analyse` is unmeasured: the model alone took 0.30 s a photo at 2 threads there (ADR-0027), and the pass 0.13 s to 0.7 s a photo at 4 threads on the Mac. The boxes the overlay draws are stored in the preview cache (§2.6, #81 D24 (a)), and have been drawn only on fakes and the demo roll's made-up overlays.
15. **Depth.** No number of it has marks behind it (§4.7): John marked the harness's bands, and every depth model agreed with about half of his 20 frames, so the bands themselves are right about half the time on that roll. "Subject in a softer layer" compares bands of different texture, so a sharp face before sharp foliage can read as soft; its line of a quarter of the variance rests on how often it fires on the measured roll, not on marks. The subject's band is the one holding most of the subject, where the harness read the one under its centroid; John's marks were taken on the harness's reading. The pass has run inside `analyse` on fakes, opt-in on one public-domain photo with the real models, and on the guest on 150 shots of a real roll ([journal](../journal/261218-composition-deploy.md) §2), with no marks to check it by.
