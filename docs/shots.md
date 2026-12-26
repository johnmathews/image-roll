# Shots, formats and file metadata

**Status:** active. **Last updated:** 2026-12-26. **Last verified:** 2026-12-26 ([tests](../tests/catalogue/test_shots.py)). **Supersedes:** none. **Covers:** `src/image_roll/catalogue/shots.py`, `src/image_roll/catalogue/formats.py`, `src/image_roll/catalogue/metadata.py`.

> Purpose
>
> How image-roll decides what kind of file it holds, what the file says about itself, and which
> files belong to one shot. For an engineer or agent changing ingest, analysis or promote, all of
> which work on shots.

## 1. Grouping rules

`group_into_shots(files)` takes the scanned files of one roll and returns one `ShotDraft` per capture. It is a pure function: the same files in any order give the same shots. Every input file lands in exactly one shot. No rule looks at a camera make or model. One rule reads a format name: rule 6 is about `.aae` sidecars alone.

Two files are in the same place when they share a folder and a stem. The stem is the file name up to its first dot, so `DSCF0001.RAF.xmp` has the stem `DSCF0001`. A leading dot stays part of the stem, which keeps `._DSCF0001.JPG` apart from `DSCF0001.JPG`.

The rules apply in this order.

1. **Same capture.** RAW and rendered files in the same place form one shot when their capture times lie within two seconds of the earliest one. A file with no capture time joins the earliest capture of its place. Same-place files further apart are different captures, which happens when a camera's file counter wraps. They become separate shots.
2. **Live Photo.** A video joins the shot that holds a rendered still with the same non-empty content identifier, anywhere in the roll. A still in the same place as the video wins. Stills and videos that share an identifier and no place form one shot together. A RAW already grouped with the still by rule 1 stays in the shot (a ProRAW DNG beside its HEIC and MOV), and the shape is still `live_photo`.
3. **Video.** Every other video is its own shot. A video that shares a stem with a still and has no matching content identifier is a separate shot.
4. **Other.** A file of kind `other` is its own shot.
5. **Sidecars.** A sidecar joins the shot of its companion. Dropping the sidecar's extension gives a name: `IMG.RAF.xmp` gives `IMG.RAF`. When a file with that exact name sits in the same folder, the sidecar joins that file's shot. Otherwise the sidecar joins a shot with the same stem in the same folder, which covers `IMG.xmp` and `IMG.AAE`. When several shots share that stem, a shot with a rendered still wins, then RAW, then video, then the earliest capture. A sidecar with no companion is its own shot of shape `other`. Two sidecars with the same bytes each stay with their own shot: the catalogue keeps one row per sidecar, and ingest leaves sidecars out of its duplicate check by content ([ingest.md](ingest.md) §3.1).
6. **An `.aae` with the letter O.** Apple Photos' "Export Unmodified Original" can name the edit sidecar of `IMG_0901.HEIC` `IMG_O0901.aae`, with the letter O. An `.aae` whose stem is `IMG_O` and digits, and which rule 5 gives no companion, joins the shot in its folder with the same stem less the O, chosen as in rule 5. With no such shot it is its own shot. A photo that is really named `IMG_O0901.HEIC` keeps its own `IMG_O0901.aae` by rule 5. No other name is read this way: `IMG_E0901.HEIC`, the edited picture an iPhone writes beside `IMG_0901.HEIC`, is a shot of its own, and `IMG_E0901.aae` goes with it by rule 5. Ingest asks the same rule (`sidecar_place`) which sidecars come along with a new photo ([ingest.md](ingest.md) §3.1). The rule holds when a roll is ingested. Rolls already in the catalogue keep their shots.

### 1.1 Shape

| Files in the shot (sidecars ignored) | Shape |
| --- | --- |
| A still and a video joined by rule 2 | `live_photo` |
| RAW and rendered | `raw+rendered` |
| RAW only | `raw` |
| Rendered only (one or more formats) | `rendered` |
| One video | `video` |
| Anything else | `other` |

A JPEG, a HEIF and a RAW from one capture are one `raw+rendered` shot.

### 1.2 Primary file, key and order

1. `files[0]` is the primary file: a rendered still when the shot has one, otherwise the RAW, then the video, then a file of kind `other`, then a sidecar. Analysis looks at the primary. The remaining files follow in the same kind order, then by path.
2. `capture_time`, `make` and `model` come from the primary. When the primary lacks one, the first file in the shot that has it supplies it.
3. The key is the primary's folder and stem as a POSIX path, for example `DCIM/100MEDIA/IMG_0001`. When two shots in a roll would share a key, the earlier capture keeps it and the later ones get `~2`, `~3` and so on. The primary's path breaks a tie in time. A suffixed key never takes a name that is another shot's own key.
4. Shots come back ordered by capture time, then key. Shots with no capture time come last.

## 2. Format registry

`classify(path)` returns a `FileKind` and a canonical lower-case format name. Only the last extension counts, in any letter case, so `IMG.RAF.xmp` is a sidecar.

