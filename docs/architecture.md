# Architecture

**Status:** active. **Last updated:** 2026-12-28. **Last verified:** 2026-12-23 for §4 only, by listing every import and outbound call in `src/image_roll/`; the rest on 2026-12-14 ([test suite](../.github/workflows/ci.yml)). **Supersedes:** none. **Covers:** `src/image_roll/`.

> Purpose
>
> How image-roll's code is organised and which module owns what, for an engineer or agent about
> to change it. The product design is in the [README](../README.md). Decisions and their reasons
> are in the [ADR digest](adr/in-force.md).

## 1. The pipeline

A roll moves through folders on one dataset. Each stage reads one folder and writes the next.

```
card or folder ──ingest──▶ 00_inbox/<roll>/   read-only once complete
                           10_cull/           catalogue, previews, weights, progress
               ──promote─▶ 20_outbox/<roll>/  + READY
               ──upload──▶ 30_done/<roll>/    after immich-go succeeds
               ──archive─▶ library/YYYY/MM/DD/ kept files, by capture date
               ──close───▶ _rejected/<roll>/  files not kept, for 14 days
               ──sweep───▶ (deleted)          and the roll leaves the catalogue's live tables
```

Beside that line, `image-roll render` turns a roll's RAW files into 16-bit TIFFs in the cache under `10_cull/previews/`. It moves no file of a roll. A person starts it, or the app asks for one photo: it writes a request into `render-queue/` beside the catalogue, and a systemd unit runs `image-roll render-queue`, which also makes the reduced picture the browser edits ([render.md](render.md) §10). The same unit prepares the edited and the kept photos before anyone opens them.

`image-roll presets check` stands apart from the rolls: it reads RAW copies and exports that a person put in `presets/`, and writes verdicts and pictures to `10_cull/preset-check/` for the app's Presets page ([presets.md](presets.md) §7).

`30_done/<roll>/` is a stop on the way: the archive moves each kept file on to `library/` and removes the folder once it is empty ([promote-upload.md](promote-upload.md) §13). The close removes the keepers' inbox copies and renames what remains of the inbox roll to `_rejected/<roll>/` (§14). The daily sweep deletes those files 14 days later and retires the roll (§15). So a finished roll leaves two things: its kept files in `library/` and a short record in the catalogue. `00_inbox/.incoming/` and `20_outbox/.staging/` hold work in progress. A folder appears in `00_inbox/` or `20_outbox/` only by an atomic rename, so a half-copied roll is never mistaken for a complete one.

## 2. Modules

| Package | Owns | Doc |
| --- | --- | --- |
| `image_roll.config` | `Settings` and every pipeline path | [development.md](development.md) |
| `image_roll.errors` | `ImageRollError`, the error a person reads | [development.md](development.md) |
| `image_roll.lut` | the colour chart, exported charts and creative profiles as `.cube` LUTs, applying a LUT to a 16-bit sRGB picture, fitting one LUT per preset and camera with a rule for each photo's own change before it, and judging both on photos they have not seen. Reads no catalogue and no dataset | [presets.md](presets.md), [matching.md](matching.md) |
| `image_roll.edit` | from a render to a finished picture: the photo's own change with a person's own, the LUT, the preset's look and the photo's curve by the browser's formula, and the shape by the browser's maths: crop, straightening and perspective. Also where a RAW lies beside its JPG, and the form a page gets a LUT in. Reads no catalogue and no dataset. The render queue uses the place, and the web app the rest, for the photo with its edit | [presets.md](presets.md) §7.6, [edit.md](edit.md) |
| `image_roll.presets` | `image-roll presets check`: judging the presets exported from Lightroom with the render stage and the LUT tools, what it writes for the app's Presets page, and which of its LUTs a photo can have | [presets.md](presets.md) §7 |
| `image_roll.originals` | where a catalogued original is now: inbox, `library/`, set aside or gone | [analysis.md](analysis.md) |
| `image_roll.preview_cache` | the names of the cached files under `10_cull/previews/`, renders included, and the only code that removes them. Its clean-up takes a roll's requests out of the render queue too | [analysis.md](analysis.md) |
| `image_roll.readback` | reading a stored file's checksum from the disk or the NAS, not from memory | [ingest.md](ingest.md) §5 |
| `image_roll.cli` | the `image-roll` command and command registration | [development.md](development.md) |
| `image_roll.catalogue` | models, the SQLite store, file formats, metadata, shot grouping | [catalogue.md](catalogue.md), [shots.md](shots.md) |
| `image_roll.ingest` | copy, verify, and turn a card or folder into a roll | [ingest.md](ingest.md) |
| `image_roll.analysis` | previews, burst grouping, signals, scoring on the roll's sharpness scale, the model passes that run one model at a time, and the pinned model files with their fetch and their ONNX Runtime sessions | [analysis.md](analysis.md) |
| `image_roll.promote` | copy kept shots to the outbox | [promote-upload.md](promote-upload.md) |
| `image_roll.upload` | run immich-go, record the upload, archive the kept files into `library/`, and close the roll | [promote-upload.md](promote-upload.md) |
| `image_roll.retention` | the daily sweep, which deletes set-aside files after 14 days and retires finished rolls, `remove-roll`, and `bring-back`, which puts the photos a closed roll did not keep under review again | [promote-upload.md](promote-upload.md) §15, §16 and §18 |
| `image_roll.progress` | the progress files of running ingests, analyses and renders, and reading them for the app | [ingest.md](ingest.md) §9 |
| `image_roll.render` | the recipe, running darktable on one RAW file, checking its TIFF, `image-roll render`, and the app's queue: the requests, the reduced picture, the edited and kept photos ahead of time and `image-roll render-queue` | [render.md](render.md) |
| `image_roll.finished` | the finished photos of edits: what an approval freezes, making them in the render queue, sending them after the upload, and `image-roll finish` | [promote-upload.md](promote-upload.md) §17 |
| `image_roll.heavy_work` | the locks that keep a render or a preset check, and an analysis apart, and let the app's queue give way | [render.md](render.md) §6 |
| `image_roll.search` | reading a search query for shots, and the calls to the documentation server: its settings, passages and the relayed answer | [api.md](api.md) §1.4, §4.14 to §4.16 |
| `image_roll.web` | the review API, and serving the built front end | [api.md](api.md) |
| `image_roll.demo` | a drawn demo roll with every shot shape, and a made-up preset check | [api.md](api.md) |

