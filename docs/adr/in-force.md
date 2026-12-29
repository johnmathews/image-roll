# Decisions in force

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-28 ([the digest check](../../scripts/check_adr_digest.py)). **Supersedes:** none. **Covers:** `docs/adr/`.

> Purpose
>
> What is decided now, by topic, for anyone about to change image-roll. Each bullet names the
> ADRs that hold it. The ADR wins on why, and the code and specs win on what the system does.
> The README's decision table records the product decisions made before the build.

## 1. Code layout

- One installable package, `image_roll`, under `src/`. The pipeline's parts are its subpackages. (0001)

- **In force:** 0001

## 2. Catalogue

- The catalogue is one SQLite database with numbered SQL migrations, opened with the rollback journal. Its path can be moved to local disk. Only `Catalogue` runs SQL. (0002)
- A file's stage, a shot's decision and a roll's state change only through `Catalogue`, which refuses illegal moves and logs every change in the same transaction. (0003)
- `Catalogue.deletable_files` alone says which files may be deleted. An event is deleted only when `retire_roll` moves a finished roll into the retired tables, which keep each file's checksum, fate and times. (0003, amended 2026-12-12)
- A roll under review, with every file at `inbox`, can be removed from the catalogue (`image-roll remove-roll`). It leaves through the same retired tables, marked `removed`. Its name stays taken, its files are not touched, and ingest imports them again. (0003, amended 2026-12-12)
- File metadata comes from exiftool 12.88 or later, behind a `MetadataReader` protocol. (0005)

- A card file is a duplicate only while its catalogued copy is on disk with its recorded size: in the inbox, or in `library/` once it is archived. Otherwise ingest stops and makes no roll: before it copies anything when the card file's path and size match the catalogued file, and after the copy, which it removes, when they do not. Sidecars may share content. (0008, amended by 0015)
- A card file that was set aside or deleted, in a live roll or a retired one, is known and discarded: ingest skips and counts it. A file of a roll backed out before approval is imported again. A closed roll has no inbox folder and gives no warning. (0008, amended 2026-12-12)

- **In force:** 0002, 0003, 0005, 0008

## 3. Files on disk

- A card is never written to. A roll in the inbox is read-only until it is closed. Promote copies. (0010)
- After a roll's upload is recorded, each kept original moves to `library/YYYY/MM/DD/` by capture date. Closing the roll verifies those copies, removes the keepers' inbox copies and renames what remains, the files of the shots not kept, to `_rejected/<roll>/`. (0010)
- A file is deleted only when it is a verified duplicate of a `library/` copy, or its shot was not kept, its roll's upload is recorded and 14 days have passed. (0010, 0013)
- Until the sweep has deleted one, the shots that a closed roll did not keep can come back under review: `image-roll bring-back` makes them a new, undecided roll, renames the folder back into the inbox and retires the old roll with its kept files. It is a command, and the app has no button for it. (0051, amends 0010)
- The archive and the close are built ([promote-upload.md](../promote-upload.md) §13 and §14), and so is the deletion after 14 days: the daily sweep ([promote-upload.md](../promote-upload.md) §15). Replaced: 0004 → 0010.

- Ingest reads a new card file once: it checksums the bytes as it writes the copy, then reads the copy back from the NAS, past the page cache, while it copies the next file. A card file whose path and size match a catalogued file is read and checksummed before any copy, and written only when its content is new. A copied duplicate is removed from `.incoming`. Two reads of the card no longer have to agree. ([ingest.md](../ingest.md) §3.3 and §5.) (0015)

- **In force:** 0010, 0015, 0051
- **Superseded:** 0004

## 4. Upload

- A roll is uploaded only when immich-go exits 0 with a clean log. `READY` is renamed before immich-go starts, and a failure leaves a `FAILED` marker and waits for a person. (0006)

- A later run records a roll as uploaded only when its folder carries the `UPLOADED` marker a clean run wrote. `READY` beside `FAILED` asks for a retry. One promote of a roll runs at a time, and it ships exactly the shots that were marked keep when the roll became `approved`. (0009, 0013)

- A file immich-go leaves out of a clean upload (a `WARN` file event such as `discovered unknown file`) is recorded as not in Immich, in the same transaction that records the upload. A duplicate of an asset Immich holds counts as in Immich when the checksums match (0019). The file still moves to `uploaded`, is archived into `library/` and loses its inbox copy at the close. The summary and the review API name it. (0014)

