# image-roll

A self-hosted workflow for getting photos and video from cameras and phones into **Immich** on the homelab: automatic ingest, a browser-based culling and editing app, then upload with immich-go.

It is **camera-agnostic**. The first source is a **Fujifilm X100VI**; the second is likely to be an **iPhone**. Nothing in the pipeline may assume one camera, one file format, or that every shot has both a RAW and a JPEG.

Each import is a **roll**. The review screen is the **contact sheet**, and the edit view is the **darkroom**. The tool is built around one person's way of working, not as a general tool for everyone: opinionated, streamlined, and flexible only where it counts.

This README records the design discussion and the decisions made so far (December 2026). The build started on 2026-12-12. For the code, see [docs/architecture.md](docs/architecture.md), [docs/development.md](docs/development.md) and the [decisions in force](docs/adr/in-force.md).

---

## Goals

- Get photos and videos off each source without slow, clunky transfers such as the X100VI's WiFi.
- Accept any mix of formats per shot: RAW+JPEG pairs, RAW only, JPEG only, HEIC, or others.
- Store and track videos alongside photos. Videos aren't analysed or edited for now.
- Keep only the keepers, and store them safely on TrueNAS. A roll is reviewed once: the shots marked keep go on, and every other shot is deleted 14 days later.
- Cull bad and repeated shots in a web UI **before** they reach Immich.
- Do basic edits in the browser: exposure, contrast, dodge and burn, crop.
- Apply Lightroom presets to RAW files. The result needs to be close to Lightroom's, not identical.
- View, share and print from Immich.

## Decisions

