# The recipe keeps the camera's exposure compensation

**Status:** accepted (2026-12-25).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A photographer sets exposure compensation to make a photo brighter or darker. Lightroom keeps that. darktable's exposure step undoes it, because [ADR-0033](0033-one-recipe-that-reads-each-file.md) leaves the step to darktable's defaults. Lightroom's pictures were brighter than the renders by a step that grew with the setting, and one LUT cannot follow that.

The switch for this is one of seven settings of the step, and a recipe gives all or none. In darktable 5.8.0's source (`exposure.c`) others depend on the file: the exposure includes a DNG's own `BaselineExposure`, and a monochrome sensor gets another exposure and black level.

## 2. Decision

1. The exposure step keeps empty parameters.
2. exiftool sets the exposure compensation to 0 in the scratch copy darktable gets, once the copy's checksum is right. The original is never written.
3. The two tags darktable reads it from are set, whatever the camera or format. A copy with nothing to undo is not written.
4. The tags are read back. A copy that does not say 0 gets no render.
5. The tags are part of the recipe, and so of its identity.
6. The dynamic-range mode stays as darktable handles it.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| fixed exposure settings in the recipe | wrong for a DNG with a base exposure of its own, and for a monochrome sensor. A made-up DNG with a base exposure of +1 came out 1.03 stops too dark, and nothing said so |
| image-roll works the settings out for each file | repeats darktable's rules in this code, where an upgrade can break them silently |
| put the difference back after the render | the tone curve has been applied by then |

## 4. Consequences

1. Every render gets a new identity. The matching LUTs need a refit.
2. A render now needs exiftool, which ingest needs already.
3. A file exiftool cannot write is not rendered when it has compensation. Sixteen public files of nine RAW formats gave the same pixels as with darktable's own switch turned off.
4. An engine upgrade has to check which tags darktable reads.
