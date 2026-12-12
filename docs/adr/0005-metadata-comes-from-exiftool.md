# File metadata comes from exiftool

**Status:** accepted (2026-12-12).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Shot grouping needs capture time, camera make and model, and the Live Photo identifier from RAW files of many makes, JPEG, HEIC, DNG and video containers. No pure-Python library reads all of these, and the pipeline may not assume one camera.

## 2. Decision

1. Metadata is read by running the `exiftool` binary with JSON output, in batches.
2. The code depends on a small `MetadataReader` protocol. `ExiftoolReader` implements it, and tests may pass a fake.
3. exiftool 12.88 or later is required. From that version the Apple Live Photo tag is named `ContentIdentifier` on the still and on the MOV, and large-file support is on by default.
4. A named set of further tags (burst mode, sequence number, lens and the like) is kept as JSON beside the mapped fields, so later features need no second read. `EXTRA_TAGS` in `metadata.py` is the list.

## 3. Consequences

1. exiftool is a system dependency on every host and in the container image.
2. A missing binary is an `ImageRollError` that names it and says how to install it.
3. A new camera or format works when exiftool reads it, with no code change.
4. The tag mapping has been checked against exiftool's source and against generated files. It has not been checked against a real X100VI RAF or an iPhone Live Photo.