| # | Decision | Status |
|---|----------|--------|
| 1 | Ingest by plugging an SD card reader into the server (or the camera itself in USB card-reader mode). A udev rule starts a systemd service. | Decided |
| 2 | A pipeline of folders, where each stage reads one directory and writes to the next, so components can be swapped. | Decided |
| 3 | **fineshyt dropped**: hobby project (3 stars, 45 commits, no releases, README calls its scoring "still buggy"). | Decided |
| 4 | **Build our own culling tool.** Use Facet (MIT licence) as a reference for its burst detection and best-of-burst logic, not as a dependency. | Decided |
| 5 | **No training on my own photos or taste.** Volume is low and the styles and purposes of my photos are too varied. Use pretrained models plus scoring weights I set by hand. | Decided |
| 6 | The web UI is where I review groups and scores and **approve** moving files to the next stage. | Decided |
| 7 | Lightroom presets on RAW via **preset → 3D LUT conversion** (approach 2). Close is good enough. | Decided |
| 8 | immich-go does the upload (RAW+JPEG stacking). It has no watch mode, so a systemd `.path` unit starts it. | Decided |
| 9 | Main RAW engine: darktable-cli for final renders, pinned at 5.8.0 with one full recipe, and rawpy for fast previews. image-roll's own code applies the LUTs ([ADR-0032](docs/adr/0032-darktable-renders-raw-files.md)). A render takes about 30 s on the guest, inside 2200 MB. The render stage is built ([docs/render.md](docs/render.md)). | Decided |
| 10 | **Camera-agnostic.** Fujifilm first, iPhone second. Camera-specific behaviour (e.g. matching LUTs) is keyed by camera make and model from EXIF, never hard-coded. | Decided |
| 11 | **The unit of work is a shot, not a file.** A shot is a group of files from one capture: RAW+JPEG, RAW only, JPEG only, HEIC, or a Live Photo (HEIC + MOV). Culling decisions apply to the whole shot. | Decided |
| 12 | **Videos are stored and tracked, but not analysed or edited** for now. They're catalogued at ingest and passed through to Immich. | Decided |
| 13 | How iPhone photos get in (Immich app, USB/Image Capture export, or iCloud export). Deferred on 2026-12-12. Until then `image-roll ingest <folder>` takes an exported folder, and nothing in the pipeline may rule a route out. | Deferred |
| 14 | **Built agentically**, with a lead agent (the engineering-team skill, on Opus) overseeing the build and handing work to subagents. See [How to build it](#how-to-build-it). Fable was named here at first and was dropped on 2026-12-17: it is never used. | Decided |
| 15 | Use the **design-system** and **engineering** skills wherever they apply. | Decided |
| 16 | **Linear (linear.app) is the UI/UX reference**: keyboard-first, fast and dense. It's a reference for how the app behaves, not a visual clone. | Decided |
| 17 | One Python package, `image_roll`, under `src/` ([ADR-0001](docs/adr/0001-one-python-package-under-src.md)). | Decided |
| 18 | The catalogue is SQLite with numbered migrations and a rollback journal, on local disk when the dataset is a network share ([ADR-0002](docs/adr/0002-sqlite-catalogue-with-numbered-migrations.md)). | Decided |
| 19 | Stage changes go through the catalogue and are logged ([ADR-0003](docs/adr/0003-stage-changes-go-through-the-catalogue.md)). | Decided |
| 20 | **Keep only the keepers.** After upload, a second copy of each kept original goes to `library/YYYY/MM/DD/`. The files not kept are set aside in `_rejected/<roll>/` and deleted 14 days later. The app has no Restore ([ADR-0010](docs/adr/0010-keep-only-the-keepers.md), which replaces ADR-0004). | Decided |
| 21 | File metadata comes from exiftool 12.88 or later ([ADR-0005](docs/adr/0005-metadata-comes-from-exiftool.md)). | Decided |
| 22 | An upload counts only when immich-go exits 0 with a clean log ([ADR-0006](docs/adr/0006-an-upload-succeeds-only-with-a-clean-log.md)). | Decided |
| 23 | Front-end framework: Vue 3, Vite and Tailwind v4 ([ADR-0007](docs/adr/0007-the-review-front-end-is-vue-3.md)). | Decided |
| 24 | **Brand direction: Safelight** (warm near-black, safelight amber accent, groups as film strips with frame numbers, IBM Plex Sans and Mono), with a grease-pencil loop round a kept shot. The cross for a reject was withdrawn with the rejected state (row 32). Picked from the [brand directions mockup](brand/design-system/mockups/261212-brand-directions/README.md). | Decided |
| 25 | Voice: plain words. The screen says group, shot, Edit and Retry preview. Strips and frame numbers are drawn and never named. Picked from round 2 of the same mockup. | Decided |
| 26 | A card file is a duplicate only while its catalogued copy is on disk. Otherwise ingest refuses the card ([ADR-0008](docs/adr/0008-a-duplicate-needs-its-copy-on-disk.md)). | Decided |
| 27 | An upload is proven by the `UPLOADED` marker a clean run writes. `READY` beside `FAILED` asks for a retry. One promote of a roll runs at a time ([ADR-0009](docs/adr/0009-the-uploaded-marker-proves-an-upload.md)). | Decided |
| 28 | The app has its own login for one user: a signed session cookie, a scrypt password hash, credentials in the environment file ([ADR-0011](docs/adr/0011-the-app-has-its-own-login.md)). Once changed on Profile, the password lives in the catalogue and the file's hash no longer opens the app ([ADR-0016](docs/adr/0016-the-password-lives-in-the-catalogue-once-changed.md)). The API side and the login screen are built. A login that the server holds back is refused at once with the seconds left, and the login screen counts them down. | Decided |
| 29 | Follow the latest stable release of Immich, immich-go and every library. A new major Immich version is adopted after a test upload passes on a test instance ([ADR-0012](docs/adr/0012-follow-the-latest-stable.md)). | Decided |
| 30 | Runs in one Proxmox guest, a VM first, with the card reader passed through. The photos are on an NFS dataset on the NAS, with the originals on a mirrored pool. The catalogue is on the guest's local disk and has its own backup. | Decided |
| 31 | Edit is shown as a disabled control that says it is coming, until the first edit view exists. The Edit view is built, so the control works. | Decided |
| 32 | **Keep or nothing.** A shot is undecided or keep. Every shot starts undecided, and only a shot marked keep goes to Immich and `library/`. Every other shot is set aside at close and deleted 14 days later. The app has no reject. A roll with nothing kept needs a second confirmation ([ADR-0013](docs/adr/0013-keep-or-nothing.md), which amends ADR-0010). | Decided |
| 33 | **Read the card once.** Ingest checksums each new card file as it writes the copy, then reads the copy back from the NAS, not from the guest's memory. A card inserted again is read but nothing is written: a file whose path and size match a catalogued file is checksummed before any copy. The check that the card reads the same twice is gone ([ADR-0015](docs/adr/0015-a-card-file-is-read-once.md)). | Decided |

---

## Architecture

### Folder layout (TrueNAS dataset)

```
photos/
  00_inbox/2026-12-11_x100vi_01/ ← one roll per import, named by date and source; read-only until the roll is closed
  10_cull/                      ← culling app state (SQLite, thumbnails, embeddings, masks, and the preset check's results in `preset-check/`); the SQLite file moves to local disk if this is a network share
  20_outbox/.staging/           ← promote step writes here first
  20_outbox/2026-12-11_x100vi_01/ ← approved roll + READY file
  30_done/                      ← batches already uploaded to Immich, on their way to library/
  library/2026/12/11/           ← the kept originals, by capture date in local time: year, month, day
  _rejected/2026-12-11_x100vi_01/ ← a closed roll's files not kept, deleted 14 days after they are set aside
  presets/                      ← exports and RAW copies for the preset check, put there by hand; only ever read, and perhaps the only copies
```

`library/` and `_rejected/<roll>/` were decided on 2026-12-12 ([ADR-0010](docs/adr/0010-keep-only-the-keepers.md)). A finished roll leaves its kept originals in `library/` and nothing else: its inbox folder and its `30_done/` folder are gone, and the files it did not keep are deleted after 14 days ([docs/promote-upload.md](docs/promote-upload.md) §13 to §15).

The safety net is ZFS snapshots on the dataset plus an offsite copy (e.g. TrueNAS Cloud Sync to Backblaze B2). A NAS on its own isn't a backup. The catalogue sits on the guest's local disk, outside those snapshots, so it has its own backup ([docs/runbook.md](docs/runbook.md) §2).

### Stages

1. **Ingest**: each source has its own small ingest adapter that ends with the same result, a new roll in `00_inbox`. For SD cards, a udev rule on card insert starts a systemd unit, which:
   - mounts the card read-only
   - copies to `00_inbox/<date>_<source>_<n>`
   - verifies checksums
   - catalogues every file (see below)
   - sends a notification (Home Assistant / ntfy)

   The card is never wiped; it's formatted in the camera.
2. **Analyse**: a background job scores and groups the photos in the new roll (see below). A video gets a poster frame and is never scored ([ADR-0021](docs/adr/0021-video-frames-come-from-pyav.md)).
3. **Review and edit** (web UI): review groups, mark the keepers, edit, approve. Every shot starts undecided, and only a shot marked keep goes on ([ADR-0013](docs/adr/0013-keep-or-nothing.md)).
4. **Promote**: copies every file of each kept shot (all formats, plus sidecars), videos included, to `.staging`, then atomically renames the roll into `20_outbox` and writes `READY`. The fallback is "keep everything": if the culler breaks, the whole roll goes through.
5. **Upload**: a systemd `.path` unit watches for `READY` (`PathExistsGlob=…/20_outbox/*/READY`) and runs `image-roll upload --all-ready`, which renames `READY` and then runs:
   ```
   IMMICH_GO_UPLOAD_API_KEY=<key> immich-go upload from-folder --server=<url> --no-ui \
     --pause-immich-jobs=false --manage-raw-jpeg=StackCoverJPG \
     --log-file=<log> --log-type=JSON <batch>
   ```
   The batch moves to `30_done` only when immich-go exits 0 and its log holds no error. A failed batch stays in the outbox with a `FAILED` marker. Flags checked against immich-go v0.32.0.

6. **Archive**: after the upload is recorded, each kept original moves from `30_done` to `library/YYYY/MM/DD/`, by the shot's capture date in local time. Immich holds one copy and `library/` holds the second. A file immich-go left out of the upload is in `library/` alone: the catalogue records it as not in Immich, and the upload summary and the app name it ([ADR-0014](docs/adr/0014-a-file-immich-go-leaves-out-is-not-in-immich.md)).
7. **Close**: each keeper's `library/` copy is verified against its catalogued checksum, then its inbox copy is removed. What remains in the inbox roll is the files of the shots not kept, and the folder is renamed to `_rejected/<roll>/`. A keeper that fails verification stops the close with nothing renamed.
8. **Sweep**: a daily timer runs `image-roll sweep`, which deletes set-aside files 14 days after they were set aside and then retires the finished roll from the catalogue. Until then `image-roll bring-back` puts them under review again. A file is deleted only when it is a verified duplicate of a `library/` copy, or its shot is not kept, its roll's upload is recorded and 14 days have passed.

Stages 6 to 8 were decided on 2026-12-12 ([ADR-0010](docs/adr/0010-keep-only-the-keepers.md)). Setting aside follows the recorded upload, never Approve: promote rebuilds the outbox from the inbox after a crash, so the inbox stays whole until the upload is done. The app has no Restore. An approved roll shows the `_rejected/<roll>/` path and the deletion date, and a shot that should have been kept is rescued from that folder by hand.

Why immich-go: it groups RAW+JPEG pairs so each shot appears once in Immich. Immich imports RAW files but doesn't stack the pairs itself. immich-go also checks for duplicates and is a single binary.

Versions: image-roll follows the latest stable release of Immich and immich-go, which on 2026-12-12 are Immich v3.4.2 and immich-go v0.32.0. A new major version of Immich is adopted only after a test upload passes on a test instance ([ADR-0012](docs/adr/0012-follow-the-latest-stable.md)). immich-go v0.32.0 predates Immich v4 and that pairing is untested.

---

## Sources, formats and the catalogue

### Sources

| Source | Status | Typical files |
|--------|--------|---------------|
| Fujifilm X100VI | First | RAF + JPG (or HEIF), MOV/MP4 video |
| iPhone | Second (ingest route deferred) | HEIC, JPG, ProRAW DNG, Live Photos (HEIC + MOV), MOV video |
| Other cameras | Later | Any RAW format LibRaw reads, JPG, HEIC, common video containers |

### Shots, not files

At ingest, files are grouped into **shots**: files from the same capture, matched by source, basename and capture time (and, for Live Photos, Apple's content identifier). Supported shapes:

- RAW + JPEG (or RAW + HEIF)
- RAW only
- JPEG only, HEIC only, or another single rendered format
- Live Photo: still + short MOV
- Sidecars (`.xmp`, `.aae`) attached to their shot

Rules that follow from this:

- A culling decision (keep, or left undecided) applies to the whole shot.
- Analysis uses the best available rendered image for the shot: the camera JPEG/HEIC if there is one, otherwise the preview embedded in the RAW, otherwise a quick `rawpy` render.
- An edit reads the RAW when it has a preset or changes the tones (exposure, contrast, a curve). An edit of the shape alone (crop, straightening, perspective) reads the JPG or HEIC. A shot with one of the two uses what it has, and one without a RAW takes no preset ([ADR-0043](docs/adr/0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md)).

### Videos

- Catalogued at ingest like any other file: checksum, size, capture time, duration, resolution, codec, source device.
- Shown on the contact sheet as poster frames, so a roll's videos are visible, but never scored or edited. A video is left undecided, so not kept, unless it is marked keep.
- Passed through to Immich unchanged.

### Catalogue

A SQLite catalogue records every file of every roll that is still in the pipeline: path, checksum (also used to catch duplicate imports: a file is a duplicate only while its catalogued copy is on disk, [ADR-0008](docs/adr/0008-a-duplicate-needs-its-copy-on-disk.md)), source, camera make and model, capture time, format, the shot it belongs to, its roll, and its stage (`inbox`, `rejected`, `promoted`, `uploaded`, `archived`, `set_aside`, `deleted`; a file is at `rejected` when promote did not keep its shot). Something can only leave the pipeline through an explicit state change, so nothing is silently lost. Once a roll is finished and the files it did not keep are deleted, the roll is retired: its rows are replaced by a short record that keeps each file's checksum, size, path and fate, so the same card inserted again imports nothing ([docs/catalogue.md](docs/catalogue.md) §11). A roll ingested by mistake is removed with `image-roll remove-roll` before it is approved.

---

## Culling engine (custom build)

Pretrained models only, with no fine-tuning. Run on the CPU with ONNX Runtime from pinned model files (the Ryzen 5 PRO 4650G has no GPU these models can use; [ADR-0026](docs/adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)), one model at a time, as part of the analysis after ingest. Phase 1's models were picked from measurements on the guest and a real roll ([journal](journal/261217-model-measurements.md)): about 1 s a photo for all of them together.

| Signal | Approach |
|--------|----------|
| Input | The shot's rendered image (camera JPEG/HEIC), or the preview embedded in the RAW (via `rawpy`), so no full RAW decoding is needed for analysis. HEIC is read with `pillow-heif` |
| Grouping | EXIF capture-time gaps (bursts) and a difference hash first, then CLIP ViT-B/32 embeddings join groups of look-alikes taken further apart |
| Closed eyes | MediaPipe Face Landmarker's models as ONNX: `eyeBlinkLeft` / `eyeBlinkRight` per face, judged only when the head faces the camera |
| Sharpness | Laplacian variance across the whole frame and **inside the subject region** (U²-Net), each with its weight |
| Subject and supporting subjects | Salient-object model (BiRefNet / U²-Net) for the main subject. D-FINE-S (COCO, as ONNX) for secondary objects ([ADR-0027](docs/adr/0027-d-fine-s-finds-the-supporting-subjects.md)). Scores: one dominant subject vs clutter, subject size and placement (thirds, cut-off at edges), whether supporting subjects sit near the main one or compete with it |
| Depth layering | MiDaS v2.1 small at 256 px ([ADR-0028](docs/adr/0028-midas-small-reads-the-depth.md)) → foreground, middle and background bands. Check each band has content, and that the subject's band is sharper than the others |
| Overall aesthetics | NIMA (Inception-ResNet-v2, AVA; exported to ONNX from `pyiqa`, [ADR-0029](docs/adr/0029-nima-scores-the-aesthetics.md)), used as one input to the score, not the verdict |

**Scoring**: a weighted sum with weights set by hand, ranked within each group; the top one or two are pre-selected.

- **Suggestions to skip** only for clear failures: closed eyes, a blurred subject, an exact duplicate. The tag reads "Suggested skip". It is a hint, never a decision.
- **Composition scores** sort photos and highlight problems. They never decide for the reviewer.

---

## Web app

**Stack:** FastAPI + SQLite, with a Vue 3 front end (Vite, Tailwind v4).

### Review

- View one group at a time with scores and reasons ("eyes closed", "subject soft", "flat depth").
- Keyboard shortcuts for keep and for clearing a keep.
- Sliders for the scoring weights, with rankings updating live, to judge how well the scoring works.
- An **Approve roll** button runs the promote step. It takes two presses, because approving can't be undone.
- Decisions go into SQLite. A kept shot can also get 1 to 5 stars, and promote sends them to Immich as an XMP sidecar beside each file of the outbox copy, never beside an original. A shot with a camera sidecar of its own reaches Immich without stars ([ADR-0022](docs/adr/0022-star-ratings-ride-on-keep.md)).

### Edits (non-destructive)

- Each photo's edits are a JSON list in SQLite; originals are never touched.
- The live preview is WebGL on a proxy image.
- A preset, exposure, contrast, a tone curve, black and white points, crop, straightening and perspective ([docs/edit.md](docs/edit.md)).
- **Dodge and burn** (not built): paint a soft-edged mask on a canvas, applied as a local exposure adjustment.
- The final render is done server-side at full resolution with numpy.

### Render pipeline

```
RAW (RAF, DNG, …) → RAW development (darktable-cli) → 16-bit TIFF
   (shots with no RAW start from their JPEG/HEIC instead)
    → the preset's LUT (darktable look → Lightroom's look with that preset)
    → user edits (exposure, contrast, curve, crop; dodge and burn is not built)
    → JPEG
```

Why RAW development is a separate step: a LUT only changes colours in an image that already exists. darktable is what creates that image from the sensor data. That means demosaicing (including Fuji's X-Trans sensor), white balance, highlight reconstruction, lens correction, noise reduction, colour space conversion and a base tone curve.

The alternatives for that step:

- **rawpy (LibRaw):** lightweight and Python-native, but weaker highlight recovery, and lens correction needs lensfun added. Good for previews.
- **RawTherapee-cli:** quality similar to darktable, with config files that are easier to generate from code.

Use the same engine for final renders and for fitting the LUTs.

---

## Lightroom presets → LUTs

The chosen approach is to convert each preset to a 3D LUT. The other options were:

- **darktable's partial Lightroom XMP import:** handles only some settings, and results differ.
- **Adobe's Lightroom API:** exact, but paid, and it sends photos to Adobe's cloud.

### One HALD per preset is enough

A HALD is a synthetic image containing every colour, so a single one records the preset's full colour transform. More HALDs add nothing.

1. Import a neutral HALD (level 8 → 64³ LUT) into Lightroom.
2. Apply the preset, with **sharpening, grain and vignetting off**.
3. Export as an uncompressed 16-bit PNG or TIFF.
4. Convert to `.cube`. That file is the preset on top of Lightroom's rendering, and the start for the LUT below.

### One LUT per preset and camera model

A chart records what a preset does on top of *Lightroom's* rendering, but our pipeline starts from *darktable's* rendering. So each preset gets a LUT of its own, fitted on photos and picked by the EXIF make and model ([ADR-0037](docs/adr/0037-one-lut-per-preset-judged-by-the-other-photos.md)). The X100VI's come first. To build them:

1. Take **15 varied RAW files from that camera**: skin, sky, foliage, low light, tungsten light. Variety matters more than count.
2. Export each from Lightroom with every preset, and once with no preset.
3. Render each with darktable. Apply the preset's chart to the render, and fit a correction that brings the result to Lightroom's export. A preset whose own strong tones spoilt its chart does without it ([ADR-0052](docs/adr/0052-a-preset-can-do-without-its-chart.md)).
4. With the LUT, learn a rule that changes each photo's exposure and contrast first ([ADR-0038](docs/adr/0038-each-photo-gets-its-own-change-before-the-lut.md)). It stands in the record beside the `.cube` file, so another program that loads only the `.cube` does not give the whole preset.

How it is done: [docs/matching.md](docs/matching.md).

### Validation

Each photo is judged by a LUT that was fitted without it and without the other photos of its scene. The web app shows Lightroom's export and our output in the same place, one switched for the other, with a colour-difference score (ΔE), to show which presets convert well.

### Known limits

- **Settings that depend on the photo's content** convert only roughly: highlights, shadows, clarity, texture, dehaze, auto settings. The rule above follows the part that changes a whole photo.
- **RAW-only settings** never reach a HALD, because Lightroom treats it as an ordinary image: white balance in Kelvin, camera profiles (including Adobe's Fuji film simulation profiles). Set white balance in the darktable base instead.
- Grain, sharpening and vignetting can't be held in a LUT.

---

## Options considered and set aside

- **Camera WiFi**: slow and clunky.
- **Frame.io Camera to Cloud**: the X100VI supports it, but it needs a paid account and goes to Adobe's cloud, not the NAS.
- **Fujifilm XApp → phone → Immich mobile backup**: fine for JPEGs on the go; RAW and video don't come across.
- **Facet as the culler**: active (≈440 stars, tests and CI, MIT licence, tagged releases since late 2026), but its higher-end models need an NVIDIA GPU. Kept as a reference implementation.
- **fineshyt**: dropped (see decisions).
- **Staging Immich user + Immich-Deduper**: less work, but no scoring for sharpness, blinks or composition.
- **digiKam in a browser (KasmVNC)**: mature, but a desktop app streamed to the browser, so clunky on a tablet.

---

## Roadmap

The order was set on 2026-12-17: finish the model signals, then RAW and presets, then the Edit view. Each phase has a GitHub tracking issue, filed when the phase starts, with its goal, its checklist and its open questions. John approves a phase before it starts and tests it on a real roll before the next one begins.

| Phase | State | Tracking issue |
|-------|-------|----------------|
| 0 Ingest | Done | none |
| 1 Culling, first version | Done: John approved it on 2026-12-18 | [#76](https://github.com/johnmathews/image-roll/issues/76) |
| 2 Composition scoring | Done: John approved it on 2026-12-18 | [#81](https://github.com/johnmathews/image-roll/issues/81) |
| 3 RAW and presets | Built and installed: waits for John's test on a real roll | [#94](https://github.com/johnmathews/image-roll/issues/94) |
| 4 Edits | In progress: the Edit view and finished photos are installed, dodge and burn is not built | [#14](https://github.com/johnmathews/image-roll/issues/14) |
| iPhone ingest | Deferred (decision 13) | none |

1. **Phase 0: ingest.** Done: udev + systemd + copy and verify for SD cards, the catalogue and grouping into shots (videos included), and the dataset with its daily snapshots. Two real-hardware checks are still to run ([#2](https://github.com/johnmathews/image-roll/issues/2)): a video to the real Immich, and the sweep's first deletions on 2026-12-29.
2. **Phase 1: culling, first version.** Done: grouping by capture time and difference hash, whole-frame sharpness on the roll's scale, exposure, the review app, and approve → promote → immich-go upload → `library/` → sweep. The model signals came after it:
   - each candidate model measured on the guest first ([journal](journal/261217-model-measurements.md));
   - closed eyes (MediaPipe's face models as ONNX);
   - subject sharpness inside a saliency mask (U²-Net);
   - near-duplicates by CLIP embeddings;
   - sliders for the scoring weights.

   Motion blur told apart from missed focus did not separate on a real roll and stays open ([#15](https://github.com/johnmathews/image-roll/issues/15)).
3. **Phase 2: composition scoring.** Done: the subject's placement and size, supporting and competing subjects (D-FINE-S), depth bands (MiDaS small) and an aesthetic score (NIMA), each with its weight on the sliders, and an overlay on the shot view that shows objects, the subject mask and the depth bands ([ADR-0027](docs/adr/0027-d-fine-s-finds-the-supporting-subjects.md) to [ADR-0030](docs/adr/0030-reviewer-preferences-live-in-the-catalogue.md)). A better subject model is left for later ([#86](https://github.com/johnmathews/image-roll/issues/86)).
4. **Phase 3: RAW and presets.** Started on 2026-12-23 ([#94](https://github.com/johnmathews/image-roll/issues/94)): darktable-cli as the RAW engine (decision 9), a LUT per Lightroom preset for the X100VI, and its validation with ΔE. Built: `image-roll render` ([docs/render.md](docs/render.md)), the tools that fit a preset's LUT and judge it ([docs/matching.md](docs/matching.md)), and the app's Presets page with each preset's sliders, curve and black and white points ([docs/presets.md](docs/presets.md)). John's first five presets pass their limits. The phase stops at rendering and comparing. Choosing a preset for a photo and sending a render to Immich belong to Phase 4.
5. **Phase 4: edits** ([#14](https://github.com/johnmathews/image-roll/issues/14)). The Edit view edits the RAW for a preset or a change of tones, and the JPG or HEIC for a crop, straightening or perspective ([ADR-0043](docs/adr/0043-an-edit-reads-the-raw-for-tones-and-the-jpg-for-shape.md)).
   - Built and installed: the Edit view with its preview in the browser ([docs/edit.md](docs/edit.md)), finished photos sent to Immich on top of their originals ([docs/promote-upload.md](docs/promote-upload.md) §17), and the RAWs of kept photos prepared ahead of time ([docs/render.md](docs/render.md) §10.6).
   - Not built: dodge and burn.
   - Not yet tried: John's test on a real roll ([#94](https://github.com/johnmathews/image-roll/issues/94)), and with it the first finished photo in the real Immich.
6. **iPhone ingest** stays deferred. Until a route is picked, `image-roll ingest <folder>` takes an exported folder.

## How to build it

This project is built by agents. A **lead agent** (the engineering-team skill, on Opus) oversees the build: it owns the plan, splits work into tasks, hands them to subagents, reviews what comes back, and keeps this README and the decision log current. John approves each phase before the next one starts.

### Roles

| Role | Who | Responsibilities |
|------|-----|------------------|
| Product owner | John | Sets priorities, answers open questions, approves phase gates, tests the work on real photos |
| Overseer | Lead agent | Plans each phase, keeps its tracking issue current, assigns subagents, reviews and merges, guards the architecture and the rules below |
| Builders | Subagents | Carry out one well-defined task each (a module, a migration, a UI view), with tests, on a branch |
| Reviewer | A separate subagent | Reviews every change without having seen it being built, so work never grades itself |

### Skills to use

| Skill | Used for |
|-------|----------|
| `engineering:system-design` / `engineering:architecture` | Module boundaries, data model, ADRs for each significant decision (stored in `docs/adr/`) |
| `engineering:testing-strategy` | Test plan for each phase, the fixture library, golden-image tests for rendering |
| `engineering:code-review` | Every change before merge |
| `engineering:debug` | Structured investigation when something fails |
| `engineering:documentation` | README, runbooks, operator notes |
| `engineering:deploy-checklist` | Before each deployment to the homelab |
| `engineering:tech-debt` | A short review at the end of each phase |
| `design:design-system` | Tokens, components and patterns, defined **before** any screens are built |
| `design:design-critique` / `design:accessibility-review` | Reviewing each screen against the Linear reference and WCAG AA |
| `design:ux-copy` | Labels, empty states, error messages, reasons shown on the contact sheet |
| `design:design-handoff` | Specs for each screen before a builder implements it |

### UI and UX reference: Linear

What we take from Linear is how it **feels to use**, not its brand, logo or exact visuals:

- **Keyboard-first:** every action has a shortcut. A command palette (`⌘K`) reaches everything. Moving through a contact sheet should need no mouse (`H`/`L` or the arrows to move, `J`/`K` by row, `P` keep, `U` or `X` clear the keep, `⌘Z` undo and `⇧⌘Z` redo, `E` edit, `⏎` open).
- **Fast:** actions update the screen at once and sync in the background. No page reloads, no spinners for local actions.
- **Dense but calm:** lots of information, little chrome. A muted palette, one accent colour, and the photos as the main thing on screen.
- **Lists and detail views:** a roll list → contact sheet → shot detail/darkroom, with the same layout patterns throughout.
- **Dark mode first**, which also suits judging photos. Light mode second.
- **Undo, not "are you sure?":** reversible actions happen immediately with an undo toast. Confirmation is only for actions that can't be undone.

The design system (tokens, typography, spacing, components) is the first design deliverable, and every screen is built from it.

### Rules for every agent

1. **Originals are sacred.** Nothing writes to, moves or deletes a file on a card, and a card is mounted read-only. A roll in `00_inbox` is read-only by file mode until the roll is closed. A file is deleted only under [ADR-0010](docs/adr/0010-keep-only-the-keepers.md)'s conditions: it is a verified duplicate of a `library/` copy, or its shot is not kept, its roll's upload is recorded and 14 days have passed.
2. **No silent loss.** A file only changes stage through an explicit, logged state change in the catalogue. That covers setting a shot that was not kept aside and deleting it. Nothing is deleted without a catalogue record of what it was.
3. **Camera-agnostic.** No hard-coded camera models, formats or "every shot has a RAW and a JPEG" assumptions. Camera-specific behaviour is keyed by EXIF make and model.
4. **Shots, not files.** Every feature works on shots (see above), including single-file shots and Live Photos.
5. **Small, reviewed changes.** One task per branch, tests included, independently reviewed before merge.
6. **Decisions are written down.** Significant choices get an ADR; this README's decision table stays current.
7. **Ask, don't guess, on open questions.** The overseer escalates anything marked *Open* to John rather than deciding it.

### Repository layout

```
image-roll/
  README.md
  CLAUDE.md               ← agent instructions: these rules, commands, conventions
  pyproject.toml          ← uv project: dependencies, ruff, mypy, pytest, coverage
  src/image_roll/         ← the one Python package
    config.py             ← settings and every pipeline path
    cli.py                ← the image-roll command
    catalogue/            ← models, SQLite store, migrations, formats, metadata, shot grouping
    ingest/               ← ingest adapters: copy, verify, build a roll
    analysis/             ← previews, grouping, signals, scoring (CPU)
    promote/              ← copy kept shots to the outbox
    upload/               ← run immich-go
    lut/                  ← Lightroom presets as LUTs
    presets/              ← the preset check behind the app's Presets page
    render/               ← RAW files to 16-bit TIFFs with darktable
    edit/                 ← an edit of a photo: its document, shape and picture
    finished/             ← finished photos: made at full size and sent to Immich
    web/                  ← FastAPI review API, and serving the built review app
    demo/                 ← a drawn demo roll with every shot shape
  tests/                  ← mirrors the package; builders for synthetic rolls of every shot shape
  frontend/               ← the review app: Vue 3, Vite, Tailwind v4
  scripts/                ← the ADR digest check, the design-system gate and preview
  docs/                   ← one page per part (CLAUDE.md lists them)
    adr/                  ← architecture decision records and the digest of those in force
  brand/design-system/    ← brand, tokens, components, mockups
  deploy/                 ← udev rule, systemd units, environment file
  Dockerfile              ← the container image
  .github/workflows/      ← CI, and the image build and publish
  journal/                ← dated development notes
```

### How each phase runs

1. **Tracking issue:** the overseer files the phase's GitHub tracking issue with its goal, its checklist and its open questions, links it from the [roadmap](#roadmap), and John approves it. There is no separate brief: the plan lives in the issue, and the decisions in ADRs and the journal.
2. **Design** (UI phases): design-system updates and screen specs, then a critique against the Linear reference.
3. **Build:** subagents take tasks in parallel where they don't depend on each other.
4. **Review:** an independent code review for every change, an accessibility review for every screen.
5. **Verify:** run the full test suite plus an end-to-end run of a fixture roll from ingest to Immich (on a test Immich instance or user).
6. **Gate:** John tests on a real roll and approves. Then a tech-debt pass, and the README and ADRs are updated before the next phase.

### Definition of done (every task)

- Tests pass, including the fixture rolls that cover every shot shape.
- Independent review completed and comments resolved.
- No writes outside the task's allowed paths; originals untouched (checked by a test).
- Docs and ADRs updated where behaviour or decisions changed.
- For UI work: matches the design system, fully keyboard-operable, passes the accessibility review.

## Homelab context

- Proxmox host (Ryzen 5 PRO 4650G, no discrete GPU).
- TrueNAS for storage.
- Immich, Home Assistant, Traefik, Tailscale and Cloudflare Tunnels already running.
- The NAS disks under the photo dataset sleep from midnight to 09:00 to save energy. Nothing scheduled in image-roll reads or writes the dataset then: the timers keep quiet hours ([runbook](docs/runbook.md) §5), and the dataset's snapshot task runs once a day after 09:00. New scheduled work, such as analysing old rolls again with new models, keeps the same hours.

## References

- Immich RAW and RAW+JPEG handling: https://www.ssdnodes.com/learn/lang/ja/immich-raw-photos-and-raw-jpeg-pairs
- immich-go: https://github.com/simulot/immich-go
- Facet: https://github.com/ncoevoet/facet
- fineshyt: https://github.com/qweliant/fineshyt
- darktable Lightroom sidecar import: https://docs.darktable.org/usermanual/stable/en/overview/sidecar-files/sidecar-import/
- Adobe Lightroom API (apply XMP): https://developer.adobe.com/firefly-services/docs/lightroom/guides/apply-xmp
- Lightroom preset → LUT via HALD: https://photography.tutsplus.com/tutorials/how-to-lightroom-preset-into-lut--cms-39980
