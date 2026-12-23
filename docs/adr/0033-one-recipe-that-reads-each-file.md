# One render recipe that reads each file's own settings

**Status:** accepted (2026-12-23).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

[ADR-0032](0032-darktable-renders-raw-files.md) asks for one full recipe that lists every module. The matching LUT will be fitted to its output, so changing it later means a refit and new renders.

A recipe exported from darktable for one photo holds that photo's black level, white balance and lens. On another camera's file those are wrong, and pipeline code may hold nothing that belongs to one camera.

A module listed with empty parameters makes darktable 5.8.0 work them out from the file at hand. That is in its source (`develop.c`), and Fujifilm, Nikon and iPhone files rendered well with it.

## 2. Decision

1. One recipe for every camera, shipped as `recipe.xmp`: twelve modules in darktable's order.
2. Modules whose settings depend on the file have empty parameters. Orientation, the tone curve and the output are fixed in the recipe.
3. darktable's automatic presets are off. Lens correction is on, listed like any other module.
4. The tone curve is `sigmoid` with its defaults.
5. The resource level is pinned to `mini`.
6. A render's identity is a hash of the recipe, the options that decide pixels, and the engine's version.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| darktable's defaults, no recipe | what it adds depends on version, settings and camera |
| a recipe per camera | a new camera renders wrongly until someone writes one |
| no lens correction | saves 0.2 GB at the default level, none at `mini`. Lightroom corrects lenses, so comparisons would be off at the edges |
| the default resource level | follows the machine's memory: other tiles, and about 0.002% of pixels differ |

## 4. Consequences

1. The matching LUT is fitted to this recipe. Any change to it gives new renders and needs a refit.
2. Empty parameters are defined by darktable's code, not by a documented promise. An engine upgrade has to check them again.
3. A lens that neither the file nor Lensfun describes is left uncorrected.
4. The look was judged by eye on three photos of one scene and two other cameras' files. Closeness to Lightroom is not measured yet.