Outside the package:

| Folder | Holds | Doc |
| --- | --- | --- |
| `frontend/` | the review app (Vue 3, Vite, Tailwind v4). Its build lands in `src/image_roll/web/static/` | [frontend.md](frontend.md) |
| `brand/design-system/` | the brand, its tokens and components | [brand.md](brand.md) |
| `deploy/` | the udev rule, the card-ingest script, the wrappers that analyse, render and check presets with no network, and the systemd units: the upload's path unit with its fallback timer ([promote-upload.md](promote-upload.md) §3.1), the sweep's timer, the render queue's path unit ([render.md](render.md) §10.2), and the script and timer that upgrade the server | [runbook.md](runbook.md), [self-upgrade.md](self-upgrade.md) |

## 3. The catalogue is the record

1. Every file of a live roll has a row: its roll, its shot, its checksum and its stage. A roll that is finished and swept is retired: its rows leave the live tables, and `retired_rolls` and `retired_files` keep its name and each file's checksum, fate and times ([catalogue.md](catalogue.md) §11).
2. The unit of work is a shot. A file always belongs to exactly one shot, and a decision applies to the whole shot.
3. A file's stage changes only through `Catalogue`, which accepts the moves in `LEGAL_STAGE_MOVES` and writes an event row in the same transaction ([ADR-0003](adr/0003-stage-changes-go-through-the-catalogue.md)). The retention methods are `mark_archived`, `close_roll`, `deletable_files`, `mark_deleted`, `retire_roll` and `remove_roll`. `deletable_files` alone says which files may be deleted.
4. The types in `image_roll.catalogue.models` carry no I/O. Every other module imports them.

## 4. Dependencies between modules

The list covers every module, the `cli.py` files included. It leaves out two imports many modules share: the package's version, and `image_roll.cli`, which the command modules import for a type only.