- The fact outlives the roll: a retired file keeps the reason Immich did not take it. A file retired before schema 14 reads as not known, never as in Immich. Schema 14 is one-way. ([catalogue.md](../catalogue.md) §11.5.) (0049, in place of 0014 §3 item 4)

- Every upload tags each asset it adds `image-roll/<roll>`, so a roll can be found in Immich and cleared out of it by its tag. An asset Immich held before the upload gets no tag. (0018)

- A kept file is in Immich only when the log is clean and Immich holds its SHA-1 checksum. After a clean immich-go run, and before `UPLOADED` is written, upload checks every kept file it sent, sidecars and the files the log left out aside, with `POST /api/assets/bulk-upload-check`. A file Immich lacks is recorded as not in Immich (`not found in Immich by checksum`), and so is one only in its trash (`in Immich's trash`), through 0014's record. A check that cannot run fails the attempt with `FAILED`, and nothing is recorded. A dry run makes no check. (0019, amends 0014 and 0018)

- **In force:** 0006, 0009, 0014, 0018, 0019, 0049

## 5. Review app

- The review front end is a Vue 3 single-page app (Vite, Tailwind v4, TypeScript) in `frontend/`. It talks to the FastAPI review API over JSON, and FastAPI serves its built files. (0007)

- The app has its own login for one user: a signed session cookie and a scrypt password hash. The user name and the session secret are in the environment file, and so is the hash until the password is changed. Every route under `/api` needs a session, except the health check and the log-in route. The API side and the login screen are built. A login that the server holds back is refused at once with the seconds left, and the login screen counts them down. (0011, amended by 0016)

- Once the password is changed, in the app (`POST /api/account/password`) or with `image-roll reset-password` on the server, the catalogue's `account` row holds its hash and the environment file's no longer logs in. The login reads the catalogue at every check. A new password has 15 to 1024 characters and no other rule, and a wrong current password counts toward the login's failures. A new hash ends every session through the cookie's stamp, and the changing browser gets a new cookie. `reset-password --forget` gives the environment file's password back. Schema 6 is one-way. (0016)

- A shot is undecided or keep, and there is no rejected state. Promote and Approve keep only the shots marked keep; every other shot is set aside at close and deleted 14 days later. A roll with nothing kept needs a second confirmation (`--keep-nothing`, `keep_nothing`), and `--keep-all` keeps everything. The names `rejected`, `set_aside`, `_rejected/` and the stored value `reject` stay as internal names; an old `reject` decision reads as undecided. A roll approved before this rule keeps what it kept. Past review, the roll header's third count reads "rejected" (words decision, 2026-12-13). (0013, amended by 0056)

- A shot is also viewed or not (`shots.viewed`). Moving on from the focused shot marks it, L on the roll's last shot included, and so does a decision on it. Under review a kept shot is Kept, one viewed and not kept is Rejected, with a red cross, and any other is Not viewed. No reject is stored, and approval, upload, close and sweep never read it: every shot that is not kept is set aside, viewed or not. An undo gives back what a shot had before the action, and a mark from only moving on is no action. Schema 16 is one-way. ([catalogue.md](../catalogue.md) §4, [api.md](../api.md) §4.27.) (0056, amends 0013)

- Docs search goes through the image-roll server, behind its login, to the documentation server's REST API. Passages: `GET /api/search` with `source=image-roll` and a service token, kept from a rerank score of -5. An answer: `POST /api/chat/stream` with no token, so the chat runs on the public scope and reads only the sources marked public there (image-roll is one), relayed as server-sent events that cite only image-roll's docs. Three settings, no defaults, all or none: the API's address, the token, and the documentation web app's address for links. The browser never sees the address or the token, every failure is one "didn't answer" state, and the web app logs at startup a token the documentation server doesn't know. ([api.md](../api.md) §1.4.) (0017)

- With no login, `serve` refuses to listen on an address that is not loopback. `IMAGE_ROLL_LOCAL_PORT_ONLY=1`, for a port published on this machine only, is the one way through, and the container image does not set it. A login with the public demo password is refused there too. ([api.md](../api.md) §1.2 item 9.) (0020)

- A kept shot can hold 1 to 5 stars (`shots.rating`), and no other shot holds any: clearing a keep clears them, they change only under review, and an undo restores the keep and the stars together. Promote writes `<file>.<ext>.xmp` with `xmp:Rating` beside each RAW, rendered and video file of a rated keeper in the staging copy, never beside an original; a Live Photo's video gets none. A shot with its own catalogued `.xmp` gets none and reaches Immich unrated. The generated sidecars are not catalogued, and the archive deletes them from `30_done/`. Schema 7 is one-way. (0022)

