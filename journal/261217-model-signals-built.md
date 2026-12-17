# Model signals built: closed eyes, subject sharpness, look-alikes

> Purpose: what batch 2 of Phase 1 (#76) built on the models John picked, the choices made on the way, and what is still open. The measurements behind the picks are in [261217-model-measurements.md](261217-model-measurements.md).

## 1. What was built

1. **Model store** ([ADR-0026](../docs/adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)). Five pinned files, fetched once by `image-roll models fetch` and checked by `image-roll models check`. The face models come from image-roll's own release `models-2026-12-17` (D13). ONNX Runtime's telemetry is switched off before the library loads. Analysis tests cannot reach the network.
2. **One model at a time.** Each model pass loads its files, measures every preview and lets them go before the next pass loads, so peak memory is the largest single model (U²-Net, about 1 GiB on the guest). A missing or wrong model file refuses the roll before any image is read (D5).
3. **Closed eyes.** Blink of 0.5 or more on a face at least 160 px wide whose head tips down less than 10° (D14); a suggested skip with the reason "Eyes closed" (D2). On the real roll: the 4 frames John marked shut, plus 726 (open, head tipped up) and shot 4 (unmarked).
4. **Subject sharpness.** Laplacian variance inside U²-Net's mask, on the roll's own scale; no subject under 0.2% of the frame (D9). Blurry and Soft read the subject when there is one (D3). Default weights: whole frame 0.8, subject 2.4, which pick the better frame in 16 of the 20 groups John marked (today's picks: 1 of 20).
5. **Look-alike groups.** CLIP ViT-B/32 embeddings join groups that have any pair at cosine 0.951 or more, transitively (D8). On the real roll, 356 groups become 262. The threshold is `look_alike_similarity` in the tuning file and takes effect on `analyse` (D4).
6. **Sliders mockup.** John picked a panel beside the review view (D15); built in a later batch.

## 2. Choices made on the way

1. The demo build and the tests run without model files: they pass no model signals and no look-alike pass. Production analysis runs all three by default. CI never downloads a model.
2. The closed-eyes and look-alike thresholds are module constants or tuning keys that take effect on `analyse`: the catalogue stores one reading per signal and shot, and no migration was wanted.
3. A merged look-alike group takes the kind `similar`, which the schema already allows.
4. "Eyes closed" is searchable like the other reasons: `eyes closed`, `closed eyes` or `eyes` finds it, and the "Eyes closed (2 of 5 faces)" form too, by a match on the reason's start that is always a query parameter (review finding on #79).

## 3. Still open

1. D16: subject sharpness needs about three times the weight of whole-frame sharpness, outside the mockup's 0–1 slider range.
2. The head-pitch cut-off rests on 13 frames; John's test on a new roll (W13) checks it.
3. Analysis now takes about 15 minutes for a 900-photo roll on the guest, most of it U²-Net. The deploy blocks outbound network for analysis as the second telemetry layer.