| Kind | Extensions (format name when it differs) |
| --- | --- |
| `rendered` | `jpg`, `jpeg`, `jpe` (`jpeg`). `heic`, `heif`, `hif` (`heic`). `tif`, `tiff` (`tiff`). `png`, `webp`, `avif`, `jxl`, `gif`, `bmp` |
| `raw` | the extensions LibRaw reads, among them `raf`, `dng`, `cr2`, `cr3`, `crw`, `nef`, `nrw`, `arw`, `srf`, `sr2`, `orf`, `rw2`, `raw`, `rwl`, `pef`, `srw`, `x3f`, `3fr`, `fff`, `iiq`, `erf`, `mef`, `mos`, `mrw`, `kdc`, `dcr`, `gpr` |
| `video` | `mov`, `mp4`, `m4v`, `avi`, `mkv`, `webm`, `wmv`, `mxf`, `3gp`, `3g2`. `mts`, `m2ts`, `m2t` (`mts`). `mpg`, `mpeg` (`mpeg`) |
| `sidecar` | `xmp`, `aae` |
| `other` | every other extension, named by the lower-cased extension. A name with no extension, and a dot-file such as `.DS_Store`, is `unknown` |

The registry is keyed by format. An unknown file gets kind `other` and stays in the roll: ingest catalogues it and promote passes it through. `FORMATS` in `formats.py` is the full table.

## 3. Metadata mapping

`ExiftoolReader.read(paths)` runs exiftool once per batch of paths (500 by default) and returns a `FileMetadata` for every path it was given. The arguments go to exiftool on standard input, one per line, so a batch of any size fits and names with spaces or unicode need no quoting. A file exiftool cannot read, or cannot find, gets an empty `FileMetadata()`. `read_tags(paths)` returns the raw tags instead. The reader needs exiftool 12.88 or later and checks the version on first use. A missing or older binary raises an `ImageRollError` that names the binary, the version found, and how to install or point to a newer one (`IMAGE_ROLL_EXIFTOOL`).

`metadata_from_tags(tags)` maps one exiftool JSON object to a `FileMetadata`. Keys carry exiftool's family 1 group (`-G1`), for example `ExifIFD:DateTimeOriginal`.

| Field | exiftool tag, first match wins |
| --- | --- |
| `capture_time` | `Composite:SubSecDateTimeOriginal`, then `DateTimeOriginal` in any group, then `Keys:CreationDate`, then `QuickTime:CreateDate` |
| `utc_offset_minutes` | the offset inside the chosen timestamp, then `OffsetTimeOriginal` when the time came from `DateTimeOriginal` |
| `make`, `model` | `Make`, `Model`, preferring groups `IFD0`, `Keys`, `UserData` |
| `width`, `height` | `Composite:ImageSize`, then `ImageWidth` and `ImageHeight`, preferring group `File` |
| `duration_seconds` | `Duration` as a number of seconds, preferring groups `QuickTime`, `Composite` |
| `codec` | `CompressorID`, then `VideoCodec` |
| `content_identifier` | `ContentIdentifier` in any group, then `MediaGroupUUID`, the name older exiftool versions used |
| `extra` | `SequenceNumber`, `DriveMode`, `ImageCount`, `AutoBracketing`, `BurstUUID`, `LensModel`, `ISO`, `ExposureTime`, `FNumber`, `FocalLength`, `Orientation`, `Rotation`, `VideoFrameRate`, `StillImageTime` when present, plus `capture_time_source`, the tag the capture time came from |

### 3.1 Time zones

1. `capture_time` is the camera's local wall-clock time with no time zone, to sub-second precision. The mapping moves an offset inside a timestamp to `utc_offset_minutes` and keeps the clock time as the camera wrote it.
2. `Keys:CreationDate` is local time with an offset. Phones write it on video.
3. `QuickTime:CreateDate` is UTC by the QuickTime specification, and many cameras write local time there. Nothing in the file says which. The reader stores the value as written, leaves `utc_offset_minutes` empty, and records `QuickTime:CreateDate` in `extra["capture_time_source"]`. The reader never asks exiftool to convert it, because exiftool would use the time zone of the machine it runs on.
4. A zero or malformed date counts as missing, and the mapping tries the next tag in the list.

### 3.2 Dimensions

`width` and `height` are the stored pixel dimensions before any rotation. `extra["Orientation"]` (stills, EXIF values 1 to 8) and `extra["Rotation"]` (video, degrees) say how to turn them. A HEIC written with a clean-aperture crop reports its coded size.

### 3.3 What has not been checked

1. No test has checked the mapping against a real camera RAW or a real Live Photo. No such files are in the repository (evaluation finding F10).
2. The tests read a JPEG and a HEIC written by Pillow, and a half-second MOV written by ffmpeg with `Keys:ContentIdentifier` and `Keys:CreationDate` added by exiftool. They prove the reader, the batching and the mapping of those tags.
3. The still side of a Live Photo (`ContentIdentifier` in the maker notes) and the burst tags in `extra` come from reading exiftool 13.55's tag tables. exiftool cannot write maker notes into a file that has none, so no generated file exercises them.
4. A short real roll from each camera settles this. The check is to ingest it and compare the catalogue with the card.

## 4. Test support

`tests/support/rolls.py` builds a synthetic card that holds every shot shape in section 1, with the shots it should produce and a fake metadata reader. Later units test against it. `tests/fixtures/` holds the one committed binary, described in its README.