- An edited render goes to Immich as its own asset, stacked on the shot's originals with the render as cover, and carries the roll's tag; the originals go to Immich unchanged and stay in `library/`. (0023)

- The reviewer's preferences, such as the depth overlay's colours (`depth_colours`: `hues` by default, or `ramp`), belong to the account: the catalogue's `preferences` table holds one row per preference set, and every browser reads the same value through `GET` and `PUT /api/preferences`. The names, values and defaults are in `image_roll.catalogue.preferences`, never in the schema, so a new one needs no migration. A change is all or none, and a name or value not taken is `422 preference_invalid`. The theme stays per browser. Schema 8 is one-way. (0030)

- **In force:** 0007, 0011, 0013, 0016, 0017, 0020, 0022, 0023, 0030, 0056

## 6. Versions

- image-roll follows the latest stable release of Immich, immich-go and every library and tool. A new major version of Immich is adopted only after a test upload passes on a test instance. Pins stay and are moved forward by a reviewed change. (0012)
- The server upgrades itself to the newest version that has passed every CI job, outside the quiet hours and while nothing runs. A version that does not work there is undone. Nothing that root runs changes without a person: a version whose `deploy/` differs waits. ([self-upgrade.md](../self-upgrade.md).) (0050)

- **In force:** 0012, 0050

## 7. Analysis

- Analysis reads one frame of each video through PyAV, whose wheels bundle FFmpeg: the first frame at or after 1 second, upright by the stream's rotation. It is cached as the video's proxies like a photo's. The video's analysis row holds that poster, or the reason there is none, and never a reading, score, rank or suggestion. ([analysis.md](../analysis.md) §2.5.) (0021)

- Ranking counts sharpness on its roll's scale: a straight line on `ln(1 + variance)` from the roll's 5th percentile (0.15) to its 95th (0.85), bending toward 0 and 1 beyond them, at least a factor of 4 wide. It is built from every photo shot's stored raw value, so a re-rank opens no image. "Blurry" (the tuned `blur_floor`) and "Soft" stay on the absolute score `v / (v + 100)`, so a roll blurred throughout still says so. ([analysis.md](../analysis.md) §5.2.) (0025)

- ONNX Runtime, on the CPU, is the one model runtime. Each model file is pinned by address, size and SHA-256 in `image_roll.analysis.models` and downloaded only by `image-roll models fetch`, at install, into `IMAGE_ROLL_MODELS_DIR` (beside the catalogue by default). Analysis never downloads, and refuses a file that is missing or the wrong size. The face models are MediaPipe's Face Landmarker as ONNX, served from image-roll's release `models-2026-12-17`, not the `mediapipe` package. The session opener switches ONNX Runtime's telemetry off before it loads, and the deploy runs every analysis with no network as a second layer: `deploy/bin/image-roll-analyse` starts it in a systemd unit that can open no IP connection and look up no name. ([analysis.md](../analysis.md) §11.) (0026)

- Supporting subjects come from D-FINE-S (COCO), pinned as the onnx-community export at a fixed Hugging Face commit, with its input (squash to 640 px, scale to 0..1) kept as constants. It agreed with 16 of John's 20 marks and takes 0.30 s a photo on the guest. Apache-2.0. (0027)

- Depth comes from MiDaS v2.1 small at 256 px, the official ONNX export from the MiDaS release `v2_1`. The five depth models agreed with 10 to 12 of 20 marks, so the cheapest was picked, 0.07 s a photo on the guest. MIT. John set a low weight and may revisit it. (0028)

- The aesthetic score comes from NIMA (Inception-ResNet-v2, AVA), which agreed with John on 8 of 10 pairs, at a modest weight. No public ONNX file exists, so image-roll hosts its own export in the release `models-2026-12-18`, 0.16 s a photo on the guest. CC-BY-NC-SA-4.0 weights, PolyForm-Noncommercial-1.0.0 code: non-commercial only. (0029)

- **In force:** 0021, 0025, 0026, 0027, 0028, 0029

## 8. Rendering and edits

