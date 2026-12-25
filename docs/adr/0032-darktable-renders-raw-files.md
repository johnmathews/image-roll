# darktable 5.8.0 renders RAW files

**Status:** accepted (2026-12-23). Nothing is built yet: the render stage is #94.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Phase 3 (#94) needs an engine that turns a RAW file into an image a LUT can change. Engines were tried on public X100VI samples in a container on a Mac (arm64), not on the guest (amd64). John approved darktable on 2026-12-23, with the plan.

## 2. Decision

1. darktable renders RAW files, pinned at 5.8.0.
2. One full recipe goes with the pin. It lists every module explicitly and adds none of darktable's automatic defaults. The output is a 16-bit TIFF.
3. image-roll's own code applies the LUTs to that TIFF. The same code can then serve JPG and HEIC.
4. rawpy stays for previews.

## 3. Why this version

1. Debian 13 packages 5.0.1, and its backports 5.4.1. 5.4.1 failed on a lossy RAF, and 5.8.0 rendered both the lossy and the lossless sample. No test of 5.0.1 is recorded.
2. Default output moved between 5.4.1 and 5.8.0 by a mean ΔE00 of 0.56, with a maximum of 23. Repeat runs of one version were bit-identical.
3. The matching LUT is fitted to one engine's output, so an upgrade means a refit. The pin moves only with one.

## 4. Alternatives

| Engine | Peak memory, 40 MP | Against it |
| --- | --- | --- |
| RawTherapee 5.11 | 1.78 GB | saves little memory. It rendered the lossy sample too |
| rawpy 0.28.0 | 0.68 GB | no lens correction |

darktable's own LUT module also works without a display. Trial numpy code matched it to a mean ΔE00 of 0.001. The engines' image quality was not compared by eye.

## 5. Consequences

1. **Memory is not yet shown to be enough.** darktable peaked at 1.93 GB on the Mac, worked under a 1700 MB limit and was killed at 1500 MB. The guest had about 1.76 GB available. A test render on the guest (#94, W5) settles it. If it fails, another ADR supersedes this one.
2. Renders run one at a time, never beside an analysis.
3. Whether the result comes close enough to Lightroom is also open, and is measured on photos the fit has not seen.
