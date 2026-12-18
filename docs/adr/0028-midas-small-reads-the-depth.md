# MiDaS v2.1 small reads the depth

**Status:** accepted (2026-12-18).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

Depth layering (#81) splits a frame into foreground, middle and background. Five depth models were measured on the guest and a real roll against John's marks on 20 frames. The full tables are in `journal/261218-composition-measurements.md`. John picked at gate G1 (2026-12-18, D20).

## 2. Decision

1. Depth comes from MiDaS v2.1 small at 256 px. All five models agreed with 10 to 12 of the 20 marks, so none was clearly better, and the cheapest was picked.
2. On the guest it takes 0.07 s a photo at 2 threads, with a 284 MiB peak.
3. The pin is the official ONNX export in the isl-org/MiDaS release `v2_1`, `model-small.onnx`, 66,764,249 bytes. Input: the frame squashed to 256 by 256 (bicubic), scaled to 0..1, normalised by ImageNet's mean and spread. Output: relative inverse depth, larger is nearer.
4. Licence: MIT (the MiDaS repository). Licences did not filter the candidates (D19).
5. John chose a low weight for depth and may revisit the model (D27).

## 3. Rejected

1. Depth Anything V2 Small at 518 px agreed with 12 of 20 marks, one more than the pick, and costs 2.0 s a photo: about 30 minutes for a roll of 900.
2. Depth Anything V2 Large did not fit the guest's memory.
3. The other models agreed with 10 to 12 marks at no gain.

## 4. Consequences

1. `models fetch` downloads 67 MB more, from GitHub.
2. The depth pass (W7) works on relative depth within one frame, never across frames.
3. Moving to a larger model later is a reviewed change to the pin, and costs a re-analysis.