- An edit list is identified by the SHA-256 of the original it was made on, and a render by that checksum and its recipe. Neither is tied to a shot, a file row or a roll, so retiring a roll deletes no edit list. Cached render files can be rebuilt and are never the only copy of anything. The render cache ([render.md](../render.md) §2) and the table of edits ([catalogue.md](../catalogue.md) §16) are built, and so is the Edit view (#14, [edit.md](../edit.md)). (0031)

- An edit is one JSON document in the catalogue, by the checksum it belongs to, and it stays when its original is deleted. It changes only under review, and the roll's undo takes a change back. A save names the version it was made on, a hash of the document, and is refused when another one is stored. A preset that is gone changes no edit. ([catalogue.md](../catalogue.md) §16, [api.md](../api.md) §4.20.) (0046, which adds to 0031)

- The transaction that approves a roll freezes what each edited keeper's finished photo is made from, the LUT's bytes included, in the catalogue. The render queue's unit makes the photo from `library/` with no network, and the upload's service sends it after the close and puts it on top of one stack with the originals. ([promote-upload.md](../promote-upload.md) §17.) Neither happens in the quiet hours, and another recipe is used only when a person asks for it. (0048, which carries out 0023)

- An edit reads the RAW when it has a preset or changes the tones: exposure, contrast, a curve, black and white points. An edit of the shape alone (crop, straightening, perspective) reads the JPG or HEIC. A shot with one of the two uses what it has, and one without a RAW takes no preset. A shot has one edit list, which belongs to the checksum of its RAW, or of its JPG or HEIC when it has no RAW, and names the file it reads. The shape is one for both files, and marks the same part of the scene in each. A preset is offered only for its own camera and recipe. A RAW without a preset starts from Lightroom's default look, the LUT of `no-preset`, or from the plain render where that LUT does not fit. (0043)

- A shape is measured in the RAW's frame, or in that of the shot's only file. The camera's JPG or HEIC lies in the middle of it by definition, and what is measured is how the RAW lies beside it. A wrong place is never used. Where none is found, the whole RAW is the frame and the app asks to check the crop. The document keeps the crop as a hand drew it, and the browser and the server both work out its ratio and the nearest crop with no empty corner. No crop means the camera's edge, on both files. A crop shows the same part on both, unless `beyond_camera` says that a hand drew it beyond the JPG on the RAW. Then it has the RAW's room, and the JPG cuts it. Perspective is what aiming a camera of 35 mm elsewhere would have done. ([edit.md](../edit.md) §1.) (0045, which carries out 0043)

- A photo can be turned by quarters, as part of its shape. The file is turned first, and the crop, the ratio, the straightening and the perspective hold for what is seen after that. A press turns the whole picture, crop included, and four give the same document. `frame` and `place` are those before the turn. The server turns the edit that it has stored, so no version is sent. ([edit.md](../edit.md) §1.9, [api.md](../api.md) §4.26.) (0053, which adds to 0045 and 0046)

- darktable, pinned at 5.8.0 with one full, explicit recipe, renders RAW files to a 16-bit TIFF. image-roll's own code applies the LUTs to it, and rawpy stays for previews. An engine upgrade means a refit of the matching LUT. Renders run one at a time and never beside an analysis. On the guest this recipe took about 30 s a photo inside a limit of 2200 MB, and the review app stayed quick, so the memory is enough. A roll's photo gets a LUT in the Edit view and in its finished photo ([edit.md](../edit.md)). `image-roll render` applies none. ([render.md](../render.md).) (0032)
- The app asks for a render with a small file in `render-queue/` beside the catalogue, and a systemd path unit starts `image-roll render-queue`, which prepares the photo asked for last first. The queue gives way to an analysis after the photo it is on, and the analysis waits for that photo, 15 minutes at most. A render started by hand neither waits nor is waited for. Edited and then kept photos are prepared last and without a request, and stop for an analysis, an ingest, a request or a render started by hand ([render.md](../render.md) §10.6). After the render the queue makes the picture the browser edits: 2048 px, 16 bits, before any LUT, as plain numbers. It goes when its roll is closed. ([render.md](../render.md) §10.) (0044)

- One recipe renders every camera's RAW files: twelve modules, lens correction among them, with empty parameters where darktable works the settings out from the file. Its automatic presets are off and its resource level is pinned. A render's identity is a hash of the recipe, the options and the engine's version, so any change makes another render and needs a refit of the matching LUT. ([render.md](../render.md) §3.) (0033)

- A render keeps the exposure compensation set on the camera, as Lightroom does. darktable would undo it, so exiftool sets it to 0 in the scratch copy darktable gets. The original is never written, and a copy whose tag cannot be set gets no render. The tags are part of the recipe's identity. ([render.md](../render.md) §3.1.) (0036)

- A LUT holds for one preset, one camera make and model and one recipe, and a record beside it says which. A photo is judged whole but for the outer 1% and what the export lacks beside it, at about 1,000 pixels on the long side. ([matching.md](../matching.md).) (0034 items 1, 3 and 6)

- Each folder of exports gives one LUT, fitted from the render, with the preset's chart as its start, or no change when the preset's own strong tone settings spoilt the chart. The photos are dealt into five groups by capture time, and a LUT fitted without a group judges it, so fewer than five scenes are refused. A photo passes at a median CIEDE2000 of 3 and a 95th percentile of 8, and fails badly over 6 or 16. A preset passes when at most one photo in five does not, and none fails badly. A photo that cannot be compared counts as not passing. ([matching.md](../matching.md) §2 and §5.) (0037, in place of 0034 items 2, 4 and 5; its item 1 amended by 0052)

- Before the LUT, a photo's exposure and contrast change by a rule that reads two figures of its render. The rule is learned with the LUT, from the same photos, so a photo is judged by a rule that saw nothing of its group. The record beside the `.cube` holds the rule, so the `.cube` alone is not the whole preset. A folder whose fits have fewer than six scenes gets no rule. John's first five presets pass on the present recipe. ([matching.md](../matching.md) §4.3.) (0038, which adds to 0037 item 1)

- `image-roll presets check` judges the presets exported from Lightroom and keeps its results as files in `10_cull/preset-check/`, each named by a hash of what it was made from. One changed export takes the verdicts of its whole preset, since each photo is judged by a LUT fitted to the others. The app's Presets page only reads them. The catalogue holds nothing of the check. The exports and RAW copies in `presets/` are a person's own, and no command writes there. ([presets.md](../presets.md) §7.) (0035)

- A preset has three sliders for its look, Shadows, Midtone contrast and Highlights, from -100 to 100 and the same for all of its photos. The catalogue holds them by the name of the preset's folder. They are a tone curve on the finished picture, after the match: the check never reads them, and saving changes no score or verdict. The browser draws the curve. Rendered photos get it with the Edit view (#14). ([presets.md](../presets.md) §7.6.) (0039)

- After its sliders a preset can have a curve: the level of its darkest and lightest tone, and up to 5 points between them, in whole tones from 0 to 255. Tones never change places. The sliders and the curve are saved together or not at all. The check reads neither. ([presets.md](../presets.md) §7.6.) (0041, which adds to 0039)

- A preset can have a black and a white point, from 0 to 100: how far each photo's own darkest 0.1% goes to black and its lightest 0.1% to white. They act before the sliders, and they are saved with the sliders and the curve. The browser reads each photo's tones from its reduced picture. The check reads neither point. ([presets.md](../presets.md) §7.6.) (0042, which adds to 0041)

- image-roll does not copy Lightroom's local effects, and does not set a photo's black and white points or a tone curve by itself. Both were tried and gained too little or did harm. Black and white points and a curve that a person sets are on the preset (0041, 0042), and for one photo they belong to the Edit view (#14). ([matching.md](../matching.md) §4.4.) (0040)

- When a person asks for it, the server works out an exposure from the photo's light and saves it as the edit's own, up or down. At most 8% of the photo turns plain white, and a fine photo is left alone. While the RAW of an edit without a preset is not ready, the app shows a quick version made from the JPG or HEIC, and marks it. Edited photos are prepared before kept ones. ([edit.md](../edit.md) §2 and §3, [render.md](../render.md) §10.6.) (0054, which adds to 0040 and 0043)

- Undo takes back a roll's last action, whatever it was, and redo brings back what was undone last. A redo is a new action in the event log, and a new action that is no redo ends what a redo can reach. A press that changed nothing and moved on to the next shot counts as an action on screen alone. In Edit, in crop mode and in the preset's sliders the steps are that screen's own. An approval is never undone. ([api.md](../api.md) §5, [frontend.md](../frontend.md) §6.) (0055)

- **In force:** 0031, 0032, 0033, 0035, 0036, 0037, 0038, 0039, 0040, 0041, 0042, 0043, 0044, 0045, 0046, 0048, 0052, 0053, 0054, 0055
- **In force in part:** 0034
- **Superseded:** 0024