1. `errors`, `readback` and `catalogue.models` import nothing from the package.
2. `config` and `progress` import `errors` only. `heavy_work` imports `config` and `errors`.
3. `catalogue` imports `config` and `errors`. `catalogue.store` builds on the models, `catalogue.db`, `catalogue.preferences`, `catalogue.look` and `catalogue.edit`.
4. `ingest`, `analysis`, `promote` and `upload` import `catalogue`, `config` and `errors`, and they do not import each other. `ingest` and `analysis` also import `progress`. `ingest`, `promote`, `upload` and `retention` import `readback`. `analysis`, `upload` and `retention` import `preview_cache`, and `analysis` imports `originals` and `heavy_work`.
5. `retention` runs after those four. Beside `catalogue`, `config` and `errors`, it imports the close and the library lock from `upload`, and from `ingest` the notification sender and the helpers for a roll's folder and name.
6. `search` imports `config`, `errors`, `catalogue` and `analysis`. From `analysis` it takes the reasons a query can name, in `scoring`, `signals`, `composition`, `depth`, `detection` and `eyes`.
7. `web` imports `analysis`, `promote`, `upload`, `search`, `progress`, `catalogue`, `config` and `errors`, and the demo login from `demo.login`. It reads the preset check's results through `presets.record`, `presets.files` and `presets.fitted`, and takes the pass mark, one word, the errors and "no change" from `lut`. From `edit` it takes the form of a LUT for a page, what makes the photo with its edit, and the rule for an exposure. From `render` it takes the current recipe, the queue, the reduced picture's place, its size and what was measured with it, the camera's picture beside a RAW, the reasons, the wake for a kept or an edited photo, and when a photo may be ready. It never runs darktable. It imports `preview_cache`. It does not import `ingest`, `retention` or `presets.check`.
8. `demo` imports `ingest`, `analysis`, `promote`, `upload`, `progress`, `presets`, `render`, `lut`, `catalogue`, `config` and `errors`.
9. `lut` imports `errors`, the file formats and `FileKind` from `catalogue`, and the current recipe from `render`.
10. `render` imports `catalogue`, `config`, `errors`, `heavy_work`, `originals`, `preview_cache`, `progress` and, from `lut`, the test of an sRGB profile, the TIFF reader and a render's tones. From `edit` it takes the place of a RAW. It does not import `analysis`, whose libraries would take memory beside darktable. The command line, `lut`, `presets`, `demo`, `web` and `preview_cache` import it. `upload` takes the wake for the kept photos. `preview_cache` and `promote` take only `render.queue`, which imports nothing but `config`, `errors` and `heavy_work`.
11. `presets` imports `render`, `lut`, `heavy_work`, `progress`, the file formats from `catalogue`, `config` and `errors`. It opens no catalogue.
12. `edit` imports `lut`, `errors`, and the models of a look and an edit from `catalogue.look` and `catalogue.edit`. It opens no catalogue. `web` and `render` import it.

The front end reaches the pipeline only through the API under `/api`.

image-roll reaches these services:

- **Immich**, in three places: the immich-go that `upload` runs, the checksum check after it (`upload.immich_check`), and the ping behind `GET /api/settings` (`web.account`).
- **ntfy**, which `ingest` and `retention` post to with the standard library.
- **The documentation server**, whose REST API `search` calls with `httpx`: passages with a service token, and answers without one, on its public scope ([ADR-0017](adr/0017-docs-search-goes-through-the-image-roll-server.md)).
- **GitHub and Hugging Face**, from which `image-roll models fetch` downloads the model files at install ([ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)).

The browser calls only the review API.

## 5. How each rule is enforced

| Rule | Check |
| --- | --- |
| Originals are sacred | Rolls are read-only on disk after ingest. Tests compare the inbox tree before and after each operation. The systemd unit mounts the card read-only. Every sweep test compares `library/` and every open inbox roll before and after the sweep. Every render test compares the inbox, `library/` and `_rejected/`, and darktable only ever gets a copy. The preset check refuses to start when a folder it writes to and one it reads lead into one another, and its tests compare `presets/` before and after a run. |
| No silent loss | `Catalogue` refuses illegal stage moves and logs every change. Tests assert one event row per change. The sweep deletes only what `Catalogue.deletable_files` returns, after it checks each file's place, size and checksum. |
| Camera-agnostic | Tests fail if a camera make or model appears in the catalogue, ingest, analysis or render code. |
| Shots, not files | Fixture rolls cover every shot shape and each stage's tests run on them. |
| Decisions are written down | CI fails when an ADR is missing from the digest. |

Rules 1 and 2 were reworded on 2026-12-12 ([ADR-0010](adr/0010-keep-only-the-keepers.md)): an inbox roll is read-only until its roll is closed, and a file is deleted only when it is a verified duplicate of a `library/` copy, or its shot is not kept, its roll's upload is recorded and 14 days have passed. A shot is kept only when it is marked keep ([ADR-0013](adr/0013-keep-or-nothing.md)). The archive, the close and the deletion are built, each with its check. The archive's tests show that a kill at each step leaves a whole copy of every kept file in `30_done/` or `library/`, and that a second run changes nothing in `library/`. The close stops when a `library/` copy fails its checksum. The catalogue hands the sweep only files that meet all three conditions, and the sweep leaves any file that is not at its catalogued place with its catalogued size and checksum ([promote-upload.md](promote-upload.md) §15).

The first run on real hardware (2026-12-13) used a real card, real camera and phone files and a test Immich 3.4.2. [runbook.md](runbook.md) §8 lists each check and its result, and what is still to run.
